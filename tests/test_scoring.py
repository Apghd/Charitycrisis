import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from charityrisk import scoring as S  # noqa: E402
from charityrisk.config import load_config, size_band  # noqa: E402

CFG = load_config()
D, R = CFG["deficit"], CFG["reserves"]
# The optional streak floors (off in the live config since Stage 3) are still tested via this variant.
D_ALL = {**D, "enable_floors": True, "streak_high_floors": True, "severe_floor_max_reserve_months": 3}


def yrs(*pairs, qualified=()):
    """Financial years newest first, each (income, expenditure)."""
    return [{"end_date": dt.date(2025 - k, 3, 31), "income": i, "expenditure": e, "qualified": k in qualified}
            for k, (i, e) in enumerate(pairs)]


def base(**kw):
    f = dict(as_of=dt.date(2026, 11, 29), point_in_time=False,
             years=yrs(*[(1_000_000, 900_000)] * 4), reserves=500_000, funds_unrestricted=600_000,
             pb_expenditure=900_000, funds_total=800_000, assets_cash=400_000, creditors_1yr=100_000, db_pension=0,
             govt_income=0, pa_income=1_000_000, reporting_status="Submission Received", late_count=0, cycles_seen=5,
             insolvent=False, in_administration=False, cio_is_dissolved=False, reports=None,
             n_trustees=8, n_recent=1, has_corporate_trustee=False)
    f.update(kw)
    return f


DEF3 = yrs(*[(1_000_000, 1_050_000)] * 3, (1_000_000, 900_000))


# ------------------------------------------------------------------ helpers & config
def test_interp():
    c = [[0, 0], [10, 50], [20, 100]]
    assert [S.interp(c, x) for x in (-5, 5, 15, 99)] == [0, 25, 75, 100]


def test_step():
    assert [S.step({"1": 15, "2": 40, "3": 60}, n) for n in (0, 2, 9)] == [0, 40, 60]


def test_money():
    assert S.money(1_234_567) == "£1.2m" and S.money(-45_000) == "(£45k)" and S.money(None) == "n/a"


def test_money_units_chosen_after_rounding():
    assert S.money(999_600) == "£1.0m" and S.money(999_499) == "£999k"
    assert S.money(999.6) == "£1k" and S.money(1_480_000_000) == "£1.48bn" and S.money(-0.4) == "£0"


def test_weights_sum_to_one_and_bands_ordered():
    assert abs(sum(CFG["weights"].values()) - 1) < 1e-9
    b = CFG["bands"]
    assert 0 < b["moderate"] < b["high"] < b["severe"] <= 100


def test_size_band():
    assert size_band(600_000, CFG) == "£0.5m–£1m" and size_band(60e6, CFG) == "£50m+" and size_band(None, CFG) is None


def test_numpy_array_years_handled():
    np = pytest.importorskip("numpy")
    assert S.score_deficit(base(years=np.array(yrs((1e6, 1.1e6)), dtype=object)), D, R).score > 0


# ------------------------------------------------------------------ 1. deficits
def test_surplus_is_zero():
    r = S.score_deficit(base(), D, R)
    assert r.score == 0 and r.reasons[0].startswith("Surplus") and not r.floors


def test_deficit_curve():
    r = S.score_deficit(base(years=yrs((1e6, 1.1e6), (1e6, 0.9e6)), reserves=50_000), D, R)
    assert r.score == pytest.approx(S.interp(D["curve"], 10)) and not r.floors


def test_mitigation_by_free_reserves():
    r = S.score_deficit(base(years=yrs((1e6, 1.2e6), (1e6, 0.9e6)), reserves=600_000, funds_unrestricted=700_000), D, R)
    assert r.score == pytest.approx(S.interp(D["curve"], 20) * 0.5) and "Mitigated" in r.reasons[-1]


def test_streak_minimum_score_and_reason():
    r = S.score_deficit(base(years=DEF3, reserves=100_000, pb_expenditure=1_050_000), D, R)
    assert r.score >= D["streak_score"]["3"] and "last 3 years" in " ".join(r.reasons)


def test_three_deficits_thin_reserves_severe_floor():
    r = S.score_deficit(base(years=DEF3, reserves=100_000, pb_expenditure=1_050_000), D_ALL, R)
    assert [b for b, _ in r.floors] == ["Severe"]


