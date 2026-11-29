function _plain(value::JSON3.Object)
    result = Dict{String,Any}()
    for (key, item) in pairs(value)
        result[String(key)] = _plain(item)
    end
    return result
end


_plain(value::JSON3.Array) = Any[_plain(item) for item in value]
_plain(value) = value


function _parse_collection(document)
    raw = JSON3.read(document)
    levels = String.(collect(keys(raw["taco:metadata"])))
    return _plain(raw), levels
end
