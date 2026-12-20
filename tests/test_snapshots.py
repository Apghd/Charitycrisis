import datetime as dt
import sys
from pathlib import Path

import pandas as pd
import pandas.testing as pdt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from charityrisk import snapshots as SN  # noqa: E402
from charityrisk.regions import area_region, normalise  # noqa: E402
from charityrisk.risers import build_risers  # noqa: E402


def scores(rows, version="v1"):
    df = pd.DataFrame(rows, columns=["organisation_number", "overall_score", "band", "score_deficit", "score_reserves"])
    df = df.assign(registered_charity_number=df.organisation_number + 1000, weighted_score=df.overall_score,
                   latest_income=1e6, latest_fy_end=dt.date(2025, 3, 31), config_version=version)
    feat = pd.DataFrame({"organisation_number": df.organisation_number, "reporting_status": "Submission Received",
                         "insolvent": False, "in_administration": False})
    return df, feat


def trustees(rows):
    return pd.DataFrame(rows, columns=SN.TRUSTEE_COLS)


DAYS = [dt.date(2026, 11, 29), dt.date(2026, 11, 30), dt.date(2026, 12, 1), dt.date(2026, 12, 31)]
SC = [[(1, 10.0, "Low", 0.0, 20.0), (2, 40.0, "High", 50.0, 40.0), (3, 5.0, "Low", 0.0, 10.0)],
      [(1, 10.0, "Low", 0.0, 20.0), (2, 55.0, "Severe", 80.0, 40.0), (4, 30.0, "Moderate", 10.0, None)],
      [(1, 25.0, "Moderate", 30.0, 20.0), (2, 55.0, "Severe", 80.0, 40.0), (4, 30.0, "Moderate", 10.0, None)],
      [(1, 25.0, "Moderate", 30.0, 20.0), (2, 20.0, "Moderate", 10.0, 40.0), (4, 60.0, "Severe", 90.0, 50.0)]]
TR = [[(1, 11, True, "P", dt.date(2020, 1, 1)), (1, 12, False, "P", None), (2, 21, False, "O", dt.date(2019, 5, 1))],
      [(1, 11, True, "P", dt.date(2020, 1, 1)), (2, 21, False, "O", dt.date(2019, 5, 1)), (2, 22, False, "P", dt.date(2026, 11, 1))],
      [(1, 11, False, "P", dt.date(2020, 1, 1)), (2, 21, False, "O", dt.date(2019, 5, 1)), (2, 22, False, "P", dt.date(2026, 11, 1))],
      [(1, 13, True, "P", dt.date(2026, 12, 20)), (2, 22, False, "P", dt.date(2026, 11, 1))]]


def run_days(root):
    for d, s, t in zip(DAYS, SC, TR):
        SN.write_scores(*scores(s), d, root)
        SN.write_trustees(trustees(t), d, root)


def test_every_day_rebuilds_exactly(tmp_path):
    run_days(tmp_path)
    for d, s, t in zip(DAYS, SC, TR):
        want = SN.score_table(*scores(s))
        pdt.assert_frame_equal(SN.scores_on(tmp_path, d)[want.columns], want, check_dtype=False)
        pdt.assert_frame_equal(SN.trustees_on(tmp_path, d), SN.trustee_table(trustees(t)), check_dtype=False)


def test_monthly_base_plus_daily_changes(tmp_path):
    run_days(tmp_path)
    assert sorted(p.stem for p in (tmp_path / "scores" / "base").glob("*")) == ["2026-11-29", "2026-12-01"]
    assert sorted(p.stem for p in (tmp_path / "scores" / "changes").glob("*/*")) == ["2026-11-30", "2026-12-01", "2026-12-31"]
    ch = pd.read_parquet(tmp_path / "scores" / "changes" / "2026" / "2026-11-30.parquet")
    assert dict(ch.groupby("change").size()) == {"added": 1, "changed": 1, "removed": 1}
    tch = pd.read_parquet(tmp_path / "trustees" / "changes" / "2026" / "2026-12-31.parquet")
    assert set(zip(tch.trustee_id, tch.change)) == {(13, "added"), (11, "removed"), (21, "removed")}
    assert "trustee_name" not in tch.columns


def test_unchanged_day_writes_empty_change_file(tmp_path):
    SN.write_scores(*scores(SC[0]), DAYS[0], tmp_path)
    assert SN.write_scores(*scores(SC[0]), DAYS[1], tmp_path) == "changes +0 ~0 -0"


