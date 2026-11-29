"""Write the JSON files the static site reads (site/data/)."""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path

import pandas as pd

from .scoring import FACTOR_LABELS, _v

REGISTER_URL = ("https://register-of-charities.charitycommission.gov.uk/en/charity-search/-/charity-details/"
                "{org}/charity-overview")
N_SHARDS = 100


def _clean(o):
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    o = _v(o)
    if isinstance(o, float):
        return None if math.isnan(o) else round(o, 2)
    if isinstance(o, (dt.date, dt.datetime, pd.Timestamp)):
        return o.isoformat()[:10]
    if isinstance(o, list):
        return [_clean(v) for v in o]
    return o


def _dump(obj, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_clean(obj), separators=(",", ":"), ensure_ascii=False))


def export_site_data(out: Path, scores: pd.DataFrame, feat: pd.DataFrame, attrs: pd.DataFrame,
                     fin_tr: pd.DataFrame, band_tr: pd.DataFrame, risers: dict, cfg: dict, as_of: dt.date,
                     n_snapshots: int):
    df = scores.merge(feat, on=["organisation_number", "registered_charity_number", "charity_name"], how="left",
                      suffixes=("", "_f")).merge(attrs[["organisation_number", "region", "region_source"]],
                                                 on="organisation_number", how="left")
    causes = sorted({c for cs in df.causes.dropna() for c in list(cs)})
    cidx = {c: i for i, c in enumerate(causes)}
    df = df.sort_values("overall_score", ascending=False).reset_index(drop=True)
    df["rank"] = df.index + 1
    rows = []
    for r in df.to_dict("records"):
        cs = _v(r.get("causes")) or []
        rows.append([r["organisation_number"], r["registered_charity_number"], r["charity_name"], r["band"],
                     r["overall_score"], r["size_band"], r.get("region") or "Unknown",
                     [cidx[c] for c in cs], r.get("latest_fy_end"), r.get("latest_income"), r["summary"]])
    _dump({"columns": ["org", "regno", "name", "band", "score", "size", "region", "causes", "fy_end", "income", "summary"],
           "causes": causes, "rows": rows}, out / "charities.json")

    shards: dict[int, dict] = {}
    for r in df.to_dict("records"):
        org = int(r["organisation_number"])
        years = [dict(y) for y in (_v(r.get("years")) or [])][:5]
        factors = [{"key": k, "label": FACTOR_LABELS[k], "weight": cfg["weights"][k],
                    "score": r.get(f"score_{k}"), "reasons": _v(r.get(f"reasons_{k}")) or []} for k in FACTOR_LABELS]
        shards.setdefault(org % N_SHARDS, {})[str(org)] = {
            "org": org, "regno": r["registered_charity_number"], "name": r["charity_name"], "rank": r["rank"],
            "band": r["band"], "score": r["overall_score"], "weighted_score": r["weighted_score"],
            "floor": r["band_floor_reason"], "summary": r["summary"], "missing": _v(r["missing_factors"]) or [],
            "size": r["size_band"], "region": r.get("region"), "region_source": r.get("region_source"),
            "causes": list(_v(r.get("causes")) or []), "charity_type": r.get("charity_type"),
            "reporting_status": r.get("reporting_status"), "factors": factors,
            "financials": [{"fy_end": y["end_date"], "income": y["income"], "expenditure": y["expenditure"]}
                           for y in reversed(years)],
            "partb": {"fy_end": r.get("pb_end"), "reserves": r.get("reserves"), "unrestricted": r.get("funds_unrestricted"),
                      "total_funds": r.get("funds_total"), "cash": r.get("assets_cash"),
                      "creditors_1yr": r.get("creditors_1yr"), "employees": r.get("count_employees"),
                      "db_pension": r.get("db_pension"), "consolidated": r.get("consolidated_accounts")},
            "trustees": {"n": r.get("n_trustees"), "recent": r.get("n_recent")},
            "register_url": REGISTER_URL.format(org=org),
        }
    for k, v in shards.items():
        _dump(v, out / "detail" / f"{k}.json")

    _dump({"financial": fin_tr.to_dict("records"), "bands": band_tr.to_dict("records")}, out / "trends.json")
    _dump(risers, out / "risers.json")
    fy = pd.to_datetime(df.latest_fy_end)
    _dump({"extract_date": as_of, "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "config_version": cfg["version"], "n_charities": len(df), "n_snapshots": n_snapshots,
           "bands": df.band.value_counts().to_dict(), "weights": cfg["weights"], "band_cuts": cfg["bands"],
           "latest_fy_end_median": fy.median(), "share_accounts_older_than_12m": float((pd.Timestamp(as_of) - fy > pd.Timedelta(days=365)).mean()),
           "n_shards": N_SHARDS}, out / "meta.json")
