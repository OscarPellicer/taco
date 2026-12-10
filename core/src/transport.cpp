#include "transport.hpp"

#include "error.hpp"
#include "paths.hpp"
#include "progress.hpp"

#include <karu/karu.h>

#include <algorithm>
#include <filesystem>
#include <fstream>
#include <functional>
#include <future>
#include <limits>
#include <memory>

namespace fs = std::filesystem;

namespace taco {
namespace {

// Each thread reuses its connection pool while the transport configuration in
// the environment stays the same. A change is noticed on the next call.
thread_local std::shared_ptr<karu_client> cached_client;

struct LocatorDeleter {
    void operator()(karu_locator* locator) const noexcept { karu_locator_free(locator); }
};

struct ConfigDeleter {
    void operator()(karu_config* config) const noexcept { karu_config_free(config); }
};

using Locator = std::unique_ptr<karu_locator, LocatorDeleter>;

struct BatchDeleter {
    void operator()(karu_batch* batch) const noexcept { karu_batch_free(batch); }
};

[[noreturn]] void transport_error(karu_status status, const std::string& action) {
    const char* detail = karu_last_error();
    std::string message = action + ": " + (detail && *detail ? detail : karu_status_string(status));
    switch (status) {
    case KARU_ERR_NOT_FOUND:
        throw Error(TACO_ERR_NOT_FOUND, message, status);
    case KARU_ERR_URI:
    case KARU_ERR_INVALID:
    case KARU_ERR_UNSUPPORTED:
        throw Error(TACO_ERR_INVALID, message, status);
    default:
        throw Error(TACO_ERR_IO, message, status);
    }
}

std::shared_ptr<karu_client> client() {
    karu_config* raw_config = nullptr;
    karu_status status = karu_config_create(&raw_config);
    if (status != KARU_OK)
        transport_error(status, "could not read the transport configuration");
    const std::unique_ptr<karu_config, ConfigDeleter> config(raw_config);

    if (cached_client) {
        int matches = 0;
        status = karu_client_matches_config(cached_client.get(), config.get(), &matches);
        if (status != KARU_OK)
            transport_error(status, "could not compare the transport configuration");
        if (matches)
            return cached_client;
    }

    karu_client* created = nullptr;
    status = karu_client_create(config.get(), &created);
    if (status != KARU_OK)
        transport_error(status, "could not create the transport");
    cached_client = std::shared_ptr<karu_client>(created, karu_client_free);
    return cached_client;
}

// The file:// URI karu reads as the local file a file:// URI names. taco
// decodes the path, as for the locations built from it, and makes it absolute
// so that file://relative/x keeps naming a file under the working directory.
// The path goes back to karu encoded once: as a bare path, /vsicurl/https://...
// would be a remote VSI path.
std::string karu_file_uri(const std::string& uri) {
    const std::string decoded = file_uri_path(uri);
    if (decoded.empty())
        return uri;
    std::error_code error;
    const fs::path absolute = fs::absolute(local_path(decoded), error);
    std::string path = error ? decoded : utf8_path(absolute);
    std::string target = "file://";
    // karu finds a drive letter before it decodes, so C: stays as written.
    const auto letter = [](char c) { return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z'); };
    if (path.size() >= 2 && letter(path[0]) && path[1] == ':') {
        target += "/" + path.substr(0, 2);
        path.erase(0, 2);
    }
    return target + encode_uri_path(path);
}

Locator resolve(const std::string& uri) {
    const std::string target = uri.starts_with("file://") ? karu_file_uri(uri) : uri;
    karu_locator* raw = nullptr;
    const karu_status status = karu_resolve(target.c_str(), &raw);
    if (status != KARU_OK)
        transport_error(status, "could not resolve " + redact_uri(uri));
    return Locator(raw);
}

std::uint64_t size_with(const std::shared_ptr<karu_client>& transport, const std::string& uri) {
    const Locator locator = resolve(uri);
    std::uint64_t size = 0;
    const karu_status status = karu_client_size(transport.get(), locator.get(), &size);
    if (status != KARU_OK)
        transport_error(status, "could not open " + redact_uri(uri));
    return size;
}

} // namespace

std::string canonical_uri(const std::string& uri) {
    return karu_locator_uri(resolve(uri).get());
}

std::uint64_t object_size(const std::string& uri) {
    return size_with(client(), uri);
}

std::future<std::uint64_t> object_size_async(const std::string& uri) {
    return std::async(std::launch::async, [transport = client(), uri] { return size_with(transport, uri); });
}

std::vector<std::uint64_t> object_sizes(const std::vector<std::string>& uris) {
    constexpr std::size_t batch_size = 8;
    std::vector<std::uint64_t> sizes(uris.size());
    if (uris.empty())
        return sizes;
    const auto transport = client();
    for (std::size_t start = 0; start < uris.size(); start += batch_size) {
        const auto stop = std::min(start + batch_size, uris.size());
        std::vector<std::future<std::uint64_t>> pending;
        pending.reserve(stop - start);
        for (std::size_t index = start; index < stop; ++index) {
            pending.push_back(std::async(std::launch::async, [transport, &uris, index] {
                return size_with(transport, uris[index]);
            }));
        }
        for (std::size_t index = start; index < stop; ++index)
            sizes[index] = pending[index - start].get();
    }
    return sizes;
}

std::vector<std::string> read_ranges(const std::vector<Range>& ranges) {
    std::vector<std::string> buffers(ranges.size());
    std::vector<Locator> locators;
    std::vector<karu_req> requests;
    for (std::size_t i = 0; i < ranges.size(); ++i) {
        if (ranges[i].length == 0)
            continue;
        locators.push_back(resolve(ranges[i].uri));
        buffers[i].resize(ranges[i].length);
        requests.push_back(karu_req{.locator = locators.back().get(),
                                    .offset = ranges[i].offset,
                                    .length = ranges[i].length,
                                    .buffer = buffers[i].data(),
                                    .tag = nullptr,
                                    .if_match = nullptr});
    }
    if (requests.empty())
        return buffers;
    const auto transport = client();
    const karu_status status = karu_client_fetch(transport.get(), requests.data(), requests.size());
    if (status != KARU_OK)
        transport_error(status, "could not read " + redact_uri(ranges.front().uri));
    return buffers;
}

std::string read_prefix(const std::string& uri, std::uint64_t length) {
    std::string buffer(length, '\0');
    if (length == 0)
        return buffer;
    const Locator locator = resolve(uri);
    const karu_req request{.locator = locator.get(),
                           .offset = 0,
                           .length = length,
                           .buffer = buffer.data(),
                           .tag = nullptr,
                           .if_match = nullptr};
    const auto transport = client();
    karu_batch* raw = nullptr;
    karu_status status = karu_client_submit(transport.get(), &request, 1, &raw);
    if (status != KARU_OK)
        transport_error(status, "could not read " + redact_uri(uri));
    const std::unique_ptr<karu_batch, BatchDeleter> batch(raw);
    karu_done done{};
    status = karu_batch_next(batch.get(), &done, -1);
    if (status != KARU_OK)
        transport_error(status, "could not read " + redact_uri(uri));
    // Karu may return no bytes for a short object; retry at its actual size.
    if (done.status == KARU_ERR_RANGE && done.got == 0) {
        const std::uint64_t size = std::min(object_size(uri), length);
        return size == 0 ? std::string() : std::move(read_ranges({Range{uri, 0, size}}).front());
    }
    if (done.status != KARU_OK && !(done.status == KARU_ERR_RANGE && done.got < length))
        transport_error(done.status, "could not read " + redact_uri(uri));
    buffer.resize(std::min<std::uint64_t>(done.got, length));
    return buffer;
}

std::string read_object(const std::string& uri, std::uint64_t limit, const std::string& what) {
    const auto too_large = [&] {
        fail(what + " is larger than " + std::to_string(limit / (1024 * 1024)) +
             " MiB, refusing to read it: " + redact_uri(uri));
    };
    // Small objects need no size request.
    constexpr std::uint64_t first_read = 1024 * 1024;
    std::string bytes = read_prefix(uri, std::min(first_read, limit + 1));
    if (bytes.size() < std::min(first_read, limit + 1))
        return bytes;
    const std::uint64_t size = object_size(uri);
    if (size > limit)
        too_large();
    if (size > bytes.size())
        bytes += std::move(read_ranges({Range{uri, bytes.size(), size - bytes.size()}}).front());
    return bytes;
}

// Split ranges into chunks of at most chunk_bytes, with at most 8 * chunk_bytes
// per Karu batch. Pass chunks to sink in range order. An empty phase suppresses
// progress reports.
void read_in_batches(const std::vector<Range>& ranges, std::uint64_t chunk_bytes, const std::string& phase,
                     const std::function<void(std::size_t, std::string_view)>& sink) {
    if (chunk_bytes == 0)
        fail("read chunk size must be positive");
    std::uint64_t total = 0;
    for (const Range& range : ranges) {
        // A wrapped total of 0 would report success without reading.
        if (range.length > std::numeric_limits<std::uint64_t>::max() - total)
            fail("read ranges add up to more than 2^64 bytes");
        total += range.length;
    }
    if (total == 0)
        return;
    const std::uint64_t batch_bytes = 8 * chunk_bytes;
    std::uint64_t done = 0;
    if (!phase.empty())
        report_progress(phase, done, total);
    // Build only the next batch, even for a huge declared length.
    std::size_t range = 0;
    std::uint64_t at = 0;
    while (range < ranges.size()) {
        std::vector<Range> batch;
        std::vector<std::size_t> owners;
        std::uint64_t bytes = 0;
        while (range < ranges.size() && bytes < batch_bytes) {
            if (at == ranges[range].length) {
                ++range;
                at = 0;
                continue;
            }
            const std::uint64_t length = std::min(chunk_bytes, ranges[range].length - at);
            if (!batch.empty() && bytes + length > batch_bytes)
                break;
            batch.push_back(Range{ranges[range].uri, ranges[range].offset + at, length});
            owners.push_back(range);
            bytes += length;
            at += length;
        }
        if (batch.empty())
            break;
        const auto buffers = read_ranges(batch);
        for (std::size_t i = 0; i < batch.size(); ++i)
            sink(owners[i], buffers[i]);
        done += bytes;
        if (!phase.empty())
            report_progress(phase, done, total);
    }
}

std::vector<std::string> download(const std::vector<Range>& ranges, const std::string& phase) {
    std::vector<std::string> buffers(ranges.size());
    std::vector<Locator> locators;
    std::vector<karu_req> requests;
    std::uint64_t total = 0;
    for (std::size_t i = 0; i < ranges.size(); ++i) {
        const Range& range = ranges[i];
        buffers[i].resize(range.length);
        if (range.length == 0)
            continue;
        locators.push_back(resolve(range.uri));
        for (std::uint64_t at = 0; at < range.length; at += fetch_chunk_bytes) {
            const std::uint64_t length = std::min(fetch_chunk_bytes, range.length - at);
            requests.push_back(karu_req{.locator = locators.back().get(),
                                        .offset = range.offset + at,
                                        .length = length,
                                        .buffer = buffers[i].data() + at,
                                        .tag = reinterpret_cast<void*>(i),
                                        .if_match = nullptr});
        }
        total += range.length;
    }
    if (requests.empty())
        return buffers;
    if (!phase.empty())
        report_progress(phase, 0, total);
    const auto transport = client();
    karu_batch* raw = nullptr;
    karu_status status = karu_client_submit(transport.get(), requests.data(), requests.size(), &raw);
    if (status != KARU_OK)
        transport_error(status, "could not read " + redact_uri(ranges.front().uri));
    const std::unique_ptr<karu_batch, BatchDeleter> batch(raw);
    std::uint64_t done = 0;
    for (std::size_t completed = 0; completed < requests.size(); ++completed) {
        karu_done result{};
        status = karu_batch_next(batch.get(), &result, -1);
        if (status != KARU_OK)
            transport_error(status, "could not read " + redact_uri(ranges.front().uri));
        const auto index = reinterpret_cast<std::size_t>(result.tag);
        if (result.status != KARU_OK)
            transport_error(result.status, "could not read " + redact_uri(ranges[index].uri));
        done += result.got;
        if (!phase.empty())
            report_progress(phase, std::min(done, total), total);
    }
    return buffers;
}

std::vector<std::string> read_objects(const std::vector<std::string>& uris) {
    const std::vector<std::uint64_t> sizes = object_sizes(uris);
    std::vector<Range> ranges;
    ranges.reserve(uris.size());
    for (std::size_t i = 0; i < uris.size(); ++i)
        ranges.push_back(Range{uris[i], 0, sizes[i]});
    return download(ranges, "");
}

void fetch_files(const std::vector<Fetch>& fetches, std::uint64_t chunk_bytes) {
    std::vector<Range> ranges;
    for (const Fetch& fetch : fetches) {
        std::uint64_t length = fetch.length;
        if (length == 0) {
            const std::uint64_t size = object_size(fetch.uri);
            if (fetch.offset > size)
                fail("fetch offset " + std::to_string(fetch.offset) + " is past the end of " + redact_uri(fetch.uri));
            length = size - fetch.offset;
        }
        ranges.push_back(Range{fetch.uri, fetch.offset, length});

        const fs::path target = local_path(fetch.path);
        std::error_code error;
        fs::create_directories(target.parent_path(), error);
        if (!std::ofstream(target, std::ios::binary | std::ios::trunc))
            throw Error(TACO_ERR_IO, "could not write " + fetch.path);
    }

    // Pieces arrive in file order, so each file is appended from start to end.
    const std::string phase = "downloading " + std::to_string(fetches.size()) + (fetches.size() == 1 ? " file" : " files");
    read_in_batches(ranges, chunk_bytes, phase, [&](std::size_t index, std::string_view bytes) {
        const std::string& path = fetches[index].path;
        std::ofstream stream(local_path(path), std::ios::binary | std::ios::app);
        stream.write(bytes.data(), static_cast<std::streamsize>(bytes.size()));
        if (!stream)
            throw Error(TACO_ERR_IO, "could not write " + path);
    });
}

std::shared_ptr<void> current_transport() {
    return client();
}

void use_transport(const std::shared_ptr<void>& transport) {
    cached_client = std::static_pointer_cast<karu_client>(transport);
}

void shutdown_transport() noexcept {
    cached_client.reset();
}

} // namespace taco
