"""Build one feature row per charity from the Parquet copies of the register extract.

Two modes:
  * current (point_in_time=False): uses everything in the extract, plus current
    register flags (reporting status, insolvency, trustees).
  * point-in-time (point_in_time=True): only uses filings *received* on or before
    `as_of`, and drops fields that only exist as a current snapshot (trustees,
    insolvency/administration flags, reporting status). Used for back-testing.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import duckdb
import pandas as pd


def connect(parquet_dir: str | Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("SET preserve_insertion_order=false")
    d = Path(parquet_dir)
    for t in ["charity", "charity_annual_return_history", "charity_annual_return_parta",
              "charity_annual_return_partb", "charity_trustee", "charity_published_report",
              "charity_classification", "charity_event_history"]:
        con.execute(f"CREATE OR REPLACE VIEW {t} AS SELECT * FROM read_parquet('{d / (t + '.parquet')}')")
    return con


def current_population(con, cfg) -> None:
    """Temp table `pop(organisation_number)`: charities in scope today."""
    s = cfg["scope"]
    main = "AND linked_charity_number = 0" if s["main_charities_only"] else ""
    con.execute(f"""CREATE OR REPLACE TEMP TABLE pop AS
        SELECT organisation_number FROM charity
        WHERE charity_registration_status = '{s['registration_status']}' {main}
          AND latest_income > {float(s['min_latest_income'])}""")


def build_features(con, as_of: dt.date, point_in_time: bool, cfg) -> pd.DataFrame:
    """Return one row per charity in temp table `pop`."""
    pit = "TRUE" if point_in_time else "FALSE"
    a = f"DATE '{as_of.isoformat()}'"
    n_cycles = int(cfg["filings"]["history_cycles"])
    lookback_months = int(cfg["trustees"]["turnover_window_months"])

    sql = f"""
    WITH ar_raw AS (
        SELECT h.* FROM charity_annual_return_history h JOIN pop USING (organisation_number)
        QUALIFY row_number() OVER (PARTITION BY organisation_number, fin_period_end_date
                                   ORDER BY date_annual_return_received DESC NULLS LAST) = 1
    ),
    ar AS (  -- received status as known at as_of
        SELECT *,
            CASE WHEN {pit} AND date_annual_return_received > {a} THEN NULL
                 ELSE date_annual_return_received END AS rec
        FROM ar_raw
    ),
    fin AS (  -- financial years known at as_of
        SELECT organisation_number,
            list(struct_pack(end_date := fin_period_end_date::DATE, income := total_gross_income,
                             expenditure := total_gross_expenditure, qualified := coalesce(accounts_qualified, FALSE))
                 ORDER BY fin_period_end_date DESC) AS years
        FROM ar
        WHERE total_gross_income IS NOT NULL AND (NOT {pit} OR rec IS NOT NULL)
          AND fin_period_end_date <= {a}
        GROUP BY 1
    ),
    cyc AS (  -- filing cycles already due at as_of, newest first
        SELECT organisation_number, reporting_due_date, rec,
               (rec IS NULL OR rec > reporting_due_date) AS late,
               (rec IS NULL) AS missing,
               coalesce(suppression_ind, FALSE) AS suppressed,
               row_number() OVER (PARTITION BY organisation_number ORDER BY reporting_due_date DESC) AS k
        FROM ar WHERE reporting_due_date < {a}
    ),
    filing AS (
        SELECT organisation_number,
            count(*) FILTER (WHERE late AND NOT suppressed AND k <= {n_cycles}) AS late_count,
            count(*) FILTER (WHERE k <= {n_cycles}) AS cycles_seen,
            bool_or(missing AND NOT suppressed) FILTER (WHERE k = 1) AS pit_overdue,
            bool_and(missing AND NOT suppressed) FILTER (WHERE k <= 2) AND count(*) FILTER (WHERE k <= 2) = 2 AS pit_double_default,
            bool_or(late AND NOT missing) FILTER (WHERE k = 1) AS pit_latest_late
        FROM cyc GROUP BY 1
    ),
    pb AS (
        SELECT p.* FROM charity_annual_return_partb p JOIN pop USING (organisation_number)
        WHERE (NOT {pit} OR p.ar_received_date <= {a}) AND p.fin_period_end_date <= {a}
        QUALIFY row_number() OVER (PARTITION BY organisation_number ORDER BY fin_period_end_date DESC) = 1
    ),
    pa AS (
        SELECT p.organisation_number, p.fin_period_end_date AS pa_end,
               coalesce(income_from_government_contracts, 0) + coalesce(income_from_government_grants, 0) AS govt_income,
               p.total_gross_income AS pa_income
        FROM charity_annual_return_parta p JOIN pop USING (organisation_number)
        WHERE (NOT {pit} OR p.ar_received_date <= {a}) AND p.fin_period_end_date <= {a}
        QUALIFY row_number() OVER (PARTITION BY organisation_number ORDER BY fin_period_end_date DESC) = 1
    ),
    rep AS (
        SELECT organisation_number,
               list(struct_pack(name := report_name, published := date_published::DATE) ORDER BY date_published DESC) AS reports
        FROM charity_published_report JOIN pop USING (organisation_number)
        WHERE date_published <= {a} GROUP BY 1
    ),
    tr AS (
        SELECT organisation_number, count(*) AS n_trustees,
               count(trustee_date_of_appointment) AS n_with_date,
               count(*) FILTER (WHERE trustee_date_of_appointment > {a} - INTERVAL {lookback_months} MONTH) AS n_recent,
               bool_or(individual_or_organisation = 'O') AS has_corporate_trustee
        FROM charity_trustee JOIN pop USING (organisation_number)
        WHERE linked_charity_number = 0 GROUP BY 1
    ),
    what AS (
        SELECT organisation_number, list(classification_description ORDER BY classification_code) AS causes
        FROM charity_classification JOIN pop USING (organisation_number)
        WHERE classification_type = 'What' AND linked_charity_number = 0 GROUP BY 1
    )
    SELECT c.organisation_number, c.registered_charity_number, c.charity_name, c.charity_type,
           c.charity_contact_postcode AS postcode,
           c.charity_reporting_status AS reporting_status,
           c.charity_insolvent AS insolvent, c.charity_in_administration AS in_administration,
           c.cio_is_dissolved, c.date_cio_dissolution_notice::DATE AS cio_dissolution_notice,
           c.latest_income, c.latest_expenditure, c.latest_acc_fin_period_end_date::DATE AS latest_fy_end,
           fin.years,
           filing.late_count, filing.cycles_seen, filing.pit_overdue, filing.pit_double_default, filing.pit_latest_late,
           pb.fin_period_end_date::DATE AS pb_end, pb.reserves, pb.funds_unrestricted, pb.funds_total,
           pb.expenditure_total AS pb_expenditure, pb.income_total_income_and_endowments AS pb_income,
           pb.assets_cash, pb.creditors_one_year_total_current AS creditors_1yr,
           pb.defined_benefit_pension_scheme AS db_pension, pb.consolidated_accounts,
           pb.income_donations_and_legacies, pb.income_charitable_activities, pb.income_other_trading_activities,
           pb.income_investments, pb.income_other, pb.count_employees,
           pa.govt_income, pa.pa_income, pa.pa_end,
           rep.reports,
           tr.n_trustees, tr.n_with_date, tr.n_recent, tr.has_corporate_trustee,
           what.causes
    FROM pop JOIN charity c USING (organisation_number)
    LEFT JOIN fin USING (organisation_number)
    LEFT JOIN filing USING (organisation_number)
    LEFT JOIN pb USING (organisation_number)
    LEFT JOIN pa USING (organisation_number)
    LEFT JOIN rep USING (organisation_number)
    LEFT JOIN tr USING (organisation_number)
    LEFT JOIN what USING (organisation_number)
    """
    df = con.execute(sql).df()
    df["as_of"] = as_of
    df["point_in_time"] = point_in_time
    if point_in_time:
        # Snapshot-only fields are not known historically: blank them so scoring skips them.
        for col in ["reporting_status", "insolvent", "in_administration", "cio_is_dissolved",
                    "cio_dissolution_notice", "n_trustees", "n_with_date", "n_recent", "has_corporate_trustee"]:
            df[col] = None
    return df
