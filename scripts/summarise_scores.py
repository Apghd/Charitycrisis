"""Print a compact summary of a scores parquet. Usage: python scripts/summarise_scores.py <scores.parquet>"""
import sys, pandas as pd
s = pd.read_parquet(sys.argv[1])
n = len(s)
print(f"n={n:,}")
print("\nBand distribution:"); vc = s.band.value_counts().reindex(["Low","Moderate","High","Severe"]).fillna(0)
for b, k in vc.items(): print(f"  {b:9s} {int(k):6,} {k/n:6.1%}")
print("\nBand from weighted score alone (no floors):")
w = pd.cut(s.weighted_score, [-1, 20, 35, 50, 101], right=False, labels=["Low","Moderate","High","Severe"]).value_counts().sort_index()
for b, k in w.items(): print(f"  {b:9s} {int(k):6,} {k/n:6.1%}")
fl = s.band_floor_reason.dropna().str.extract(r"Band raised to (\w+): (.*)")
fl[1] = fl[1].str.replace(r"[\d.,£km-]+", "#", regex=True).str.replace(r"published.*", "published", regex=True)
print(f"\nFloors applied: {len(fl):,}"); print(fl.groupby([0, 1]).size().sort_values(ascending=False).head(12).to_string())
print("\nOverall score pctiles:", s.overall_score.quantile([.1,.25,.5,.75,.9,.95,.99]).round(1).tolist())
print("\nFactor coverage & distribution (p50/p75/p90, share>=50):")
for c in [c for c in s.columns if c.startswith("score_")]:
    x = s[c].dropna()
    print(f"  {c[6:]:16s} cov {len(x)/n:5.1%}  p50 {x.quantile(.5):5.1f} p75 {x.quantile(.75):5.1f} p90 {x.quantile(.9):5.1f}  >=50 {(x>=50).mean():5.1%}")
print("\nBand by size:"); print(pd.crosstab(s.size_band, s.band, normalize="index").round(3)[["Low","Moderate","High","Severe"]].to_string())
