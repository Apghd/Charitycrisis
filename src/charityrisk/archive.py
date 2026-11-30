"""Monthly archive of the ranking and factor scores (no per-charity detail pages).

data/archive/YYYY-MM.json.gz   one file per month, written by the first run of that month and
                               NEVER overwritten (so a month always shows what was published then)
data/archive/index.json        list of months with headline counts, rebuilt from the files

Each file: {"month", "extract_date", "config_version", "columns": [...], "rows": [[...], ...]},
rows in rank order. About 0.6 MB per month gzipped (about 7 MB a year).
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import math
from pathlib import Path

import pandas as pd

from .scoring import BANDS, FACTOR_LABELS

COLUMNS = ["rank", "org", "regno", "name", "band", "score", "weighted_score", "size", "region",
           "latest_income", "accounts_to"] + [f"score_{k}" for k in FACTOR_LABELS]


def _clean(v):
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    if isinstance(v, (dt.date, dt.datetime, pd.Timestamp)):
        return str(v)[:10]
    if hasattr(v, "item"):
        v = v.item()
    return round(v, 1) if isinstance(v, float) else v


def archive_rows(scores: pd.DataFrame, attrs: pd.DataFrame) -> list[list]:
    df = scores.merge(attrs[["organisation_number", "region"]], on="organisation_number", how="left")
    df = df.sort_values(["overall_score", "weighted_score"], ascending=False).reset_index(drop=True)
    rows = []
    for i, r in enumerate(df.to_dict("records")):
        rows.append([_clean(x) for x in [
            i + 1, r["organisation_number"], r["registered_charity_number"], r["charity_name"], r["band"],
            r["overall_score"], r["weighted_score"], r.get("size_band"), r.get("region") or "Unknown",
            r.get("latest_income"), r.get("latest_fy_end")] + [r.get(f"score_{k}") for k in FACTOR_LABELS]])
    return rows


def write_archive(scores: pd.DataFrame, attrs: pd.DataFrame, cfg: dict, as_of: dt.date, root: Path) -> str:
    """Write this month's archive file if it does not exist yet, then rebuild the index."""
    root.mkdir(parents=True, exist_ok=True)
    month = as_of.strftime("%Y-%m")
    path = root / f"{month}.json.gz"
    if path.exists():
        status = f"{month} exists (not overwritten)"
    else:
        doc = {"month": month, "extract_date": str(as_of), "config_version": cfg["version"],
               "columns": COLUMNS, "rows": archive_rows(scores, attrs)}
        raw = json.dumps(doc, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        with open(path, "wb") as fh:          # mtime=0: identical input gives an identical file
            fh.write(gzip.compress(raw, compresslevel=9, mtime=0))
        status = f"{month} written ({path.stat().st_size / 1e6:.2f} MB)"
    rebuild_index(root)
    return status


def read_archive(path: Path) -> dict:
    return json.loads(gzip.decompress(path.read_bytes()))


def rebuild_index(root: Path) -> list[dict]:
    months = []
    for p in sorted(root.glob("????-??.json.gz")):
        d = read_archive(p)
        bi = d["columns"].index("band")
        counts = {b: 0 for b in BANDS}
        for row in d["rows"]:
            counts[row[bi]] = counts.get(row[bi], 0) + 1
        months.append({"month": d["month"], "file": p.name, "extract_date": d["extract_date"],
                       "config_version": d["config_version"], "n": len(d["rows"]), "band_counts": counts,
                       "size_bytes": p.stat().st_size})
    (root / "index.json").write_text(json.dumps({"months": months}, indent=1))
    return months
