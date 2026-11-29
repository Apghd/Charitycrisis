# Stage 1: data exploration and field mapping

Extract date examined: **2026-11-29** (`date_of_extract`, same on every table).
Source: the JSON extracts at `https://ccewuksprdoneregsadata1.blob.core.windows.net/data/json/publicextract.<table>.zip`.

Reproduce with:
`python scripts/convert_raw.py <raw_json_dir> <parquet_dir>`, then `python scripts/explore/0N_*.py <parquet_dir>`.

## 0. Access and caveats

| Host | From this dev environment | Needed in GitHub Actions |
|---|---|---|
| `register-of-charities.charitycommission.gov.uk` (download page) | OK, after an allow-list change | No |
| `ccewuksprdoneregsadata1.blob.core.windows.net` (the zip files) | OK, after an allow-list change | **Yes, the only host the pipeline needs** |
| `prd-ds-register-of-charities.charitycommission.gov.uk` (Data Definition .docx) | **Blocked by the site's own Azure firewall (HTTP 403)** | No |

**The Data Definition document has not been read.** The site's firewall rejects automated requests for it, and I did not try to get around that.
- The **field names and types below come from the actual data files**, so they are authoritative.
- The **meaning** of some fields is inferred, and each inference is marked *(inferred)*. The one that matters most is `partb.reserves`.
- To close this gap, download the .docx yourself and add it as `docs/Data_Definition.docx`. I will then check every inferred meaning against it.

## 1. Tables (13) and fields

Every table has `date_of_extract`, `organisation_number` (the join key) and `registered_charity_number`. Most also have `linked_charity_number`, where `0` means the main charity and a value above 0 means a linked subsidiary charity.

| Table | Rows | Fields used by the dashboard |
|---|---|---|
| `charity` | 399,397 | `charity_name, charity_type, charity_registration_status` (Registered/Removed), `date_of_registration, date_of_removal, charity_reporting_status, latest_acc_fin_period_start_date, latest_acc_fin_period_end_date, latest_income, latest_expenditure, charity_contact_postcode, charity_company_registration_number, charity_insolvent, charity_in_administration, charity_is_cio, cio_is_dissolved, date_cio_dissolution_notice, charity_activities` |
| `charity_annual_return_history` | 1,253,784 | `fin_period_start_date, fin_period_end_date, ar_cycle_reference, reporting_due_date, date_annual_return_received, date_accounts_received, total_gross_income, total_gross_expenditure, accounts_qualified, suppression_ind, suppression_type` |
| `charity_annual_return_parta` | 670,003 | `latest_fin_period_submitted_ind, fin_period_order_number` (1 = latest … 5), `fin_period_end_date, total_gross_income, income_from_government_contracts, income_from_government_grants, count_volunteers` (plus fundraising, trustee-benefit and salary-band fields) |
| `charity_annual_return_partb` | 80,546 | `latest_fin_period_submitted_ind, fin_period_order_number` (1–5), `fin_period_start/end_date, ar_due_date, ar_received_date, income_donations_and_legacies, income_other_trading_activities, income_charitable_activities, income_investments, income_other, income_total_income_and_endowments, income_legacies, income_endowments, expenditure_raising_funds, expenditure_charitable_expenditure, expenditure_other, expenditure_total, expenditure_grants_institution, expenditure_governance, expenditure_support_costs, expenditure_depreciation, gain_loss_investment, gain_loss_pension_fund, gain_loss_revaluation_fixed_investment, gain_loss_other, reserves, assets_total_fixed, assets_own_use, assets_long_term_investment, defined_benefit_pension_scheme, assets_other_assets, assets_total_liabilities, assets_current_investment, assets_total_assets_and_liabilities, creditors_one_year_total_current, creditors_falling_due_after_one_year, assets_cash, funds_endowment, funds_unrestricted, funds_restricted, funds_total, count_employees, charity_only_accounts, consolidated_accounts` |
| `charity_event_history` | 701,893 | `charity_event_order, event_type, date_of_event, reason, assoc_organisation_number, assoc_charity_name` |
| `charity_trustee` | 921,895 | `trustee_id, trustee_name, trustee_is_chair, individual_or_organisation` (I/O), `trustee_date_of_appointment` |
| `charity_classification` | 1,752,937 | `classification_type` (What/Who/How), `classification_code, classification_description` |
| `charity_area_of_operation` | 542,133 | `geographic_area_type` (Local Authority/Country/Region), `geographic_area_description, parent_geographic_area_*, welsh_ind` |
| `charity_published_report` | 170 | `report_name, report_location, date_published` |
| `charity_governing_document` | 399,397 | not used |
| `charity_other_names` | 175,572 | used for name search only |
| `charity_other_regulators` | 11,906 | not used |
| `charity_policy` | 1,448,002 | not used |

