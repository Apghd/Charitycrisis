"""Stage 1 profiling: code lists, scope, coverage, data quality and the distributions behind
each proposed risk threshold. Prints summaries only.
Usage: python scripts/explore/profile.py <parquet_dir>"""
import sys
import duckdb

c = duckdb.connect()
P = sys.argv[1]
for t in ["charity", "charity_annual_return_history", "charity_annual_return_parta", "charity_annual_return_partb",
          "charity_trustee", "charity_published_report", "charity_classification", "charity_event_history",
          "charity_area_of_operation"]:
    c.execute(f"CREATE VIEW {t.replace('charity_annual_return_', 'ar_')} AS SELECT * FROM '{P}/{t}.parquet'")


def q(title, sql, n=40):
    print(f"\n# {title}")
    for r in c.execute(sql).fetchmany(n):
        print("  ", tuple(round(x, 3) if isinstance(x, float) else x for x in r))


def qs(title, sql, n=40):  # with scope view
    q(title, sql, n)


# ---------------------------------------------------------------- code lists
q("extract date", "SELECT DISTINCT date_of_extract FROM charity")
q("registration status x main charity (linked_charity_number=0)",
  "SELECT charity_registration_status, linked_charity_number = 0, count(*) FROM charity GROUP BY ALL ORDER BY ALL")
q("reporting status (registered main)", "SELECT charity_reporting_status, count(*) FROM charity WHERE charity_registration_status='Registered' AND linked_charity_number=0 GROUP BY 1 ORDER BY 2 DESC")
q("event_type", "SELECT event_type, count(*) FROM charity_event_history GROUP BY 1 ORDER BY 2 DESC")
q("removal reasons", "SELECT reason, count(*) FROM charity_event_history WHERE event_type='Removed' GROUP BY 1 ORDER BY 2 DESC")
q("published report types", "SELECT report_name, count(*), min(date_published)::DATE, max(date_published)::DATE FROM charity_published_report GROUP BY 1 ORDER BY 2 DESC")
q("suppression", "SELECT suppression_ind, suppression_type, count(*) FROM ar_history GROUP BY ALL ORDER BY 3 DESC")
q("trustee individual_or_organisation values (doc says O/P)", "SELECT individual_or_organisation, count(*) FROM charity_trustee GROUP BY 1")
q("classification types", "SELECT classification_type, count(DISTINCT classification_code), count(*) FROM charity_classification GROUP BY 1")
q("area of operation types", "SELECT geographic_area_type, count(*) FROM charity_area_of_operation GROUP BY 1")

# ---------------------------------------------------------------- scope
c.execute("""CREATE VIEW scope AS SELECT * FROM charity WHERE charity_registration_status='Registered'
             AND linked_charity_number=0 AND latest_income > 500000""")
c.execute("CREATE VIEW pbl AS SELECT p.* FROM ar_partb p JOIN scope USING (organisation_number) WHERE latest_fin_period_submitted_ind")
q("SCOPE: n, min/max latest FY end", "SELECT count(*), min(latest_acc_fin_period_end_date)::DATE, max(latest_acc_fin_period_end_date)::DATE FROM scope")
q("scope: latest FY end year", "SELECT year(latest_acc_fin_period_end_date), count(*) FROM scope GROUP BY 1 ORDER BY 1")
q("scope: with latest Part B; Part B period = latest period",
  "SELECT count(p.organisation_number), count(*) FILTER (WHERE p.fin_period_end_date = s.latest_acc_fin_period_end_date) FROM scope s LEFT JOIN pbl p USING (organisation_number)")
