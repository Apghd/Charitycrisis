"""Point-in-time back-test.

For a cutoff date `as_of`: take main charities registered on that date whose latest income
*known at that date* exceeded the scope threshold; score them using only filings received
by then; then label what happened in the following `months`:
    failure  - removed as Does not operate / Ceased to exist / Funds spent / Admin dissolution
    merger   - removed as Amalgamated or any funds-transferred reason (reported separately)
    other    - any other removal reason
    survived - not removed in the window
"""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

from .features import build_features
from .run import score_frame
from .scoring import free_reserves, streak, val, years

FAILURE = {"Does not operate", "Ceased to exist", "Funds spent (by trustees)", "Funds spent up (s.75)",
           "Administrative dissolution under consideration"}
MERGER = {"Amalgamated", "Funds transferred (incor)", "Transfer of funds", "Funds transferred (gi)",
          "Funds transferred (s.74)"}


def population_as_of(con, as_of: dt.date, cfg) -> None:
    a = f"DATE '{as_of.isoformat()}'"
    con.execute(f"""CREATE OR REPLACE TEMP TABLE pop AS
        WITH inc AS (SELECT organisation_number, total_gross_income FROM charity_annual_return_history
                     WHERE total_gross_income IS NOT NULL AND date_annual_return_received <= {a} AND fin_period_end_date <= {a}
                     QUALIFY row_number() OVER (PARTITION BY organisation_number ORDER BY fin_period_end_date DESC) = 1)
        SELECT c.organisation_number FROM charity c JOIN inc USING (organisation_number)
        WHERE c.linked_charity_number = 0 AND c.date_of_registration <= {a}
          AND (c.date_of_removal IS NULL OR c.date_of_removal > {a})
          AND inc.total_gross_income > {float(cfg['scope']['min_latest_income'])}""")


def outcomes(con, as_of: dt.date, months: int) -> pd.DataFrame:
    a = f"DATE '{as_of.isoformat()}'"
    df = con.execute(f"""SELECT e.organisation_number, e.reason, e.date_of_event::DATE AS removed_on
        FROM charity_event_history e JOIN pop USING (organisation_number)
        WHERE e.event_type = 'Removed' AND e.date_of_event > {a} AND e.date_of_event <= {a} + INTERVAL {months} MONTH
        QUALIFY row_number() OVER (PARTITION BY e.organisation_number ORDER BY e.date_of_event) = 1""").df()
    df["outcome"] = np.where(df.reason.isin(FAILURE), "failure", np.where(df.reason.isin(MERGER), "merger", "other"))
    return df


def run_cohort(con, cfg, as_of: dt.date, months: int) -> pd.DataFrame:
    population_as_of(con, as_of, cfg)
    feat = build_features(con, as_of, True, cfg)
    sc = score_frame(feat, cfg)
    sc = sc.merge(outcomes(con, as_of, months), on="organisation_number", how="left")
    sc["outcome"] = sc.outcome.fillna("survived")
    sc["cohort"] = as_of
    recs = feat.to_dict("records")
    sc["n_years"] = [len(years(f)) for f in recs]
    sc["streak"] = [streak(years(f)) for f in recs]
    rm = []
    for f in recs:
        u, e = val(f.get("funds_unrestricted")), val(f.get("pb_expenditure"))
        r, _ = free_reserves(f, cfg["reserves"])
        rm.append(-1.0 if u is not None and u < 0 else (r / e * 12 if r is not None and e and e > 0 else np.nan))
    sc["reserve_months"] = rm
    return sc


def auc(score: pd.Series, y: pd.Series) -> float:
    m = score.notna()
    s, y = score[m], y[m].astype(bool)
    n1, n0 = int(y.sum()), int((~y).sum())
    if not n1 or not n0:
        return float("nan")
    return float((s.rank()[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def auc_ci(score: pd.Series, y: pd.Series, n_boot: int = 300, seed: int = 0) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    s, yy = score.reset_index(drop=True), y.reset_index(drop=True)
    vals = [auc(s.iloc[b].reset_index(drop=True), yy.iloc[b].reset_index(drop=True))
            for b in (rng.integers(0, len(s), len(s)) for _ in range(n_boot))]
    vals = [v for v in vals if v == v]
    return (float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))) if vals else (float("nan"),) * 2


def logistic(X: np.ndarray, y: np.ndarray, l2: float = 2.0) -> np.ndarray:
    """L2-regularised logistic regression (Newton); intercept unpenalised. Returns [b0, b1..]."""
    Xb = np.column_stack([np.ones(len(X)), X])
    w = np.zeros(Xb.shape[1])
    P = np.eye(Xb.shape[1]) * l2
    P[0, 0] = 0
    for _ in range(100):
        p = 1 / (1 + np.exp(-Xb @ w))
        step = np.linalg.solve((Xb * (p * (1 - p))[:, None]).T @ Xb + P, Xb.T @ (p - y) + P @ w)
        w -= step
        if np.abs(step).max() < 1e-9:
            break
    return w
