# Scoring config changelog

Every change to `config/scoring.toml` is recorded here with its evidence.

## 2026.11-s2 (Stage 2, initial)
- **Thresholds:** as accepted after Stage 1 (`docs/stage1_field_mapping.md` §4), including the conditional deficit-streak floors and capping reserves at unrestricted funds.
- **Weights:** set by judgement, not fitted. Pension is a flag only (weight 0).
- **Band cut-offs 20/35/50:** chosen from the weighted-score distribution on the 2026-11-29 extract (p90 34.5, p95 41.5, p99 54.4). A 25/50/75 split would leave 0.0% Severe and 1.8% High on the weighted score alone. **Provisional until the Stage 3 back-test.**

## 2026.11-s2b (approved by owner)
Fixes a ranking defect: a band floor set the score to exactly the floor value, so 1,152 of 1,424 Severe charities tied at 50.0 and 1,962 of 2,618 High charities tied at 35.0. Floored charities are now placed **within** their band by their weighted score (`floor + band width × weighted / 100`, capped below the next band). **No charity changes band.**

## 2026.11-s3 (Proposal D, approved by owner after Stage 3)
Evidence: `docs/stage3_validation.md` (2023+2024 cohorts, 24 months; out-of-sample checks 2022 and 2025).
| Change | Before | After | Why |
|---|---|---|---|
| Deficit-streak High floors | on | **off** (`streak_high_floors = false`) | The charities they raised failed at 0.15–0.34%, below the 0.49% base rate |
| Deficit-streak Severe floor | 3+ deficits with free reserves under 3 months | 3+ deficits with free reserves **under 1 month** | The under-3-months version failed at 0.22%. The under-1-month combination merged or transferred funds at 3.3%, about 4× the merger base rate (distress mergers). |
| Thin-reserves floor | none | free reserves under 1 month → at least **High** | 1.65× the base failure rate even with no deficit streak. Negative funds (already Severe): about 4×. |
| Weights | deficit .20, reserves .20, filings .12, income .12, spending vs income .06 | deficit **.12**, reserves **.25**, filings **.15**, income **.14**, spending vs income **.04** | Factor AUCs: reserves 0.653 (strongest); deficit 0.569 |
Result: AUC 0.657 → 0.686 on 2023+24, and 0.697 → 0.743 on 2025 (12 months). Failure rate by band now rises: 0.29 / 0.64 / 0.99 / 1.79%.

## 2026.11-s4 (fixes from the site audit, approved by owner: "fix all")
Evidence: back-test on the 2023 and 2024 cohorts over 24 months, plus 2025 over 12 months (`docs/validation/live_backtest.json`). The previous config, s3, is shown for comparison.
| Change | Why |
|---|---|
| **Overdue return → at least High; double default → Severe** (`filings.status_floor`) | Overdue charities failed at 3.70%, 7.5× the base rate. 47 of 193 overdue charities were rated Low. Double default: 13% (26×, n=23). Partly mechanical: non-filers get removed as "does not operate". |
| **Band taken from the displayed, 1-decimal score** | 15 charities showed e.g. "Low · 20.0", because the band used the unrounded 19.96. |
| **Zero unrestricted funds with a missing fund split → cap declared reserves at total funds, not at 0** | 96 charities with declared reserves were scored as having none. Where restricted plus endowment funds don't account for total funds, the £0 is an unfilled field (33 charities). Where the split is complete, the declared figure contradicts the balance sheet: the cap stays and the reason now says so. |
| Money in reasons uses accounting brackets, units chosen after rounding | Fixes "(-£10.9m)" mixed notation and "£1000k" |
Result: AUC 0.686 → **0.696** (2025: 0.743 → 0.746). High-or-Severe catches 38.3% → **43.6%** of failures, flagging 15.7% → 16.8% of charities. Failure rate by band 0.27 / 0.59 / 1.06 / 1.94%.

## 2026.12-s5 (owner's changes)
| Change | Detail |
|---|---|
| **New Insolvent category** | Charities the register marks as insolvent or in administration (161 on the 29 Nov 2026 extract) get band "Insolvent" and a score of exactly **100**, with the note "The Charity Commission register shows this charity as insolvent or in administration." All other charities are capped at 99.9, so 100 always means insolvent. Not back-testable: past insolvency flags are not published. |
| **Trustee indicator replaced** (owner's rule) | Old: fewer than 3 trustees, or a large share appointed in the last 12 months. New: **2 or more trustees resigning in the last 12 months** (score 70) and/or a **board of 5 or fewer today** (score 50); both together 90; none listed 80. Weight unchanged at 5%. Resignations are measured from this project's own trustee snapshots (tracking began 29 Nov 2026), so the 12-month count builds up over the first year. A board of 5 or fewer applies to about 31% of charities. Not back-testable (past boards are not published). |
| Monthly updates | The pipeline now runs on the 1st of each month (retries on the 2nd and 3rd), not daily. Scoring unchanged by this. |
| Display only | "Stale" tag replaced by "Overdue accounts" at 22 months (see the site audit); no effect on scores. |
Back-test (2023+24, 24m) is unchanged by these changes because neither the Insolvent category nor trustees can be scored point-in-time; regenerated in `docs/validation/live_backtest.json` for the new version.