def test_three_deficits_ample_reserves_high_floor():
    r = S.score_deficit(base(years=DEF3, reserves=2_000_000, funds_unrestricted=2_000_000, pb_expenditure=1_050_000), D_ALL, R)
    assert [b for b, _ in r.floors] == ["High"]


def test_two_deficits_conditional_high_floor():
    ys = yrs((1e6, 1.05e6), (1e6, 1.05e6), (1e6, 0.9e6))
    assert S.score_deficit(base(years=ys, reserves=900_000, funds_unrestricted=900_000, pb_expenditure=1.05e6), D_ALL, R).floors == []
    assert [b for b, _ in S.score_deficit(base(years=ys, reserves=200_000, pb_expenditure=1.05e6), D_ALL, R).floors] == ["High"]
    big = yrs((1e6, 1.2e6), (1e6, 1.2e6), (1e6, 0.9e6))  # cumulative 40% of income
    assert [b for b, _ in S.score_deficit(base(years=big, reserves=5e6, funds_unrestricted=5e6, pb_expenditure=1.2e6), D_ALL, R).floors] == ["High"]


def test_streak_high_floors_can_be_switched_off():
    c = {**D, "streak_high_floors": False, "severe_floor_max_reserve_months": 1}
    ample = S.score_deficit(base(years=DEF3, reserves=2e6, funds_unrestricted=2e6, pb_expenditure=1.05e6), c, R)
    thin = S.score_deficit(base(years=DEF3, reserves=50_000, pb_expenditure=1.05e6), c, R)
    assert ample.floors == [] and [b for b, _ in thin.floors] == ["Severe"]


def test_summary_does_not_repeat_floor_reason():
    out = S.score_charity(base(funds_unrestricted=-20_000), CFG)
    assert out["summary"].count("Unrestricted funds are negative") == 1 and "(£20k)" in out["summary"]


def test_nil_reserves_with_unrestricted_funds_not_severe():
    r = S.score_deficit(base(years=DEF3, reserves=0, funds_unrestricted=3_000_000, pb_expenditure=1.05e6), D_ALL, R)
    assert [b for b, _ in r.floors] == ["High"]


def test_floors_can_be_disabled():
    r = S.score_deficit(base(years=DEF3, reserves=100_000, pb_expenditure=1.05e6), {**D, "enable_floors": False}, R)
    assert r.floors == [] and r.score >= D["streak_score"]["3"]


def test_deficit_no_data():
    assert S.score_deficit(base(years=None), D, R).score is None


# ------------------------------------------------------------------ 2. reserves
def test_reserve_months_curve():
    r = S.score_reserves(base(reserves=75_000, pb_expenditure=900_000), R)  # 1.0 month
    assert r.score == pytest.approx(70) and "1.0 months" in r.reasons[0]


def test_reserves_capped_at_unrestricted():
    r = S.score_reserves(base(reserves=900_000, funds_unrestricted=75_000, pb_expenditure=900_000), R)
    assert r.score == pytest.approx(70) and "capped" in r.reasons[0]


def test_negative_unrestricted_is_severe():
    r = S.score_reserves(base(funds_unrestricted=-1), R)
    assert r.score == 100 and r.floors[0][0] == "Severe"


def test_nil_reserves():
    assert S.score_reserves(base(reserves=0, funds_unrestricted=50_000), R).score == 75
    assert S.score_reserves(base(reserves=0, funds_unrestricted=0), R).score == 100


def test_thin_reserves_floor():
    f = base(reserves=50_000, pb_expenditure=900_000)  # 0.7 months
    assert S.score_reserves(f, R).floors[0][0] == "High"            # live config: on at 1 month
    assert S.score_reserves(f, {**R, "thin_floor_max_months": 0}).floors == []
    assert S.score_reserves(base(reserves=100_000, pb_expenditure=900_000), R).floors == []  # 1.3 months


def test_live_streak_rules():
    thin = S.score_deficit(base(years=DEF3, reserves=50_000, pb_expenditure=1.05e6), D, R)       # 0.6 months
    mid = S.score_deficit(base(years=DEF3, reserves=120_000, pb_expenditure=1.05e6), D, R)       # 1.4 months, no mitigation
    two = S.score_deficit(base(years=yrs((1e6, 1.05e6), (1e6, 1.05e6), (1, 0)), reserves=50_000, pb_expenditure=1.05e6), D, R)
    assert [b for b, _ in thin.floors] == ["Severe"] and mid.floors == [] and two.floors == []
    assert mid.score >= D["streak_score"]["3"]  # streak still raises the factor score


