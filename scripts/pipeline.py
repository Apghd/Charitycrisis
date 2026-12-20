"""Daily pipeline: download -> score -> snapshot -> risers -> trends -> site data.

Usage:
  python scripts/pipeline.py                         # full run (downloads the extract to work/)
  python scripts/pipeline.py --parquet-dir work/parquet   # reuse an existing Parquet copy
Committed outputs:   data/snapshots/, data/archive/ (one file per month), data/reference/postcode_region.parquet
Uncommitted outputs: work/ (extract), site/data/ (deployed to GitHub Pages)
"""
import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from charityrisk.archive import write_archive  # noqa: E402
from charityrisk.config import load_config  # noqa: E402
from charityrisk.download import fetch_all  # noqa: E402
from charityrisk.export import export_site_data  # noqa: E402
from charityrisk.features import connect, current_population, extract_date  # noqa: E402
from charityrisk.freeze import freeze_trends  # noqa: E402
from charityrisk.regions import assign_regions  # noqa: E402
from charityrisk.risers import build_risers  # noqa: E402
from charityrisk.features import build_features  # noqa: E402
from charityrisk.run import score_frame  # noqa: E402
from charityrisk.snapshots import list_score_snapshots, scores_on, trustee_resignations, write_scores, write_trustees  # noqa: E402
from charityrisk.trends import band_trends, financial_trends  # noqa: E402

MAX_DROP = 0.10  # abort if the in-scope count falls by more than this vs the last snapshot


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--parquet-dir", type=Path)
    ap.add_argument("--work-dir", type=Path, default=ROOT / "work")
    ap.add_argument("--data-dir", type=Path, default=ROOT / "data")
    ap.add_argument("--site-data", type=Path, default=ROOT / "site" / "data")
    ap.add_argument("--no-api", action="store_true", help="no postcode lookups (cache + area fallback only)")
    a = ap.parse_args()
    t0, cfg = time.time(), load_config()

    pq = a.parquet_dir
    if pq is None:
        pq = a.work_dir / "parquet"
        print("Downloading extract", flush=True)
        fetch_all(pq)
    con = connect(pq)
    as_of = extract_date(con)
    current_population(con, cfg)
    snaps = a.data_dir / "snapshots"
    feat = build_features(con, as_of, False, cfg)
    # Trustee resignations come from our own snapshots (current board vs earlier snapshots).
    trustees = con.execute("SELECT t.* FROM charity_trustee t JOIN pop USING (organisation_number) WHERE t.linked_charity_number = 0").df()
    resigned, since = trustee_resignations(snaps, trustees, set(feat.organisation_number), as_of,
                                           window_days=int(30.44 * cfg["trustees"]["window_months"]))
    feat["trustees_resigned_12m"] = feat.organisation_number.map(lambda o: resigned.get(int(o), 0)) if since else None
    feat["trustee_tracking_since"] = since
    scores = score_frame(feat, cfg)
    print(f"Extract {as_of}: scored {len(scores):,} charities {scores.band.value_counts().to_dict()}"
          f" | trustee resignations tracked since {since or 'n/a (first snapshot)'}", flush=True)

    prev = [d for d in list_score_snapshots(snaps) if d < as_of]
    if prev:
        n_prev = len(scores_on(snaps, prev[-1]))
        if len(scores) < (1 - MAX_DROP) * n_prev:
            sys.exit(f"ABORT: {len(scores):,} in scope vs {n_prev:,} on {prev[-1]}; the extract may be incomplete. Nothing written.")
    print(f"Score snapshot: {write_scores(scores, feat, as_of, snaps)}", flush=True)
    print(f"Trustee snapshot: {write_trustees(trustees, as_of, snaps)}", flush=True)

    attrs = con.execute(f"""
        SELECT c.organisation_number, c.charity_contact_postcode AS postcode_raw, w.causes, b.beneficiaries
        FROM charity c LEFT JOIN (SELECT organisation_number, list(classification_description ORDER BY classification_code) causes
                                  FROM charity_classification WHERE classification_type = 'What' AND linked_charity_number = 0 GROUP BY 1) w
             USING (organisation_number)
             LEFT JOIN (SELECT organisation_number, list(classification_description ORDER BY classification_code) beneficiaries
                        FROM charity_classification WHERE classification_type = 'Who' AND linked_charity_number = 0 GROUP BY 1) b
             USING (organisation_number)
        WHERE c.linked_charity_number = 0 AND c.organisation_number IN
              (SELECT organisation_number FROM charity_annual_return_history WHERE total_gross_income > {float(cfg['scope']['min_latest_income'])})""").df()
    attrs = attrs.join(assign_regions(attrs.postcode_raw, a.data_dir / "reference" / "postcode_region.parquet", not a.no_api)[["region", "region_source"]])
    print(f"Regions: {attrs.region_source.value_counts().to_dict()}", flush=True)

    print(f"Archive: {write_archive(scores, attrs, cfg, as_of, a.data_dir / 'archive')}", flush=True)
    risers = build_risers(snaps)
    fin = financial_trends(con, attrs, cfg)
    bands = band_trends(con, cfg, attrs, as_of)
    export_site_data(a.site_data, scores, feat, attrs, fin, bands, risers, cfg, as_of, len(list_score_snapshots(snaps)), archive_dir=a.data_dir / 'archive')
    print(f"Site data -> {a.site_data} ({time.time() - t0:.0f}s)", flush=True)
    print(f"Trends frozen: {freeze_trends(a.site_data / 'trends.json', cfg, as_of, a.data_dir / 'trends')}", flush=True)


if __name__ == "__main__":
    main()
