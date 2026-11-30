"""'Biggest risers' between dated score snapshots: a rolling 30-day view plus one entry per
calendar month (last snapshot of the month vs last snapshot of the previous month)."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd

from .scoring import BANDS, FACTOR_LABELS
from .snapshots import list_score_snapshots, scores_on


def compare(prev: pd.DataFrame, cur: pd.DataFrame, top: int = 100) -> pd.DataFrame:
    m = cur.merge(prev, on="organisation_number", how="inner", suffixes=("", "_prev"))
    m["delta"] = (m.overall_score - m.overall_score_prev).round(1)
    m["band_change"] = m.band.map(BANDS.index) - m.band_prev.map(BANDS.index)
    m["config_changed"] = m.config_version != m.config_version_prev
    up = m[(m.delta > 0) | (m.band_change > 0)].sort_values(["band_change", "delta"], ascending=False).head(top)
    fac = [c[6:] for c in cur.columns if c.startswith("score_")]

    def drivers(r):
        ch = []
        for k in fac:
            a, b = r[f"score_{k}_prev"], r[f"score_{k}"]
            if pd.notna(a) and pd.notna(b) and abs(b - a) >= 5:
                ch.append((b - a, f"{FACTOR_LABELS[k]} {a:.0f}→{b:.0f}"))
            elif pd.isna(a) and pd.notna(b) and b >= 5:
                ch.append((b, f"{FACTOR_LABELS[k]} newly scored {b:.0f}"))
        ch.sort(key=lambda x: -x[0])
        txt = "; ".join(t for _, t in ch[:3]) or "small changes across factors"
        return txt + (" (scoring method changed in this period)" if r.config_changed else "")

    up = up.assign(drivers=up.apply(drivers, axis=1) if len(up) else pd.Series(dtype=str))
    return up[["organisation_number", "registered_charity_number", "overall_score_prev", "overall_score", "delta",
               "band_prev", "band", "band_change", "drivers", "config_changed"]]


def build_risers(root: Path, window_days: int = 25, top: int = 100) -> dict:
    # Snapshots are monthly: compare the latest with the most recent one at least ~a month earlier.
    snaps = list_score_snapshots(root)
    if len(snaps) < 2:
        return {"status": "insufficient_history", "snapshots": [str(d) for d in snaps],
                "message": "Risers need two dated snapshots; history starts with the first pipeline run."}
    last = snaps[-1]
    older = [d for d in snaps if d <= last - dt.timedelta(days=window_days)]
    start = older[-1] if older else snaps[0]
    month_end: dict[str, dt.date] = {}
    for d in snaps:
        month_end[d.isoformat()[:7]] = d
    keys = sorted(month_end)
    months = [{"month": b, "from": str(month_end[a]), "to": str(month_end[b]),
               "risers": compare(scores_on(root, month_end[a]), scores_on(root, month_end[b]), top).to_dict("records")}
              for a, b in zip(keys, keys[1:])]
    return {"status": "ok", "from": str(start), "to": str(last), "partial_window": not older,
            "window_days": window_days, "rolling": compare(scores_on(root, start), scores_on(root, last), top).to_dict("records"),
            "months": months[-12:]}