def test_reserves_missing():
    assert S.score_reserves(base(reserves=None), R).score is None


# ------------------------------------------------------------------ 3. filings
@pytest.mark.parametrize("status,score,floor", [("Submission Double Default", 100, True), ("Submission Overdue", 75, True),
                                                 ("Submission Received Late", 35, False), ("Submission Received", 0, False),
                                                 ("Suppressed", 0, False)])
def test_filing_status(status, score, floor):
    r = S.score_filings(base(reporting_status=status), CFG["filings"])
    assert r.score == score and bool(r.floors) == floor


def test_late_history_takes_max():
    r = S.score_filings(base(late_count=2), CFG["filings"])
    assert r.score == 40 and "2 of the last 5" in r.reasons[0]


def test_point_in_time_status_reconstructed():
    f = base(reporting_status=None, point_in_time=True, pit_overdue=True, pit_double_default=False)
    assert S.score_filings(f, CFG["filings"]).score == 75


# ------------------------------------------------------------------ 4. regulatory
def test_insolvent_severe():
    r = S.score_regulatory(base(insolvent=True), CFG["regulatory"])
    assert r.score == 100 and r.floors == [("Severe", "Marked insolvent on the register")]


def test_suppressed_scored_here():
    assert S.score_regulatory(base(reporting_status="Suppressed"), CFG["regulatory"]).score == 50


def test_inquiry_recency():
    rec = S.score_regulatory(base(reports=[{"name": "STATEMENT OF INQUIRY", "published": dt.date(2025, 6, 1)}]), CFG["regulatory"])
    old = S.score_regulatory(base(reports=[{"name": "STATEMENT OF INQUIRY", "published": dt.date(2019, 6, 1)}]), CFG["regulatory"])
    assert rec.score == 80 and rec.floors[0][0] == "High" and old.score == 40 and not old.floors


def test_qualified_accounts():
    assert S.score_regulatory(base(years=yrs((1, 1), (1, 1), qualified=(0,))), CFG["regulatory"]).score == 40
    assert S.score_regulatory(base(years=yrs((1, 1), (1, 1), qualified=(1,))), CFG["regulatory"]).score == 20


def test_regulatory_clean():
    assert S.score_regulatory(base(), CFG["regulatory"]).score == 0


# ------------------------------------------------------------------ 5. trustees
def test_trustee_rule_board_size_and_resignations():
    T = CFG["trustees"]
    since = dt.date(2026, 11, 29)
    sc = lambda **k: S.score_trustees(base(trustee_tracking_since=since, **k), T)
    assert sc(n_trustees=8, trustees_resigned_12m=0).score == 0
    assert sc(n_trustees=5, trustees_resigned_12m=0).score == T["small_board_score"]          # 5 or fewer
    assert sc(n_trustees=6, trustees_resigned_12m=1).score == 0                               # one resignation is not enough
    assert sc(n_trustees=8, trustees_resigned_12m=2).score == T["resignations_score"]
    both = sc(n_trustees=4, trustees_resigned_12m=3)
    assert both.score == T["both_score"] and "3 trustees resigned" in both.reasons[0] and "Board of 4" in both.reasons[1]
    assert sc(n_trustees=0).score == T["none_listed_score"]


def test_trustee_resignations_unknown_before_history():
    r = S.score_trustees(base(n_trustees=9, trustees_resigned_12m=None, trustee_tracking_since=None), CFG["trustees"])
    assert r.score == 0 and any("not yet measurable" in x for x in r.reasons)


def test_trustees_skipped_point_in_time():
    assert S.score_trustees(base(point_in_time=True), CFG["trustees"]).score is None


# ------------------------------------------------------------------ 6/7. income, extras
def test_income_decline_persistent():
    c = CFG["income_decline"]
    r = S.score_income_decline(base(years=yrs((600e3, 1), (800e3, 1), (900e3, 1), (1e6, 1))), c)
    expected = min(100, max(S.interp(c["yoy_fall_curve"], 25), S.interp(c["trend_fall_curve"], 40)) + 15)
    assert r.score == pytest.approx(expected) and "persistent" in r.reasons[-1]


