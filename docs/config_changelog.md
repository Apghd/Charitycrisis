# Scoring config changelog

Every change to `config/scoring.toml` is recorded here with its evidence.

## 2026.11-s2 (Stage 2, initial)
- **Thresholds:** as accepted after Stage 1 (`docs/stage1_field_mapping.md` §4), including the conditional deficit-streak floors and capping reserves at unrestricted funds.
- **Weights:** set by judgement, not fitted. Pension is a flag only (weight 0).
- **Band cut-offs 20/35/50:** chosen from the weighted-score distribution on the 2026-11-29 extract (p90 34.5, p95 41.5, p99 54.4). A 25/50/75 split would leave 0.0% Severe and 1.8% High on the weighted score alone. **Provisional until the Stage 3 back-test.**
