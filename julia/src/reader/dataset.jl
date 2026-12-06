struct Contract
    structure::Vector{String}
    metadata::Dict{String,Any}
    levels::Vector{String}
end


struct Dataset
    sources::Vector{String}
    collection::Dict{String,Any}
    contract::Contract
    _opened::Vector{NativeDataset}
end


function _build_contract(collection, levels)
    raw_structure = collection["taco:structure"]
    structure = String.(raw_structure)
    metadata = Dict{String,Any}(collection["taco:metadata"])
    return Contract(structure, metadata, levels)
end


const _SHORT_ESCAPES = Dict('\\' => "\\\\", '\'' => "\\'", '\n' => "\\n", '\r' => "\\r", '\t' => "\\t")

# Quote text as a Python string literal that evaluates back to it, as the Python,
# R and JavaScript readers do too: backslash, quote and control characters are
# escaped, and a byte that is not UTF-8 becomes the lone surrogate os.fsdecode gives.
function _python_string(text)
    io = IOBuffer()
    print(io, '\'')
    for char in string(text)
        if !isvalid(char)
            for byte in codeunits(string(char))
                print(io, "\\udc", string(byte; base=16, pad=2))
            end
        elseif haskey(_SHORT_ESCAPES, char)
            print(io, _SHORT_ESCAPES[char])
        elseif char < ' ' || '\x7f' <= char <= '\u9f'
            print(io, "\\x", string(UInt32(char); base=16, pad=2))
        else
            print(io, char)
        end
    end
    print(io, '\'')
    return String(take!(io))
end


# Taco.jl reads TACO 3.0.0 datasets, whose levels the core renames, until taco 1.0.0.
function _warn_legacy(collection, source)
    if get(collection, "taco:version", nothing) == "3.0.0"
        @warn "$source is a TACO 3.0.0 dataset, which taco reads only until version 1.0.0. " *
              "Convert it to TACO 4.0.0 in Python with taco.export($(_python_string(source)), output, sql='SELECT * FROM samples')."
    end
    return nothing
end


function _open_dataset(source)
    sources = _source_list(source)
    native = _open_all(sources)
    collection, levels = _parse_collection(_merged_collection(native))
    _warn_legacy(collection, first(sources))
    return Dataset(_native_source.(native), collection, _build_contract(collection, levels), native)
end


function Base.show(io::IO, dataset::Dataset)
    collection = dataset.collection
    print(io, "Taco.Dataset(")
    show(io, collection["id"])
    print(io, ", sources=", length(dataset.sources), ")")
end
