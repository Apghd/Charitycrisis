"""Daily pipeline: download -> score -> snapshot -> risers -> trends -> site data.

Usage:
  python scripts/pipeline.py                      # full run (downloads the extract)
  python scripts/pipeline.py --parquet-dir DIR    # reuse an existing Parquet copy (no download)

Writes (committed):  data/snapshots/..., data/reference/postcode_region.parquet
Writes (not committed): work/ (raw + Parquet extract), site/data/ (deployed to Pages)
"""
import argparse
import datetime as dt
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from charityrisk.config import load_config  # noqa: E402
from charityrisk.download import fetch_all  # noqa: E402
from charityrisk.export import export_site_data  # noqa: E402
from charityrisk.features import connect, current_population  # noqa: E402
from charityrisk.regions import assign_regions  # noqa: E402
from charityrisk.risers import build_risers  # noqa: E402
from charityrisk.run import score_population  # noqa: E402
from charityrisk.snapshots import list_score_snapshots, scores_on, write_scores_snapshot, write_trustee_snapshot  # noqa: E402
from charityrisk.trends import band_trends, financial_trends  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--parquet-dir", type=Path)
    ap.add_argument("--work-dir", type=Path, default=ROOT / "work")
    ap.add_argument("--data-dir", type=Path, default=ROOT / "data")
    ap.add_argument("--site-data", type=Path, default=ROOT / "site" / "data")
    ap.add_argument("--no-api", action="store_true", help="skip postcode lookups (area fallback only)")
    a = ap.parse_args()
    t0 = time.time()
    cfg = load_config()

    pq = a.parquet_dir
    if pq is None:
        pq = a.work_dir / "parquet"
        print("Downloading extract ...", flush=True)
        fetch_all(a.work_dir / "raw", pq)
    con = connect(pq)
    as_of = con.execute("SELECT max(date_of_extract)::DATE FROM charity").fetchone()[0]
    print(f"Extract date {as_of}", flush=True)

    current_population(con, cfg)
    feat, scores = score_population(con, cfg, as_of, point_in_time=False)
    print(f"Scored {len(scores):,} charities: {scores.band.value_counts().to_dict()}", flush=True)

    # Attributes for every charity that appears in trends (registered or removed, income over threshold in any year)
    attrs = con.execute(f"""
        SELECT c.organisation_number, c.charity_contact_postcode AS postcode_raw,
               (SELECT list(classification_description ORDER BY classification_code) FROM charity_classification k
                 WHERE k.organisation_number = c.organisation_number AND k.classification_type = 'What'
                   AND k.linked_charity_number = 0) AS causes
        FROM charity c
        WHERE c.linked_charity_number = 0 AND c.organisation_number IN (
            SELECT organisation_number FROM charity_annual_return_history
            WHERE total_gross_income > {float(cfg['scope']['min_latest_income'])})""").df()
    reg = assign_regions(attrs.postcode_raw, a.data_dir / "reference" / "postcode_region.parquet", use_api=not a.no_api)
    attrs = attrs.join(reg[["region", "region_source"]])
    print(f"Regions: {attrs.region_source.value_counts().to_dict()}", flush=True)

    snaps = a.data_dir / "snapshots"
    prev = [d for d in list_score_snapshots(snaps) if d < as_of]
    if prev:  # guard against a truncated/broken extract overwriting history with nonsense
        n_prev = len(scores_on(snaps, prev[-1]))
        if len(scores) < 0.9 * n_prev:
            sys.exit(f"ABORT: {len(scores):,} charities in scope vs {n_prev:,} on {prev[-1]} (>10% drop); "
                     "extract may be incomplete. No snapshot written.")
    print(f"Score snapshot: {write_scores_snapshot(scores, feat, as_of, snaps)}", flush=True)
    tr = con.execute("""SELECT t.* FROM charity_trustee t JOIN pop USING (organisation_number)
                        WHERE t.linked_charity_number = 0""").df()
    print(f"Trustee snapshot: {write_trustee_snapshot(tr, as_of, snaps)}", flush=True)

    risers = build_risers(snaps)
    fin_tr = financial_trends(con, attrs, cfg)
    band_tr = band_trends(con, cfg, scores, attrs, as_of)
    current_population(con, cfg)  # band_trends replaced `pop`; restore for consistency
    export_site_data(a.site_data, scores, feat, attrs, fin_tr, band_tr, risers, cfg, as_of,
                     len(list_score_snapshots(snaps)))
    print(f"Site data written to {a.site_data} in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
