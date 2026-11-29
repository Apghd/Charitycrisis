# Stage 3: validation

Two questions: are the figures right, and do high scores predict bad outcomes?
Reproduce:
- `python scripts/validation/sample_check.py <parquet_dir> <scores.parquet> <out_dir>`
- `python scripts/validation/backtest.py <parquet_dir> <out_dir> [months] [cohort_years] [config]`

Raw outputs are in `docs/validation/`.

## A. Sample check against the public register (10 charities)

**Method.**
- **Sample:** stratified by band (3 Severe, 3 High, 2 Moderate, 2 Low; seed 7).
- **Pages:** three public register pages per charity (overview, financial history, assets and liabilities), fetched with a 3-second pause between requests.
- **Comparison:** each figure shown on the page is compared with the extract. The pages round figures (e.g. £3.02m), so "match" means equal to within the page's rounding.

**Result: 536 of 536 checks match.** The checks cover 5 years of gross income and expenditure, the income and spending breakdowns, government grants, own-use assets, investments, other assets, DB pension, total liabilities, employees, trustee count and reporting status.

| Charity (reg. no.) | Band / score | Latest FY: register income / exp | Extract income / exp | Consecutive deficit years (register / our score) | Match |
|---|---|---|---|---|---|
| Whipperley Nursery (1149155) | Severe / 50 | £565k / £575k | £565k / £575k | 1 / 1 | 44/44 |
| St Helens And Knowsley Caring Associat (700938) | Severe / 50 | £2.84m / £2.91m | £2.84m / £2.91m | 3 / 3 | 61/61 |
| Bury Park Educational Institute (1118199) | Severe / 50 | £964k / £1.05m | £964k / £1.05m | 5 / 5 | 60/60 |
| Southampton City Mission (Cio) (1162099) | High / 35 | £750k / £771k | £750k / £771k | 2 / 2 | 63/63 |
| Treat-Nmd Alliance Ltd (1200765) | High / 35 | £3.09m / £3.10m | £3.09m / £3.10m | 2 / 2 | 39/39 |
| The Batchworth Trust (245061) | High / 35 | £621k / £1.48m | £621k / £1.48m | 4 / 4 | 58/58 |
| Ironbridge Gorge Museum Trust Limited (503717) | Moderate / 24 | £9.19m / £9.56m | £9.19m / £9.56m | 1 / 1 | 63/63 |
| The Chris Banton Foundation (1197936) | Moderate / 32 | £14.87m / £5.74m | £14.87m / £5.74m | 0 / 0 | 36/36 |
| The Fircroft Trust (1167428) | Low / 2 | £1.80m / £1.62m | £1.80m / £1.62m | 0 / 0 | 63/63 |
| The Duke Of Lancaster Housing Trust (1130880) | Low / 9 | £831k / £116k | £831k / £116k | 0 / 0 | 49/49 |

**What this does and doesn't prove.**
- It confirms that the extract and our joins reproduce what the register shows.
- It can't check the Part B **`reserves`** figure, because the public pages don't display it. It only appears in the filed accounts (the "Accounts and annual returns" tab), which have to be checked by hand.
- Register detail URLs are keyed on **`organisation_number`**, not the charity number: `…/charity-details/<organisation_number>/financial-history`. The dashboard will use this format.

## B. Back-test

### Design
- **Point-in-time scoring.** On each cutoff date (29 Nov of each cohort year), the charities in scope are those that were registered, are main charities, and had latest *known* income above £500k. Each is scored using only filings **received** by that date. Filing status is rebuilt from due and received dates.
- **Outcome.** Removal within the next 24 months, classed as:
  - *failure*: Does not operate, Ceased to exist, Funds spent, or Administrative dissolution;
  - *merger*: Amalgamated or any funds-transferred reason, reported separately as agreed;
  - *other*: e.g. Exempt charity or Registered in error.
- **What can't be back-tested.**
  - Trustees: only the current board is published.
  - Insolvency and administration flags: they're cleared on removal, and only the current state exists.
  - Spending vs income: it needs 4 years of history, which few charities have as of past dates.
  - The regulatory factor is therefore only partly tested, through published reports and qualified accounts.
- **Survivorship bias I found and controlled for.** The extract keeps only about the last 5–6 annual-return cycles per charity. On early cutoff dates, surviving charities have lost older history that removed charities still have. 2021 is unusable (only 1,251 charities qualify). In 2022, survivors have a median of 1 year of history against 2 for failures. **The primary analysis therefore uses the 2023 and 2024 cohorts**, where history depth is equal across outcomes (2 and 3 years respectively). 2022, and 2025 over a 12-month window, are used as out-of-sample checks.

