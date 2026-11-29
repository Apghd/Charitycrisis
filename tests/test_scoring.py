import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from charityrisk.config import load_config, size_band  # noqa: E402
from charityrisk import scoring as S  # noqa: E402

CFG = load_config()
# Deficit floors are switched off in the live config (stage 3) but remain a supported option.
DEF_FLOORS = {**CFG["deficit"], "enable_floors": True}
AS_OF = dt.date(2026, 11, 29)


def yrs(*pairs, qualified=None):
    """Years newest first: yrs((income, expenditure), ...)."""
    out = []
    for k, (i, e) in enumerate(pairs):
        out.append({"end_date": dt.date(2025 - k, 3, 31), "income": i, "expenditure": e,
                    "qualified": bool(qualified and k in qualified)})
    return out


def base(**kw):
    f = dict(as_of=AS_OF, point_in_time=False, years=yrs((1_000_000, 900_000), (1_000_000, 900_000),
             (1_000_000, 900_000), (1_000_000, 900_000)),
             reserves=500_000, funds_unrestricted=600_000, pb_expenditure=900_000, funds_total=800_000,
             assets_cash=400_000, creditors_1yr=100_000, db_pension=0, govt_income=0, pa_income=1_000_000,
             reporting_status="Submission Received", late_count=0, cycles_seen=5,
             insolvent=False, in_administration=False, cio_is_dissolved=False, cio_dissolution_notice=None,
             reports=None, n_trustees=8, n_recent=1, has_corporate_trustee=False)
    f.update(kw)
    return f


# ------------------------------------------------------------- helpers
def test_interp_clamps_and_interpolates():
    c = [[0, 0], [10, 50], [20, 100]]
    assert S.interp(c, -5) == 0
    assert S.interp(c, 5) == 25
    assert S.interp(c, 15) == 75
    assert S.interp(c, 99) == 100


def test_step_score_uses_highest_threshold_met():
    assert S.step_score({"1": 15, "2": 40, "3": 60}, 0) == 0
    assert S.step_score({"1": 15, "2": 40, "3": 60}, 2) == 40
    assert S.step_score({"1": 15, "2": 40, "3": 60}, 7) == 60


def test_money_format():
    assert S.money(1_234_567) == "£1.2m"
    assert S.money(-45_000) == "-£45k"


def test_config_weights_sum_to_one():
    assert abs(sum(CFG["weights"].values()) - 1) < 1e-9


def test_size_band():
    assert size_band(600_000, CFG) == "£0.5m–£1m"
    assert size_band(60_000_000, CFG) == "£50m+"


# ------------------------------------------------------------- deficits
def test_surplus_scores_zero():
    r = S.score_deficit(base(), CFG["deficit"])
    assert r.score == 0 and "Surplus" in r.reasons[0] and not r.floors


def test_single_deficit_uses_curve():
    f = base(years=yrs((1_000_000, 1_100_000), (1_000_000, 900_000)), reserves=50_000)
    r = S.score_deficit(f, CFG["deficit"])
    assert r.score == pytest.approx(S.interp(CFG["deficit"]["curve"], 10))
    assert not r.floors


def test_three_deficits_thin_reserves_is_severe_floor():
    f = base(years=yrs(*[(1_000_000, 1_050_000)] * 3, (1_000_000, 900_000)),
             reserves=100_000, pb_expenditure=1_050_000)  # ~1.1 months
    r = S.score_deficit(f, DEF_FLOORS)
    assert ("Severe" in [b for b, _ in r.floors])
    assert "last 3 years" in " ".join(r.reasons)
    assert r.score >= CFG["deficit"]["streak_score"]["3"]


def test_three_deficits_strong_reserves_no_floor():
    f = base(years=yrs(*[(1_000_000, 1_050_000)] * 3, (1_000_000, 900_000)),
             reserves=2_000_000, pb_expenditure=1_050_000)  # ~23 months, cum deficit 15%
    r = S.score_deficit(f, DEF_FLOORS)
    assert r.floors == []
    assert any("No band floor" in x for x in r.reasons)


def test_three_deficits_moderate_reserves_high_floor():
    f = base(years=yrs(*[(1_000_000, 1_050_000)] * 3, (1_000_000, 900_000)),
             reserves=600_000, pb_expenditure=1_050_000)  # ~6.9 months
    r = S.score_deficit(f, DEF_FLOORS)
    assert [b for b, _ in r.floors] == ["High"]


