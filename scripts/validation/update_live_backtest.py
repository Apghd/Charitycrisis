"""Back-test the LIVE config and save the figures the methodology page shows.

Usage: python scripts/validation/update_live_backtest.py <parquet_dir>
Writes docs/validation/live_backtest.json. Re-run after every change to config/scoring.toml:
tests/test_live_backtest.py fails if the file's config version differs from the live config.
"""
import datetime as dt
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from charityrisk.backtest import auc, auc_ci, run_cohort  # noqa: E402
from charityrisk.config import load_config  # noqa: E402
from charityrisk.features import connect  # noqa: E402

BANDS = ["Low", "Moderate", "High", "Severe"]


def summarise(bt: pd.DataFrame) -> dict:
    fail = bt.outcome.eq("failure")
    base = float(fail.mean())
    by_band = []
    for b in BANDS:
        g = bt[bt.band == b]
        by_band.append({"band": b, "n": int(len(g)), "failure_pct": 100 * float((g.outcome == "failure").mean()),
                        "merger_pct": 100 * float((g.outcome == "merger").mean()),
                        "not_removed_pct": 100 * float((g.outcome == "survived").mean()),
                        "lift": float((g.outcome == "failure").mean() / base) if base else None})
    hp = bt.band.isin(["High", "Severe"])
    lo, hi = auc_ci(bt.overall_score, fail, 300)
    return {"n": int(len(bt)), "failures": int(fail.sum()), "base_failure_pct": 100 * base, "by_band": by_band,
            "auc": auc(bt.overall_score, fail), "auc_ci": [lo, hi],
            "high_plus_share_pct": 100 * float(hp.mean()), "high_plus_capture_pct": 100 * float(fail[hp].sum() / fail.sum())}


def main():
    cfg = load_config()
    con = connect(sys.argv[1])
    main_bt = pd.concat([run_cohort(con, cfg, dt.date(y, 11, 29), 24) for y in (2023, 2024)], ignore_index=True)
    oos = run_cohort(con, cfg, dt.date(2025, 11, 29), 12)
    out = {"config_version": cfg["version"], "generated": dt.date.today().isoformat(),
           "primary": {"cohorts": ["2023-11-29", "2024-11-29"], "window_months": 24, **summarise(main_bt)},
           "out_of_sample": {"cohorts": ["2025-11-29"], "window_months": 12, "n": int(len(oos)),
                             "failures": int(oos.outcome.eq("failure").sum()), "auc": auc(oos.overall_score, oos.outcome.eq("failure"))}}
    path = ROOT / "docs" / "validation" / "live_backtest.json"
    path.write_text(json.dumps(out, indent=1))
    p = out["primary"]
    print(f"{cfg['version']}: AUC {p['auc']:.3f} [{p['auc_ci'][0]:.3f}-{p['auc_ci'][1]:.3f}], 2025 AUC {out['out_of_sample']['auc']:.3f}, "
          f"High+ {p['high_plus_share_pct']:.1f}% of charities / {p['high_plus_capture_pct']:.1f}% of failures")
    for b in p["by_band"]:
        print(f"  {b['band']:9s} n={b['n']:6d} failure {b['failure_pct']:.2f}% ({b['lift']:.1f}x)  not removed at all {b['not_removed_pct']:.1f}%")


if __name__ == "__main__":
    main()
