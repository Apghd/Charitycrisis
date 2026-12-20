"""JSON files read by the static site (site/data/). Not committed; rebuilt on every run."""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from .scoring import FACTOR_LABELS, contributions, key_metrics, val

REGISTER_URL = "https://register-of-charities.charitycommission.gov.uk/en/charity-search/-/charity-details/{org}/charity-overview"
N_SHARDS = 400


def clean(o):
    o = val(o)
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, float):
        return None if math.isnan(o) else round(o, 2)
    if isinstance(o, (dt.date, dt.datetime, pd.Timestamp)):
        return o.isoformat()[:10]
    return o


def dump(obj, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(clean(obj), separators=(",", ":"), ensure_ascii=False))


def charity_number_lookup(recs) -> dict[int, dict]:
    """{shard: {charity number: organisation number}} for charity.html?no=<charity number>.
    Every shard is present (possibly empty), so the page can tell "not in scope" from "data missing"."""
    shards: dict[int, dict] = {k: {} for k in range(N_SHARDS)}
    for r in recs:
        no = int(r["registered_charity_number"])
        shards[no % N_SHARDS][str(no)] = int(r["organisation_number"])
    return shards


def beneficiary_coverage(attrs, scores) -> dict | None:
    """How many of today's in-scope charities declare at least one beneficiary group, and how many on average."""
    if "beneficiaries" not in attrs.columns:
        return None
    cur = attrs[attrs.organisation_number.isin(scores.organisation_number)]
    k = cur.beneficiaries.map(lambda v: len(v) if isinstance(v, (list, tuple, np.ndarray)) else 0)   # missing -> None / NaN / NA
    return {"n": int(len(cur)), "with_any_pct": round(float((k > 0).mean() * 100), 1),
            "avg_groups": round(float(k[k > 0].mean()), 1)}


def export_site_data(out: Path, scores, feat, attrs, fin_tr, band_tr, risers, cfg, as_of, n_snapshots, archive_dir=None):
    df = (scores.merge(feat.drop(columns=["registered_charity_number", "charity_name"]), on="organisation_number", how="left")
          .merge(attrs[["organisation_number", "region", "region_source"]], on="organisation_number", how="left")
          .sort_values(["overall_score", "weighted_score"], ascending=False).reset_index(drop=True))
    df["rank"] = df.index + 1
    causes = sorted({c for cs in df.causes for c in (val(cs) or [])})
    ci = {c: i for i, c in enumerate(causes)}
    recs = df.to_dict("records")
    dump({"columns": ["org", "regno", "name", "band", "score", "size", "region", "causes", "fy_end", "income", "summary"],
          "causes": causes,
          "rows": [[r["organisation_number"], r["registered_charity_number"], r["charity_name"], r["band"], r["overall_score"],
                    r["size_band"], r.get("region") or "Unknown", [ci[c] for c in (val(r.get("causes")) or [])],
                    r["latest_fy_end"], r["latest_income"], r["summary"]] for r in recs]}, out / "charities.json")
    shards: dict[int, dict] = {}
    for r in recs:
        org = int(r["organisation_number"])
        ys = [dict(y) for y in (val(r.get("years")) or [])][:5]
        shards.setdefault(org % N_SHARDS, {})[str(org)] = {
            "org": org, "regno": r["registered_charity_number"], "name": r["charity_name"], "rank": r["rank"],
            "band": r["band"], "score": r["overall_score"], "weighted_score": r["weighted_score"],
            "floor": r["band_floor_reason"], "summary": r["summary"], "missing": val(r["missing_factors"]) or [],
            "size": r["size_band"], "region": r.get("region"), "region_source": r.get("region_source"),
            "causes": val(r.get("causes")) or [], "charity_type": r.get("charity_type"),
            "reporting_status": r.get("reporting_status"),
            "factors": [{"key": k, "label": FACTOR_LABELS[k], "weight": cfg["weights"][k], "score": r[f"score_{k}"],
                         "reasons": val(r[f"reasons_{k}"]) or []} for k in FACTOR_LABELS],
            "financials": [{"fy_end": y["end_date"], "income": y["income"], "expenditure": y["expenditure"]} for y in reversed(ys)],
            "partb": {"fy_end": r.get("pb_end"), "free_reserves": r.get("reserves"), "unrestricted": r.get("funds_unrestricted"),
                      "total_funds": r.get("funds_total"), "cash": r.get("assets_cash"), "creditors_1yr": r.get("creditors_1yr"),
                      "employees": r.get("count_employees"), "db_pension": r.get("db_pension"),
                      "consolidated": r.get("consolidated_accounts")},
            "trustees": {"n": r.get("n_trustees"), "appointed_last_12m": r.get("n_recent"),
                         "resigned_12m": r.get("trustees_resigned_12m"), "tracking_since": r.get("trustee_tracking_since")},
            "metrics": key_metrics(r, cfg),
            "contributions": contributions(r, cfg),
            "register_url": REGISTER_URL.format(org=org)}
    for k, v in shards.items():
        dump(v, out / "detail" / f"{k}.json")
    for k, v in charity_number_lookup(recs).items():
        dump(v, out / "no" / f"{k}.json")
    dump({"financial": fin_tr.to_dict("records"), "bands": band_tr.to_dict("records"),
          "beneficiary": beneficiary_coverage(attrs, scores)}, out / "trends.json")
    dump(risers, out / "risers.json")
    # Monthly archive (ranking + factor scores) is published as-is from the committed data/archive/.
    arch_src = Path(archive_dir) if archive_dir else None
    if arch_src and arch_src.exists():
        (out / "archive").mkdir(parents=True, exist_ok=True)
        for f in list(arch_src.glob("????-??.json.gz")) + [arch_src / "index.json"]:
            if f.exists():
                (out / "archive" / f.name).write_bytes(f.read_bytes())
    bt_path = Path(__file__).resolve().parents[2] / "docs" / "validation" / "live_backtest.json"
    if bt_path.exists():
        (out / "backtest.json").write_text(bt_path.read_text())
    fy = pd.to_datetime(df.latest_fy_end)
    dump({"extract_date": as_of, "generated_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
          "config_version": cfg["version"], "weights": cfg["weights"], "bands": cfg["bands"], "size_bands": cfg["size_bands"],
          "thresholds": {k: cfg[k] for k in ["deficit", "reserves", "filings", "regulatory", "trustees", "income_decline", "cost_growth", "liquidity", "govt_dependency", "insolvent"] if k in cfg},
          "n_charities": len(df), "band_counts": df.band.value_counts().to_dict(), "n_snapshots": n_snapshots,
          "median_latest_fy_end": fy.median(), "share_latest_accounts_over_12m_old": float((pd.Timestamp(as_of) - fy > pd.Timedelta(days=365)).mean()),
          "n_shards": N_SHARDS}, out / "meta.json")
