"""Point-in-time back-test: score charities as they looked at `as_of` (using only
filings received by then) and compare against removals in the following window."""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

from .run import score_frame
from .features import build_features

FAILURE_REASONS = {"Does not operate", "Ceased to exist", "Funds spent (by trustees)",
                   "Funds spent up (s.75)", "Administrative dissolution under consideration"}
MERGER_REASONS = {"Amalgamated", "Funds transferred (incor)", "Transfer of funds",
                  "Funds transferred (gi)", "Funds transferred (s.74)"}


def population_as_of(con, as_of: dt.date, cfg) -> None:
    a = f"DATE '{as_of.isoformat()}'"
    con.execute(f"""CREATE OR REPLACE TEMP TABLE pop AS
        WITH inc AS (
            SELECT organisation_number, total_gross_income
            FROM charity_annual_return_history
            WHERE total_gross_income IS NOT NULL AND date_annual_return_received <= {a}
              AND fin_period_end_date <= {a}
            QUALIFY row_number() OVER (PARTITION BY organisation_number ORDER BY fin_period_end_date DESC) = 1)
        SELECT c.organisation_number FROM charity c JOIN inc USING (organisation_number)
        WHERE c.linked_charity_number = 0 AND c.date_of_registration <= {a}
          AND (c.date_of_removal IS NULL OR c.date_of_removal > {a})
          AND inc.total_gross_income > {float(cfg['scope']['min_latest_income'])}""")


def outcomes(con, as_of: dt.date, months: int) -> pd.DataFrame:
    a = f"DATE '{as_of.isoformat()}'"
    df = con.execute(f"""
        SELECT e.organisation_number, e.reason, e.date_of_event::DATE AS removed_on
        FROM charity_event_history e JOIN pop USING (organisation_number)
        WHERE e.event_type = 'Removed' AND e.date_of_event > {a}
          AND e.date_of_event <= {a} + INTERVAL {months} MONTH
        QUALIFY row_number() OVER (PARTITION BY e.organisation_number ORDER BY e.date_of_event) = 1""").df()
    df["outcome"] = np.where(df.reason.isin(FAILURE_REASONS), "failure",
                             np.where(df.reason.isin(MERGER_REASONS), "merger", "other_removal"))
    return df


def auc(score: pd.Series, y: pd.Series) -> float:
    """Rank-based AUC (Mann-Whitney), ties averaged. NaN scores dropped."""
    m = score.notna()
    s, y = score[m], y[m].astype(bool)
    n1, n0 = y.sum(), (~y).sum()
    if n1 == 0 or n0 == 0:
        return float("nan")
    r = s.rank()
    return float((r[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def auc_ci(score, y, n_boot=300, seed=0):
    rng = np.random.default_rng(seed)
    idx = np.arange(len(score))
    vals = []
    s, yy = score.reset_index(drop=True), y.reset_index(drop=True)
    for _ in range(n_boot):
        b = rng.choice(idx, len(idx), replace=True)
        vals.append(auc(s.iloc[b].reset_index(drop=True), yy.iloc[b].reset_index(drop=True)))
    return float(np.nanpercentile(vals, 2.5)), float(np.nanpercentile(vals, 97.5))


def run_cohort(con, cfg, as_of: dt.date, months: int) -> pd.DataFrame:
    population_as_of(con, as_of, cfg)
    feat = build_features(con, as_of, True, cfg)
    sc = score_frame(feat, cfg)
    oc = outcomes(con, as_of, months)
    sc = sc.merge(oc, on="organisation_number", how="left")
    sc["outcome"] = sc["outcome"].fillna("survived")
    sc["cohort"] = as_of
    # Coverage indicators for bias checks
    sc["has_partb"] = feat["pb_end"].notna().values
    sc["n_years"] = feat["years"].apply(lambda v: 0 if v is None or (isinstance(v, float)) else len(v)).values
    return sc


def logistic_fit(X: np.ndarray, y: np.ndarray, l2: float = 1.0, iters: int = 50) -> np.ndarray:
    """L2-regularised logistic regression by Newton's method (intercept unpenalised)."""
    Xb = np.column_stack([np.ones(len(X)), X])
    w = np.zeros(Xb.shape[1])
    P = np.eye(Xb.shape[1]) * l2
    P[0, 0] = 0
    for _ in range(iters):
        p = 1 / (1 + np.exp(-Xb @ w))
        g = Xb.T @ (p - y) + P @ w
        H = (Xb * (p * (1 - p))[:, None]).T @ Xb + P
        step = np.linalg.solve(H, g)
        w -= step
        if np.abs(step).max() < 1e-8:
            break
    return w
