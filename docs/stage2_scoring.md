# Stage 2: scoring

Code: `src/charityrisk/` (`features.py` builds the data, `scoring.py` holds the pure scoring rules). Config: `config/scoring.toml`. Tests: `tests/test_scoring.py` (42 tests).
Run: `python scripts/score.py <parquet_dir> <out.parquet>`, then `python scripts/summarise_scores.py <out.parquet>`.

## How a score is built
1. **Ten factors**, each scored 0–100 by piecewise-linear curves defined in the config. Each factor also returns plain-English reasons.
2. **Overall score** is the weighted average of the factors that have data. Missing factors are dropped and the remaining weights re-normalised, and the missing ones are listed in `missing_factors`.
3. **Band** comes from the overall score (Low <20 ≤ Moderate <35 ≤ High <50 ≤ Severe).
4. **Band floors** override the average for conditions that matter on their own. They raise the score to the band's minimum, and the summary starts with "Band raised to …: reason".
   - Severe: 3+ deficits with reserves under 3 months; negative unrestricted funds; insolvent, in administration, CIO dissolution, or interim manager appointed.
   - High: 3+ deficits with reserves under 12 months or cumulative deficits ≥25%; 2 deficits with reserves under 6 months or cumulative deficits ≥25%; double default; statutory inquiry or official warning in the last 3 years.
5. **Summary** = the floor reason (if any), followed by the first reason of the top three weighted factors that scored ≥40.

| Factor | Weight | Source | Notes |
|---|---|---|---|
| Deficits | 0.20 | AR history: gross income and expenditure | Halved when reserves cover ≥3 years of the deficit. Gross figures exclude investment gains. |
| Reserves | 0.20 | Part B `reserves`, `funds_unrestricted`, `expenditure_total` | Negative unrestricted funds = 100. Nil reserves = 75, or 100 if there are no unrestricted funds either. |
| Filings | 0.12 | `charity_reporting_status` + late/missing returns over the last 5 cycles | Point-in-time mode rebuilds the status from due and received dates. |
| Regulatory | 0.12 | insolvency/administration flags, CIO dissolution, suppressed reporting, qualified accounts, published inquiry/warning reports | Reports older than 3 years count half. |
| Income decline | 0.12 | AR history | Max of the 1-year and 3-year scores, +15 if the fall is persistent. |
| Liquidity | 0.08 | Part B cash ÷ creditors due within one year | |
| Spending vs income | 0.06 | AR history, 3-year growth gap | |
| Trustees | 0.05 | current trustees | <3 trustees (softened if one is a corporate trustee); share appointed in the last 12 months, boards of 4+ only. |
| Government dependency | 0.03 | Part A government contracts + grants | Replaces "single income source" (dropped, see Stage 1). |
| Pension deficit | 0.02 | Part B defined-benefit pension (negative = deficit) | |

The weights are my judgement, not fitted to data. Stage 3 tests them against outcomes.

## Result on the 2026-11-29 extract (15,448 charities)
| Band | Final | Weighted score alone |
|---|---|---|
| Low | 9,639 (62.4%) | 69.7% |
| Moderate | 1,858 (12.0%) | 21.3% |
| High | 2,589 (16.8%) | 7.4% |
| Severe | 1,362 (8.8%) | 1.7% |

3,069 charities have a band floor applied. **Deficit-streak floors account for 2,669 of them**: 1,279 High from thin reserves, 629 High from large cumulative deficits, and 734 Severe. The next largest are negative unrestricted funds (285 Severe) and insolvency or administration (84).

Band mix is almost the same in every size band, from 8% to 10% Severe.

## Known weaknesses (to be tested in Stage 3, not tuned by eye)
- **25.6% of charities are High or Severe.** That comes mainly from your "2+ consecutive deficits" rule. Even in its conditional form it fires often, because 40% of the sector holds under 3 months of reserves. Whether that's right is a question for the back-test: if High charities fail at no higher rate than Moderate ones, the floor should be tightened.
- **The `reserves` field is self-declared and inconsistent.** Some charities report free reserves, others total unrestricted funds, and some leave it at 0. This is the biggest data-quality risk in the model.
- **Gross income excludes investment gains**, so endowed charities appear to run deficits. Partly handled by the mitigation and the 12-month reserves condition.
- **The trustee factor is a weak proxy**: it uses only the current board's appointment dates. Real resignations will come from the daily snapshots (Stage 4).
- Weights and bands are provisional (see `docs/config_changelog.md`).
