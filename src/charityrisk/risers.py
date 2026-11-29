"""'Biggest risers': charities whose score rose most between two dated snapshots."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd

from .snapshots import list_score_snapshots, scores_on
from .scoring import BAND_ORDER, FACTOR_LABELS


def compare(prev: pd.DataFrame, cur: pd.DataFrame, top: int = 100) -> pd.DataFrame:
    m = cur.merge(prev, on="organisation_number", how="inner", suffixes=("", "_prev"))
    m["delta"] = (m.overall_score - m.overall_score_prev).round(1)
    m["band_change"] = m.band.map(BAND_ORDER.index) - m.band_prev.map(BAND_ORDER.index)
    fac = [c[6:] for c in cur.columns if c.startswith("score_")]

    def driver(r):
        ch = []
        for k in fac:
            a, b = r.get(f"score_{k}_prev"), r.get(f"score_{k}")
            if pd.notna(a) and pd.notna(b) and abs(b - a) >= 5:
                ch.append((b - a, f"{FACTOR_LABELS.get(k, k)} {a:.0f}→{b:.0f}"))
            elif pd.isna(a) and pd.notna(b) and b >= 5:
                ch.append((b, f"{FACTOR_LABELS.get(k, k)} newly scored {b:.0f}"))
        ch.sort(key=lambda x: -x[0])
        return "; ".join(t for _, t in ch[:3]) or "small changes across factors"

    up = m[(m.delta > 0) | (m.band_change > 0)].sort_values(["band_change", "delta"], ascending=False)
    up = pd.concat([up[up.band_change > 0], up[up.band_change <= 0]]).drop_duplicates("organisation_number")
    up = up.sort_values("delta", ascending=False).head(top) if len(up) > top else up.sort_values("delta", ascending=False)
    up["drivers"] = up.apply(driver, axis=1)
    return up[["organisation_number", "registered_charity_number", "overall_score_prev", "overall_score", "delta",
               "band_prev", "band", "band_change", "drivers"]]


def build_risers(root: Path, window_days: int = 30, top: int = 100) -> dict:
    snaps = list_score_snapshots(root)
    if len(snaps) < 2:
        return {"status": "insufficient_history", "snapshots": [str(d) for d in snaps],
                "message": "Risers need at least two dated snapshots. History starts with the first pipeline run."}
    latest_d = snaps[-1]
    cur = scores_on(root, latest_d)
    older = [d for d in snaps if d <= latest_d - dt.timedelta(days=window_days)]
    partial = not older
    base_d = older[-1] if older else snaps[0]
    rolling = compare(scores_on(root, base_d), cur, top)
    months = []
    by_month: dict[str, dt.date] = {}
    for d in snaps:
        by_month[d.strftime("%Y-%m")] = d  # last snapshot in each month
    keys = sorted(by_month)
    for a, b in zip(keys, keys[1:]):
        da, db = by_month[a], by_month[b]
        r = compare(scores_on(root, da), scores_on(root, db), top)
        months.append({"month": b, "from": str(da), "to": str(db), "risers": r.to_dict("records")})
    return {"status": "ok", "from": str(base_d), "to": str(latest_d), "partial_window": partial,
            "window_days": window_days, "rolling": rolling.to_dict("records"), "months": months[-12:]}
