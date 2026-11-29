# Stage 1: data exploration and field mapping

Extract examined: **2026-11-29** (`date_of_extract`).

Reproduce:
1. `python scripts/fetch_extract.py work/parquet` downloads all 13 tables (about 1m40s) and converts them to Parquet.
2. `python scripts/explore/schema_vs_definition.py work/parquet docs/reference/Data_Definition.docx`
3. `python scripts/explore/profile.py work/parquet`

## 0. Access
| Host | Purpose | Reachable from this dev environment | Needed by GitHub Actions |
|---|---|---|---|
| `register-of-charities.charitycommission.gov.uk` | download page and charity pages | yes (allow-listed) | no |
| `ccewuksprdoneregsadata1.blob.core.windows.net` | the 13 zip files | yes (allow-listed) | **yes, the only host the pipeline needs** |
| `prd-ds-register-of-charities.charitycommission.gov.uk` | Data Definition .docx | yes, **this time**. In the earlier attempt the site's firewall returned 403. | no |

The Data Definition is saved at `docs/reference/Data_Definition.docx` (Crown copyright, OGL v3), so it doesn't need to be fetched again.

## 1. Data definition vs actual data
`schema_vs_definition.py` checks every column. **All 13 tables match the definition** except:
- `charity_published_report`: the document calls the key `charity_id`, but the data has **`organisation_number`**.

From the definition text (these change how the fields can be used):
- `partb.reserves` is "unrestricted funds which are **freely available** for the charity to spend … will exclude endowments". So **free reserves**, which is what you asked for. But **12.5%** of in-scope charities report `reserves` larger than `funds_unrestricted`, which is impossible under that definition. They are probably reporting total funds. See §4.
- `partb.funds_unrestricted` "includes unrestricted income funds, designated funds, revaluation reserves and any pension reserve". So it is **not** free reserves, only an upper bound.
- `charity.latest_income/expenditure` are Part A gross figures. `annual_return_history` gives the same Part A figures by year.
- `charity_trustee` and `charity_published_report` hold only **currently active** trustees and reports. Past boards and expired reports are not published. That's why daily snapshots are needed.
- `trustee_id` "is unique for each trustee" across charities.
- `date_of_removal` "will not necessarily be the same date that the charity ceased to exist or ceased to operate".
- Part B is "only required … when their income for that year exceeds £500k".
- The document gives **no code lists**. The observed values are below.

## 2. Tables and the fields used
Every table has `organisation_number` (the join key), `registered_charity_number` and, on most tables, `linked_charity_number` (`0` = main charity).

| Table | Rows | Used for | Fields |
|---|---|---|---|
| `charity` | 399,397 | scope, flags, contact postcode | `charity_name, charity_type, charity_registration_status, date_of_registration, date_of_removal, charity_reporting_status, latest_acc_fin_period_start/end_date, latest_income, latest_expenditure, charity_contact_postcode, charity_company_registration_number, charity_insolvent, charity_in_administration, charity_is_cio, cio_is_dissolved, date_cio_dissolution_notice` |
| `charity_annual_return_history` | 1,253,784 | 5-yr income/expenditure, late filings, qualified accounts | `fin_period_start/end_date, ar_cycle_reference, reporting_due_date, date_annual_return_received, date_accounts_received, total_gross_income, total_gross_expenditure, accounts_qualified, suppression_ind, suppression_type` |
| `charity_annual_return_partb` | 80,546 | reserves, balance sheet, income mix | `fin_period_end_date, ar_received_date, fin_period_order_number` (1 = latest … 5), `latest_fin_period_submitted_ind, income_* (donations_and_legacies, charitable_activities, other_trading_activities, investments, other, total_income_and_endowments, legacies, endowments), expenditure_* (total, charitable_expenditure, raising_funds, grants_institution, governance, support_costs, depreciation, investment_management, other), gain_loss_* (investment, pension_fund, revaluation_fixed_investment, other), reserves, funds_unrestricted, funds_restricted, funds_endowment, funds_total, assets_cash, assets_own_use, assets_long_term_investment, assets_other_assets, assets_current_investment, assets_total_fixed, assets_total_liabilities, assets_total_assets_and_liabilities, creditors_one_year_total_current, creditors_falling_due_after_one_year, defined_benefit_pension_scheme, count_employees, consolidated_accounts, charity_only_accounts` |
| `charity_annual_return_parta` | 670,003 | government income | `fin_period_end_date, ar_received_date, total_gross_income, income_from_government_contracts, income_from_government_grants, grant_making_is_main_activity` |
| `charity_event_history` | 701,893 | outcomes for the back-test | `event_type, date_of_event, reason, assoc_organisation_number` |
| `charity_trustee` | 921,895 | trustee factor and snapshots | `trustee_id, trustee_is_chair, individual_or_organisation` (P/O), `trustee_date_of_appointment` (`trustee_name` is not needed) |
| `charity_published_report` | 170 | regulatory factor | `report_name, report_location, date_published` |
| `charity_classification` | 1,752,937 | cause | `classification_type` = What (17 codes), Who (7), How (10) |
| `charity_area_of_operation` | 542,133 | not usable for region (§5) | |
| `charity_other_names` | 175,572 | name search (optional) | |
| `charity_governing_document`, `charity_other_regulators`, `charity_policy` | – | not used | |