def test_never_overwrites(tmp_path):
    run_days(tmp_path)
    assert SN.write_scores(*scores([(1, 99.0, "Severe", 99.0, 99.0)]), DAYS[0], tmp_path).startswith("exists")
    assert SN.scores_on(tmp_path, DAYS[0]).overall_score.tolist() == [10.0, 40.0, 5.0]


def test_risers(tmp_path):
    SN.write_scores(*scores(SC[0]), dt.date(2026, 10, 1), tmp_path)
    SN.write_scores(*scores(SC[3]), dt.date(2026, 11, 5), tmp_path)
    r = build_risers(tmp_path)
    assert r["status"] == "ok" and not r["partial_window"] and r["months"][0]["month"] == "2026-11"
    top = r["rolling"][0]
    assert (top["organisation_number"], top["delta"], top["band_change"]) == (1, 15.0, 1)
    assert "Deficits 0→30" in top["drivers"]
    assert all(x["organisation_number"] != 2 for x in r["rolling"])  # score fell


def test_risers_never_compare_across_a_method_change(tmp_path):
    # v1 snapshots, then the method changes to v2 on 1 Dec: nothing may be listed across the change
    SN.write_scores(*scores(SC[0], "v1"), dt.date(2026, 10, 1), tmp_path)
    SN.write_scores(*scores(SC[1], "v1"), dt.date(2026, 11, 30), tmp_path)
    SN.write_scores(*scores(SC[2], "v2"), dt.date(2026, 12, 1), tmp_path)
    SN.write_scores(*scores(SC[3], "v2"), dt.date(2026, 12, 3), tmp_path)
    r = build_risers(tmp_path)
    assert r["status"] == "ok" and r["method"] == "v2"
    assert r["rolling"] == [] and "scoring method changed" in r["rolling_message"]   # only 2 days of v2 history
    dec = next(m for m in r["months"] if m["month"] == "2026-12")
    assert dec["method_changed"] and dec["risers"] == [] and (dec["method_from"], dec["method_to"]) == ("v1", "v2")
    nov = next(m for m in r["months"] if m["month"] == "2026-11")
    assert not nov["method_changed"] and nov["risers"]          # same-method months still list risers


def test_risers_use_the_earliest_snapshot_made_with_the_current_method(tmp_path):
    SN.write_scores(*scores(SC[0], "v1"), dt.date(2026, 10, 1), tmp_path)
    SN.write_scores(*scores(SC[1], "v2"), dt.date(2026, 11, 1), tmp_path)    # method changes here
    SN.write_scores(*scores(SC[3], "v2"), dt.date(2026, 11, 20), tmp_path)   # 19 days later: a usable, partial window
    r = build_risers(tmp_path)
    assert (r["from"], r["to"], r["partial_window"]) == ("2026-11-01", "2026-11-20", True) and r["rolling"]
    assert not r["rolling_message"]


def test_risers_need_two_snapshots(tmp_path):
    SN.write_scores(*scores(SC[0]), DAYS[0], tmp_path)
    assert build_risers(tmp_path)["status"] == "insufficient_history"


def test_postcodes():
    assert normalise(" sw1a1aa ") == "SW1A 1AA" and normalise("nonsense") is None and normalise(None) is None
    assert area_region("CF10 1AA") == "Wales" and area_region("M1 1AE") == "North West"
    assert area_region("EH1 1AA") == "Outside England & Wales" and area_region(None) is None


def test_trustee_resignations_counted_only_while_in_scope(tmp_path):
    run_days(tmp_path)   # 29 Nov .. 31 Dec, see TR / SC above
    cur = trustees([(1, 13, True, "P", dt.date(2026, 12, 20)), (2, 22, False, "P", dt.date(2026, 11, 1))])
    counts, since = SN.trustee_resignations(tmp_path, cur, {1, 2, 4}, dt.date(2027, 1, 15))
    # charity 1: trustee 12 left (29->30 Nov), trustee 11 left (1 Dec -> 31 Dec) = 2
    # charity 2: trustee 21 left (1 Dec -> 31 Dec) = 1; charity 3 left scope, so its board is not counted
    assert counts == {1: 2, 2: 1} and since == dt.date(2026, 11, 29)


def test_trustee_resignations_unknown_without_history(tmp_path):
    counts, since = SN.trustee_resignations(tmp_path, trustees([]), set(), dt.date(2026, 12, 1))
    assert counts == {} and since is None
