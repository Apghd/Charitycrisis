"""Score current in-scope charities. Usage: python scripts/score.py <parquet_dir> <out.parquet> [config]"""
import datetime as dt, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from charityrisk.config import load_config, DEFAULT
from charityrisk.features import connect, current_population
from charityrisk.run import score_population

pq, out = sys.argv[1], pathlib.Path(sys.argv[2])
cfg = load_config(sys.argv[3] if len(sys.argv) > 3 else DEFAULT)
con = connect(pq)
as_of = con.execute("select max(date_of_extract)::DATE from charity").fetchone()[0]
current_population(con, cfg)
feat, scores = score_population(con, cfg, as_of, point_in_time=False)
scores["as_of"] = as_of
out.parent.mkdir(parents=True, exist_ok=True)
scores.to_parquet(out, index=False)
feat.to_parquet(out.with_name(out.stem + "_features.parquet"), index=False)
print(f"scored {len(scores):,} charities as of {as_of} -> {out}")
