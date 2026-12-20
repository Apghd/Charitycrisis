"""Sector trends.

financial_trends: by accounts financial year (the year the financial period ENDS), for every
    main charity (registered or since removed) whose gross income that year exceeded the scope
    threshold: number of filings, % running a deficit, median free reserves in months (same rules
    as the scoring; nil declarations alongside positive unrestricted funds are excluded as likely blank).
    NOTE the population differs year to year: charities enter/leave the £500k band, and the extract
    keeps only ~5-6 returns per charity, so early years cover fewer charities.
    Accounts are due 10 months after year end, so recent years are incomplete;
    `completeness` = filings that year / the most filings of any year. Years below 50%
    completeness at the START of the series (a retention artefact) are dropped; at the END
    they are kept but must be shown as incomplete.
band_trends: % of charities in each risk band, scored point-in-time as at 29 November of every
    year from 2023 and as at today (a 29 November within 28 days of today is left out; today's
    extract stands in for it). Only filings received by each date; current-only inputs such as
    insolvency flags and trustees excluded on every date, so the series is like-for-like and
    differs slightly from the live scores). Each point carries the accounts year most charities'
    latest accounts relate to. Pre-2023 dates are omitted (biased, see Stage 3).
Breakdowns: all, size band (by that year's income), cause ('What' classification; a charity
with several causes counts in each), region of registered address. Groups under min_n dropped.
"""
from __future__ import annotations

import datetime as dt

import pandas as pd

from .backtest import population_as_of
from .config import size_band
from .features import build_features
from .run import score_frame
from .scoring import reserve_months


def tidy_label(s):
    """Sentence case for the register's Title Case labels ("Children/young People" -> "Children/young people")."""
    return s[:1].upper() + s[1:].lower() if isinstance(s, str) else s


def _dims(df: pd.DataFrame, attrs: pd.DataFrame, cfg) -> pd.DataFrame:
    has_ben = "beneficiaries" in attrs.columns
    d = df.merge(attrs[["organisation_number", "region", "causes"] + (["beneficiaries"] if has_ben else [])],
                 on="organisation_number", how="left")
    d["size"] = d.income.map(lambda x: size_band(x, cfg))
    c = d.explode("causes")
    parts = [d.assign(dimension="All", group="All charities"),
             d.assign(dimension="Size", group=d["size"]),
             d.assign(dimension="Region", group=d.region.fillna("Unknown")),
             c.assign(dimension="Cause", group=c.causes.fillna("Unclassified"))]
    if has_ben:   # the register's "Who" classification; a charity can serve several groups and counts in each
        b = d.explode("beneficiaries")
        b = b[b.beneficiaries.notna()]          # charities that declare no group (about 0.4%) are not a group
        parts.append(b.assign(dimension="Beneficiary", group=b.beneficiaries.map(tidy_label)))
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
                                       ORDER BY h.date_annual_return_received DESC NULLS LAST) = 1)
        SELECT ar.*, year(ar.fy_end) AS fy_year, ar.expenditure > ar.income AS deficit,
               p.reserves, p.funds_unrestricted, p.funds_total, p.funds_restricted, p.funds_endowment,
               p.expenditure_total AS pb_expenditure
        FROM ar LEFT JOIN charity_annual_return_partb p
             ON p.organisation_number = ar.organisation_number AND p.fin_period_end_date::DATE = ar.fy_end""").df()
    # Free reserves in months, using exactly the scoring's rules (capping, fund-split check).
    # Filings declaring nil reserves while holding unrestricted funds are likely blank: excluded.
    def months(r):
        if r["reserves"] == 0 and (r["funds_unrestricted"] or 0) > 0:
            return None
        return reserve_months(r, cfg["reserves"])
    df["reserve_months"] = [months(r) for r in df.to_dict("records")]
    g = _dims(df, attrs, cfg).groupby(["dimension", "group", "fy_year"]).agg(
        n=("organisation_number", "size"), pct_deficit=("deficit", "mean"),
        median_reserve_months=("reserve_months", "median")).reset_index()
    allg = g[g.dimension == "All"].set_index("fy_year").n
    comp = (allg / allg.max()).round(3)
    first = int(comp[comp >= 0.5].index.min())
    g["completeness"] = g.fy_year.map(comp)
    g["pct_deficit"] = (g.pct_deficit * 100).round(1)
    g["median_reserve_months"] = g.median_reserve_months.round(2)
    return g[(g.n >= min_n) & (g.fy_year >= first)].sort_values(["dimension", "group", "fy_year"]).reset_index(drop=True)


FIRST_BAND_YEAR = 2023      # earlier 29 Novembers are survivorship-biased (see Stage 3)
BAND_MERGE_DAYS = 28        # an annual date this close to today is replaced by today's extract


def band_dates(today: dt.date, first_year: int = FIRST_BAND_YEAR, merge_days: int = BAND_MERGE_DAYS) -> list[dt.date]:
    """29 November of every year from `first_year` that is more than `merge_days` before `today`, then `today`.
    Derived from the calendar, so each new November appears by itself (nothing to edit each year)."""
    annual = [dt.date(y, 11, 29) for y in range(first_year, today.year + 1)]
    return [d for d in annual if (today - d).days > merge_days] + [today]


def band_trends(con, cfg, attrs: pd.DataFrame, today: dt.date, min_n: int = 10) -> pd.DataFrame:
    frames = []
    for d in band_dates(today):
        population_as_of(con, d, cfg)
        frames.append(score_frame(build_features(con, d, True, cfg), cfg).assign(as_of=d, basis="point-in-time"))
    s = pd.concat(frames, ignore_index=True)[["organisation_number", "band", "latest_income", "latest_fy_end", "as_of", "basis"]]
    s = s.rename(columns={"latest_income": "income"})
    s["accounts_year"] = pd.to_datetime(s.latest_fy_end).dt.year
    x = _dims(s, attrs, cfg)
    g = x.groupby(["dimension", "group", "as_of", "basis"]).agg(
        n=("band", "size"), typical_accounts_year=("accounts_year", lambda v: int(v.mode().iloc[0]) if v.notna().any() else None),
        **{f"pct_{b.lower()}": ("band", lambda v, b=b: round((v == b).mean() * 100, 1)) for b in ["Low", "Moderate", "High", "Severe"]}
    ).reset_index()
    return g[g.n >= min_n].sort_values(["dimension", "group", "as_of"]).reset_index(drop=True)
