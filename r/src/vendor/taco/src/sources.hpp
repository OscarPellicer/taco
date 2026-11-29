#pragma once

#include "dataset.hpp"

#include <string>
#include <vector>

namespace taco {

// Preserve URIs; expand and resolve local paths.
std::string normalize_source(const std::string& source);

// Open distinct sources concurrently; report the first error in input order.
std::vector<Dataset> open_datasets(const std::vector<std::string>& sources, const std::string& cache_dir);

// Merge compatible collections, including extents and split counts (SPEC 7.5).
std::string merge_collections(const std::vector<const Dataset*>& datasets);

} // namespace taco
