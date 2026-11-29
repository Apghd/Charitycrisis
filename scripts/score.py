"""Score in-scope charities. Usage: python scripts/score.py <parquet_dir> <out.parquet> [config.toml]"""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from charityrisk.config import DEFAULT, load_config
from charityrisk.features import connect, current_population, extract_date
from charityrisk.run import score_population

out = pathlib.Path(sys.argv[2])
cfg = load_config(sys.argv[3] if len(sys.argv) > 3 else DEFAULT)
con = connect(sys.argv[1])
as_of = extract_date(con)
current_population(con, cfg)
feat, scores = score_population(con, cfg, as_of, point_in_time=False)
out.parent.mkdir(parents=True, exist_ok=True)
scores.to_parquet(out, index=False)
feat.to_parquet(out.with_name(out.stem + "_features.parquet"), index=False)
print(f"scored {len(scores):,} charities as of {as_of} with config {cfg['version']} -> {out}")
