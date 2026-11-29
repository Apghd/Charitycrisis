"""Compact summary of a scores file. Usage: python scripts/summarise_scores.py <scores.parquet> [config.toml]"""
import pathlib, re, sys
import pandas as pd
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from charityrisk.config import DEFAULT, load_config

s = pd.read_parquet(sys.argv[1]); cfg = load_config(sys.argv[2] if len(sys.argv) > 2 else DEFAULT); n = len(s)
order = ["Low", "Moderate", "High", "Severe"]; b = cfg["bands"]
print(f"n={n:,}  config {s.config_version.iloc[0]}  bands {b['moderate']}/{b['high']}/{b['severe']}")
w = pd.cut(s.weighted_score, [-1, b["moderate"], b["high"], b["severe"], 101], right=False, labels=order)
print("\nband        final            weighted score alone (no floors)")
for k in order:
    print(f"  {k:9s} {(s.band == k).sum():6,} {(s.band == k).mean():6.1%}     {(w == k).sum():6,} {(w == k).mean():6.1%}")
print("\nweighted score pctiles p50/p75/p90/p95/p99:", s.weighted_score.quantile([.5, .75, .9, .95, .99]).round(1).tolist())
for cuts in [(25, 50, 75), (20, 35, 50)]:
    x = pd.cut(s.weighted_score, [-1, *cuts, 101], right=False, labels=order).value_counts(normalize=True).reindex(order)
    print(f"  weighted alone with cuts {cuts}: " + ", ".join(f"{k} {v:.1%}" for k, v in x.items()))
fl = s.band_floor_reason.dropna().str.replace(r"-?£[\d.,]+[km]?|\d+(\.\d+)?", "#", regex=True).str.replace(r"published.*", "published", regex=True)
print(f"\nbands raised by floors: {len(fl):,}"); print(fl.value_counts().head(12).to_string())
print("\nfactor   coverage  p50  p75  p90  share>=50")
for c in [c for c in s.columns if c.startswith("score_")]:
    x = s[c].dropna()
    print(f"  {c[6:]:16s} {len(x)/n:6.1%} {x.quantile(.5):5.1f} {x.quantile(.75):5.1f} {x.quantile(.9):5.1f} {(x >= 50).mean():6.1%}")
sb = list(cfg["size_bands"])
print("\nband mix by size"); print(pd.crosstab(s.size_band, s.band, normalize="index").reindex(index=sb, columns=order).round(3).to_string())