def test_income_growth_zero():
    assert S.score_income_decline(base(), CFG["income_decline"]).score == 0


def test_cost_growth():
    r = S.score_cost_growth(base(years=yrs((1e6, 1.5e6), (1, 1), (1, 1), (1e6, 1e6))), CFG["cost_growth"])
    assert r.score == pytest.approx(70)


def test_liquidity():
    assert S.score_liquidity(base(assets_cash=50_000), CFG["liquidity"]).score == pytest.approx(60)
    assert S.score_liquidity(base(creditors_1yr=0), CFG["liquidity"]).score is None


def test_govt_dependency():
    assert S.score_govt_dependency(base(govt_income=950_000), CFG["govt_dependency"]).score == pytest.approx(65)
    assert S.score_govt_dependency(base(govt_income=500_000), CFG["govt_dependency"]).score == 0


def test_pension_flag_scored_but_zero_weight():
    assert S.score_pension(base(db_pension=-200_000), CFG["pension"]).score == pytest.approx(50)
    out = S.score_charity(base(db_pension=-200_000), CFG)
    assert out["score_pension"] == 50 and CFG["weights"]["pension"] == 0


# ------------------------------------------------------------------ overall
def test_healthy_charity_low():
    out = S.score_charity(base(), CFG)
    assert out["band"] == "Low" and out["band_floor_reason"] is None


def test_floor_raises_band_with_reason_first():
    out = S.score_charity(base(reports=[{"name": "INTERIM MANAGER", "published": dt.date(2026, 1, 1)}]), CFG)
    assert out["band"] == "Severe" and out["overall_score"] >= CFG["bands"]["floor_score"]["Severe"]
    assert out["summary"].startswith("Band raised to Severe: Interim Manager")


def test_floored_score_stays_in_band_and_orders_by_weighted():
    b = CFG["bands"]
    sev = [S.floored_score(w, "Severe", CFG) for w in (0, 20, 49.9)]
    hi = [S.floored_score(w, "High", CFG) for w in (0, 20, 34.9)]
    assert sev == sorted(sev) and sev[0] == b["floor_score"]["Severe"] and all(b["severe"] <= x <= 100 for x in sev)
    assert hi == sorted(hi) and hi[0] == b["floor_score"]["High"] and all(b["high"] <= x < b["severe"] for x in hi)


def test_floored_charities_no_longer_tie():
    im = [{"name": "INTERIM MANAGER", "published": dt.date(2026, 1, 1)}]   # Severe band rule, not the Insolvent category
    a = S.score_charity(base(reports=im), CFG)
    worse = S.score_charity(base(reports=im, reserves=10_000, funds_unrestricted=10_000, assets_cash=10_000,
                                 years=yrs((600e3, 900e3), (1e6, 900e3), (1e6, 900e3), (1e6, 900e3))), CFG)
    assert a["band"] == worse["band"] == "Severe" and worse["overall_score"] > a["overall_score"]


def test_missing_factors_reweighted_and_listed():
    out = S.score_charity(base(reserves=None, assets_cash=None), CFG)
    assert {"reserves", "liquidity"} <= set(out["missing_factors"]) and out["score_reserves"] is None


def test_band_boundaries():
    b = CFG["bands"]
    assert [S.band_for(x, CFG) for x in (b["moderate"] - .1, b["moderate"], b["high"], b["severe"])] == \
           ["Low", "Moderate", "High", "Severe"]


# ------------------------------------------------------------------ display figures
def test_key_metrics_match_scoring_inputs():
    f = base(years=yrs((800_000, 1_000_000), (1_000_000, 1_100_000), (1e6, 0.9e6), (1_000_000, 900_000)),
             reserves=900_000, funds_unrestricted=150_000, pb_expenditure=1_000_000, assets_cash=50_000, creditors_1yr=100_000,
             govt_income=400_000, pa_income=800_000, late_count=2)
    m = S.key_metrics(f, CFG)
    assert m["surplus"] == -200_000 and m["surplus_pct"] == pytest.approx(-25)
    assert m["deficit_streak"] == 2 and m["years_available"] == 4
    assert m["income_change_1y_pct"] == pytest.approx(-20) and m["income_change_3y_pct"] == pytest.approx(-20)
    assert m["reserves_capped"] and m["free_reserves_used"] == 150_000
    assert m["reserve_months"] == pytest.approx(S.reserve_months(f, R)) == pytest.approx(1.8)
    assert m["cash_cover"] == pytest.approx(0.5) and m["govt_share_pct"] == pytest.approx(50) and m["late_returns"] == 2


