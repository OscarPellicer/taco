#pragma once

// Progress of downloads and copies, in bytes. A phase starts with done 0 and
// ends when done reaches total. Bindings render it with their own bars; the
// built-in one writes to stderr when that is a terminal.

#include <taco/taco.h>

#include <cstdint>
#include <functional>
#include <string>

namespace taco {

void set_progress(taco_progress_fn callback, void* user);
void report_progress(const std::string& phase, std::uint64_t done, std::uint64_t total);

// Redirect worker progress so bindings receive callbacks on the caller's thread.
using ProgressSink = std::function<void(const std::string& phase, std::uint64_t done, std::uint64_t total)>;

class ProgressRedirect {
  public:
    explicit ProgressRedirect(ProgressSink sink);
    ~ProgressRedirect();
    ProgressRedirect(const ProgressRedirect&) = delete;
    ProgressRedirect& operator=(const ProgressRedirect&) = delete;

  private:
    ProgressSink sink_;
    ProgressSink* previous_;
};

} // namespace taco
