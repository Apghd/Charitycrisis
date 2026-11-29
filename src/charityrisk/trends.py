"""Sector trends.

1. Financial health by accounts financial year (year the financial period ENDS):
   % running a deficit and median reserves in months, for every main charity (registered
   or since removed) whose gross income that year was over the scope threshold.
   Accounts are filed up to 10 months after year end and published after processing,
   so the latest years are incomplete; `completeness` = filings / max filings of any year.
2. Risk bands over time: point-in-time scores as at 29 November of recent years (using
   only filings received by then) plus the current extract. Earlier years are omitted
   because the extract's limited history biases them (see docs/stage3_validation.md).
All breakdowns: overall, size band, cause ('What' classification; a charity with several
causes counts in each) and region of registered address. Groups under `min_n` suppressed.
"""
from __future__ import annotations

import datetime as dt

import pandas as pd

from .backtest import population_as_of
from .config import size_band
from .features import build_features
from .run import score_frame


def _explode_dims(df: pd.DataFrame, attrs: pd.DataFrame, cfg) -> pd.DataFrame:
    d = df.merge(attrs[["organisation_number", "region", "causes"]], on="organisation_number", how="left")
    d["size_band"] = d["income"].map(lambda x: size_band(x, cfg))
    parts = [d.assign(dimension="All", group="All charities"),
             d.assign(dimension="Size", group=d.size_band),
             d.assign(dimension="Region", group=d.region.fillna("Unknown"))]
    c = d.explode("causes")
    parts.append(c.assign(dimension="Cause", group=c.causes.fillna("Unclassified")))
    return pd.concat(parts, ignore_index=True)


def financial_trends(con, attrs: pd.DataFrame, cfg, min_n: int = 10) -> pd.DataFrame:
    thr = float(cfg["scope"]["min_latest_income"])
    df = con.execute(f"""
        WITH ar AS (
            SELECT h.organisation_number, h.fin_period_end_date::DATE AS fy_end,
                   h.total_gross_income AS income, h.total_gross_expenditure AS expenditure
            FROM charity_annual_return_history h JOIN charity c USING (organisation_number)
            WHERE c.linked_charity_number = 0 AND h.total_gross_income > {thr}
            QUALIFY row_number() OVER (PARTITION BY h.organisation_number, h.fin_period_end_date
                                       ORDER BY h.date_annual_return_received DESC NULLS LAST) = 1),
        pb AS (SELECT organisation_number, fin_period_end_date::DATE AS fy_end, reserves, expenditure_total
               FROM charity_annual_return_partb)
        SELECT ar.*, year(ar.fy_end) AS fy_year,
               (ar.expenditure > ar.income) AS deficit,
               CASE WHEN pb.expenditure_total > 0 THEN pb.reserves / pb.expenditure_total * 12 END AS reserve_months
        FROM ar LEFT JOIN pb USING (organisation_number, fy_end)""").df()
    d = _explode_dims(df, attrs, cfg)
    g = d.groupby(["dimension", "group", "fy_year"]).agg(
        n=("organisation_number", "size"), pct_deficit=("deficit", "mean"),
        median_reserve_months=("reserve_months", "median"), n_reserves=("reserve_months", "count")).reset_index()
    peak = g[g.dimension == "All"].n.max()
    comp = g[g.dimension == "All"].set_index("fy_year").n / peak
    g["completeness"] = g.fy_year.map(comp).round(3)
    g = g[g.n >= min_n]
    g["pct_deficit"] = (g.pct_deficit * 100).round(1)
    g["median_reserve_months"] = g.median_reserve_months.round(2)
    first = int(comp[comp >= 0.5].index.min())  # drop sparse early years (retention artefact)
    return g[g.fy_year >= first].sort_values(["dimension", "group", "fy_year"])


def band_trends(con, cfg, current_scores: pd.DataFrame, attrs: pd.DataFrame, as_of_current: dt.date,
                years=(2023, 2024, 2025), min_n: int = 10) -> pd.DataFrame:
    frames = []
    for y in years:
        d = dt.date(y, 11, 29)
        if d >= as_of_current:
            continue
        population_as_of(con, d, cfg)
        sc = score_frame(build_features(con, d, True, cfg), cfg)
        frames.append(sc.assign(as_of=d, basis="point-in-time"))
    frames.append(current_scores.assign(as_of=as_of_current, basis="current extract"))
    allsc = pd.concat(frames, ignore_index=True)[["organisation_number", "band", "latest_income", "latest_fy_end", "as_of", "basis"]]
    allsc = allsc.rename(columns={"latest_income": "income"})
    allsc["dominant_fy"] = pd.to_datetime(allsc.latest_fy_end).dt.year
    x = _explode_dims(allsc, attrs, cfg)
    g = x.groupby(["dimension", "group", "as_of", "basis", "band"]).size().unstack("band", fill_value=0)
    for b in ["Low", "Moderate", "High", "Severe"]:
        if b not in g:
            g[b] = 0
    g["n"] = g[["Low", "Moderate", "High", "Severe"]].sum(axis=1)
    for b in ["Low", "Moderate", "High", "Severe"]:
        g[f"pct_{b.lower()}"] = (g[b] / g.n * 100).round(1)
    fy = x.groupby(["dimension", "group", "as_of"]).dominant_fy.agg(lambda s: int(s.mode().iloc[0]) if len(s.dropna()) else None)
    g = g.reset_index().merge(fy.rename("typical_accounts_year").reset_index(), on=["dimension", "group", "as_of"])
    return g[g.n >= min_n].drop(columns=["Low", "Moderate", "High", "Severe"])