def test_key_metrics_tolerate_missing_data():
    m = S.key_metrics(base(years=None, reserves=None, assets_cash=None, govt_income=None), CFG)
    assert m["surplus"] is None and m["reserve_months"] is None and m["cash_cover"] is None and m["deficit_streak"] == 0


def test_contributions_sum_to_weighted_score():
    out = S.score_charity(base(reserves=50_000, pb_expenditure=900_000, late_count=2), CFG)
    c = S.contributions(out, CFG)
    assert sum(c.values()) == pytest.approx(out["weighted_score"], abs=0.1)
    assert "pension" not in c  # weight 0: shown as a flag, never contributes


def test_contributions_treat_nan_as_missing():
    # Real rows come from pandas, where a factor without data is NaN, not None.
    out = S.score_charity(base(years=yrs((1e6, 0.9e6), (1e6, 0.9e6))), CFG)   # cost_growth has no data
    assert out["score_cost_growth"] is None
    row = {**out, "score_cost_growth": float("nan")}
    c = S.contributions(row, CFG)
    assert "cost_growth" not in c and sum(c.values()) == pytest.approx(out["weighted_score"], abs=0.1)


# ------------------------------------------------------------------ audit fixes (2026.11-s4)
def test_status_floors():
    F = CFG["filings"]
    assert S.score_filings(base(reporting_status="Submission Overdue"), F).floors[0][0] == "High"
    assert S.score_filings(base(reporting_status="Submission Double Default"), F).floors[0][0] == "Severe"
    assert S.score_charity(base(reporting_status="Submission Overdue"), CFG)["band"] == "High"


def test_band_taken_from_displayed_score():
    # Whatever the weighted average, the band must agree with the 1-decimal score shown.
    for k in range(400):
        f = base(reserves=1000 * k, pb_expenditure=900_000, late_count=k % 4)
        out = S.score_charity(f, CFG)
        if out["band_floor_reason"] is None:
            assert out["band"] == S.band_for(out["overall_score"], CFG)


def test_zero_unrestricted_with_missing_fund_split_uses_total_funds():
    f = base(reserves=600_000, funds_unrestricted=0, funds_total=800_000, funds_restricted=0, funds_endowment=0,
             pb_expenditure=900_000)
    assert S.fund_split_missing(f)
    r, capped = S.free_reserves(f, R)
    assert r == 600_000 and not capped                   # declared figure kept (below total funds)


def test_zero_unrestricted_with_complete_split_is_a_conflict():
    f = base(reserves=600_000, funds_unrestricted=0, funds_total=800_000, funds_restricted=800_000, funds_endowment=0,
             pb_expenditure=900_000)
    assert not S.fund_split_missing(f)
    r, capped = S.free_reserves(f, R)
    assert r == 0 and capped
    assert "conflicts with the balance sheet" in S.score_reserves(f, R).reasons[0]


# ------------------------------------------------------------------ Insolvent category (2026.12-s5)
NOTE = "The Charity Commission register shows this charity as insolvent or in administration."


def test_insolvent_flag_gives_category_and_100():
    for flags in ({"insolvent": True}, {"in_administration": True}, {"insolvent": True, "in_administration": True}):
        out = S.score_charity(base(**flags), CFG)
        assert out["band"] == "Insolvent" and out["overall_score"] == 100.0
        assert out["summary"].startswith(NOTE) and out["band_floor_reason"] == NOTE
        assert ".;" not in out["summary"] and ";;" not in out["summary"]


def test_non_insolvent_never_reaches_100():
    worst = base(years=yrs(*[(1e6, 3e6)] * 4), reserves=0, funds_unrestricted=-5e6, assets_cash=0, creditors_1yr=1e6,
                 reporting_status="Submission Double Default", late_count=5, n_trustees=0, govt_income=1e6,
                 reports=[{"name": "INTERIM MANAGER", "published": dt.date(2026, 1, 1)}])
    out = S.score_charity(worst, CFG)
    assert out["band"] == "Severe" and out["overall_score"] <= 99.9


def test_insolvent_is_top_band():
    assert S.BANDS[-1] == "Insolvent"
