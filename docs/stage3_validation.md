# Stage 3: validation

Two questions: are the figures right, and do high scores predict bad outcomes?

Reproduce:
- `python scripts/validation/sample_check.py work/parquet out/scores.parquet out/sample`
- `python scripts/validation/backtest.py work/parquet out/bt --months 24 --cohorts 2023,2024 [--config config/proposals/D_C_plus_thin_streak_severe.toml]`

Raw outputs are in `docs/validation/`.

## A. Sample check against the public register

**Method.**
- **Sample:** 10 charities, stratified by band (3 Severe, 3 High, 2 Moderate, 2 Low; seed 7).
- **Pages:** three public register pages each (financial history, assets and liabilities, overview).
- **Comparison:** every displayed figure is compared with the extract. "Match" means equal within the page's rounding (e.g. £3.02m).
- **Access:** the site rate-limits automated requests (HTTP 403 after a few quick requests), so the script pauses 8 seconds between requests and backs off for a minute after any 403. Detail pages are keyed on **`organisation_number`**, not the charity number. The dashboard links will use that format.

**Result: 523 of 523 figures match**, covering 5 years of income and spending, the income and spending breakdowns, government grants, the balance sheet, DB pension, employees, trustee count and reporting status. The deficit streaks worked out from the register's own figures equal ours for every charity.

| Charity (reg. no.) | Live band / score | Band under D | Register latest income / spending | Extract income | Deficit years (register / ours) | Figures matched |
|---|---|---|---|---|---|---|
| The Mohn Westlake Foundation (1170045) | Severe / 65 | Severe | £11.07m / £12.52m | £11.07m | 2 / 2 | 58/58 |
| Home For Good (1158707) | Severe / 67 | Severe | £582k / £2.44m | £582k | 5 / 5 | 62/62 |
| The Proclamation Trust (1094952) | Severe / 66 | Moderate | £1.58m / £1.75m | £1.58m | 5 / 5 | 50/50 |
| Communication Unlimited (1188251) | High / 37 | Low | £512k / £519k | £512k | 3 / 3 | 34/34 |
| The British Wheelchair Sports Foundation (265498) | High / 35 | Moderate | £795k / £1.24m | £795k | 5 / 5 | 60/60 |
| The Bedford And District Citizens Advice (1106738) | High / 38 | Moderate | £656k / £705k | £656k | 2 / 2 | 60/60 |
| Lister Steps Limited (1083268) | Moderate / 31 | High | £674k / £671k | £674k | 0 / 0 | 58/58 |
| International Fellowship Of Evangelical  (247919) | Moderate / 28 | High | £6.64m / £7.10m | £6.64m | 1 / 1 | 59/59 |
| The Liversage Trust (1155282) | Low / 5 | Low | £3.11m / £2.45m | £3.11m | 0 / 0 | 60/60 |
| The Hampshire Buildings Preservation Tru (269378) | Low / 15 | Low | £862k / £771k | £862k | 0 / 0 | 22/22 |

**Limit:** the public pages don't show the Part B **free reserves** figure, so the most important input can only be checked against the filed accounts PDF (the "Accounts and annual returns" tab), by hand.

## B. Back-test

### Design
- **Point-in-time.** On each cutoff date (29 Nov), the charities in scope are those that were registered, are main charities, and had latest income *known on that date* above £500k. Each is scored using only filings **received** by then. Filing status is rebuilt from due and received dates.
- **Outcomes over the next 24 months:**
  - **failure:** removed as Does not operate, Ceased to exist, Funds spent, or Administrative dissolution;
  - **merger:** Amalgamated or funds transferred, reported separately as agreed;
  - **other:** any other removal reason.
- **Not testable:**
  - Trustees, because only the current board is published.
  - Insolvency and administration flags, which are cleared on removal.
  - Spending vs income, which needs 4 years of history and so covers only 3% of charities on past dates.
  - The regulatory factor is therefore tested only through qualified accounts and active published reports.
- **Survivorship bias, checked and controlled for.** The extract keeps only about 5–6 annual-return cycles per charity, so on early cutoff dates surviving charities have lost history that removed charities still have.

  | Cohort | Charities | Median years of history (survivors / failures) | Verdict |
  |---|---|---|---|
  | 2021 | 1,251 | 1 / 2 | unusable |
  | 2022 | 11,517 | 1 / 2 | biased; out-of-sample check only |
  | 2023 | 13,131 | 2 / 2 | **primary** |
  | 2024 | 13,932 | 3 / 3 | **primary** |

  2025 over a 12-month window is the second out-of-sample check.

### Live config (2026.11-s2b) on 2023 + 2024: 27,063 charity-cohorts, 133 failures (base rate 0.49%), 242 mergers
| Band | Charities | Failure rate | Lift | Merger rate |
|---|---|---|---|---|
| Low | 17,933 | 0.31% | 0.62× | 0.79% |
| Moderate | 3,670 | 0.79% | 1.61× | 0.68% |
| High | 4,057 | **0.74%** | 1.50× | 1.36% |
| Severe | 1,403 | 1.35% | 2.76× | 1.50% |

- **AUC 0.657** (95% CI 0.60–0.70). Without floors it's 0.685, so the floors make the ranking *worse*.
- **High fails less often than Moderate.**
- High or Severe flags **20.2%** of charities and catches 36.8% of failures.

