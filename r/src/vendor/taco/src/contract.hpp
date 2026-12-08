#pragma once

// The contract COLLECTION.json declares: its version, taco:structure and the
// fields of every level, checked as SPEC 5 requires.

#include "json.hpp"

#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace taco {

struct Contract {
    struct FileScope {
        std::string level;
        std::string field;
        std::vector<std::string> files;
    };

    std::vector<std::string> structure;
    // A TACO 3.0.0 dataset: its levels carry 4.0.0 names but keep their
    // 3.0.0 files (SPEC 1.2).
    bool legacy = false;
    // Every level with the user fields it declares, in COLLECTION.json order.
    std::vector<std::pair<std::string, std::vector<std::string>>> fields;
    std::vector<FileScope> file_scopes;

    [[nodiscard]] const std::vector<std::string>* fields_of(std::string_view level) const;
    [[nodiscard]] bool field_applies(std::string_view level, std::string_view field,
                                     std::string_view declaration) const;
};

json::Value parse_collection(const std::string& text, const std::string& source);

Contract read_contract(const std::string& collection, const std::string& source);

std::string upgraded_collection(const std::string& collection, const std::string& source);

} // namespace taco
