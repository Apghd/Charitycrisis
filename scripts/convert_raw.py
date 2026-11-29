"""Convert raw Charity Commission JSON extracts to Parquet (local working copy, never committed)."""
import sys, pathlib, duckdb
src, dst = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
dst.mkdir(parents=True, exist_ok=True)
con = duckdb.connect()
con.execute("SET memory_limit='10GB'; SET preserve_insertion_order=false")
for f in sorted(src.glob("publicextract.*.json")):
    table = f.name.removeprefix("publicextract.").removesuffix(".json")
    out = dst / f"{table}.parquet"
    con.execute(f"""COPY (SELECT * FROM read_json('{f}', format='array', maximum_object_size=104857600,
                    sample_size=-1)) TO '{out}' (FORMAT parquet, COMPRESSION zstd)""")
    n = con.execute(f"select count(*) from '{out}'").fetchone()[0]
    print(f"{table}: {n:,} rows", flush=True)