def test_two_deficits_floor_only_when_thin_or_large():
    ys = yrs((1_000_000, 1_050_000), (1_000_000, 1_050_000), (1_000_000, 900_000))
    thick = S.score_deficit(base(years=ys, reserves=900_000, pb_expenditure=1_050_000), DEF_FLOORS)
    thin = S.score_deficit(base(years=ys, reserves=200_000, pb_expenditure=1_050_000), DEF_FLOORS)
    assert thick.floors == []
    assert [b for b, _ in thin.floors] == ["High"]
    big = S.score_deficit(base(years=yrs((1_000_000, 1_200_000), (1_000_000, 1_200_000), (1, 0)),
                               reserves=5_000_000, pb_expenditure=1_200_000), DEF_FLOORS)
    assert [b for b, _ in big.floors] == ["High"]  # cumulative 40% >= 25%


def test_nil_reserves_with_positive_unrestricted_not_severe():
    f = base(years=yrs(*[(1_000_000, 1_050_000)] * 3, (1_000_000, 900_000)),
             reserves=0, funds_unrestricted=3_000_000, pb_expenditure=1_050_000)
    r = S.score_deficit(f, DEF_FLOORS)
    assert [b for b, _ in r.floors] == ["High"]
    assert "not reliably reported" in r.floors[0][1]


def test_live_config_has_no_deficit_floors_but_streak_still_scores():
    f = base(years=yrs(*[(1_000_000, 1_050_000)] * 3, (1_000_000, 900_000)),
             reserves=100_000, pb_expenditure=1_050_000)
    r = S.score_deficit(f, CFG["deficit"])
    assert r.floors == [] and r.score >= CFG["deficit"]["streak_score"]["3"]


def test_deficit_mitigated_by_large_reserves():
    f = base(years=yrs((1_000_000, 1_200_000), (1_000_000, 900_000)), reserves=1_000_000)
    r = S.score_deficit(f, CFG["deficit"])
    assert r.score == pytest.approx(S.interp(CFG["deficit"]["curve"], 20) * 0.5)
    assert any("Mitigated" in x for x in r.reasons)


def test_deficit_missing_years():
    assert S.score_deficit(base(years=None), CFG["deficit"]).score is None


# ------------------------------------------------------------- reserves
def test_negative_unrestricted_is_severe():
    r = S.score_reserves(base(funds_unrestricted=-10_000), CFG["reserves"])
    assert r.score == 100 and r.floors[0][0] == "Severe"


def test_nil_reserves_variants():
    assert S.score_reserves(base(reserves=0, funds_unrestricted=50_000), CFG["reserves"]).score == 75
    assert S.score_reserves(base(reserves=0, funds_unrestricted=0), CFG["reserves"]).score == 100


def test_reserve_months_curve_and_reason():
    r = S.score_reserves(base(reserves=75_000, pb_expenditure=900_000), CFG["reserves"])  # 1.0 month
    assert r.score == pytest.approx(70)
    assert "1.0 months" in r.reasons[0]


def test_reserves_missing():
    assert S.score_reserves(base(reserves=None), CFG["reserves"]).score is None


# ------------------------------------------------------------- filings
@pytest.mark.parametrize("status,score,floor", [
    ("Submission Double Default", 100, True), ("Submission Overdue", 75, False),
    ("Submission Received Late", 35, False), ("Submission Received", 0, False)])
def test_filing_status(status, score, floor):
    r = S.score_filings(base(reporting_status=status), CFG["filings"])
    assert r.score == score
    assert bool(r.floors) == floor


def test_filing_history_combines_by_max():
    r = S.score_filings(base(reporting_status="Submission Received", late_count=2), CFG["filings"])
    assert r.score == 40 and "2 of last 5" in r.reasons[0]


def test_filing_point_in_time_reconstruction():
    f = base(reporting_status=None, point_in_time=True, pit_overdue=True, pit_double_default=False)
    assert S.score_filings(f, CFG["filings"]).score == 75


# ------------------------------------------------------------- regulatory
def test_insolvent_is_severe():
    r = S.score_regulatory(base(insolvent=True), CFG["regulatory"])
    assert r.score == 100 and r.floors == [("Severe", "Marked insolvent on the register")]


def test_inquiry_recent_vs_old():
    recent = S.score_regulatory(base(reports=[{"name": "STATEMENT OF INQUIRY", "published": dt.date(2025, 6, 1)}]), CFG["regulatory"])
    old = S.score_regulatory(base(reports=[{"name": "STATEMENT OF INQUIRY", "published": dt.date(2019, 6, 1)}]), CFG["regulatory"])
    assert recent.score == 80 and recent.floors[0][0] == "High"
    assert old.score == 40 and old.floors == []