**Observed code lists**
- `charity_reporting_status`: Submission Received, Submission Received Late, Submission Overdue, Submission Double Default, Suppressed, New.
- `event_type`: Standard registration, Removed, Asset transfer in/out, CIO registration, Re-registered, Previously excepted registration.
- Removal `reason`: Ceased to exist (100.5k), Does not operate (41.3k), Amalgamated (21.7k), Funds transferred (incor/gi/s.74), Transfer of funds, Voluntary removal, Removed by application, Funds spent up (s.75), Funds spent (by trustees), Exempt/Excepted charity, Duplicate registration, Ceased to be charitable, Registered in error, Administrative dissolution under consideration, Policy removal, and 4,408 with no reason.
- `report_name`: STATEMENT OF INQUIRY (117), INTERIM MANAGER (21), INQUIRY REPORT (SORI) (21), OFFICIAL WARNING (10), REGULATORY CASE REPORT (1).
- `suppression_type`: Other (3,820), Covid (61).

## 3. Scope
`Registered AND linked_charity_number = 0 AND latest_income > 500000` gives **15,448 charities**.
- **Part B:** 15,435 (99.9%) have a latest Part B row. The other 13 will be scored without Part B and labelled as such.
- **Latest accounts:** for 13,271 charities the year ends in 2025, for 1,750 in 2026, and 427 have accounts ending 2024 or earlier (stale filers).
- **History:** `annual_return_history` gives 5 years of income and expenditure for 14,164 charities. Part B gives 5 years for only 10,031, because it's only filed in years income exceeded £500k. **The 5-year financials therefore come from `annual_return_history`**, and Part B is used for the balance sheet and income/expenditure breakdowns.
- **Retention:** the extract keeps about 5–6 annual-return cycles per charity. The oldest year end held for any in-scope charity is 31 Mar 2020.
- **Consistency:** Part B total income equals `latest_income` for 94.5% of charities. The rest are consolidated vs charity-only differences, and the dashboard shows which basis each figure uses.

## 4. Field mapping per factor and your thresholds against the real data

| Factor | Fields | Supported? |
|---|---|---|
| 1. Deficits | AR history gross income/expenditure, 5 years | Yes. Gross figures **exclude investment gains**. |
| 2. Reserves | Part B `reserves` (free reserves) ÷ `expenditure_total` × 12; `funds_unrestricted` | Yes, with the data-quality caveats below |
| 3. Late/missing filings | `charity_reporting_status` (current); AR history `reporting_due_date` vs `date_annual_return_received` (history) | Yes |
| 4. Regulatory | `charity_insolvent` (78 in scope), `charity_in_administration` (83), `cio_is_dissolved` (2), active published reports (57 charities), `accounts_qualified`, Suppressed status (173) | Partly |
| 5. Trustees | `charity_trustee`: appointment date (94% present), count, P/O | Proxy only, plus snapshots |
| 6. Income decline | AR history | Yes |
| 7. Extras | Part A government income; Part B cash, creditors, pension, income mix | Yes |

