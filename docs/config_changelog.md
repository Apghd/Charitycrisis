# Scoring config changelog

Every change to `config/scoring.toml` is recorded here with the evidence behind it.

## 2026.11-stage2 (initial)
Thresholds as agreed after Stage 1 (docs/stage1_field_mapping.md §4). Bands 25/50/70.

## 2026.11-stage2b
Evidence: first full run on the 2026-11-29 extract (15,448 charities).
| Change | Before | After | Why |
|---|---|---|---|
| Band cut points | 25 / 50 / 70 | 20 / 35 / 50 | A 10-factor weighted average is compressed: only 1.7% of charities reached 50 on the weighted score alone, and the p95 was 40.9. With 50/70, a charity with a 30% deficit, 1 month of reserves and a 30% income fall scored about 47 and showed as "Moderate". **Provisional, to be tested in Stage 3.** |
| 3+ consecutive deficits | always at least High | High only if reserves are under 12 months or cumulative deficits are ≥25% of income | The unconditional rule raised 1,171 charities with **median reserves of 10 months**. Their investment-income share is 4.5× the sector median, which is the planned endowment draw-down pattern. |
| Nil reserves in band floors | `reserves = 0` treated as 0 months | treated as "unknown" when unrestricted funds are positive | 254 of 944 Severe deficit floors rested on `reserves = 0`. Overall, 631 charities report nil reserves despite unrestricted funds above 3 months' spending, which looks like an unfilled field. |
