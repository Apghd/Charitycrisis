"""Download the Charity Commission JSON extract and convert each table to Parquet.

Usage: python scripts/fetch_extract.py <out_parquet_dir> [table ...]
One table at a time: download zip -> unzip -> Parquet -> delete zip and JSON.
"""
import shutil, sys, time, urllib.request, zipfile
from pathlib import Path
import duckdb

URL = "https://ccewuksprdoneregsadata1.blob.core.windows.net/data/json/publicextract.{t}.zip"
ALL = ["charity", "charity_annual_return_history", "charity_annual_return_parta", "charity_annual_return_partb",
       "charity_area_of_operation", "charity_classification", "charity_event_history", "charity_governing_document",
       "charity_other_names", "charity_other_regulators", "charity_policy", "charity_published_report", "charity_trustee"]


def fetch(t: str, out: Path) -> int:
    tmp = out / "_tmp"; tmp.mkdir(parents=True, exist_ok=True)
    z = tmp / f"{t}.zip"
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(URL.format(t=t), headers={"User-Agent": "charity-risk-dashboard"}), timeout=600) as r, open(z, "wb") as fh:
                shutil.copyfileobj(r, fh, 1 << 20)
            break
        except Exception:
            if i == 3: raise
            time.sleep(2 ** (i + 2))
    with zipfile.ZipFile(z) as zf:
        names = [n for n in zf.namelist() if n.endswith(".json")]
        if len(names) != 1 or "/" in names[0] or ".." in names[0]:
            raise ValueError(f"unexpected archive contents for {t}: {names}")
        zf.extract(names[0], tmp)
    z.unlink()
    js = tmp / names[0]
    con = duckdb.connect(); con.execute("SET memory_limit='6GB'; SET preserve_insertion_order=false")
    con.execute(f"COPY (SELECT * FROM read_json('{js}', format='array', maximum_object_size=104857600, sample_size=-1)) "
                f"TO '{out / (t + '.parquet')}' (FORMAT parquet, COMPRESSION zstd)")
    js.unlink()
    return con.execute(f"SELECT count(*) FROM '{out / (t + '.parquet')}'").fetchone()[0]


if __name__ == "__main__":
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    for t in sys.argv[2:] or ALL:
        print(f"{t}: {fetch(t, out):,} rows", flush=True)