### Code lists (observed values)

- `charity_reporting_status`: Submission Received, Submission Received Late, Submission Overdue, Submission Double Default, Suppressed, New.
- `event_type`: Standard registration, Removed, Asset transfer out, Asset transfer in, CIO registration, Re-registered, Previously excepted registration.
- Removal `reason` (top values): Ceased to exist (100.5k), Does not operate (41.3k), Amalgamated (21.7k), Funds transferred (incor) (9.1k), Transfer of funds (8.8k), Funds transferred (gi) (8.1k), Voluntary removal, Removed by application, Funds spent up (s.75), Funds spent (by trustees), Exempt charity, Duplicate registration, Ceased to be charitable, Registered in error, Administrative dissolution under consideration.
- `report_name`: STATEMENT OF INQUIRY (117), INTERIM MANAGER (21), INQUIRY REPORT (SORI) (21), OFFICIAL WARNING (10), REGULATORY CASE REPORT (1).
- Classification "What" has 17 codes (101–117). I'll use these for cause.

## 2. Scope

`charity_registration_status = 'Registered' AND linked_charity_number = 0 AND latest_income > 500000` gives **15,448 charities**.
- 15,435 of them (99.9%) have a latest Part B row. The other 13 will be listed and scored with a "no Part B" note rather than dropped silently.
- Latest financial year end: 13,271 in 2025 and 1,750 in 2026. There is a tail of 427 charities whose latest accounts end in 2024 or earlier, which are stale filers.
- Part B gives 5 years for 10,031 charities and fewer for the rest, because Part B is only required in years when income was over £500k. **For the 5-year income/expenditure series I will use `annual_return_history`**, which gives 5 years for 14,164 charities, and use Part B only for balance-sheet and breakdown fields.
- Part B total income equals `charity.latest_income` for 94.5% of charities. The rest are mostly consolidated vs charity-only differences. The dashboard will show which basis each figure is on.

## 3. Field mapping per risk factor

| Factor | Fields | Verdict |
|---|---|---|
| 1. Deficits | `annual_return_history.total_gross_income/expenditure` (5 yrs). Part B `gain_loss_*` gives context | Supported |
| 2. Reserves | `partb.reserves` *(inferred to be free reserves as declared on the annual return)*, `partb.funds_unrestricted`, `partb.expenditure_total` | Supported, with caveats (see §4) |
| 3. Late/missing filings | Current: `charity.charity_reporting_status`. History: `annual_return_history.reporting_due_date` vs `date_annual_return_received` / `date_accounts_received` (reliable from AR21 onwards, about 5 cycles) | Supported |
| 4. Regulatory | `charity_insolvent`, `charity_in_administration` (78 and 83 charities in scope); `charity_published_report` (statutory inquiry, interim manager, official warning: 57 charities in scope); `cio_is_dissolved`; `accounts_qualified` | Partly supported (see below) |
| 5. Trustees | `charity_trustee` (current board only; appointment date present for 94%) | Proxy only, plus daily snapshots |
| 6. Income decline | `annual_return_history` 5-yr gross income | Supported |
| 7. Extras | Part B income-source split; Part A government income; Part B `creditors_*`, `assets_cash`, `defined_benefit_pension_scheme` | Supported |