q("scope: years of Part B", "SELECT n, count(*) FROM (SELECT organisation_number, count(*) n FROM ar_partb JOIN scope USING (organisation_number) GROUP BY 1) GROUP BY 1 ORDER BY 1")
q("scope: years of AR history with income", "SELECT n, count(*) FROM (SELECT organisation_number, count(*) n FROM ar_history JOIN scope USING (organisation_number) WHERE total_gross_income IS NOT NULL GROUP BY 1) GROUP BY 1 ORDER BY 1")
q("AR history rows by cycle (retention)", "SELECT ar_cycle_reference, count(*) FROM ar_history GROUP BY 1 ORDER BY 1 DESC", 10)
q("scope: reporting status", "SELECT charity_reporting_status, count(*) FROM scope GROUP BY 1 ORDER BY 2 DESC")
q("scope: insolvent, in administration, CIO dissolving, with an active published report",
  "SELECT sum(charity_insolvent::INT), sum(charity_in_administration::INT), sum(cio_is_dissolved::INT), (SELECT count(DISTINCT organisation_number) FROM charity_published_report JOIN scope USING (organisation_number)) FROM scope")
q("removed main charities: insolvent / in-admin flags still set?", "SELECT count(*), sum(charity_insolvent::INT), sum(charity_in_administration::INT) FROM charity WHERE charity_registration_status='Removed' AND linked_charity_number=0")

# ---------------------------------------------------------------- data quality
q("AR history duplicate financial periods", "SELECT count(*) FROM (SELECT organisation_number, fin_period_end_date FROM ar_history GROUP BY ALL HAVING count(*) > 1)")
q("Part B latest: null reserves / null unrestricted / expenditure<=0", "SELECT count(*), count(*) - count(reserves), count(*) - count(funds_unrestricted), count(*) FILTER (WHERE expenditure_total <= 0) FROM pbl")
q("reserves: share <0, =0, > unrestricted funds (inconsistent with definition)", "SELECT avg((reserves < 0)::INT), avg((reserves = 0)::INT), avg((reserves > funds_unrestricted + 1)::INT) FROM pbl")
q("reserves = 0 but unrestricted funds > 3 months spend (likely unfilled)", "SELECT count(*) FROM pbl WHERE reserves = 0 AND funds_unrestricted > expenditure_total / 4")
q("DB pension: <0 (deficit), >0, =0", "SELECT count(*) FILTER (WHERE defined_benefit_pension_scheme < 0), count(*) FILTER (WHERE defined_benefit_pension_scheme > 0), count(*) FILTER (WHERE defined_benefit_pension_scheme = 0) FROM pbl")
q("creditors sign: <0, >0", "SELECT count(*) FILTER (WHERE creditors_one_year_total_current < 0), count(*) FILTER (WHERE creditors_one_year_total_current > 0) FROM pbl")
q("Part B total income = charity.latest_income (within £1)", "SELECT avg((abs(p.income_total_income_and_endowments - s.latest_income) < 1)::INT) FROM pbl p JOIN scope s USING (organisation_number)")
q("accounts_qualified values (doc: True or NULL)", "SELECT accounts_qualified, count(*) FROM ar_history GROUP BY 1")

# ---------------------------------------------------------------- distributions vs thresholds
c.execute("""CREATE VIEW m AS SELECT reserves / nullif(expenditure_total, 0) * 12 res_m,
             funds_unrestricted / nullif(expenditure_total, 0) * 12 unr_m,
             (expenditure_total - income_total_income_and_endowments) / nullif(income_total_income_and_endowments, 0) * 100 def_pct
             FROM pbl""")
q("1. latest-year deficit: share in deficit; deficit % p50/p75/p90 among deficits; share > 5/10/20%",
  "SELECT avg((def_pct > 0)::INT), quantile_cont(def_pct, [0.5, 0.75, 0.9]) FILTER (WHERE def_pct > 0), avg((def_pct > 5)::INT), avg((def_pct > 10)::INT), avg((def_pct > 20)::INT) FROM m")
c.execute("""CREATE VIEW hist AS SELECT h.organisation_number, h.total_gross_income i, h.total_gross_expenditure e,
             row_number() OVER (PARTITION BY h.organisation_number ORDER BY h.fin_period_end_date DESC) rn
             FROM ar_history h JOIN scope USING (organisation_number) WHERE h.total_gross_income IS NOT NULL""")
