"""One feature row per charity, built with DuckDB from the Parquet extract.

current mode (point_in_time=False): everything in the extract plus current-only fields
    (reporting status, insolvency/administration flags, trustees).
point-in-time mode (point_in_time=True): only filings *received* on or before `as_of`;
    current-only fields are blanked, so those factors are skipped. Used by the back-test.
Operates on the charities in temp table `pop(organisation_number)`.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import duckdb
import pandas as pd

TABLES = ["charity", "charity_annual_return_history", "charity_annual_return_parta", "charity_annual_return_partb",
          "charity_trustee", "charity_published_report", "charity_classification", "charity_event_history"]
CURRENT_ONLY = ["reporting_status", "insolvent", "in_administration", "cio_is_dissolved",
                "n_trustees", "n_recent", "has_corporate_trustee"]


def connect(parquet_dir: str | Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("SET preserve_insertion_order=false")
    for t in TABLES:
        con.execute(f"CREATE OR REPLACE VIEW {t} AS SELECT * FROM read_parquet('{Path(parquet_dir) / (t + '.parquet')}')")
    return con


def extract_date(con) -> dt.date:
    return con.execute("SELECT max(date_of_extract)::DATE FROM charity").fetchone()[0]


def current_population(con, cfg) -> None:
    s = cfg["scope"]
    main = "AND linked_charity_number = 0" if s["main_charities_only"] else ""
    con.execute(f"""CREATE OR REPLACE TEMP TABLE pop AS SELECT organisation_number FROM charity
        WHERE charity_registration_status = '{s['registration_status']}' {main}
          AND latest_income > {float(s['min_latest_income'])}""")


def build_features(con, as_of: dt.date, point_in_time: bool, cfg) -> pd.DataFrame:
    pit = "TRUE" if point_in_time else "FALSE"
    a = f"DATE '{as_of.isoformat()}'"
    ncyc = int(cfg["filings"]["history_cycles"])
    win = int(cfg["trustees"]["turnover_window_months"])
    df = con.execute(f"""
    WITH ar AS (
        SELECT h.*, CASE WHEN {pit} AND h.date_annual_return_received > {a} THEN NULL
                         ELSE h.date_annual_return_received END AS rec
        FROM charity_annual_return_history h JOIN pop USING (organisation_number)
        QUALIFY row_number() OVER (PARTITION BY organisation_number, fin_period_end_date
                                   ORDER BY date_annual_return_received DESC NULLS LAST) = 1),
    fin AS (
        SELECT organisation_number,
               list(struct_pack(end_date := fin_period_end_date::DATE, income := total_gross_income,
                                expenditure := total_gross_expenditure,
                                qualified := coalesce(accounts_qualified, FALSE)) ORDER BY fin_period_end_date DESC) AS years
        FROM ar WHERE total_gross_income IS NOT NULL AND fin_period_end_date <= {a} AND (NOT {pit} OR rec IS NOT NULL)
        GROUP BY 1),
    cyc AS (
        SELECT organisation_number, rec, reporting_due_date,
               (rec IS NULL OR rec > reporting_due_date) AS late, rec IS NULL AS missing,
               coalesce(suppression_ind, FALSE) AS suppressed,
               row_number() OVER (PARTITION BY organisation_number ORDER BY reporting_due_date DESC) AS k
        FROM ar WHERE reporting_due_date < {a}),
    filing AS (
        SELECT organisation_number,
               count(*) FILTER (WHERE late AND NOT suppressed AND k <= {ncyc}) AS late_count,
               count(*) FILTER (WHERE k <= {ncyc}) AS cycles_seen,
               bool_or(missing AND NOT suppressed) FILTER (WHERE k = 1) AS pit_overdue,
               (count(*) FILTER (WHERE k <= 2 AND missing AND NOT suppressed)) = 2 AS pit_double_default,
               bool_or(late AND NOT missing) FILTER (WHERE k = 1) AS pit_latest_late
        FROM cyc GROUP BY 1),
    pb AS (
        SELECT p.* FROM charity_annual_return_partb p JOIN pop USING (organisation_number)
        WHERE p.fin_period_end_date <= {a} AND (NOT {pit} OR p.ar_received_date <= {a})
        QUALIFY row_number() OVER (PARTITION BY organisation_number ORDER BY fin_period_end_date DESC) = 1),
    pa AS (
        SELECT p.organisation_number, p.total_gross_income AS pa_income,
               coalesce(p.income_from_government_contracts, 0) + coalesce(p.income_from_government_grants, 0) AS govt_income
        FROM charity_annual_return_parta p JOIN pop USING (organisation_number)
        WHERE p.fin_period_end_date <= {a} AND (NOT {pit} OR p.ar_received_date <= {a})
        QUALIFY row_number() OVER (PARTITION BY organisation_number ORDER BY fin_period_end_date DESC) = 1),
    rep AS (
        SELECT organisation_number,
               list(struct_pack(name := report_name, published := date_published::DATE) ORDER BY date_published DESC) AS reports
        FROM charity_published_report JOIN pop USING (organisation_number)
        WHERE date_published <= {a} GROUP BY 1),
    tr AS (
        SELECT organisation_number, count(*) AS n_trustees,
               count(*) FILTER (WHERE trustee_date_of_appointment > {a} - INTERVAL {win} MONTH) AS n_recent,
               bool_or(individual_or_organisation = 'O') AS has_corporate_trustee
        FROM charity_trustee JOIN pop USING (organisation_number) WHERE linked_charity_number = 0 GROUP BY 1),
    what AS (
        SELECT organisation_number, list(classification_description ORDER BY classification_code) AS causes
        FROM charity_classification JOIN pop USING (organisation_number)
        WHERE classification_type = 'What' AND linked_charity_number = 0 GROUP BY 1)
    SELECT c.organisation_number, c.registered_charity_number, c.charity_name, c.charity_type,
           c.charity_contact_postcode AS postcode, c.charity_reporting_status AS reporting_status,
           c.charity_insolvent AS insolvent, c.charity_in_administration AS in_administration, c.cio_is_dissolved,
           fin.years, filing.late_count, filing.cycles_seen, filing.pit_overdue, filing.pit_double_default, filing.pit_latest_late,
           pb.fin_period_end_date::DATE AS pb_end, pb.reserves, pb.funds_unrestricted, pb.funds_total,
           pb.funds_restricted, pb.funds_endowment,
           pb.expenditure_total AS pb_expenditure, pb.income_total_income_and_endowments AS pb_income,
           pb.assets_cash, pb.creditors_one_year_total_current AS creditors_1yr, pb.defined_benefit_pension_scheme AS db_pension,
           pb.consolidated_accounts, pb.count_employees,
           pa.govt_income, pa.pa_income, rep.reports, tr.n_trustees, tr.n_recent, tr.has_corporate_trustee, what.causes
    FROM pop JOIN charity c USING (organisation_number)
    LEFT JOIN fin USING (organisation_number) LEFT JOIN filing USING (organisation_number)
    LEFT JOIN pb USING (organisation_number) LEFT JOIN pa USING (organisation_number)
    LEFT JOIN rep USING (organisation_number) LEFT JOIN tr USING (organisation_number)
    LEFT JOIN what USING (organisation_number)""").df()
    df["as_of"] = as_of
    df["point_in_time"] = point_in_time
    if point_in_time:
        for col in CURRENT_ONLY:
            df[col] = None
    return df