**Not in the extract (so I won't fake them):**
- Regulatory alerts, live (unpublished) statutory inquiries, and regulatory action plans. Only *published* inquiry and warning reports appear, which is 170 rows across the whole register. Possible source: GOV.UK "Charity inquiry" reports and Commission announcements, scraped from gov.uk (a new host, to be approved separately).
- Insolvency for **removed** charities: `charity_insolvent` is 0 for every removed charity, so the flag appears to be cleared or never set on removal. Possible source: the Companies House bulk data or API for charitable companies (liquidation/administration status by `charity_company_registration_number`), and The Gazette insolvency notices.
- Trustee resignations or past boards: only the current board is published. That is why daily snapshots are needed.

## 4. Your starting thresholds against the real distribution (in-scope charities)

| Your rule | What the data shows | Problem | Suggestion |
|---|---|---|---|
| Deficit % of income | 40% of charities ran a deficit in the latest year. Among those, the median deficit is 8% of income, p75 is 20% and p90 is 49%. | Gross income in the extract **excludes investment gains**, so endowed charities and grant-makers spending capital show "deficits" by design. | Score deficit % on a curve (5% low, 10–20% high, ≥30% severe). Reduce the score when `reserves` cover more than 3 years of the deficit, and state that in the reason text. |
| ≥2 consecutive deficits gives at least High | Streak from latest year: 2 yrs 8.7%, 3 yrs 5.7%, 4 yrs 3.2%, all 5 yrs 5.4% | ≥2 would force **23% of charities (about 3,500) into High or above**. | Keep it as a floor, but only when reserves are under 6 months or cumulative deficits exceed 25% of one year's income. |
| ≥3 consecutive deficits gives Severe | 14.3% (about 2,200 charities) | Severe would be dominated by well-endowed charities drawing down reserves deliberately. | Apply the Severe floor only when there are ≥3 deficits **and** reserves are under 3 months. Otherwise use High. |
| Negative reserves = severe | `reserves` is **never negative** (min 0; 8.9% exactly 0). `funds_unrestricted` is negative for 2.9%. | The rule can't fire on `reserves`. A 0 could also mean "not reported". | Use negative `funds_unrestricted` as the "negative reserves" test. Treat `reserves = 0` as severe only if `funds_unrestricted` is also ≤ 0. Otherwise flag it as "reserves reported as nil" and score it high, not severe. |
| Under 3 months = high | Reserves in months: p10 0.1, p25 1.5, median 4.1, p75 10.5. **40.6% are under 3 months.** | High would cover 40% of the sector, which doesn't discriminate. | Use a graded scale: <1 month high (19%), 1–3 months moderate, 3–6 months low-moderate. Validate in Stage 3. |
| YoY income fall >20% | 8.3% of charities. p5 is −30%. | Reasonable. Single-year drops are often one-off grants or legacies. | Keep 20%, and add the 3-year trend (8% are down more than 20% over 3 years). Give more weight to a fall that persists over 3 years. |
| <3 trustees | 4.4% (plus 33 charities with no trustee rows at all) | Fine as a flag. Most of these are corporate-trustee structures. | Keep it, but exempt or soften it where a corporate trustee (`individual_or_organisation='O'`) exists. |
| Share of trustees appointed in last 12m | Median 0%, p75 20%, p90 36%, p95 50% | Board refreshment is healthy, so a moderate share isn't a risk. | Score from >33% (moderate) to ≥50% (high). Ignore boards with fewer than 4 trustees. |
| Overdue filing | 193 Overdue, 45 Double Default, 742 Received Late, 173 Suppressed. 24% filed at least one return late in about 5 cycles, 8.4% two or more. | "Suppressed" often goes with insolvency or inquiry, so it isn't "late". | Double Default is severe, Overdue high, and ≥2 historical lates moderate. Show Suppressed as its own reason. |

**Extra factors, with my view on each:**
- *Expenditure growing faster than income (3 yrs):* 33.5% show more than 10 points of gap and 18% show more than 25 points. **Include** it at a low weight: it is an early warning that comes before deficits.
- *Reliance on one income source:* the median largest-source share is 89%. "Charitable activities" lumps together fees, contracts and grants, so reliance on a single source is the norm, not a risk signal. **I recommend dropping it.** Use *government income above 75%* instead (Part A, 7.7% of charities), which is a real concentration risk.
- *Liquidity:* `assets_cash` against `creditors_one_year_total_current`, as cash cover of short-term creditors. **Include** it. It catches charities with "reserves" tied up in property.
- *Defined-benefit pension liability* relative to funds: **include it as a flag only**, because the field is sparse.
- *Qualified accounts* (`accounts_qualified` in AR history): **include** it in the regulatory factor.

## 5. Region

`charity_area_of_operation` **can't give a region**. 59% of scoped charities have no Region row, and the Region values are only "Throughout England/Wales/London".
**Proposal:** derive region from `charity_contact_postcode` (97.5% present) using the ONS postcode-to-region lookup, downloaded inside GitHub Actions. That needs an ONS host approved for this dev environment, or I can build the lookup in Actions only. The label is "region of registered address", which is HQ location, not where the charity operates. National charities are therefore attributed to their HQ (for example, London), and the methodology page will say so.

## 6. Back-test feasibility (Stage 3 preview)

- Removed charities **keep** their AR history (21,612 of 21,634 removed since 2022) and Part B. So I can rebuild point-in-time scores using only filings received before a cutoff date.
- Outcome sample: **about 530 charities with income over £500k removed in the last 5 years.** "Failure-like" reasons are Does not operate (120), Ceased to exist (105), Funds spent (4) and Administrative dissolution (1), about 230 in total. Amalgamated and funds-transferred removals (about 245) are mergers. Some of those are distress mergers, but the data can't tell which, so I'll report them separately.
- Last accounts are filed a median of 1.7 years before removal, so the useful prediction window is about 1–3 years.
- What can't be rebuilt point-in-time: past trustee boards, past insolvency flags, and past reporting status. The last of these can be rebuilt from due and received dates. The other two will be excluded from the back-test, and the report will say so.
- The sample is small: about 230 failures in roughly 15k charities over 5 years. Expect wide confidence intervals, and treat any weight change as tentative.
