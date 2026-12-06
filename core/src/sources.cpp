#include "sources.hpp"

#include "error.hpp"
#include "json.hpp"
#include "paths.hpp"
#include "progress.hpp"
#include "transport.hpp"

#include <algorithm>
#include <atomic>
#include <charconv>
#include <condition_variable>
#include <cstdint>
#include <exception>
#include <filesystem>
#include <limits>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <set>
#include <thread>
#include <utility>

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#else
#include <sys/stat.h>
#endif

namespace fs = std::filesystem;

namespace taco {
namespace {

constexpr std::size_t max_open_workers = 16;

// Detect aliases such as hard links and file:// paths.
std::string identity(const std::string& source) {
    std::string path = source;
    if (path.starts_with("file://"))
        path = file_uri_path(without_query(path));
    else if (has_uri_scheme(path))
        return "uri " + path;
#ifdef _WIN32
    const HANDLE file = CreateFileW(local_path(path).c_str(), 0, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                                    nullptr, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, nullptr);
    if (file != INVALID_HANDLE_VALUE) {
        BY_HANDLE_FILE_INFORMATION information{};
        const bool found = GetFileInformationByHandle(file, &information) != 0;
        CloseHandle(file);
        if (found)
            return "file " + std::to_string(information.dwVolumeSerialNumber) + ":" +
                   std::to_string((std::uint64_t{information.nFileIndexHigh} << 32) | information.nFileIndexLow);
    }
#else
    struct stat status {};
    if (::stat(path.c_str(), &status) == 0)
        return "file " + std::to_string(status.st_dev) + ":" + std::to_string(status.st_ino);
#endif
    std::error_code error;
    const fs::path resolved = fs::weakly_canonical(local_path(path), error);
    return "path " + (error ? path : utf8_path(resolved));
}

// Join workers on every exit path.
struct Workers {
    std::vector<std::thread> threads;
    ~Workers() {
        for (auto& thread : threads) {
            if (thread.joinable())
                thread.join();
        }
    }
};

// Report worker progress on the calling thread for R and Julia callbacks.
std::vector<Dataset> open_in_parallel(const std::vector<std::string>& sources, const std::string& cache_dir) {
    const std::size_t count = sources.size();
    std::vector<std::optional<Dataset>> opened(count);
    std::vector<std::exception_ptr> errors(count);

    std::mutex mutex;
    std::condition_variable wake;
    std::size_t finished = 0;
    bool moved = false;
    std::map<std::pair<std::size_t, std::string>, std::uint64_t> progress;

    // Workers share the caller's transport and release it before they exit.
    // Windows runs thread_local destructors under the loader lock, where
    // destroying a Karu client and joining its threads deadlocks.
    const std::shared_ptr<void> transport = current_transport();
    std::atomic<std::size_t> next{0};
    const auto open_one = [&](std::size_t index) {
        try {
            opened[index] = open_dataset(sources[index], cache_dir);
        } catch (...) {
            errors[index] = std::current_exception();
        }
    };
    const auto work = [&] {
        struct Release {
            ~Release() { shutdown_transport(); }
        } release;
        use_transport(transport);
        for (std::size_t index; (index = next.fetch_add(1)) < count;) {
            {
                const ProgressRedirect redirect([&, index](const std::string& phase, std::uint64_t done, std::uint64_t) {
                    const std::lock_guard lock(mutex);
                    progress[{index, phase}] = done;
                    moved = true;
                    wake.notify_one();
                });
                open_one(index);
            }
            const std::lock_guard lock(mutex);
            ++finished;
            wake.notify_one();
        }
    };

    // Destruct before the state captured by work.
    Workers workers;
    const std::size_t worker_count = std::min(count, max_open_workers);
    workers.threads.reserve(worker_count);
    try {
        for (std::size_t i = 0; i < worker_count; ++i)
            workers.threads.emplace_back(work);
    } catch (...) {
        if (workers.threads.empty()) {
            for (std::size_t index = 0; index < count; ++index)
                open_one(index);
            finished = count;
        }
    }

    // The aggregate total is unknown until all sources finish.
    const std::string phase = "downloading metadata of " + std::to_string(count) + " sources";
    bool reported = false;
    std::uint64_t done = 0;
    {
        std::unique_lock lock(mutex);
        while (finished < count) {
            wake.wait(lock, [&] { return finished == count || moved; });
            if (!moved)
                continue;
            moved = false;
            done = 0;
            for (const auto& [key, bytes] : progress)
                done += bytes;
            lock.unlock();
            report_progress(phase, done, 0);
            reported = true;
            lock.lock();
        }
    }
    for (auto& thread : workers.threads)
        thread.join();

    // Close the aggregate bar before any error, so a failed list leaves none open.
    if (reported)
        report_progress(phase, std::max<std::uint64_t>(done, 1), std::max<std::uint64_t>(done, 1));
    for (const auto& error : errors) {
        if (error)
            std::rethrow_exception(error);
    }
    std::vector<Dataset> result;
    result.reserve(count);
    for (auto& dataset : opened)
        result.push_back(std::move(*dataset));
    return result;
}

// Partition summaries may differ between sources (SPEC 7.5).
constexpr std::string_view split_counts = "split:counts";
constexpr std::string_view per_source_keys[] = {"extent", "taco:sources", split_counts};

bool per_source(std::string_view key) {
    return std::find(std::begin(per_source_keys), std::end(per_source_keys), key) != std::end(per_source_keys);
}

// Treat null and absent members alike.
bool same_collection(const json::Value& left, const json::Value& right) {
    const auto shared = [](const json::Value& value) {
        std::size_t count = 0;
        for (const auto& [key, item] : value.members)
            count += per_source(key) || item.is_null() ? 0 : 1;
        return count;
    };
    if (shared(left) != shared(right))
        return false;
    for (const auto& [key, item] : left.members) {
        if (per_source(key) || item.is_null())
            continue;
        const json::Value* other = right.find(key);
        if (!other || !json::equal(item, *other))
            return false;
    }
    return true;
}

struct Number {
    double value = 0;
    std::string text;
};

Number number_of(const json::Value& value) {
    std::string text(value.raw);
    if (text.find_first_of(".eE") == std::string::npos)
        text += ".0";
    return Number{json::number(value), std::move(text)};
}

bool leap_year(std::int64_t year) {
    return (year % 4 == 0 && year % 100 != 0) || year % 400 == 0;
}

// Parse the ISO 8601 forms accepted by Python's fromisoformat as UTC instants.
std::int64_t iso_micros(std::string_view value) {
    const std::string text(value);
    const auto bad = [&]() -> std::int64_t { fail("extent.temporal must hold ISO 8601 times: " + text); };
    while (!value.empty() && (value.front() == ' ' || value.front() == '\t'))
        value.remove_prefix(1);
    while (!value.empty() && (value.back() == ' ' || value.back() == '\t'))
        value.remove_suffix(1);
    std::size_t at = 0;
    const auto digits = [&](std::size_t count) -> std::int64_t {
        if (at + count > value.size())
            bad();
        std::int64_t number = 0;
        for (std::size_t i = 0; i < count; ++i) {
            const char c = value[at + i];
            if (c < '0' || c > '9')
                bad();
            number = number * 10 + (c - '0');
        }
        at += count;
        return number;
    };
    const auto next_is = [&](char c) { return at < value.size() && value[at] == c; };
    const auto expect = [&](char c) {
        if (!next_is(c))
            bad();
        ++at;
    };
    std::int64_t year = digits(4);
    expect('-');
    const std::int64_t month = digits(2);
    expect('-');
    const std::int64_t day = digits(2);
    constexpr std::int64_t month_days[] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    if (year < 1 || month < 1 || month > 12 || day < 1 ||
        day > month_days[month - 1] + (month == 2 && leap_year(year) ? 1 : 0))
        bad();
    std::int64_t hour = 0, minute = 0, second = 0, fraction = 0, offset = 0;
    if (at < value.size()) {
        if (!next_is('T') && !next_is('t') && !next_is(' '))
            bad();
        ++at;
        hour = digits(2);
        if (next_is(':')) {
            ++at;
            minute = digits(2);
            if (next_is(':')) {
                ++at;
                second = digits(2);
                if (next_is('.') || next_is(',')) {
                    ++at;
                    std::size_t places = 0;
                    while (at < value.size() && value[at] >= '0' && value[at] <= '9') {
                        if (places < 6) {
                            fraction = fraction * 10 + (value[at] - '0');
                            ++places;
                        }
                        ++at;
                    }
                    if (places == 0)
                        bad();
                    for (; places < 6; ++places)
                        fraction *= 10;
                }
            }
        }
        if (hour > 23 || minute > 59 || second > 59)
            bad();
        if (next_is('Z') || next_is('z')) {
            ++at;
        } else if (next_is('+') || next_is('-')) {
            const bool ahead = value[at] == '+';
            ++at;
            const std::int64_t hours = digits(2);
            std::int64_t minutes = 0;
            if (next_is(':'))
                ++at;
            if (at < value.size())
                minutes = digits(2);
            if (hours > 23 || minutes > 59)
                bad();
            offset = (hours * 60 + minutes) * (ahead ? 1 : -1);
        }
    }
    if (at != value.size())
        bad();
    // Days since 1970 from Howard Hinnant's days_from_civil.
    year -= month <= 2;
    const std::int64_t era = (year >= 0 ? year : year - 399) / 400;
    const std::int64_t year_of_era = year - era * 400;
    const std::int64_t day_of_year = (153 * (month + (month > 2 ? -3 : 9)) + 2) / 5 + day - 1;
    const std::int64_t day_of_era = year_of_era * 365 + year_of_era / 4 - year_of_era / 100 + day_of_year;
    const std::int64_t days = era * 146097 + day_of_era - 719468;
    const std::int64_t minutes = (days * 24 + hour) * 60 + minute - offset;
    return (minutes * 60 + second) * 1'000'000 + fraction;
}

// Cover the extents with the complement of their widest longitude gap.
std::pair<Number, Number> longitude_cover(std::vector<std::pair<Number, Number>> intervals) {
    std::sort(intervals.begin(), intervals.end(), [](const auto& left, const auto& right) {
        return left.first.value != right.first.value ? left.first.value < right.first.value
                                                     : left.second.value < right.second.value;
    });
    const Number first = intervals.front().first;
    Number reach = intervals.front().second;
    double best_gap = -std::numeric_limits<double>::infinity();
    Number west = first;
    Number east = reach;
    for (std::size_t i = 1; i < intervals.size(); ++i) {
        const auto& [start, end] = intervals[i];
        if (start.value - reach.value > best_gap) {
            best_gap = start.value - reach.value;
            west = start;
            east = reach;
        }
        if (end.value > reach.value)
            reach = end;
    }
    // Prefer a non-crossing interval on ties.
    const double wrap = first.value + 360 - reach.value;
    if (wrap >= best_gap) {
        best_gap = wrap;
        west = first;
        east = reach;
    }
    if (best_gap <= 0)
        return {Number{-180, "-180.0"}, Number{180, "180.0"}};
    return {west, east};
}

std::optional<std::string> extent_union(const std::vector<const json::Value*>& extents) {
    if (extents.empty())
        return std::nullopt;
    std::vector<std::pair<Number, Number>> intervals;
    std::optional<Number> south;
    std::optional<Number> north;
    const std::string* start = nullptr;
    const std::string* end = nullptr;
    std::int64_t earliest = 0;
    std::int64_t latest = 0;
    for (const json::Value* extent : extents) {
        const json::Value* spatial = extent->is_object() ? extent->find("spatial") : nullptr;
        if (!spatial || !spatial->is_array() || spatial->items.size() != 4 ||
            !std::all_of(spatial->items.begin(), spatial->items.end(),
                         [](const json::Value& item) { return item.kind == json::Kind::number; }))
            fail("extent.spatial must hold four numbers");
        const Number west = number_of(spatial->items[0]);
        const Number bottom = number_of(spatial->items[1]);
        const Number east = number_of(spatial->items[2]);
        const Number top = number_of(spatial->items[3]);
        if (!(west.value >= -180 && west.value <= 180 && east.value >= -180 && east.value <= 180 &&
              bottom.value >= -90 && bottom.value <= top.value && top.value <= 90))
            fail("extent.spatial is outside EPSG:4326 bounds");
        if (!south || bottom.value < south->value)
            south = bottom;
        if (!north || top.value > north->value)
            north = top;
        // Split boxes that cross the antimeridian.
        if (west.value <= east.value) {
            intervals.emplace_back(west, east);
        } else {
            intervals.emplace_back(west, Number{180, "180.0"});
            intervals.emplace_back(Number{-180, "-180.0"}, east);
        }

        const json::Value* temporal = extent->find("temporal");
        if (!temporal || temporal->is_null())
            continue;
        if (!temporal->is_array() || temporal->items.size() != 2 || !temporal->items[0].is_string() ||
            !temporal->items[1].is_string())
            fail("extent.temporal must hold two ISO 8601 times");
        const std::int64_t first = iso_micros(temporal->items[0].string);
        const std::int64_t last = iso_micros(temporal->items[1].string);
        if (first > last)
            fail("extent.temporal start must not exceed end");
        if (!start || first < earliest) {
            start = &temporal->items[0].string;
            earliest = first;
        }
        if (!end || last > latest) {
            end = &temporal->items[1].string;
            latest = last;
        }
    }
    const auto [west, east] = longitude_cover(std::move(intervals));
    std::string out = "{\"spatial\": [" + west.text + ", " + south->text + ", " + east.text + ", " + north->text + "]";
    out += ", \"temporal\": ";
    out += start ? "[" + json::quote(*start) + ", " + json::quote(*end) + "]" : "null";
    return out + "}";
}

std::string add_counts(const std::vector<const json::Value*>& values) {
    std::vector<std::pair<std::string, std::int64_t>> totals;
    for (const json::Value* counts : values) {
        if (!counts->is_object())
            fail("split:counts must be an object of sample counts");
        for (const auto& [name, count] : counts->members) {
            std::int64_t value = 0;
            const auto [stop, error] =
                std::from_chars(count.raw.data(), count.raw.data() + count.raw.size(), value);
            if (count.kind != json::Kind::number || error != std::errc() || stop != count.raw.data() + count.raw.size())
                fail("split:counts must be an object of sample counts");
            const auto found = std::find_if(totals.begin(), totals.end(),
                                            [&](const auto& total) { return total.first == name; });
            if (value < 0)
                fail("split:counts must be an object of sample counts");
            if (found == totals.end())
                totals.emplace_back(name, value);
            else if (value > std::numeric_limits<std::int64_t>::max() - found->second)
                fail("split:counts adds up beyond 2^63 samples");
            else
                found->second += value;
        }
    }
    std::string out = "{";
    for (std::size_t i = 0; i < totals.size(); ++i)
        out += (i ? ", " : "") + json::quote(totals[i].first) + ": " + std::to_string(totals[i].second);
    return out + "}";
}

} // namespace

std::string normalize_source(const std::string& source) {
    if (source.empty())
        fail_argument("taco: path must not be empty");
    if (has_uri_scheme(source))
        return source;
    const fs::path path = local_path(expand_home(source));
    std::error_code error;
    fs::path resolved = fs::weakly_canonical(path, error);
    if (error) {
        resolved = fs::absolute(path, error);
        if (error)
            return utf8_path(path);
        resolved = resolved.lexically_normal();
    }
    return utf8_path(resolved);
}

std::vector<Dataset> open_datasets(const std::vector<std::string>& sources, const std::string& cache_dir) {
    if (sources.empty())
        fail_argument("taco: source must contain at least one path");
    std::vector<std::string> normalized;
    normalized.reserve(sources.size());
    std::set<std::string> seen;
    for (const auto& source : sources) {
        normalized.push_back(normalize_source(source));
        if (!seen.insert(identity(normalized.back())).second)
            fail_argument("taco: source paths must be unique");
    }
    if (normalized.size() == 1)
        return {open_dataset(normalized.front(), cache_dir)};
    return open_in_parallel(normalized, cache_dir);
}

std::string merge_collections(const std::vector<const Dataset*>& datasets) {
    if (datasets.empty())
        fail("taco: no dataset to read");
    if (datasets.size() == 1)
        return datasets.front()->collection;

    std::vector<json::Value> documents;
    documents.reserve(datasets.size());
    for (const Dataset* dataset : datasets) {
        try {
            documents.push_back(json::parse(dataset->collection));
        } catch (const json::InvalidJson& error) {
            fail("COLLECTION.json is not valid JSON (" + std::string(error.what()) + "): " + dataset->source);
        }
        if (!documents.back().is_object())
            fail("COLLECTION.json must be a JSON object: " + dataset->source);
        if (const json::Value* catalog = documents.back().find("taco:sources"); catalog && !catalog->is_null())
            fail("a source list cannot contain TACOCAT datasets");
    }
    const auto version = [](const json::Value& document) {
        const json::Value* value = document.find("taco:version");
        return value && value->is_string() ? value->string : std::string();
    };
    for (std::size_t i = 1; i < documents.size(); ++i) {
        // A 3.0.0 and a 4.0.0 partition share their level names once opened,
        // but not their version: export the old one first.
        if (version(documents[i]) != version(documents.front()))
            fail("source list mixes TACO " + version(documents.front()) + " and " + version(documents[i]) +
                 "; export the 3.0.0 sources to 4.0.0 first: " + datasets[i]->source);
        if (!same_collection(documents.front(), documents[i]))
            fail("source does not belong to the same collection: " + datasets[i]->source);
    }

    std::vector<const json::Value*> extents;
    std::vector<const json::Value*> counts;
    for (const auto& document : documents) {
        if (const json::Value* extent = document.find("extent"); extent && !extent->is_null())
            extents.push_back(extent);
        if (const json::Value* value = document.find(split_counts); value && !value->is_null())
            counts.push_back(value);
    }
    const std::optional<std::string> extent = extent_union(extents);
    const std::optional<std::string> summed = counts.empty() ? std::nullopt : std::optional(add_counts(counts));

    // Keep the first collection's member order.
    std::string out = "{";
    bool first = true;
    bool counted = false;
    const auto member = [&](std::string_view key, std::string_view value) {
        out += (first ? "" : ", ") + json::quote(key) + ": " + std::string(value);
        first = false;
    };
    for (const auto& [key, value] : documents.front().members) {
        if (key == "extent") {
            member(key, extent ? std::string_view(*extent) : value.raw);
        } else if (key == split_counts) {
            counted = true;
            member(key, summed ? std::string_view(*summed) : value.raw);
        } else {
            member(key, value.raw);
        }
    }
    if (extent && !documents.front().find("extent"))
        member("extent", *extent);
    if (summed && !counted)
        member(split_counts, *summed);
    return out + "}";
}

} // namespace taco
