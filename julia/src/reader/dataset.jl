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


function _open_dataset(source)
    native = _open_all(_source_list(source))
    collection, levels = _parse_collection(_merged_collection(native))
    return Dataset(_native_source.(native), collection, _build_contract(collection, levels), native)
end


function Base.show(io::IO, dataset::Dataset)
    collection = dataset.collection
    print(io, "Taco.Dataset(")
    show(io, collection["id"])
    print(io, ", sources=", length(dataset.sources), ")")
end