### Results: live config (2026.11-stage2b), cohorts 2023 + 2024, 24 months
27,063 charity-cohorts; **133 failures** (base rate 0.49%) and 242 mergers.

| Band | Charities | Failure rate | Lift | Merger rate |
|---|---|---|---|---|
| Low | 18,265 | 0.32% | 0.65× | 0.78% |
| Moderate | 3,476 | 0.81% | 1.64× | 0.69% |
| High | 3,970 | 0.71% | 1.44× | 1.36% |
| Severe | 1,352 | 1.41% | 2.86× | 1.55% |

- **AUC 0.661** (95% CI 0.615–0.706) for overall score. Without floors it's 0.684: **the floors make the ranking worse.**
- **High fails no more often than Moderate.** The bands are not monotonic.
- High or Severe flags 19.7% of charities and catches 35% of failures.

**Factor AUCs (failure):**
- Reserves 0.648
- Liquidity 0.581
- Income decline 0.576
- Deficit 0.570
- Filings 0.565
- Government dependency 0.535
- Regulatory 0.498 (mostly untestable, see above)
- Pension 0.482 (no signal)

**Band floors, failure rate when each fired (base rate 0.49%):**
| Floor | Times fired | Failure rate |
|---|---|---|
| High: 2+ deficits with reserves under 6 or 12 months | 1,854 | **0.38%**, below the base rate |
| High: deficits with cumulative deficit ≥25% | 1,013 | **0.10%** |
| Severe: 3+ deficits with reserves under 3 months | 429 | **0.23%** |
| Severe: negative unrestricted funds | 623 | **1.44%**, about 3× |
| Others (double default, inquiry, interim manager) | 23 | too few to judge |

**Interpretation.** Charities with repeated deficits are *less* likely than average to be removed within 2 years. The likeliest explanation is that charities able to run deficits for years are the ones holding assets to draw on: endowed trusts, grant-makers spending down, and property-rich charities. Charities that actually fail tend to stop filing, run out of free reserves, and see income fall. **The data contradicts the starting rule "2+ consecutive deficits = at least High".**

### Proposed changes (NOT applied; files are in `config/proposals/`)
| | Live | **A: drop deficit-streak floors** | **B: A + re-weight** |
|---|---|---|---|
| Change | – | `deficit.enable_floors = false`. Streaks still raise the deficit factor score; all other floors stay. | Weights: deficit 0.20→0.12, filings 0.12→0.18, income decline 0.12→0.14, reserves 0.20→0.22, govt dependency 0.03→0.05, spending vs income 0.06→0.04, pension 0.02→0 |
| AUC, 2023+24 (in-sample for B) | 0.661 | 0.682 | 0.697 |
| Failure rate by band (L/M/H/S) | 0.32 / 0.81 / 0.71 / 1.41% | 0.31 / 0.68 / 1.55 / 1.88% | 0.30 / 0.71 / 1.69 / 2.19% |
| High+ share of charities / failures caught | 19.7% / 35% | 8.3% / 29% | 6.7% / 26% |
| **Out-of-sample: 2025 cohort, 12m (32 failures)** AUC | 0.690 | 0.716 | 0.718 |
| **Out-of-sample: 2022 cohort, 24m (65 failures)** AUC | 0.706 | 0.701 | 0.714 |

**My recommendation.**
1. **Adopt A.** The evidence against the deficit floors is consistent. It also makes the bands monotonic and cuts the High+ list by more than half for a small loss in capture. That trade matters for professional use: a list of 1 in 5 charities isn't actionable.
2. **Adopt B tentatively, or not yet.** Its gain over A is small and inside the confidence intervals, and its weights were partly informed by the same 2023–24 data. It does hold out of sample in both checks. Raising the filings weight has a catch: when the Commission removes a charity as "does not operate", that often *follows* non-filing, so part of the filings signal is the removal process itself, not early warning.
3. **Keep regulatory at 0.12 despite AUC ≈ 0.5,** because its strongest inputs (insolvency, administration) can't be tested historically. Revisit once the daily snapshots give us dated flag changes (Stage 4).
4. **Pension → 0** (no signal, sparse). Keep it as a displayed flag, not a scored one.

### Limits of this validation
- **Small samples:** 133 failures in the primary analysis, so differences of about 0.02 AUC are noise.
- **"Failure" means removal from the register.** It isn't insolvency, which the extract doesn't record for removed charities. Companies House liquidation data for charitable companies would give a better outcome label.
- **Point-in-time data is incomplete.** Trustees, flags and reporting-status history aren't available historically, so the live model (which uses them) may behave somewhat differently from the back-tested one.
- **Moderate discrimination overall (AUC about 0.7).** The score ranks risk better than chance but is far from a prediction: even in Severe, 98% of charities were not removed within 2 years. The methodology page must say this plainly.
