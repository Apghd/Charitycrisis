"""Point-in-time back-test report.

Usage: python scripts/validation/backtest.py <parquet_dir> <out_dir> --months 24 --cohorts 2023,2024 [--config path]
Prints a compact report and writes <out_dir>/backtest_<tag>.parquet + _report.json.
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from charityrisk.backtest import auc, auc_ci, logistic, run_cohort  # noqa: E402
from charityrisk.config import DEFAULT, load_config  # noqa: E402
from charityrisk.features import connect, extract_date  # noqa: E402
from charityrisk.scoring import FACTORS  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("parquet_dir"); ap.add_argument("out_dir")
ap.add_argument("--months", type=int, default=24)
ap.add_argument("--cohorts", default="2023,2024")
ap.add_argument("--config", default=str(DEFAULT))
ap.add_argument("--brief", action="store_true", help="headline numbers only")
a = ap.parse_args()
cfg = load_config(a.config)
con = connect(a.parquet_dir)
ext = extract_date(con)
cohorts = [dt.date(int(y), 11, 29) for y in a.cohorts.split(",")]
cohorts = [d for d in cohorts if (pd.Timestamp(d) + pd.DateOffset(months=a.months)).date() <= ext]
tag = f"{a.months}m_{'-'.join(str(d.year) for d in cohorts)}_{cfg['version']}"
out = Path(a.out_dir); out.mkdir(parents=True, exist_ok=True)
print(f"config {cfg['version']} | window {a.months} months | cohorts {[str(d) for d in cohorts]}")

bt = pd.concat([run_cohort(con, cfg, d, a.months) for d in cohorts], ignore_index=True)
bt.drop(columns=[c for c in bt.columns if c.startswith("reasons_")]).to_parquet(out / f"backtest_{tag}.parquet", index=False)
fail, base = bt.outcome.eq("failure"), bt.outcome.eq("failure").mean()
order = ["Low", "Moderate", "High", "Severe"]
rep = {"config": cfg["version"], "months": a.months, "cohorts": [str(c) for c in cohorts], "base_rate": base}

print("\n== Cohorts and bias check (median years of history and Part B coverage by outcome)")
print(bt.groupby(["cohort", "outcome"]).agg(n=("band", "size"), years=("n_years", "median"),
      has_reserves=("reserve_months", lambda s: s.notna().mean())).round(2).to_string())

t = bt.groupby("band").agg(n=("band", "size"), failure=("outcome", lambda s: (s == "failure").mean()),
                           merger=("outcome", lambda s: (s == "merger").mean())).reindex(order)
t["lift"] = t.failure / base
print(f"\n== Outcome rate by band (base failure rate {base:.2%}, {int(fail.sum())} failures)")
print(t.assign(failure=t.failure.map("{:.2%}".format), merger=t.merger.map("{:.2%}".format), lift=t.lift.round(2)).to_string())
rep["by_band"] = t.reset_index().to_dict("records")

a_all, ci = auc(bt.overall_score, fail), auc_ci(bt.overall_score, fail)
a_w = auc(bt.weighted_score, fail)
exit_ = bt.outcome.isin(["failure", "merger"])
a_exit = auc(bt.overall_score, exit_)
flag = bt.band.isin(["High", "Severe"])
print(f"\nAUC overall {a_all:.3f} [{ci[0]:.3f}-{ci[1]:.3f}] | weighted score without floors {a_w:.3f} | "
      f"High+ flags {flag.mean():.1%} of charities, catches {fail[flag].sum() / fail.sum():.1%} of failures, "
      f"failure rate in High+ {fail[flag].mean():.2%}")
print(f"AUC counting mergers as adverse too {a_exit:.3f} | High+ catches {exit_[flag].sum() / exit_.sum():.1%} of failures+mergers")
rep.update(auc_exit=a_exit, auc=a_all, auc_ci=ci, auc_weighted=a_w, highplus_share=flag.mean(), highplus_capture=fail[flag].sum() / fail.sum())
for c, g in bt.groupby("cohort"):
    print(f"  cohort {c}: n={len(g):,} failures={int((g.outcome == 'failure').sum())} AUC {auc(g.overall_score, g.outcome.eq('failure')):.3f}")
if a.brief:
    (out / f"backtest_{tag}_report.json").write_text(json.dumps(rep, indent=1, default=str)); sys.exit()

print("\n== Factor AUCs (failure)")
fa = {}
for k in FACTORS:
    col = bt[f"score_{k}"]
    if col.notna().mean() < 0.05:
        print(f"  {k:16s} not testable point-in-time (coverage {col.notna().mean():.0%})"); continue
    lo, hi = auc_ci(col, fail, 200)
    fa[k] = auc(col, fail)
    print(f"  {k:16s} {fa[k]:.3f} [{lo:.3f}-{hi:.3f}]  coverage {col.notna().mean():.0%}")
rep["factor_auc"] = fa

print("\n== Failure rate when each band floor fired")
fl = bt.band_floor_reason.fillna("(no floor)").str.replace(r"-?£[\d.,]+[km]?|\d+(\.\d+)?", "#", regex=True).str.replace(r"published.*", "published", regex=True)
g = pd.DataFrame({"floor": fl, "fail": fail}).groupby("floor").agg(n=("fail", "size"), failure=("fail", "mean")).sort_values("n", ascending=False)
g["lift"] = (g.failure / base).round(2); g["failure"] = g.failure.map("{:.2%}".format)
print(g.to_string()); rep["floors"] = g.reset_index().to_dict("records")

print("\n== Failure rate by free reserves x consecutive deficit years (n in brackets)")
rb = pd.cut(bt.reserve_months, [-2, -0.5, 1, 3, 6, 12, 1e9], labels=["negative", "<1m", "1-3m", "3-6m", "6-12m", "12m+"])
sb = pd.cut(bt.streak, [-1, 1, 2, 100], labels=["0-1", "2", "3+"])
grid = pd.DataFrame({"r": rb, "s": sb, "f": fail}).groupby(["r", "s"], observed=True).f.agg(["mean", "size"])
cells = grid.apply(lambda r: f"{r['mean']:.2%} ({int(r['size'])})", axis=1).unstack("s")
print(cells.to_string()); rep["grid"] = {f"{i}|{j}": v for (i, j), v in grid["mean"].items()}

print("\n== For information only: L2 logistic regression of failure on factor scores (missing -> 0 + indicator)")
fac = [k for k in FACTORS if bt[f"score_{k}"].notna().mean() > 0.5 and cfg["weights"].get(k, 0) >= 0]
X = np.column_stack([bt[f"score_{k}"].fillna(0) / 100 for k in fac] + [bt[f"score_{k}"].isna().astype(float) for k in fac])
w = logistic(X, fail.values.astype(float))
pos = {k: max(w[1 + i], 0) for i, k in enumerate(fac)}; tot = sum(pos.values()) or 1
for i, k in enumerate(fac):
    print(f"  {k:16s} coef {w[1 + i]:+.2f}  implied weight {pos[k] / tot:.2f}  current {cfg['weights'][k]:.2f}")
rep["logit"] = {k: dict(coef=float(w[1 + i]), implied=pos[k] / tot) for i, k in enumerate(fac)}
(out / f"backtest_{tag}_report.json").write_text(json.dumps(rep, indent=1, default=str))
