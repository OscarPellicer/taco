#pragma once

// Byte access through karu. Local paths, URIs and VSI paths all go through
// the same calls.

#include <cstdint>
#include <future>
#include <memory>
#include <string>
#include <vector>

namespace taco {

struct Range {
    std::string uri;
    std::uint64_t offset = 0;
    std::uint64_t length = 0;
};

// karu's canonical form of a URI, such as /vsihf/ for hf://.
std::string canonical_uri(const std::string& uri);

std::uint64_t object_size(const std::string& uri);

// Asks for a size on another thread, through this thread's connections.
std::future<std::uint64_t> object_size_async(const std::string& uri);

// Gets several sizes concurrently, preserving input order.
std::vector<std::uint64_t> object_sizes(const std::vector<std::string>& uris);

// Reads every range in one karu batch, in request order.
std::vector<std::string> read_ranges(const std::vector<Range>& ranges);

// The first length bytes of an object, or all of it when it is shorter.
std::string read_prefix(const std::string& uri, std::uint64_t length);

// A whole object, refusing anything larger than limit bytes. Most objects need
// one request, without asking their size first.
std::string read_object(const std::string& uri, std::uint64_t limit, const std::string& what);

// Read ranges in bounded batches. An empty phase suppresses progress.
std::vector<std::string> download(const std::vector<Range>& ranges, const std::string& phase);

// Read whole files in input order, without progress. Karu gets a bounded
// /vsisubfile/ size from its location.
std::vector<std::string> read_objects(const std::vector<std::string>& uris);

// A byte range copied into a local file. A zero length copies from offset to
// the end of the object.
struct Fetch {
    std::string uri;
    std::uint64_t offset = 0;
    std::uint64_t length = 0;
    std::string path;
};

constexpr std::uint64_t fetch_chunk_bytes = 8ULL * 1024 * 1024;

// Writes every fetch to its file, creating parent directories. Objects are
// read at most chunk_bytes at a time, so memory stays bounded whatever their
// size.
void fetch_files(const std::vector<Fetch>& fetches, std::uint64_t chunk_bytes = fetch_chunk_bytes);

// This thread's connections, to share with worker threads through
// use_transport, so they do not open their own.
std::shared_ptr<void> current_transport();
void use_transport(const std::shared_ptr<void>& transport);

// Stops the transport client cached by this thread.
void shutdown_transport() noexcept;

} // namespace taco
