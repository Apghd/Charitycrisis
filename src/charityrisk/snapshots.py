"""Dated, append-only snapshots committed to the repo.

Both kinds use the same layout:
  <kind>/base/YYYY-MM-DD.parquet          full table, written on the first run of each month
  <kind>/changes/YYYY/YYYY-MM-DD.parquet  rows added / changed / removed since the previous run
base + changes reconstruct the table on ANY run day exactly (`scores_on`, `trustees_on`),
at a fraction of the size of full daily copies.

scores:   one row per in-scope charity: scores, band, and the register flags that are only
          ever published as a current state (reporting status, insolvency, administration),
          so they can be back-tested in future.
trustees: one row per trustee of an in-scope charity. A trustee row that disappears while
          its charity is still in scope (check the scores snapshot) is a real departure.
          Trustee *names* are deliberately not stored: ids, dates and roles are enough to
          measure turnover, and avoid building an archive of individuals' names.

A snapshot that already exists for a date is never overwritten.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import pandas as pd

TRUSTEE_COLS = ["organisation_number", "trustee_id", "trustee_is_chair",
                "individual_or_organisation", "trustee_date_of_appointment"]
TKEY = ["organisation_number", "trustee_id"]


SCORE_KEY = ["organisation_number"]


def _snapshot_dates(root: Path, kind: str) -> list[dt.date]:
    ds = {dt.date.fromisoformat(p.stem) for p in (root / kind / "base").glob("*.parquet")}
    ds |= {dt.date.fromisoformat(p.stem) for p in (root / kind / "changes").glob("*/*.parquet")}
    return sorted(ds)


def list_score_snapshots(root: Path) -> list[dt.date]:
    return _snapshot_dates(root, "scores")


def _score_frame(scores: pd.DataFrame, feat: pd.DataFrame) -> pd.DataFrame:
    fcols = ["organisation_number", "reporting_status", "insolvent", "in_administration"]
    snap = scores.merge(feat[fcols], on="organisation_number", how="left")
    sc = [c for c in snap.columns if c.startswith("score_")]
    keep = (["organisation_number", "registered_charity_number", "overall_score", "weighted_score", "band",
             "latest_income", "latest_fy_end", "config_version"] + sc
            + ["reporting_status", "insolvent", "in_administration"])
    snap = snap[keep].copy()
    for c in sc + ["overall_score", "weighted_score"]:
        snap[c] = snap[c].astype("float64").round(1)
    for c in ["organisation_number", "registered_charity_number"]:
        snap[c] = snap[c].astype("int64")
    snap["latest_income"] = snap["latest_income"].astype("float64")
    snap["latest_fy_end"] = pd.to_datetime(snap["latest_fy_end"]).dt.date
    for c in ["insolvent", "in_administration"]:
        snap[c] = snap[c].astype("boolean")
    return snap.sort_values("organisation_number").reset_index(drop=True)


def _apply_log(root: Path, kind: str, d: dt.date, key: list[str], norm) -> pd.DataFrame | None:
    """Rebuild a table on date d from the latest monthly base plus daily change files."""
    bases = [b for b in sorted((root / kind / "base").glob("*.parquet")) if dt.date.fromisoformat(b.stem) <= d]
    if not bases:
        return None
    base_date = dt.date.fromisoformat(bases[-1].stem)
    cur = pd.read_parquet(bases[-1])
    for p in sorted((root / kind / "changes").glob("*/*.parquet")):
        cd = dt.date.fromisoformat(p.stem)
        if base_date < cd <= d:
            ch = pd.read_parquet(p)
            drop = ch[key].drop_duplicates()  # removed AND changed rows are dropped, then re-added
            cur = cur.merge(drop, on=key, how="left", indicator=True)
            cur = cur[cur._merge == "left_only"].drop(columns="_merge")
            add = ch[ch.change != "removed"].drop(columns=[c for c in ("change", "previous_snapshot") if c in ch])
            cur = pd.concat([cur, add[cur.columns]], ignore_index=True)
    return norm(cur)


def _write_log(now: pd.DataFrame, d: dt.date, root: Path, kind: str, key: list[str], rebuild) -> str:
    dates = _snapshot_dates(root, kind)
    if d in dates:
        return "exists"
    prev = [x for x in dates if x < d]
    status = []
    if prev:
        before = rebuild(root, prev[-1])
        vals = [c for c in now.columns if c not in key]
        m = before.merge(now, on=key, how="outer", indicator=True, suffixes=("_old", ""))
        removed = m[m._merge == "left_only"]
        added = m[m._merge == "right_only"]
        both = m[m._merge == "both"]
        diff = pd.Series(False, index=both.index)
        for c in vals:
            a, b = both[c + "_old"], both[c]
            diff |= ~((a == b) | (a.isna() & b.isna())).fillna(False).astype(bool)
        changed = both[diff]
        rem = removed[key].copy()
        for c in vals:
            rem[c] = removed[c + "_old"].values
        parts = [added[now.columns].assign(change="added"), changed[now.columns].assign(change="changed"),
                 rem[now.columns].assign(change="removed")]
        ch = pd.concat([x for x in parts if len(x)], ignore_index=True) if any(len(x) for x in parts) \
            else now.head(0).assign(change=pd.Series(dtype=str))
        ch["previous_snapshot"] = prev[-1]
        out = root / kind / "changes" / f"{d.year}" / f"{d.isoformat()}.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        ch.to_parquet(out, index=False, compression="zstd")
        status.append(f"changes +{len(added)} ~{len(changed)} -{len(removed)}")
    bases = list((root / kind / "base").glob("*.parquet"))
    if not prev or not any(dt.date.fromisoformat(b.stem).strftime("%Y-%m") == d.strftime("%Y-%m") for b in bases):
        out = root / kind / "base" / f"{d.isoformat()}.parquet"
        out.parent.mkdir(parents=True, exist_ok=True)
        now.to_parquet(out, index=False, compression="zstd")
        status.append("base")
    return ", ".join(status)


def scores_on(root: Path, d: dt.date) -> pd.DataFrame | None:
    return _apply_log(root, "scores", d, SCORE_KEY, lambda x: x.sort_values("organisation_number").reset_index(drop=True))


def write_scores_snapshot(scores: pd.DataFrame, feat: pd.DataFrame, d: dt.date, root: Path) -> str:
    return _write_log(_score_frame(scores, feat), d, root, "scores", SCORE_KEY, scores_on)


def _norm_trustees(df: pd.DataFrame) -> pd.DataFrame:
    t = df[TRUSTEE_COLS].copy()
    t["trustee_date_of_appointment"] = pd.to_datetime(t["trustee_date_of_appointment"]).dt.date
    return t.drop_duplicates(TKEY).sort_values(TKEY).reset_index(drop=True)


def trustees_on(root: Path, d: dt.date) -> pd.DataFrame | None:
    """Reconstruct the trustee list as of snapshot date d (None if no base on/before d)."""
    return _apply_log(root, "trustees", d, TKEY, _norm_trustees)


def write_trustee_snapshot(trustees: pd.DataFrame, d: dt.date, root: Path) -> str:
    return _write_log(_norm_trustees(trustees), d, root, "trustees", TKEY, trustees_on)