q("1. consecutive deficit years counted back from latest (AR history; 6 = all available years)", """
  WITH d AS (SELECT organisation_number, rn, e > i AS def FROM hist),
  s AS (SELECT organisation_number, coalesce(min(rn) FILTER (WHERE NOT def), 7) - 1 AS streak FROM d GROUP BY 1)
  SELECT streak, count(*), round(100.0 * count(*) / sum(count(*)) OVER (), 1) FROM s GROUP BY 1 ORDER BY 1""")
q("2. free reserves in months: p10/p25/p50/p75; share <0, <1, <3, <6", "SELECT quantile_cont(res_m, [0.1, 0.25, 0.5, 0.75]), avg((res_m < 0)::INT), avg((res_m < 1)::INT), avg((res_m < 3)::INT), avg((res_m < 6)::INT) FROM m")
q("2. unrestricted funds in months: share < 0, < 3", "SELECT avg((unr_m < 0)::INT), avg((unr_m < 3)::INT) FROM m")
q("3. late returns (received after due, or missing once due) in last 5 due cycles: share >=1, >=2, >=3", """
  WITH l AS (SELECT h.organisation_number,
      sum((h.date_annual_return_received IS NULL OR h.date_annual_return_received > h.reporting_due_date)::INT) AS nlate
      FROM (SELECT *, row_number() OVER (PARTITION BY organisation_number ORDER BY reporting_due_date DESC) k
            FROM ar_history WHERE reporting_due_date < DATE '2026-11-29') h JOIN scope USING (organisation_number) WHERE k <= 5 GROUP BY 1)
  SELECT avg((nlate >= 1)::INT), avg((nlate >= 2)::INT), avg((nlate >= 3)::INT) FROM l""")
q("5. trustees: count p10/p50/p90; share <3; share appointed in last 12 months p50/p75/p90/p95; charities with no trustees", """
  WITH t AS (SELECT organisation_number, count(*) n, avg((trustee_date_of_appointment > DATE '2025-11-29')::INT) new12
             FROM charity_trustee JOIN scope USING (organisation_number) GROUP BY 1)
  SELECT quantile_cont(n, [0.1, 0.5, 0.9]), avg((n < 3)::INT), quantile_cont(new12, [0.5, 0.75, 0.9, 0.95]), (SELECT count(*) FROM scope) - count(*) FROM t""")
q("5. trustee appointment date present", "SELECT count(*), count(trustee_date_of_appointment) FROM charity_trustee JOIN scope USING (organisation_number)")
q("6. income change: share YoY < -20%, < -10%; p5/p10/p50 YoY; share 3-yr < -20%", """
  WITH a AS (SELECT organisation_number, max(i) FILTER (WHERE rn = 1) i1, max(i) FILTER (WHERE rn = 2) i2, max(i) FILTER (WHERE rn = 4) i4 FROM hist GROUP BY 1)
  SELECT avg((i1 / i2 - 1 < -0.2)::INT), avg((i1 / i2 - 1 < -0.1)::INT), quantile_cont(i1 / i2 - 1, [0.05, 0.1, 0.5]), avg((i1 / i4 - 1 < -0.2)::INT) FILTER (WHERE i4 > 0) FROM a WHERE i2 > 0""")
q("7a. spending growth minus income growth over 3 yrs: share > 10pp, > 25pp", """
  WITH a AS (SELECT organisation_number, max(i) FILTER (WHERE rn = 1) i1, max(i) FILTER (WHERE rn = 4) i4, max(e) FILTER (WHERE rn = 1) e1, max(e) FILTER (WHERE rn = 4) e4 FROM hist GROUP BY 1)
  SELECT avg(((e1 / e4 - i1 / i4) > 0.10)::INT), avg(((e1 / e4 - i1 / i4) > 0.25)::INT) FROM a WHERE i4 > 0 AND e4 > 0""")
