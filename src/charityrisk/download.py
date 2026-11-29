"""Download Charity Commission JSON extract tables and convert them to Parquet.

One table at a time: download zip -> unzip -> Parquet -> delete zip and JSON, so peak disk
use stays around one raw table. Raw files are never committed.
"""
from __future__ import annotations

import shutil
import time
import urllib.request
import zipfile
from pathlib import Path

import duckdb

URL = "https://ccewuksprdoneregsadata1.blob.core.windows.net/data/json/publicextract.{t}.zip"
ALL_TABLES = ["charity", "charity_annual_return_history", "charity_annual_return_parta", "charity_annual_return_partb",
              "charity_area_of_operation", "charity_classification", "charity_event_history",
              "charity_governing_document", "charity_other_names", "charity_other_regulators", "charity_policy",
              "charity_published_report", "charity_trustee"]
PIPELINE_TABLES = ["charity", "charity_annual_return_history", "charity_annual_return_parta",
                   "charity_annual_return_partb", "charity_trustee", "charity_published_report",
                   "charity_classification", "charity_event_history"]


def fetch_table(t: str, out: Path) -> int:
    tmp = out / "_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    z = tmp / f"{t}.zip"
    for i in range(4):
        try:
            req = urllib.request.Request(URL.format(t=t), headers={"User-Agent": "charity-risk-dashboard"})
            with urllib.request.urlopen(req, timeout=600) as r, open(z, "wb") as fh:
                shutil.copyfileobj(r, fh, 1 << 20)
            break
        except Exception:  # noqa: BLE001
            if i == 3:
                raise
            time.sleep(2 ** (i + 2))
    with zipfile.ZipFile(z) as zf:
        names = [n for n in zf.namelist() if n.endswith(".json")]
        if len(names) != 1 or "/" in names[0] or ".." in names[0]:
            raise ValueError(f"unexpected archive contents for {t}: {names}")
        zf.extract(names[0], tmp)
    z.unlink()
    js, pq = tmp / names[0], out / f"{t}.parquet"
    con = duckdb.connect()
    con.execute("SET memory_limit='6GB'; SET preserve_insertion_order=false")
    con.execute(f"COPY (SELECT * FROM read_json('{js}', format='array', maximum_object_size=104857600, sample_size=-1)) "
                f"TO '{pq}' (FORMAT parquet, COMPRESSION zstd)")
    js.unlink()
    return con.execute(f"SELECT count(*) FROM '{pq}'").fetchone()[0]


def fetch_all(out: Path, tables=PIPELINE_TABLES) -> dict[str, int]:
    counts = {}
    for t in tables:
        counts[t] = fetch_table(t, Path(out))
        print(f"  {t}: {counts[t]:,} rows", flush=True)
    return counts
