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