q("7b. largest single income source share p50/p75/p90; share > 80%, > 90%", """
  WITH a AS (SELECT greatest(income_donations_and_legacies, income_other_trading_activities, income_charitable_activities, income_investments, income_other) / nullif(income_total_income_and_endowments, 0) s FROM pbl)
  SELECT quantile_cont(s, [0.5, 0.75, 0.9]), avg((s > 0.8)::INT), avg((s > 0.9)::INT) FROM a""")
q("7c. government contracts+grants > 75% / > 50% of income (Part A latest)", """
  SELECT avg(((coalesce(income_from_government_contracts, 0) + coalesce(income_from_government_grants, 0)) / nullif(total_gross_income, 0) > 0.75)::INT),
         avg(((coalesce(income_from_government_contracts, 0) + coalesce(income_from_government_grants, 0)) / nullif(total_gross_income, 0) > 0.5)::INT)
  FROM ar_parta JOIN scope USING (organisation_number) WHERE latest_fin_period_submitted_ind""")
q("7d. cash / creditors due < 1 yr: p10/p25/p50; share < 1, < 0.5", """
  SELECT quantile_cont(assets_cash / nullif(creditors_one_year_total_current, 0), [0.1, 0.25, 0.5]),
         avg((assets_cash / nullif(creditors_one_year_total_current, 0) < 1)::INT), avg((assets_cash / nullif(creditors_one_year_total_current, 0) < 0.5)::INT) FROM pbl""")

# ---------------------------------------------------------------- region and back-test feasibility
q("region rows in area_of_operation (scope)", "SELECT geographic_area_description, count(*) FROM charity_area_of_operation JOIN scope USING (organisation_number) WHERE geographic_area_type='Region' GROUP BY 1 ORDER BY 2 DESC")
q("scope charities with no Region row; postcode present share", """
  SELECT (SELECT count(*) FROM scope WHERE organisation_number NOT IN (SELECT organisation_number FROM charity_area_of_operation WHERE geographic_area_type='Region')),
         (SELECT avg((charity_contact_postcode IS NOT NULL)::INT) FROM scope)""")
q("removed in last 5 yrs with latest income > £500k, by reason", """
  SELECT e.reason, count(*) FROM charity c JOIN (SELECT organisation_number, reason FROM charity_event_history WHERE event_type='Removed'
         QUALIFY row_number() OVER (PARTITION BY organisation_number ORDER BY date_of_event DESC) = 1) e USING (organisation_number)
  WHERE c.charity_registration_status='Removed' AND c.linked_charity_number=0 AND c.latest_income > 500000 AND c.date_of_removal >= DATE '2021-11-29'
  GROUP BY 1 ORDER BY 2 DESC""")
q("those removed charities: keep AR history? Part B? median gap last FY end -> removal (yrs)", """
  SELECT count(*), count(DISTINCT h.organisation_number), count(DISTINCT p.organisation_number),
         median(datediff('day', c.latest_acc_fin_period_end_date, c.date_of_removal) / 365.25)
  FROM charity c LEFT JOIN ar_history h USING (organisation_number) LEFT JOIN ar_partb p USING (organisation_number)
  WHERE c.charity_registration_status='Removed' AND c.linked_charity_number=0 AND c.latest_income > 500000 AND c.date_of_removal >= DATE '2021-11-29'""")
q("history depth by status: median AR-history years, registered vs removed-since-2022", """
  SELECT c.charity_registration_status, median(n) FROM charity c JOIN (SELECT organisation_number, count(*) n FROM ar_history GROUP BY 1) h USING (organisation_number)
  WHERE c.linked_charity_number = 0 AND (c.charity_registration_status = 'Registered' OR c.date_of_removal >= DATE '2022-01-01') GROUP BY 1""")
q("oldest FY end in AR history: registered charities", "SELECT min(fin_period_end_date)::DATE, quantile_cont(fin_period_end_date::DATE - DATE '2000-01-01', 0.05) FROM ar_history JOIN scope USING (organisation_number)")