**Not in the extract (so I won't fake them):**
- Regulatory alerts/actions and unpublished or closed inquiries. Only currently active published reports appear: 170 across the whole register. Possible source: GOV.UK charity inquiry reports.
- Insolvency of **removed** charities: the flag is effectively cleared on removal (1 of 187k removed charities still has it). Possible source: Companies House (liquidation or administration, via `charity_company_registration_number`) and The Gazette.
- Trustee resignations or past boards. These will come from our own daily snapshots.

**Your starting thresholds tested on the 15,448 in scope:**

| Your rule | What the data shows | Problem | Suggestion |
|---|---|---|---|
| Deficit % of income | 40% ran a deficit in the latest year. Among those, the median deficit is 8% of income, p75 20%, p90 49%. | Gross income excludes investment gains, so endowed charities and grant-makers appear to run deficits by design. | Score on a curve (about 5% low → 30%+ severe). Reduce the score when free reserves cover ≥3 years of the deficit. |
| ≥2 consecutive deficits gives at least High | Streak back from the latest year: 2 years 8.7%, 3 years 5.7%, 4 years 3.2%, all 5 years 5.4% | Forces **23% (about 3,500 charities)** into High or above | Make it conditional on thin reserves or a large cumulative deficit. *Caution: in the earlier, discarded run, the back-test found that charities hit by this floor failed **less** often than average. Stage 3 will re-test it.* |
| ≥3 consecutive deficits gives Severe | 14.3% (about 2,200) | Severe would be dominated by endowed charities drawing down reserves | Severe only if free reserves are under 3 months, otherwise High. Same caution. |
| Negative reserves = severe | `reserves` is **never negative** (8.9% are exactly 0). `funds_unrestricted` is negative for 2.9%. | The rule can't fire on `reserves` | Use negative `funds_unrestricted` (which includes designated funds, so it's a conservative test). Treat `reserves = 0` as "nil reported". 630 charities report 0 while holding unrestricted funds above 3 months' spending, which looks like an unfilled field. |
| Under 3 months = high | Free reserves in months: p10 0.1, p25 1.5, median 4.1, p75 10.5. **40.6% are under 3 months**, 19.1% under 1. | Flags 40% of the sector | Grade it: under 1 month high, 1–3 months moderate, 3–6 months mild. |
| Reserves data quality | 12.5% report `reserves` > unrestricted funds | Overstates reserves for those charities | Cap reserves at `funds_unrestricted`, and say so in the reasons. |
| Overdue filing / late history | 193 Overdue, 45 Double Default, 742 Received Late, 173 Suppressed. In the last 5 cycles, 24.1% were late at least once, 8.4% twice, 3.7% three or more times. | Suppressed is often linked to insolvency or an inquiry, not lateness | Double Default severe, Overdue high, ≥2 late in history moderate. Score Suppressed under regulatory. |
| <3 trustees | 4.4%, plus 33 charities with no trustees listed | Often corporate-trustee structures | Keep it, but soften it where a corporate trustee (`O`) exists. |
| Share appointed in last 12 months | Median 0%, p75 20%, p90 36%, p95 50% | Some board refreshment is healthy | Score from >33% (moderate) to ≥50% (high), boards of 4+ only. |
| YoY income fall >20% | 8.3% of charities. The p5 fall is 30%. 8.1% are down more than 20% over 3 years. | One-year drops are often one-off grants or legacies | Keep 20%, add the 3-year trend, and give extra weight to persistent falls. |

**Extra factors (my proposals):**
- **Spending growing faster than income** (3 years): 33.5% show a gap of more than 10 percentage points, 18% more than 25. *Include at a low weight.* It's an early warning that comes before deficits.
- **Reliance on one income source:** the median largest-source share is 89%, because "charitable activities" lumps together fees, contracts and grants. *I recommend not using it.* It flags the norm, not risk.
- **Government dependency** (contracts + grants over 75% of income, Part A): 7.7% of charities. *Include at a low weight.* Concentration on a single funder type is a real risk (for example, council budget cuts).
- **Liquidity** (cash ÷ creditors due within one year): 24.5% are under 1×, 13.4% under 0.5×. *Include.* It catches charities whose "reserves" are tied up in property.
- **Qualified accounts** (7,692 rows across history): *include in regulatory.*
- **Defined-benefit pension deficit:** 479 charities. *Show as a flag only.* It's sparse, and the earlier run found no signal in it.

## 5. Region
`charity_area_of_operation` can't give a region. 9,109 in-scope charities (59%) have no Region row, and the Region values are only "Throughout England/Wales/London".
**Proposal:** use the region of `charity_contact_postcode` (present for 97.5%), looked up via postcodes.io (ONS Postcode Directory data, OGL) and cached in the repo. If a lookup fails, fall back to the postcode area. The label is "region of registered address", which is usually the head office, not where the charity works.

## 6. Back-test feasibility (preview of Stage 3)
- **Sample:** 529 charities with income over £500k were removed in the last 5 years.
  - **Failure-like reasons:** Does not operate (120), Ceased to exist (105), Funds spent (4), Administrative dissolution (1). About 230 in total.
  - **Mergers and transfers:** about 245, reported separately.
- **History kept:** removed charities keep their AR history (529 of 529) and Part B (527), so scores can be rebuilt point-in-time, using only filings received before a cutoff date.
- **Prediction window:** last accounts are filed a median of 1.7 years before removal, so the useful window is 1–3 years.
- **Bias risk:** only about 5–6 cycles are retained. On early cutoff dates, surviving charities will have lost their older history while removed charities still have theirs. Stage 3 must check history depth by outcome and use only cohorts where it is balanced.
- **Not testable:** past trustee boards, past insolvency flags, and expired published reports.
