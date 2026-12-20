"""Frozen monthly copies of the sector-trends data, so any figure quoted from the site can be
reproduced later. data/trends/YYYY-MM.json is written once per month and never overwritten
(same rule as data/archive/); the live site/data/trends.json is rebuilt on every run."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path


def freeze_trends(trends_json: Path, cfg: dict, as_of: dt.date, root: Path, source: str | None = None) -> str:
    root.mkdir(parents=True, exist_ok=True)
    month = as_of.strftime("%Y-%m")
    path = root / f"{month}.json"
    if path.exists():
        return f"{month} exists (not overwritten)"
    data = json.loads(Path(trends_json).read_text(encoding="utf-8"))
    doc = {"month": month, "extract_date": str(as_of), "config_version": cfg["version"]}
    if source:
        doc["source"] = source
    doc.update(data)       # financial, bands, and any other sections the site data carries
    path.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    return f"{month} written ({path.stat().st_size / 1e3:.0f} KB)"