def test_qualified_accounts():
    f = base(years=yrs((1, 1), (1, 1), qualified={0}))
    assert S.score_regulatory(f, CFG["regulatory"]).score == 40


def test_regulatory_clean():
    r = S.score_regulatory(base(), CFG["regulatory"])
    assert r.score == 0 and "No regulatory flags" in r.reasons[0]


# ------------------------------------------------------------- trustees
def test_trustees_under_three():
    assert S.score_trustees(base(n_trustees=2, n_recent=0), CFG["trustees"]).score == 60
    assert S.score_trustees(base(n_trustees=2, n_recent=0, has_corporate_trustee=True), CFG["trustees"]).score == 20
    assert S.score_trustees(base(n_trustees=0), CFG["trustees"]).score == 80


def test_trustee_turnover():
    assert S.score_trustees(base(n_trustees=8, n_recent=2), CFG["trustees"]).score == 0  # 25%
    assert S.score_trustees(base(n_trustees=8, n_recent=4), CFG["trustees"]).score == pytest.approx(70)  # 50%


def test_trustees_not_scored_point_in_time():
    assert S.score_trustees(base(point_in_time=True), CFG["trustees"]).score is None


# ------------------------------------------------------------- income decline
def test_income_decline_persistent_bonus():
    f = base(years=yrs((600_000, 1), (800_000, 1), (900_000, 1), (1_000_000, 1)))
    r = S.score_income_decline(f, CFG["income_decline"])
    yoy = S.interp(CFG["income_decline"]["yoy_fall_curve"], 25)
    tr = S.interp(CFG["income_decline"]["trend_fall_curve"], 40)
    assert r.score == pytest.approx(min(100, max(yoy, tr) + 15))
    assert any("persistent" in x for x in r.reasons)


def test_income_growth_scores_zero():
    assert S.score_income_decline(base(), CFG["income_decline"]).score == 0


# ------------------------------------------------------------- extras
def test_cost_growth_gap():
    f = base(years=yrs((1_000_000, 1_500_000), (1, 1), (1, 1), (1_000_000, 1_000_000)))  # +50pp
    r = S.score_cost_growth(f, CFG["cost_growth"])
    assert r.score == pytest.approx(70)


def test_liquidity_ratio():
    assert S.score_liquidity(base(assets_cash=50_000, creditors_1yr=100_000), CFG["liquidity"]).score == pytest.approx(60)
    assert S.score_liquidity(base(creditors_1yr=0), CFG["liquidity"]).score is None


def test_govt_dependency():
    assert S.score_govt_dependency(base(govt_income=950_000), CFG["govt_dependency"]).score == pytest.approx(65)
    assert S.score_govt_dependency(base(govt_income=500_000), CFG["govt_dependency"]).score == 0


def test_pension_deficit():
    assert S.score_pension(base(db_pension=-200_000, funds_total=800_000), CFG["pension"]).score == pytest.approx(50)


# ------------------------------------------------------------- overall
def test_overall_low_for_healthy_charity():
    out = S.score_charity(base(), CFG)
    assert out["band"] == "Low" and out["band_floor_reason"] is None


def test_floor_raises_band_and_explains():
    out = S.score_charity(base(insolvent=True), CFG)
    assert out["band"] == "Severe"
    assert out["overall_score"] >= CFG["bands"]["floor_score"]["Severe"]
    assert out["summary"].startswith("Band raised to Severe: Marked insolvent")


def test_missing_factor_reweights():
    out = S.score_charity(base(reserves=None, assets_cash=None), CFG)
    assert "reserves" in out["missing_factors"] and "liquidity" in out["missing_factors"]
    assert out["score_reserves"] is None


def test_band_thresholds():
    b = CFG["bands"]
    assert S.band_for(b["moderate"] - 0.1, CFG) == "Low"
    assert S.band_for(b["moderate"], CFG) == "Moderate"
    assert S.band_for(b["high"], CFG) == "High"
    assert S.band_for(b["severe"], CFG) == "Severe"


def test_numpy_years_array_handled():
    np = pytest.importorskip("numpy")
    f = base(years=np.array(yrs((1_000_000, 1_100_000)), dtype=object))
    assert S.score_deficit(f, CFG["deficit"]).score > 0
