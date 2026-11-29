import datetime as dt
import sys
from pathlib import Path

import pandas as pd
import pandas.testing as pdt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from charityrisk import snapshots as SN  # noqa: E402
from charityrisk.regions import area_region, normalise  # noqa: E402
from charityrisk.risers import build_risers  # noqa: E402

FAC = ["deficit", "reserves"]


def scores(rows):
    df = pd.DataFrame(rows, columns=["organisation_number", "overall_score", "band", "score_deficit", "score_reserves"])
    df["registered_charity_number"] = df.organisation_number + 1000
    df["weighted_score"] = df.overall_score
    df["latest_income"] = 1e6
    df["latest_fy_end"] = dt.date(2025, 3, 31)
    df["config_version"] = "t"
    feat = pd.DataFrame({"organisation_number": df.organisation_number, "reporting_status": "Submission Received",
                         "insolvent": False, "in_administration": False})
    return df, feat


def trustees(rows):
    return pd.DataFrame(rows, columns=["organisation_number", "trustee_id", "trustee_is_chair",
                                       "individual_or_organisation", "trustee_date_of_appointment"])


DAYS = [dt.date(2026, 11, 29), dt.date(2026, 11, 30), dt.date(2026, 12, 1), dt.date(2026, 12, 31)]
SCORES = [
    [(1, 10.0, "Low", 0.0, 20.0), (2, 40.0, "High", 50.0, 40.0), (3, 5.0, "Low", 0.0, 10.0)],
    [(1, 10.0, "Low", 0.0, 20.0), (2, 55.0, "Severe", 80.0, 40.0), (4, 30.0, "Moderate", 10.0, 50.0)],  # 3 left, 4 joined
    [(1, 25.0, "Moderate", 30.0, 20.0), (2, 55.0, "Severe", 80.0, 40.0), (4, 30.0, "Moderate", 10.0, 50.0)],
    [(1, 25.0, "Moderate", 30.0, 20.0), (2, 20.0, "Moderate", 10.0, 40.0), (4, 60.0, "Severe", 90.0, 50.0)],
]
TRUSTEES = [
    [(1, 11, True, "I", dt.date(2020, 1, 1)), (1, 12, False, "I", None), (2, 21, False, "O", dt.date(2019, 5, 1))],
    [(1, 11, True, "I", dt.date(2020, 1, 1)), (2, 21, False, "O", dt.date(2019, 5, 1)), (2, 22, False, "I", dt.date(2026, 11, 1))],
    [(1, 11, False, "I", dt.date(2020, 1, 1)), (2, 21, False, "O", dt.date(2019, 5, 1)), (2, 22, False, "I", dt.date(2026, 11, 1))],
    [(1, 13, True, "I", dt.date(2026, 12, 20)), (2, 22, False, "I", dt.date(2026, 11, 1))],
]


def run_days(root):
    for d, s, t in zip(DAYS, SCORES, TRUSTEES):
        sc, feat = scores(s)
        SN.write_scores_snapshot(sc, feat, d, root)
        SN.write_trustee_snapshot(trustees(t), d, root)


def test_reconstruction_is_exact_every_day(tmp_path):
    run_days(tmp_path)
    for d, s, t in zip(DAYS, SCORES, TRUSTEES):
        sc, feat = scores(s)
        want = SN._score_frame(sc, feat)
        got = SN.scores_on(tmp_path, d)[want.columns]
        pdt.assert_frame_equal(got.reset_index(drop=True), want, check_dtype=False)
        pdt.assert_frame_equal(SN.trustees_on(tmp_path, d), SN._norm_trustees(trustees(t)), check_dtype=False)


def test_layout_monthly_base_and_daily_changes(tmp_path):
    run_days(tmp_path)
    bases = sorted(p.stem for p in (tmp_path / "scores" / "base").glob("*.parquet"))
    assert bases == ["2026-11-29", "2026-12-01"]
    changes = sorted(p.stem for p in (tmp_path / "scores" / "changes").glob("*/*.parquet"))
    assert changes == ["2026-11-30", "2026-12-01", "2026-12-31"]
    ch = pd.read_parquet(tmp_path / "scores" / "changes" / "2026" / "2026-11-30.parquet")
    assert dict(ch.groupby("change").size()) == {"added": 1, "changed": 1, "removed": 1}
    tch = pd.read_parquet(tmp_path / "trustees" / "changes" / "2026" / "2026-12-31.parquet")
    assert set(zip(tch.trustee_id, tch.change)) == {(13, "added"), (11, "removed"), (21, "removed")}


def test_never_overwrites(tmp_path):
    run_days(tmp_path)
    sc, feat = scores([(1, 99.0, "Severe", 99.0, 99.0)])
    assert SN.write_scores_snapshot(sc, feat, DAYS[0], tmp_path) == "exists"
    assert SN.scores_on(tmp_path, DAYS[0]).overall_score.tolist() == [10.0, 40.0, 5.0]


def test_risers(tmp_path):
    root = tmp_path
    sc, feat = scores(SCORES[0]); SN.write_scores_snapshot(sc, feat, dt.date(2026, 10, 1), root)
    sc, feat = scores(SCORES[3]); SN.write_scores_snapshot(sc, feat, dt.date(2026, 11, 5), root)
    r = build_risers(root, window_days=30)
    assert r["status"] == "ok" and not r["partial_window"]
    top = r["rolling"][0]
    assert top["organisation_number"] == 1 and top["delta"] == 15.0 and top["band_change"] == 1
    assert "Deficits 0→30" in top["drivers"]
    assert all(x["organisation_number"] != 2 for x in r["rolling"])  # fell, not a riser
    assert r["months"][0]["month"] == "2026-11"


def test_risers_needs_two_snapshots(tmp_path):
    sc, feat = scores(SCORES[0]); SN.write_scores_snapshot(sc, feat, DAYS[0], tmp_path)
    assert build_risers(tmp_path)["status"] == "insufficient_history"


def test_postcode_helpers():
    assert normalise(" sw1a1aa ") == "SW1A 1AA"
    assert normalise("not a postcode") is None
    assert area_region("CF10 1AA") == "Wales"
    assert area_region("M1 1AE") == "North West"
    assert area_region("EH1 1AA") == "Outside England & Wales"
    assert area_region(None) is None
