"""Download the Charity Commission register extract and convert it to Parquet.

Each table is processed one at a time (download zip -> unzip -> Parquet -> delete
zip and JSON) so peak disk use stays around one raw table. Raw files are written
under a work directory that is git-ignored and never committed.
"""
from __future__ import annotations

import shutil
import time
import urllib.request
import zipfile
from pathlib import Path

import duckdb

URL = "https://ccewuksprdoneregsadata1.blob.core.windows.net/data/json/publicextract.{table}.zip"
TABLES = [
    "charity", "charity_annual_return_history", "charity_annual_return_parta",
    "charity_annual_return_partb", "charity_trustee", "charity_published_report",
    "charity_classification", "charity_event_history",
]


def _download(url: str, dest: Path, attempts: int = 4) -> None:
    for i in range(attempts):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "charity-risk-dashboard pipeline"})
            with urllib.request.urlopen(req, timeout=600) as r, open(dest, "wb") as fh:
                shutil.copyfileobj(r, fh, length=1 << 20)
            return
        except Exception:  # noqa: BLE001
            if i == attempts - 1:
                raise
            time.sleep(2 ** (i + 2))


def fetch_table(table: str, raw_dir: Path, parquet_dir: Path) -> int:
    raw_dir.mkdir(parents=True, exist_ok=True)
    parquet_dir.mkdir(parents=True, exist_ok=True)
    z = raw_dir / f"{table}.zip"
    _download(URL.format(table=table), z)
    with zipfile.ZipFile(z) as zf:
        members = [m for m in zf.namelist() if m.endswith(".json")]
        if len(members) != 1 or "/" in members[0] or ".." in members[0]:
            raise ValueError(f"unexpected archive contents for {table}: {members}")
        zf.extract(members[0], raw_dir)
    js = raw_dir / members[0]
    z.unlink()
    out = parquet_dir / f"{table}.parquet"
    con = duckdb.connect()
    con.execute("SET memory_limit='6GB'; SET preserve_insertion_order=false")
    con.execute(f"""COPY (SELECT * FROM read_json('{js}', format='array', maximum_object_size=104857600,
                    sample_size=-1)) TO '{out}' (FORMAT parquet, COMPRESSION zstd)""")
    n = con.execute(f"SELECT count(*) FROM '{out}'").fetchone()[0]
    js.unlink()
    return n


def fetch_all(raw_dir: Path, parquet_dir: Path, tables=TABLES) -> dict[str, int]:
    counts = {}
    for t in tables:
        counts[t] = fetch_table(t, raw_dir, parquet_dir)
        print(f"  {t}: {counts[t]:,} rows", flush=True)
    return counts
