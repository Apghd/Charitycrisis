"""Run the point-in-time back-test and print a compact report.

Usage: python scripts/validation/backtest.py <parquet_dir> <out_dir> [months=24] [cohort_years=2023,2024] [config]

Primary cohorts are 2023 and 2024: the extract keeps only ~5-6 annual-return cycles per
charity, so earlier cohorts give survivors less history than removed charities (biased).
"""
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from charityrisk.config import load_config  # noqa: E402
from charityrisk.features import connect  # noqa: E402
from charityrisk.backtest import run_cohort, auc, auc_ci, logistic_fit  # noqa: E402
from charityrisk.scoring import FACTORS  # noqa: E402

pq, out = sys.argv[1], Path(sys.argv[2])
months = int(sys.argv[3]) if len(sys.argv) > 3 else 24
years = [int(y) for y in (sys.argv[4] if len(sys.argv) > 4 else "2023,2024").split(",")]
cfg = load_config(sys.argv[5]) if len(sys.argv) > 5 else load_config()
tag = f"{months}m_{'-'.join(map(str, years))}_{cfg['version']}"
out.mkdir(parents=True, exist_ok=True)
print(f"config {cfg['version']}; window {months}m; cohorts {years}")
con = connect(pq)
extract = con.execute("select max(date_of_extract)::DATE from charity").fetchone()[0]
cohorts = [d for d in [dt.date(y, 11, 29) for y in years]
           if (pd.Timestamp(d) + pd.DateOffset(months=months)).date() <= extract]
frames = []
for d in cohorts:
    f = run_cohort(con, cfg, d, months)
    frames.append(f)
    print(f"cohort {d}: n={len(f):,} failures={int((f.outcome=='failure').sum())} mergers={int((f.outcome=='merger').sum())} other={int((f.outcome=='other_removal').sum())}", flush=True)
bt = pd.concat(frames, ignore_index=True)
bt.drop(columns=[c for c in bt.columns if c.startswith("reasons_")]).to_parquet(out / f"backtest_{tag}.parquet", index=False)

report = {"months": months, "cohorts": [str(c) for c in cohorts]}
y_fail = bt.outcome.eq("failure")
y_any = bt.outcome.isin(["failure", "merger"])

print("\n== Bias check: data coverage by outcome (share with Part B as-of; median years of history)")
print(bt.groupby(["cohort", "outcome"]).agg(n=("band", "size"), partb=("has_partb", "mean"), years=("n_years", "median")).round(3).to_string())

print("\n== Outcome rate by band (all cohorts pooled)")
order = ["Low", "Moderate", "High", "Severe"]
t = bt.groupby("band").agg(n=("outcome", "size"), failure=("outcome", lambda s: (s == "failure").mean()),
                           merger=("outcome", lambda s: (s == "merger").mean()),
                           other=("outcome", lambda s: (s == "other_removal").mean())).reindex(order)
base = y_fail.mean()
t["failure_lift"] = t.failure / base
print(t.round(4).to_string()); print(f"base failure rate {base:.4f}")
report["by_band"] = t.round(5).reset_index().to_dict("records")

print("\n== Outcome rate by band per cohort (failure rate)")
print(bt.pivot_table(index="cohort", columns="band", values="outcome", aggfunc=lambda s: round((s == "failure").mean(), 4))[order].to_string())

print("\n== Discrimination (AUC, 95% bootstrap CI)")
res = {}
for name, col in [("overall", "overall_score"), ("weighted (no floors)", "weighted_score")] + [(k, f"score_{k}") for k in FACTORS]:
    a = auc(bt[col], y_fail)
    lo, hi = auc_ci(bt[col].fillna(-1) if False else bt[col], y_fail, n_boot=200)
    a2 = auc(bt[col], y_any)
    cov = bt[col].notna().mean()
    res[name] = dict(auc_failure=a, ci=(lo, hi), auc_fail_or_merger=a2, coverage=cov)
    print(f"  {name:22s} AUC fail {a:.3f} [{lo:.3f}-{hi:.3f}]  fail|merge {a2:.3f}  coverage {cov:.1%}")
report["auc"] = res

print("\n== AUC of overall score by cohort")
for c, g in bt.groupby("cohort"):
    print(f"  {c}: n={len(g):,} failures={int((g.outcome=='failure').sum())} AUC {auc(g.overall_score, g.outcome.eq('failure')):.3f}  (no floors {auc(g.weighted_score, g.outcome.eq('failure')):.3f})")

print("\n== Capture: share of failures flagged")
for band_set, label in [(["Severe"], "Severe"), (["High", "Severe"], "High+")]:
    flag = bt.band.isin(band_set)
    prec = y_fail[flag].mean(); rec = y_fail[flag].sum() / y_fail.sum()
    print(f"  {label:7s} flagged {flag.mean():.1%} of charities, catches {rec:.1%} of failures, failure rate in group {prec:.2%}")
top = bt.overall_score >= bt.overall_score.quantile(0.9)
print(f"  top decile by score catches {y_fail[top].sum() / y_fail.sum():.1%} of failures")

print("\n== Band floors: failure rate when each floor fired")
fl = bt.band_floor_reason.fillna("none").str.replace(r"[\d.,£km-]+", "#", regex=True).str.replace(r"published.*", "published", regex=True)
g = pd.DataFrame({"floor": fl, "fail": y_fail}).groupby("floor").agg(n=("fail", "size"), failure=("fail", "mean")).sort_values("n", ascending=False)
print(g.head(12).round(4).to_string())

print("\n== Data-driven weights (L2 logistic on factor scores/100, missing -> 0 + flag). For information only.")
fac = [k for k in FACTORS if bt[f"score_{k}"].notna().mean() > 0.5]
X = np.column_stack([bt[f"score_{k}"].fillna(0).values / 100 for k in fac] + [bt[f"score_{k}"].isna().astype(float).values for k in fac])
w = logistic_fit(X, y_fail.values.astype(float), l2=2.0)
coef = dict(zip(fac, w[1:1 + len(fac)]))
pos = {k: max(v, 0) for k, v in coef.items()}
tot = sum(pos.values()) or 1
for k in fac:
    print(f"  {k:16s} coef {coef[k]:+.2f}  implied weight {pos[k]/tot:.2f}  current {cfg['weights'][k]:.2f}")
report["logit"] = {k: dict(coef=coef[k], implied=pos[k] / tot, current=cfg["weights"][k]) for k in fac}
(out / f"backtest_{tag}_report.json").write_text(json.dumps(report, indent=1, default=str))
