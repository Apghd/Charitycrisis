# Stage 2: scoring

- **Code:** `src/charityrisk/`. `features.py` builds the data with DuckDB and can work point-in-time; `scoring.py` holds the pure rules and reasons.
- **Config:** `config/scoring.toml`. All weights, thresholds and cut-offs are there.
- **Tests:** `tests/test_scoring.py`, 46 tests.
- **Run:** `python scripts/score.py work/parquet out/scores.parquet`, then `python scripts/summarise_scores.py out/scores.parquet`.

## Method
1. **Factors.** Ten factors, each scored 0–100 by piecewise-linear curves from the config. Each factor returns plain-English reasons. A factor without data returns *no score*, not zero.
2. **Overall score.** The weighted average of the factors that have data, re-normalised over those factors. The missing ones are listed in `missing_factors`.
3. **Band.** Low below 20, Moderate from 20, High from 35, Severe from 50.
4. **Band floors.** Conditions that matter on their own raise the band and the score to that band's minimum. The summary then starts with "Band raised to …: reason".
   - **Severe:** 3+ deficits with free reserves under 3 months; negative unrestricted funds; insolvent, in administration, CIO dissolution, or interim manager appointed.
   - **High:** 3+ deficits (otherwise); 2 deficits with free reserves under 6 months or cumulative deficits of 25% or more; double default; statutory inquiry or official warning in the last 3 years.
5. **Summary.** The floor reason (if any), then the first reason from each of the top three weighted factors that scored 40 or more.

| Factor | Weight | Source | Key rules |
|---|---|---|---|
| Deficits | 0.20 | AR history: gross income and expenditure | Curve on deficit % of income. Streak minimum scores of 50/70/80/90. Halved if free reserves cover 3+ years of the deficit. |
| Reserves | 0.20 | Part B `reserves`, capped at `funds_unrestricted` | Months of expenditure: 0→90, 1→70, 3→40, 6→15, 12→0. Negative unrestricted funds = 100 (Severe floor). Nil reserves = 75, or 100 if there are no unrestricted funds either. |
| Filings | 0.12 | Reporting status + late/missing returns in the last 5 cycles | Double Default 100, Overdue 75, Received Late 35. History: 1 late return = 15, 2 = 40, 3+ = 60. |
| Regulatory | 0.12 | Insolvency/administration, CIO dissolution, Suppressed, qualified accounts, active published reports | Interim manager 90, inquiry 80, official warning 70. Reports older than 3 years count half. |
| Income decline | 0.12 | AR history | Max of the 1-year and 3-year fall curves, +15 if the fall persists over both |
| Liquidity | 0.08 | Part B cash ÷ creditors due within one year | 0→90, 0.5→60, 1.0→25, 1.5→0 |
| Spending vs income | 0.06 | AR history, gap between 3-year spending and income growth | +10pp→0, +25pp→40, +50pp→70 |
| Trustees | 0.05 | Current board | Fewer than 3 trustees = 60 (20 if a corporate trustee is present), none listed = 80. Over 33% appointed in the last 12 months scores 40 and up (boards of 4+ only). |
| Government dependency | 0.05 | Part A government contracts + grants | Over 75% of income → 40–70 |
| Pension | 0 | Part B defined-benefit pension | Flag only: shown in the reasons, not scored |

**Sample output**

| Charity | Band / score | Summary |
|---|---|---|
| The Harrow Development Trust (296097) | Severe 50 | Band raised to Severe: 3 consecutive deficits with free reserves of 0.2 months; Free reserves 0.2 months of expenditure (£135k); Deficit of £63k (1% of income) in latest year; Cash covers 0.18x creditors due within a year (£200k vs £1.1m) |
| Destitute Animals Shelter (222935) | High 35 | Band raised to High: 3 consecutive deficits; Spending +125% vs income +84% over 3 years |
| Self Help Africa (UK) (298830) | Moderate 24 | Free reserves 0.8 months of expenditure (£169k); 3 of the last 5 annual returns late or missing; Government contracts and grants 78% of income |
| Epsom Sports Club (1172083) | Low 0 | No factor scored above moderate |

## Results on the 2026-11-29 extract (15,448 charities)
| Band | Final | Weighted score alone |
|---|---|---|
| Low | 9,477 (61.3%) | 68.6% |
| Moderate | 1,929 (12.5%) | 21.7% |
| High | 2,618 (16.9%) | 7.8% |
| Severe | 1,424 (9.2%) | 1.8% |

- **3,107 bands are raised by floors.** Deficit-streak floors account for 2,716 of them: 1,087 High from "3+ deficits", 783 Severe, 672 High from thin reserves, and 174 High from cumulative deficits. The others are negative unrestricted funds (278 Severe), administration or insolvency (82), double default (13), and published reports (16).
- **Band mix is flat across size bands** (8–10% Severe in each), so size isn't driving the score.
- **Reserves were capped at unrestricted funds for 1,509 charities.**

## Concerns to test in Stage 3, not tune by eye
1. **The "3+ deficits → High" floor catches well-funded charities.** The 1,087 charities it raises have *median* free reserves of **9.6 months**, and 43% hold more than 12 months, against 21% for the sector. That looks like endowed or reserve-rich charities drawing down deliberately. The back-test will show whether they actually fail more often.
2. **26% of charities end up High or Severe.** That's too many to act on if it doesn't predict outcomes.
3. **The band cut-offs and weights are judgement calls.** Stage 3 will report failure rate and AUC by band and factor, and propose changes for your approval.
4. **Data limits.** `reserves` is self-declared: 8.9% report nil, and 12.5% report more than their unrestricted funds (now capped). Gross income excludes investment gains. The trustee factor uses only the current board's appointment dates.
