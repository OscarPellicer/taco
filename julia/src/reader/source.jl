_source_list(source::AbstractString) = [String(source)]


function _source_list(source::AbstractVector)
    all(item -> item isa AbstractString, source) ||
        throw(ArgumentError("taco: source paths must be strings"))
    return String.(source)
end


_source_list(source) = throw(ArgumentError("taco: `source` must be a path or a vector of paths"))