**Factor AUCs (failure):**
- Reserves **0.653**
- Liquidity 0.581
- Income decline 0.576
- Deficit 0.569
- Filings 0.565
- Government dependency 0.535
- Regulatory 0.498 (mostly untestable)
- Pension 0.482 (no signal; already weight 0)

**Band floors: failure rate when each fired (base 0.49%):**
| Floor | Times fired | Failure rate | Lift |
|---|---|---|---|
| High: 2+ deficits with free reserves under 6 months | 1,486 | 0.34% | 0.68 |
| High: 3+ deficits (unconditional) | 758 | 0.26% | 0.54 |
| High: deficits with cumulative deficit ≥25% | 646 | 0.15% | 0.31 |
| **Severe: negative unrestricted funds** | 612 | **1.47%** | **2.99** |
| Severe: 3+ deficits with free reserves under 3 months | 454 | 0.22% | 0.45 |
| Double default, inquiry, interim manager | 14 | 0 failures | too few to judge |

### Your question: do very low reserves and repeated losses carry extra weight, and should they?
Outcome rate by free reserves × consecutive deficit years (n in brackets). The base rate is failure 0.49% and failure-or-merger 1.39%.

| Free reserves | 0–1 deficit years: failure / either | 2 deficit years | 3+ deficit years |
|---|---|---|---|
| Negative unrestricted funds | **1.93% / 2.50%** (519) | **2.15% / 3.23%** (186) | 1.69% / 3.39% (59) |
| Under 1 month | 0.81% / 1.81% (3,478) | 1.06% / 2.12% (660) | 0.37% / **3.68%** (272) |
| 1–3 months | 0.59% / 1.32% (4,610) | 0.40% / 1.45% (757) | 0.00% / 1.65% (242) |
| 3+ months | 0.31% / 1.09% (13,706) | 0.28% / 1.40% (1,782) | 0.52% / 1.94% (773) |

**Reading.**
1. **Very low reserves are the strongest warning sign**, and the live model under-weights them. Negative funds fail at about 4× the base rate. Under 1 month fails at 1.65× even with no deficit streak, yet most such charities are only Low or Moderate today.
2. **Repeated losses on their own don't predict removal.** Charities with 3+ deficit years and 1+ months of reserves fail at or below the base rate, so the live streak floors are wrong.
3. **The exception is repeated losses combined with under 1 month of reserves.** These charities rarely "fail", but they **merge or transfer their funds at 3.3%, about 4× the merger base rate**. The likeliest explanation is distress mergers.

### Proposals tested (NOT applied; files in `config/proposals/`)
| | Live | A: drop streak floors | B: A + re-weight | C: B + "free reserves under 1 month → High" | **D: C + "3+ deficits and under 1 month → Severe"** |
|---|---|---|---|---|---|
| Weights | deficit .20, reserves .20, filings .12, income .12 | same | deficit .12, **reserves .25**, filings .15, income .14, spending vs income .04 | as B | as B |
| **2023+24** AUC (failure) | 0.657 | 0.683 | 0.693 | 0.687 | 0.686 |
| High+ share of charities / failures caught | 20.2% / 36.8% | 8.7% / 30.1% | 8.4% / 28.6% | 15.7% / 38.3% | 15.7% / 38.3% |
| Failure rate High / Severe | 0.74 / 1.35% | 1.59 / 1.83% | 1.42 / 2.04% | 0.96 / 2.04% | 0.99 / 1.79% |
| **2022** AUC (out of sample) | 0.698 | 0.692 | 0.695 | 0.696 | 0.696 |
| **2025, 12 months** AUC (out of sample) | 0.697 | 0.739 | 0.747 | 0.747 | 0.743 |
| 2025: High+ share / failures caught | 25.6% / 53% | 10.9% / 47% | 9.9% / 53% | 17.9% / **66%** | 17.9% / **66%** |
| Today's register (Low/Mod/High/Severe) | 9,477 / 1,929 / 2,618 / 1,424 | | | 9,774 / 2,793 / 2,199 / 682 | 9,774 / 2,793 / 1,910 / 971 |

**Recommendation: adopt D.**
- **It matches the evidence and your intuition.** Very low reserves now carry the outsized weight you wanted: a higher reserves weight, a High floor under 1 month, and Severe for negative funds. Repeated losses push a charity to Severe only when they come with under 1 month of reserves, the combination that leads to distress mergers.
- **It's more accurate:** AUC 0.686 against 0.657 live, and it holds in both out-of-sample checks.
- **The bands rise in order of risk:** failure rate 0.29% / 0.64% / 0.99% / 1.79%.
- **The cost:** High-or-Severe is about 16% of charities, against about 8% under B. B gives a shorter, more precise list but misses about a quarter more failures. If you want a short watch-list, choose B.
- **Caveat:** D's weights were partly informed by the 2023–24 data. The differences between B, C and D are inside the confidence intervals. Only the gap between "live" and "any proposal" is robust.

### Limits of this validation
- **Small samples:** 133 failures in the primary test, so differences of about 0.02 AUC are noise.
- **"Failure" means removal from the register, not insolvency,** which the extract doesn't record for removed charities. Companies House liquidation data for charitable companies would give a better outcome label.
- **Mergers can't be told apart:** healthy and distress mergers look the same, so the AUC counting mergers is only about 0.59 for every config.
- **Trustees, insolvency flags and the spending-vs-income factor aren't tested.** The daily snapshots (Stage 4) will make the first two testable over time.
- **The score ranks risk; it doesn't predict it.** Even in Severe, about 98% of charities were *not* removed within 2 years. The methodology page must say this plainly.
