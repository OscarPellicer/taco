#include "contract.hpp"

#include "error.hpp"
#include "paths.hpp"
#include "rumi.hpp"

#include <algorithm>
#include <charconv>
#include <cstdint>
#include <map>
#include <optional>
#include <set>

namespace taco {
namespace {

constexpr std::string_view parquet_suffix = ".parquet";
constexpr std::string_view supported_version = "4.0.0";
// Read until taco 1.0.0, renaming its levels to those of 4.0.0 (SPEC 1.2).
constexpr std::string_view legacy_version = "3.0.0";
constexpr std::uint64_t max_sequence_bound = (1ULL << 53) - 1;

// The 4.0.0 name of a 3.0.0 level, or nothing when 3.0.0 had no such level.
std::optional<std::string> upgraded_level(std::string_view level) {
    if (level == "sample")
        return std::string(samples_level);
    if (level == "children")
        return std::string(sample_level);
    if (level.starts_with("children/") && level.size() > 9)
        return std::string(sample_level) + std::string(level.substr(8));
    return std::nullopt;
}

bool ends_with_parquet(std::string_view name) {
    constexpr std::string_view suffix = ".parquet";
    if (name.size() < suffix.size())
        return false;
    for (std::size_t i = 0; i < suffix.size(); ++i) {
        const char c = name[name.size() - suffix.size() + i];
        if ((c >= 'A' && c <= 'Z' ? static_cast<char>(c - 'A' + 'a') : c) != suffix[i])
            return false;
    }
    return true;
}

// The table of folder x is x.parquet, so a sibling folder named x.parquet
// would need a directory where that file is, and x.parquet must fit in 255
// bytes (SPEC 5.3).
void validate_structure_folders(const std::string& declaration, const std::string& source) {
    constexpr std::size_t max_folder = 255 - parquet_suffix.size();
    for (std::size_t start = 0, slash; (slash = declaration.find('/', start)) != std::string::npos; start = slash + 1) {
        const auto folder = std::string_view(declaration).substr(start, slash - start);
        if (ends_with_parquet(folder))
            fail("COLLECTION.json: folder in '" + declaration + "' must not end with .parquet: " + source);
        if (folder.size() > max_folder)
            fail("COLLECTION.json: folder in '" + declaration + "' is longer than " + std::to_string(max_folder) +
                 " bytes: " + source);
    }
}

// Level files and URLs are built from these components, so none may leave DATA/.
void validate_structure_path(const std::string& declaration, const std::string& source) {
    if (declaration.find_first_of(std::string_view("\\\0", 2)) != std::string::npos)
        fail("COLLECTION.json: taco:structure path '" + declaration + "' contains a backslash or NUL: " + source);
    for (std::size_t start = 0;;) {
        const auto slash = declaration.find('/', start);
        const auto component =
            std::string_view(declaration).substr(start, slash == std::string::npos ? slash : slash - start);
        if (component.empty() || component == "." || component == "..")
            fail("COLLECTION.json: taco:structure path '" + declaration + "' has an empty, '.' or '..' component: " +
                 source);
        if (slash == std::string::npos)
            return;
        start = slash + 1;
    }
}

void validate_structure_leaf(const std::string& declaration, bool legacy, const std::string& source) {
    const auto star = declaration.find('*');
    if (star == std::string::npos) {
        if (declaration.find_first_of("[]") != std::string::npos)
            fail("COLLECTION.json: malformed variable leaf '" + declaration + "': " + source);
        return;
    }

    const auto open = declaration.find('[', star);
    const auto comma = declaration.find(',', open == std::string::npos ? star : open);
    const auto close = declaration.find(']', comma == std::string::npos ? star : comma);
    // A star before the last slash makes a folder a sequence, which SPEC 5.2 never allows.
    const auto slash = declaration.rfind('/');
    const auto basename = slash == std::string::npos ? 0 : slash + 1;
    if (star == basename || declaration.find_first_of("*[]", basename) != star || open != star + 1 ||
        comma == std::string::npos || close == std::string::npos ||
        declaration.find_first_of("*[]", close + 1) != std::string::npos) {
        fail("COLLECTION.json: malformed variable leaf '" + declaration + "': " + source);
    }

    // Decimal digits without a sign, spaces or leading zeros, at most
    // 2^53 - 1 so that every reader holds the bound exactly.
    const auto parse_bound = [&](std::string_view text) {
        std::uint64_t value = 0;
        const auto [end, error] = std::from_chars(text.data(), text.data() + text.size(), value);
        if (text.empty() || error != std::errc() || end != text.data() + text.size() ||
            (text.size() > 1 && text.front() == '0') || value > max_sequence_bound)
            fail("COLLECTION.json: malformed variable leaf '" + declaration + "': " + source);
        return value;
    };

    const auto minimum = parse_bound(std::string_view(declaration).substr(open + 1, comma - open - 1));
    const auto maximum = parse_bound(std::string_view(declaration).substr(comma + 1, close - comma - 1));
    if (maximum < 1 || (legacy && minimum < 1))
        fail("COLLECTION.json: variable leaf '" + declaration + "' must allow at least one file: " + source);
    if (minimum > maximum)
        fail("COLLECTION.json: variable leaf '" + declaration + "' has min > max: " + source);
}

std::string lowercase(std::string_view text) {
    std::string out(text);
    for (char& c : out) {
        if (c >= 'A' && c <= 'Z')
            c = static_cast<char>(c - 'A' + 'a');
    }
    return out;
}

// A variable sequence with its prefix and suffix in lower case.
struct Sequence {
    std::string declaration;
    std::string prefix;
    std::string suffix;
    std::uint64_t maximum = 0;
};

bool sequence_produces(const Sequence& sequence, std::string_view name) {
    if (name.size() <= sequence.prefix.size() + sequence.suffix.size() || !name.starts_with(sequence.prefix) ||
        !name.ends_with(sequence.suffix))
        return false;
    const auto digits =
        name.substr(sequence.prefix.size(), name.size() - sequence.prefix.size() - sequence.suffix.size());
    if (digits.find_first_not_of("0123456789") != std::string_view::npos || (digits.size() > 1 && digits[0] == '0'))
        return false;
    std::uint64_t index = 0;
    const auto [end, error] = std::from_chars(digits.data(), digits.data() + digits.size(), index);
    return error == std::errc() && end == digits.data() + digits.size() && index < sequence.maximum;
}

// Find a shared name by checking each possible digit width.
bool sequences_overlap(const Sequence& first, const Sequence& second) {
    struct Side {
        const Sequence& sequence;
        std::string limit;
        std::size_t width = 0;

        // The digit position of the index at position, or npos for a fixed character.
        [[nodiscard]] std::size_t digit(std::size_t position) const {
            const auto prefix = sequence.prefix.size();
            return position >= prefix && position < prefix + width ? position - prefix : std::string::npos;
        }
        [[nodiscard]] char character(std::size_t position) const {
            const auto prefix = sequence.prefix.size();
            return position < prefix ? sequence.prefix[position] : sequence.suffix[position - prefix - width];
        }
    };
    Side sides[2] = {{first, std::to_string(first.maximum - 1), 0}, {second, std::to_string(second.maximum - 1), 0}};
    const auto fixed = [](const Side& side) { return side.sequence.prefix.size() + side.sequence.suffix.size(); };

    const auto shortest = std::max(fixed(sides[0]), fixed(sides[1])) + 1;
    const auto longest = std::min(fixed(sides[0]) + sides[0].limit.size(), fixed(sides[1]) + sides[1].limit.size());
    for (auto length = shortest; length <= longest; ++length) {
        sides[0].width = length - fixed(sides[0]);
        sides[1].width = length - fixed(sides[1]);
        if (sides[0].width > sides[0].limit.size() || sides[1].width > sides[1].limit.size())
            continue;
        // Each state tracks whether its indices still match their upper bounds.
        unsigned states = 1U << ((sides[0].width == sides[0].limit.size() ? 2U : 0U) +
                                 (sides[1].width == sides[1].limit.size() ? 1U : 0U));
        for (std::size_t position = 0; position < length && states; ++position) {
            std::string choices;
            const std::size_t digits[2] = {sides[0].digit(position), sides[1].digit(position)};
            if (digits[0] == std::string::npos && digits[1] == std::string::npos) {
                if (sides[0].character(position) == sides[1].character(position))
                    choices = sides[0].character(position);
            } else if (digits[0] == std::string::npos || digits[1] == std::string::npos) {
                const char fixed_char = sides[digits[0] == std::string::npos ? 0 : 1].character(position);
                if (fixed_char >= '0' && fixed_char <= '9')
                    choices = fixed_char;
            } else {
                choices = "0123456789";
            }
            for (std::size_t side = 0; side < 2; ++side) {
                if (digits[side] == 0 && sides[side].width > 1)
                    std::erase(choices, '0');
            }

            unsigned next = 0;
            for (unsigned state = 0; state < 4; ++state) {
                if (!(states & (1U << state)))
                    continue;
                for (const char value : choices) {
                    bool tight[2] = {(state & 2U) != 0, (state & 1U) != 0};
                    bool allowed = true;
                    for (std::size_t side = 0; side < 2 && allowed; ++side) {
                        if (digits[side] == std::string::npos || !tight[side])
                            continue;
                        const char limit = sides[side].limit[digits[side]];
                        allowed = value <= limit;
                        tight[side] = value == limit;
                    }
                    if (allowed)
                        next |= 1U << ((tight[0] ? 2U : 0U) + (tight[1] ? 1U : 0U));
                }
            }
            states = next;
        }
        if (states)
            return true;
    }
    return false;
}

// Enforce sibling name uniqueness (SPEC 5.2).
void validate_structure_tree(const std::vector<std::string>& structure, const std::string& source) {
    struct Entries {
        std::vector<std::string> identifiers;
        std::set<std::string> folders;
        // Folder and fixed file names, which no sequence may produce.
        std::vector<std::string> names;
        std::vector<Sequence> sequences;
    };
    std::map<std::string, Entries> tree;
    const auto where = [](const std::string& folder) {
        return folder.empty() ? std::string("the sample root") : folder;
    };
    const auto add = [&](const std::string& folder, const std::string& identifier) {
        auto& identifiers = tree[folder].identifiers;
        for (const auto& other : identifiers) {
            if (other == identifier)
                fail("COLLECTION.json: taco:structure has two entries named '" + identifier + "' under " +
                     where(folder) + ": " + source);
            if (lowercase(other) == lowercase(identifier))
                fail("COLLECTION.json: taco:structure entries '" + other + "' and '" + identifier + "' under " +
                     where(folder) + " differ only in case: " + source);
        }
        identifiers.push_back(identifier);
    };

    std::set<std::string> declarations;
    for (const auto& declaration : structure) {
        if (!declarations.insert(declaration).second)
            fail("COLLECTION.json: taco:structure declares '" + declaration + "' twice: " + source);
        std::string parent;
        std::size_t start = 0;
        for (std::size_t slash; (slash = declaration.find('/', start)) != std::string::npos; start = slash + 1) {
            const auto folder = declaration.substr(start, slash - start);
            if (tree[parent].folders.insert(folder).second) {
                add(parent, folder);
                tree[parent].names.push_back(folder);
            }
            parent = declaration.substr(0, slash);
        }
        const auto name = declaration.substr(start);
        const auto star = name.find('*');
        if (star == std::string::npos) {
            add(parent, name);
            tree[parent].names.push_back(name);
            continue;
        }
        add(parent, name.substr(0, star));
        const auto comma = name.find(',', star);
        const auto close = name.find(']', comma);
        Sequence sequence{declaration, lowercase(name.substr(0, star)), lowercase(name.substr(close + 1)), 0};
        if (std::from_chars(name.data() + comma + 1, name.data() + close, sequence.maximum).ec != std::errc())
            fail("COLLECTION.json: malformed variable leaf '" + declaration + "': " + source);
        tree[parent].sequences.push_back(std::move(sequence));
    }

    for (const auto& [folder, entries] : tree) {
        for (std::size_t i = 0; i < entries.sequences.size(); ++i) {
            const auto& sequence = entries.sequences[i];
            for (const auto& name : entries.names) {
                if (sequence_produces(sequence, lowercase(name)))
                    fail("COLLECTION.json: taco:structure sequence '" + sequence.declaration + "' produces '" + name +
                         "', another entry under " + where(folder) + ": " + source);
            }
            for (std::size_t j = i + 1; j < entries.sequences.size(); ++j) {
                if (sequences_overlap(sequence, entries.sequences[j]))
                    fail("COLLECTION.json: taco:structure sequences '" + sequence.declaration + "' and '" +
                         entries.sequences[j].declaration + "' produce the same name under " + where(folder) + ": " +
                         source);
            }
        }
    }
}

} // namespace

json::Value parse_collection(const std::string& text, const std::string& source) {
    try {
        json::Value root = json::parse(text);
        if (!root.is_object())
            fail("COLLECTION.json must be a JSON object: " + source);
        return root;
    } catch (const json::InvalidJson& error) {
        fail("COLLECTION.json is not valid JSON (" + std::string(error.what()) + "): " + source);
    }
}

Contract read_contract(const std::string& collection, const std::string& source) {
    const json::Value root = parse_collection(collection, source);

    Contract contract;
    const json::Value* version = root.find("taco:version");
    if (!version || !version->is_string())
        fail("COLLECTION.json has no valid taco:version: " + source);
    if (version->string != supported_version && version->string != legacy_version)
        fail("unsupported TACO version '" + version->string + "' in " + source + "; expected " +
             std::string(supported_version) + " or " + std::string(legacy_version));
    contract.legacy = version->string == legacy_version;

    const json::Value* structure = root.find("taco:structure");
    if (!structure)
        fail("COLLECTION.json has no taco:structure key: " + source);
    if (!structure->is_array() || structure->items.empty())
        fail("COLLECTION.json: taco:structure must be a non-empty array: " + source);
    for (const auto& item : structure->items) {
        if (!item.is_string())
            fail("COLLECTION.json: taco:structure must contain strings: " + source);
        validate_structure_path(item.string, source);
        validate_structure_leaf(item.string, contract.legacy, source);
        if (!contract.legacy)
            validate_structure_folders(item.string, source);
        contract.structure.push_back(item.string);
    }
    validate_structure_tree(contract.structure, source);

    // taco:metadata names the user columns of every level. The reader needs
    // them to resolve a field declared at two levels of the same branch.
    const json::Value* metadata = root.find("taco:metadata");
    if (!metadata || !metadata->is_object())
        fail("COLLECTION.json has no valid taco:metadata object: " + source);
    for (const auto& [stored, value] : metadata->members) {
        if (!value.is_object())
            fail("COLLECTION.json: metadata level must be an object: " + source);
        std::string level = stored;
        if (contract.legacy) {
            const auto upgraded = upgraded_level(stored);
            if (!upgraded)
                fail("METADATA level '" + stored + "' is not 'sample', 'children' or below it: " + source);
            level = *upgraded;
        }
        std::vector<std::string> names;
        for (const auto& member : value.members) {
            // A NUL would end the quoted identifier early in the generated SQL.
            if (member.first.find('\0') != std::string::npos)
                fail("COLLECTION.json: a field of metadata level '" + level + "' contains NUL: " + source);
            if (member.first.find("::") != std::string::npos)
                fail("COLLECTION.json: field '" + member.first + "' contains '::', which marks generated columns: " +
                     source);
            const auto suffix = rumi_file_suffix(member.first);
            if (member.first.starts_with("rumi:") && !suffix)
                fail("COLLECTION.json: invalid Rumi field '" + member.first + "': " + source);
            if (suffix) {
                const auto* type = member.second.is_object() ? member.second.find("type") : nullptr;
                const std::string_view expected = *suffix == "header" ? "binary" : "double";
                if (!type || !type->is_string() || type->string != expected)
                    fail("COLLECTION.json: field '" + member.first + "' must have type " +
                         std::string(expected) + ": " + source);
            }
            if (member.second.is_object()) {
                if (const auto* files = member.second.find("files")) {
                    if (!suffix || *suffix == "header")
                        fail("COLLECTION.json: field '" + member.first + "' cannot declare files: " + source);
                    if (!files->is_array() || files->items.empty())
                        fail("COLLECTION.json: files for field '" + member.first +
                             "' must be a non-empty array: " + source);
                    Contract::FileScope scope{level, member.first, {}};
                    for (const auto& file : files->items) {
                        if (!file.is_string())
                            fail("COLLECTION.json: files for field '" + member.first +
                                 "' must contain structure declarations: " + source);
                        if (std::find(contract.structure.begin(), contract.structure.end(), file.string) ==
                            contract.structure.end())
                            fail("COLLECTION.json: field '" + member.first +
                                 "' names an unknown structure declaration: " + source);
                        if (path_level(file.string) != level)
                            fail("COLLECTION.json: file for field '" + member.first +
                                 "' belongs to another level: " + source);
                        if (std::find(scope.files.begin(), scope.files.end(), file.string) != scope.files.end())
                            fail("COLLECTION.json: duplicate file for field '" + member.first + "': " + source);
                        scope.files.push_back(file.string);
                    }
                    contract.file_scopes.push_back(std::move(scope));
                }
            }
            names.push_back(member.first);
        }
        contract.fields.emplace_back(level, std::move(names));
    }
    return contract;
}

// COLLECTION.json of a 3.0.0 dataset with the 4.0.0 level names, so that
// every binding sees one naming. Other members keep their stored text.
std::string upgraded_collection(const std::string& collection, const std::string& source) {
    const json::Value root = parse_collection(collection, source);
    std::string out = "{";
    bool first = true;
    for (const auto& [key, value] : root.members) {
        out += (first ? "" : ", ") + json::quote(key) + ": ";
        first = false;
        if (key != "taco:metadata") {
            out += value.raw;
            continue;
        }
        out += "{";
        bool first_level = true;
        for (const auto& [level, fields] : value.members) {
            out += (first_level ? "" : ", ") + json::quote(*upgraded_level(level)) + ": " + std::string(fields.raw);
            first_level = false;
        }
        out += "}";
    }
    return out + "}";
}

const std::vector<std::string>* Contract::fields_of(std::string_view level) const {
    for (const auto& [name, names] : fields) {
        if (name == level)
            return &names;
    }
    return nullptr;
}

bool Contract::field_applies(std::string_view level, std::string_view field,
                             std::string_view declaration) const {
    for (const auto& scope : file_scopes) {
        if (scope.level == level && scope.field == field)
            return std::find(scope.files.begin(), scope.files.end(), declaration) != scope.files.end();
    }
    return true;
}

} // namespace taco
