"""Dated, append-only history committed to the repo.

Layout for each kind (scores, trustees):
    data/snapshots/<kind>/base/YYYY-MM-DD.parquet          full table, first run of each month
    data/snapshots/<kind>/changes/YYYY/YYYY-MM-DD.parquet  rows added / changed / removed since previous run
`scores_on(d)` / `trustees_on(d)` rebuild the table on ANY run day exactly, at a fraction of the
size of full daily copies (~16 MB/year instead of ~450 MB). An existing date is never rewritten.

scores:   one row per in-scope charity: scores, band, config version, and the register flags that
          are only ever published as a current state (reporting status, insolvency,
          administration), so they become back-testable over time.
trustees: one row per trustee of an in-scope charity: ids, chair flag, P/O type, appointment date.
          Names are NOT stored (ids are enough to measure turnover). A trustee row that disappears
          while its charity is still in scope (see the scores snapshot that day) is a departure.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd

SCORE_KEY = ["organisation_number"]
TRUSTEE_KEY = ["organisation_number", "trustee_id"]
TRUSTEE_COLS = ["organisation_number", "trustee_id", "trustee_is_chair", "individual_or_organisation",
                "trustee_date_of_appointment"]


def _dates(s: pd.Series) -> pd.Series:
    """datetime-like -> python dates with None for missing (matches what Parquet round-trips)."""
    d = pd.to_datetime(s).dt.date.astype(object)
    return d.where(pd.notna(s) & d.notna(), None)


def snapshot_dates(root: Path, kind: str) -> list[dt.date]:
    d = {dt.date.fromisoformat(p.stem) for p in (root / kind / "base").glob("*.parquet")}
    d |= {dt.date.fromisoformat(p.stem) for p in (root / kind / "changes").glob("*/*.parquet")}
    return sorted(d)


def list_score_snapshots(root: Path) -> list[dt.date]:
    return snapshot_dates(root, "scores")


def score_table(scores: pd.DataFrame, feat: pd.DataFrame) -> pd.DataFrame:
    s = scores.merge(feat[["organisation_number", "reporting_status", "insolvent", "in_administration"]],
                     on="organisation_number", how="left")
    fac = [c for c in s.columns if c.startswith("score_")]
    s = s[["organisation_number", "registered_charity_number", "overall_score", "weighted_score", "band",
           "latest_income", "latest_fy_end", "config_version"] + fac
          + ["reporting_status", "insolvent", "in_administration"]].copy()
    for c in fac + ["overall_score", "weighted_score", "latest_income"]:
        s[c] = s[c].astype("float64").round(1)
    for c in ["organisation_number", "registered_charity_number"]:
        s[c] = s[c].astype("int64")
    for c in ["insolvent", "in_administration"]:
        s[c] = s[c].astype("boolean")
    s["latest_fy_end"] = _dates(s.latest_fy_end)
    return s.sort_values(SCORE_KEY).reset_index(drop=True)


def trustee_table(trustees: pd.DataFrame) -> pd.DataFrame:
    t = trustees[TRUSTEE_COLS].copy()
    t["trustee_date_of_appointment"] = _dates(t.trustee_date_of_appointment)
    return t.drop_duplicates(TRUSTEE_KEY).sort_values(TRUSTEE_KEY).reset_index(drop=True)


def rebuild(root: Path, kind: str, d: dt.date, key: list[str]) -> pd.DataFrame | None:
    bases = [b for b in sorted((root / kind / "base").glob("*.parquet")) if dt.date.fromisoformat(b.stem) <= d]
    if not bases:
        return None
    b0 = dt.date.fromisoformat(bases[-1].stem)
    cur = pd.read_parquet(bases[-1])
    for p in sorted((root / kind / "changes").glob("*/*.parquet")):
        if b0 < dt.date.fromisoformat(p.stem) <= d:
            ch = pd.read_parquet(p)
            cur = cur.merge(ch[key].drop_duplicates(), on=key, how="left", indicator=True)
            cur = cur[cur._merge == "left_only"].drop(columns="_merge")
            keep = ch[ch.change != "removed"][cur.columns]
            cur = pd.concat([cur, keep], ignore_index=True) if len(keep) else cur
    return cur.sort_values(key).reset_index(drop=True)


def write(now: pd.DataFrame, d: dt.date, root: Path, kind: str, key: list[str]) -> str:
    dates = snapshot_dates(root, kind)
    if d in dates:
        return "exists (not overwritten)"
    prev = [x for x in dates if x < d]
    status = []
    if prev:
        before = rebuild(root, kind, prev[-1], key)
        vals = [c for c in now.columns if c not in key]
        m = before.merge(now, on=key, how="outer", indicator=True, suffixes=("_old", ""))
        both = m[m._merge == "both"]
        diff = pd.Series(False, index=both.index)
        for c in vals:
            a, b = both[c + "_old"], both[c]
            diff |= ~((a == b).fillna(False).astype(bool) | (a.isna() & b.isna()))
        removed = m[m._merge == "left_only"]
        rem = removed[key].copy()
        for c in vals:
            rem[c] = removed[c + "_old"].values
        parts = [m[m._merge == "right_only"][now.columns].assign(change="added"),
                 both[diff][now.columns].assign(change="changed"), rem[now.columns].assign(change="removed")]
        ch = pd.concat([p for p in parts if len(p)] or [now.head(0).assign(change="")], ignore_index=True)
        ch["previous_snapshot"] = prev[-1]
        path = root / kind / "changes" / f"{d.year}" / f"{d.isoformat()}.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        ch.to_parquet(path, index=False, compression="zstd")
        status.append(f"changes +{len(parts[0])} ~{len(parts[1])} -{len(parts[2])}")
    bases = list((root / kind / "base").glob("*.parquet"))
    if not prev or not any(b.stem[:7] == d.isoformat()[:7] for b in bases):
        path = root / kind / "base" / f"{d.isoformat()}.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        now.to_parquet(path, index=False, compression="zstd")
        status.append("monthly base")
    return ", ".join(status)


def scores_on(root: Path, d: dt.date):
    return rebuild(root, "scores", d, SCORE_KEY)


def trustees_on(root: Path, d: dt.date):
    return rebuild(root, "trustees", d, TRUSTEE_KEY)


def write_scores(scores, feat, d, root) -> str:
    return write(score_table(scores, feat), d, root, "scores", SCORE_KEY)


def write_trustees(trustees, d, root) -> str:
    return write(trustee_table(trustees), d, root, "trustees", TRUSTEE_KEY)


def trustee_resignations(root: Path, current: pd.DataFrame, current_scope: set, as_of: dt.date,
                         window_days: int = 365) -> tuple[dict, dt.date | None]:
    """Resignations per charity over the last `window_days`, measured from our own trustee
    snapshots: a trustee id present in one snapshot and gone in the next, while the charity was
    in scope in both (so a charity leaving scope is not read as its trustees resigning).
    Returns ({organisation_number: count}, date tracking began) — the date is None when there
    is no earlier snapshot yet, in which case resignations are unknown, not zero."""
    start = as_of - dt.timedelta(days=window_days)
    dates = [d for d in snapshot_dates(root, "trustees") if start <= d < as_of]
    if not dates:
        return {}, None
    boards = []
    for d in dates:
        sc = scores_on(root, d)
        boards.append((d, trustees_on(root, d), set(sc.organisation_number) if sc is not None else set()))
    boards.append((as_of, trustee_table(current), set(current_scope)))
    counts: dict = {}
    for (_, a, sa), (_, b, sb) in zip(boards, boards[1:]):
        keep = sa & sb
        m = a[a.organisation_number.isin(keep)].merge(b[TRUSTEE_KEY], on=TRUSTEE_KEY, how="left", indicator=True)
        for org, n in m[m._merge == "left_only"].groupby("organisation_number").size().items():
            counts[int(org)] = counts.get(int(org), 0) + int(n)
    first = min(snapshot_dates(root, "trustees"))
    return counts, first
