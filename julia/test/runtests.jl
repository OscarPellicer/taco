using Test
using DataFrames
import DuckDB
import JSON3
using Taco


const FIXTURE = joinpath(@__DIR__, "data", "taco.zip")
const NESTED_FIXTURE = joinpath(@__DIR__, "data", "taco_nested.zip")


@testset "taco" begin
    @testset "input validation" begin
        @test_throws "at least one path" Taco.read(String[])
        @test_throws "must not be empty" Taco.read("")
        @test_throws "unique" Taco.read(["a.zip", "a.zip"])
        @test_throws "NUL byte" Taco.read("bad\0.zip")
        @test_throws "entries must be non-empty" Taco.read(FIXTURE; files=[""])
        @test occursin("Core is older", Taco._version_message("old.dylib", Taco._API_VERSION - 1))
        @test occursin("Core is newer", Taco._version_message("new.dylib", Taco._API_VERSION + 1))
    end

    @testset "TACO 3.0.0" begin
        v3 = joinpath(@__DIR__, "data", "taco_v3.zip")
        message = Regex("^\\Q$v3\\E is a TACO 3\\.0\\.0 dataset, which taco reads only until version 1\\.0\\.0")
        dataset = @test_logs (:warn, message) Taco.open_dataset(v3)
        @test dataset.collection["taco:version"] == "3.0.0"
        @test dataset.contract.levels == ["samples", "sample"]
        @test size(Taco.sql(dataset, "SELECT * FROM samples"), 1) == 3
        @test size(Taco.sql(dataset, "SELECT * FROM sample"), 1) == 6
        # DuckDB.jl may log deprecations of its own, so only Taco's warnings are counted.
        logs, old = Test.collect_test_logs(() -> Taco.read(v3); min_level=Base.CoreLogging.Warn)
        ours = filter(log -> log._module == Taco, logs)
        @test length(ours) == 1 && occursin("taco.export($(Taco._python_string(v3)), output", ours[1].message)
        logs, new = Test.collect_test_logs(() -> Taco.read(FIXTURE); min_level=Base.CoreLogging.Warn)
        @test !any(log -> log._module == Taco, logs)
        @test names(old) == names(new)
        @test old.id == new.id
    end

    @testset "the 3.0.0 warning quotes the source as a Python string" begin
        warning(source) = only(
            filter(log -> log._module == Taco, first(Test.collect_test_logs(
                () -> Taco._warn_legacy(Dict("taco:version" => "3.0.0"), source)
            )))
        ).message
        suffix(literal) = " in Python with taco.export($literal, output, sql='SELECT * FROM samples')."
        # The Python, R and JavaScript readers test the same sources and literals.
        for (source, literal) in [
            ("C:\\data\\it's.zip", "'C:\\\\data\\\\it\\'s.zip'"),
            ("/data/a\nb.zip", "'/data/a\\nb.zip'"),
            ("/data/a\rb.zip", "'/data/a\\rb.zip'"),
            ("/data/a\tb.zip", "'/data/a\\tb.zip'"),
            ("/data/a\x00\x01\x1fb.zip", "'/data/a\\x00\\x01\\x1fb.zip'"),
            ("/data/a\x7f\u0085\u009fb.zip", "'/data/a\\x7f\\x85\\x9fb.zip'"),
            ("/data/a\xffb.zip", "'/data/a\\udcffb.zip'"),
            ("/data/a\xe6\x9db.zip", "'/data/a\\udce6\\udc9db.zip'"),
            ("/data/a\xed\xa0\x80b.zip", "'/data/a\\udced\\udca0\\udc80b.zip'"),
            ("/data/my data/lima é 東京.zip", "'/data/my data/lima é 東京.zip'"),
            ("/data/\"quoted\".zip", "'/data/\"quoted\".zip'"),
        ]
            @test Taco._python_string(source) == literal
            @test endswith(warning(source), suffix(literal))
        end
        if !Sys.iswindows()
            folder = joinpath(mktempdir(), "lima\nnorth\rsouth")
            mkdir(folder)
            source = joinpath(folder, "taco_v3.zip")
            cp(joinpath(@__DIR__, "data", "taco_v3.zip"), source)
            logs, _ = Test.collect_test_logs(() -> Taco.open_dataset(source); min_level=Base.CoreLogging.Warn)
            message = only(filter(log -> log._module == Taco, logs)).message
            @test endswith(message, suffix(Taco._python_string(source)))
            @test occursin("lima\\nnorth\\rsouth", Taco._python_string(source))
        end
    end

    @testset "read a TACO dataset" begin
        first_reads = fetch.([Threads.@spawn Taco.read(FIXTURE) for _ in 1:32])
        @test all(frame -> size(frame, 1) == 3, first_reads)

        dataset = Taco.open_dataset(FIXTURE)
        @test dataset isa Taco.Dataset
        @test normpath.(dataset.sources) == [normpath(FIXTURE)]
        @test dataset.collection["id"] == "taco-fixture"
        @test dataset.contract.structure == ["image.bin", "mask.bin"]
        @test dataset.contract.levels == ["samples", "sample"]
        @test !hasproperty(dataset.contract, :derived)
        @test size(Taco.read(dataset), 1) == 3
        @test occursin("Taco.Dataset", sprint(show, dataset))
        @test Taco.sql(dataset, "SELECT id FROM dataset WHERE \"taco:sample_index\" = 1").id == ["sample-1"]
        @test size(Taco.sql(dataset, "SELECT * FROM dataset"), 1) == 3

        wide = Taco.read(FIXTURE)
        @test size(wide, 1) == 3
        @test issubset(["taco:sample_index", "split:split", "image.bin::location", "mask.bin::location"], names(wide))
        @test wide[!, "split:split"] == ["train", "train", "test"]
        @test wide[!, "taco:sample_index"] == 0:2

        queried = Taco.sql(dataset, "SELECT * FROM dataset")
        @test size(queried, 1) == 3
        @test issubset(["image.bin::location", "mask.bin::location"], names(queried))
        @test !("cozip:location" in names(queried))
        @test !("cozip:gdal_vsi" in names(queried))
        @test_throws DuckDB.QueryException Taco.sql(dataset, "SELECT * FROM data")
        @test_throws DuckDB.QueryException Taco.sql(dataset, "SELECT * FROM files")

        @test size(Taco.sql(dataset, "SELECT * FROM dataset WHERE \"taco:sample_index\" = 1"), 1) == 1
        @test size(Taco.sql(dataset, "SELECT * FROM dataset WHERE \"taco:sample_index\" < 2"), 1) == 2

        narrowed = Taco.read(FIXTURE; files=["mask.bin"])
        @test "mask.bin::location" in names(narrowed)
        @test !("image.bin::location" in names(narrowed))
        @test Taco.read(FIXTURE; files="mask.bin") == narrowed

        @test_throws "structure leaf" Taco.read(
            FIXTURE;
            files=["mask.bin", "nope.bin"],
        )

        level = Taco.sql(dataset, "SELECT * FROM sample")
        @test size(level, 1) == 6
        @test "internal:current_id" in names(level)
        @test isempty(intersect(
            ["cozip:location", "taco:location", "cozip:gdal_vsi"],
            names(level),
        ))

        nested = Taco.open_dataset(NESTED_FIXTURE)
        nested_wide = Taco.read(nested)
        @test issubset(["before/B02.bin::location", "after/B02.bin::location"], names(nested_wide))
        @test !any(name -> occursin("__", name), names(nested_wide))
        @test size(Taco.sql(nested, "SELECT * FROM \"sample/before\""), 1) == 6

        @test Taco.inspect(FIXTURE, "structure") == ["image.bin", "mask.bin"]
        @test Taco.inspect(FIXTURE, "levels") == ["samples", "sample"]
        @test Taco.inspect(FIXTURE, "collection")["id"] == "taco-fixture"
        @test Taco.inspect(FIXTURE, "profile") == "taco"
        @test Taco.inspect(joinpath(@__DIR__, "data", "flat.zip"), "profile") == "flat"
        @test Taco.inspect(FIXTURE, "contract") isa DataFrame
        @test occursin("read_parquet", Taco.inspect(FIXTURE, "native_sql"))
        @test_throws "must be one of" Taco.inspect(FIXTURE, "unknown")
    end

    @testset "copies share the native handle" begin
        dataset = Taco.open_dataset(FIXTURE)
        copied = deepcopy(dataset)
        @test copied._opened[1] === dataset._opened[1]
        dataset = nothing
        GC.gc(true)
        @test size(Taco.read(copied), 1) == 3
        @test_throws "cannot be serialized" Taco.Serialization.serialize(IOBuffer(), copied)
    end

    @testset "paths and partitions" begin
        mktempdir() do dir
            unicode_path = joinpath(dir, "niño.zip")
            part_path = joinpath(dir, "part-1.zip")
            cp(FIXTURE, unicode_path)
            cp(FIXTURE, part_path)

            @test size(Taco.read(unicode_path), 1) == 3

            dataset = Taco.open_dataset([FIXTURE, part_path])
            parts = Taco.read(dataset)
            @test size(parts, 1) == 6
            @test sort(unique(parts.source_file)) == ["part-1.zip", "taco.zip"]
            @test parts[!, "taco:sample_index"] == 0:5
            @test Taco.read([FIXTURE, part_path]) == parts
            @test dataset.collection["split:counts"] ==
                  Dict("train" => 4, "validation" => 0, "test" => 2, "excluded" => 0)

            # Two spellings of one file are one source.
            @test_throws "unique" Taco.read([part_path, joinpath(dir, ".", "part-1.zip")])
            @test_throws "unique" Taco.read([part_path, "file://" * part_path])
            upper = joinpath(dir, "PART-1.ZIP")
            isfile(upper) && @test_throws "unique" Taco.read([part_path, upper])

            if !Sys.iswindows()
                withenv("HOME" => dir) do
                    @test size(Taco.read("~/part-1.zip"), 1) == 3
                    @test Taco.open_dataset("~/part-1.zip").sources == [realpath(part_path)]
                    @test Taco.inspect("~/part-1.zip", "levels") == ["samples", "sample"]
                end
            end
        end
    end

    @testset "read_bytes" begin
        # Read a local file or ZIP range for the expected bytes.
        function location_bytes(location)
            m = match(r"^/vsisubfile/(\d+)_(\d+),(.+)$", location)
            m === nothing && return Base.read(location)
            return open(m[3]) do io
                seek(io, parse(Int, m[1]))
                Base.read(io, parse(Int, m[2]))
            end
        end

        mktempdir() do dir
            # Test the extracted fixture too when unzip is available.
            sources = Any[FIXTURE, NESTED_FIXTURE]
            if Sys.which("unzip") !== nothing
                folder = joinpath(dir, "folder")
                mkpath(folder)
                run(`unzip -q $FIXTURE -d $folder`)
                push!(sources, folder)
            end
            for source in sources
                wide = Taco.read(source)
                locations = String[]
                for name in names(wide)
                    endswith(name, "::location") && append!(locations, wide[!, name])
                end
                expected = location_bytes.(locations)
                @test Taco.read_bytes(locations) == expected
                @test Taco.read_bytes(first(locations)) == first(expected)
            end
            @test Taco.read_bytes(String[]) == Vector{UInt8}[]

            write(joinpath(dir, "payload.bin"), "payload")
            if !Sys.iswindows()
                withenv("HOME" => dir) do
                    @test Taco.read_bytes("~/payload.bin") == Vector{UInt8}("payload")
                end
            end
            @test_throws "non-empty" Taco.read_bytes("")
            @test_throws "NUL byte" Taco.read_bytes("bad\0.bin")
            @test_throws "must be strings" Taco.read_bytes([1])
            @test_throws "could not resolve" Taco.read_bytes("/vsisubfile/x_4,a.zip")
            @test_throws "could not" Taco.read_bytes(joinpath(dir, "missing.bin"))
        end
    end

    @testset "timestamps" begin
        dataset = Taco.open_dataset(FIXTURE)
        result = Taco.sql(dataset, """
            SELECT TIMESTAMPTZ '2024-01-01 12:00:00.000250+00' AS moment,
                   epoch_us(TIMESTAMPTZ '2024-01-01 12:00:00.000250+00') AS micros
            """)
        # A DateTime holds milliseconds; epoch_us returns the stored microseconds.
        @test string.(result.moment) == ["2024-01-01T12:00:00"]
        @test result.micros == [1704110400000250]
    end

    @testset "sql time zone" begin
        dataset = Taco.open_dataset(FIXTURE)
        setting = Taco.sql(dataset, "SELECT current_setting('autoinstall_known_extensions') AS autoinstall")
        @test setting.autoinstall == [false]

        icu = Taco.sql(dataset, "SELECT installed FROM duckdb_extensions() WHERE extension_name = 'icu'")
        if only(icu.installed)
            # ICU takes the time zone of the process when it loads, so a reader
            # that does not pin UTC answers in Lima time here.
            result = withenv("TZ" => "America/Lima") do
                Taco.sql(dataset, """
                    SELECT current_setting('TimeZone') AS zone,
                           CAST(TIMESTAMPTZ '2024-03-01 03:30:00+00' AS DATE) AS day,
                           extract(hour FROM TIMESTAMPTZ '2024-03-01 03:30:00+00') AS hour
                    """)
            end
            @test result.zone == ["UTC"]
            @test string.(result.day) == ["2024-03-01"]
            @test result.hour == [3]
        else
            @test_skip "ICU is not installed"
        end
    end

    @testset "first reads on many threads" begin
        # Bound a possible hang during concurrent first reads and allocations.
        mktempdir() do dir
            paths = [joinpath(dir, "copy-$index.zip") for index in 1:48]
            foreach(path -> cp(FIXTURE, path), paths)
            script = """
                using Taco
                running = Threads.Atomic{Bool}(true)
                churn = Threads.@spawn while running[]
                    [rand(64) for _ in 1:2000]
                end
                rows = fetch.([Threads.@spawn size(Taco.read(path), 1) for path in $(repr(paths))])
                running[] = false
                wait(churn)
                exit(all(==(3), rows) ? 0 : 1)
                """
            command = `$(Base.julia_cmd()) --project=$(Base.active_project()) --threads=4 -e $script`
            child = run(pipeline(command; stdout=devnull); wait=false)
            timedwait(() -> process_exited(child), 120.0) == :ok || kill(child, Base.SIGKILL)
            @test success(child)
        end
    end
end
