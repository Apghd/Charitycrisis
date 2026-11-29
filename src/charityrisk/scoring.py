"""Pure scoring functions. Input: one charity's features as a dict. No I/O.

Each factor returns a FactorResult with a 0-100 score (or None when the data
needed is missing), plain-English reasons, and optional band floors.
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field
from typing import Any, Callable

BAND_ORDER = ["Low", "Moderate", "High", "Severe"]


@dataclass
class FactorResult:
    score: float | None
    reasons: list[str] = field(default_factory=list)
    floors: list[tuple[str, str]] = field(default_factory=list)  # (band, reason)


# ------------------------------------------------------------------ helpers
def _v(x: Any) -> Any:
    """Normalise pandas/numpy missing values to None."""
    if x is None:
        return None
    try:
        if isinstance(x, float) and math.isnan(x):
            return None
    except TypeError:
        pass
    if hasattr(x, "tolist") and getattr(x, "ndim", 0) >= 1:  # numpy array -> list
        return x.tolist()
    if hasattr(x, "item") and not isinstance(x, (list, tuple, dict)):
        try:
            x = x.item()
        except (ValueError, AttributeError):
            pass
    if str(x) in ("NaT", "nan", "<NA>"):
        return None
    return x


def interp(curve: list[list[float]], x: float) -> float:
    """Piecewise-linear interpolation through [x, y] points, clamped at the ends."""
    pts = sorted(curve)
    if x <= pts[0][0]:
        return float(pts[0][1])
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x <= x1:
            return float(y0 + (y1 - y0) * (x - x0) / (x1 - x0)) if x1 != x0 else float(y1)
    return float(pts[-1][1])


def step_score(table: dict, n: int) -> float:
    """Score from a {threshold: score} table: the highest threshold <= n."""
    best = 0.0
    for k, s in table.items():
        if n >= int(k):
            best = max(best, float(s))
    return best


def money(x: float | None) -> str:
    if x is None:
        return "n/a"
    sign = "-" if x < 0 else ""
    x = abs(x)
    if x >= 1e6:
        return f"{sign}£{x / 1e6:.1f}m"
    if x >= 1e3:
        return f"{sign}£{x / 1e3:.0f}k"
    return f"{sign}£{x:.0f}"


def years_list(f: dict) -> list[dict]:
    ys = _v(f.get("years"))
    if ys is None:
        return []
    out = []
    for y in list(ys):
        y = dict(y)
        if _v(y.get("income")) is None:
            continue
        out.append({k: _v(v) for k, v in y.items()})
    return out


def reserve_months(f: dict) -> float | None:
    r, e = _v(f.get("reserves")), _v(f.get("pb_expenditure"))
    if r is None or e is None or e <= 0:
        return None
    return r / e * 12


def deficit_streak(years: list[dict]) -> int:
    n = 0
    for y in years:
        if y["expenditure"] is not None and y["expenditure"] > y["income"]:
            n += 1
        else:
            break
    return n


# ------------------------------------------------------------- 1. Deficits
def score_deficit(f: dict, c: dict) -> FactorResult:
    ys = years_list(f)
    if not ys or ys[0]["expenditure"] is None or ys[0]["income"] <= 0:
        return FactorResult(None, ["No usable income/expenditure for latest year"])
    y0 = ys[0]
    deficit = y0["expenditure"] - y0["income"]
    pct = deficit / y0["income"] * 100
    streak = deficit_streak(ys)
    res = FactorResult(0.0)
    if deficit <= 0:
        res.reasons.append(f"Surplus of {money(-deficit)} ({-pct:.0f}% of income) in latest year")
        return res
    score = interp(c["curve"], pct)
    res.reasons.append(f"Deficit of {money(deficit)} ({pct:.0f}% of income) in latest year")
    if streak >= 2:
        score = max(score, step_score(c["streak_score"], streak))
        res.reasons.append(f"Deficit in each of the last {streak} years"
                           + (" (all years available)" if streak == len(ys) else ""))
    rm = reserve_months(f)
    reserves = _v(f.get("reserves"))
    if reserves is not None and deficit > 0 and reserves / deficit >= c["mitigation_cover_years"]:
        score *= c["mitigation_multiplier"]
        res.reasons.append(f"Mitigated: reserves cover {reserves / deficit:.1f} years of this deficit")
    res.score = score
    # Conditional band floors
    if not c.get("enable_floors", True):
        return res
    cum = sum(y["expenditure"] - y["income"] for y in ys[:streak]) if streak else 0
    cum_pct = cum / y0["income"] * 100
    u = _v(f.get("funds_unrestricted"))
    rm_floor = rm
    if c.get("nil_reserves_unknown_for_floors") and reserves == 0 and u is not None and u > 0:
        rm_floor = None  # ambiguous nil: don't treat as 0 months
    big = cum_pct >= c["high_floor_min_cum_deficit_pct"]
    if streak >= c["severe_floor_streak"]:
        if rm_floor is not None and rm_floor < c["severe_floor_max_reserve_months"]:
            res.floors.append(("Severe", f"{streak} consecutive deficits with reserves of {rm_floor:.1f} months"))
        elif rm_floor is None or rm_floor < c["high_floor_streak3_max_reserve_months"] or big:
            why = ("reserves not reliably reported" if rm_floor is None
                   else f"reserves of {rm_floor:.1f} months" if rm_floor < c["high_floor_streak3_max_reserve_months"]
                   else f"cumulative deficits of {cum_pct:.0f}% of income")
            res.floors.append(("High", f"{streak} consecutive deficits with {why}"))
        else:
            res.reasons.append(f"No band floor: reserves of {rm_floor:.1f} months absorb the deficits")
    elif streak >= c["high_floor_streak"]:
        thin = rm_floor is not None and rm_floor < c["high_floor_max_reserve_months"]
        if thin or big:
            why = f"reserves of {rm_floor:.1f} months" if thin else f"cumulative deficits of {cum_pct:.0f}% of income"
            res.floors.append(("High", f"{streak} consecutive deficits with {why}"))
    return res


# ------------------------------------------------------------- 2. Reserves
def score_reserves(f: dict, c: dict) -> FactorResult:
    r, u, e = _v(f.get("reserves")), _v(f.get("funds_unrestricted")), _v(f.get("pb_expenditure"))
    if u is not None and u < 0:
        res = FactorResult(float(c["negative_unrestricted_score"]),
                           [f"Negative unrestricted funds ({money(u)})"])
        if c.get("severe_floor_on_negative"):
            res.floors.append(("Severe", f"Negative unrestricted funds ({money(u)})"))
        return res
    if r is None or e is None or e <= 0:
        return FactorResult(None, ["Reserves or expenditure not reported in Part B"])
    if r == 0:
        if u is None or u <= 0:
            return FactorResult(float(c["nil_and_no_unrestricted_score"]),
                                ["Reserves reported as nil and no unrestricted funds"])
        return FactorResult(float(c["nil_reserves_score"]),
                            [f"Reserves reported as nil (unrestricted funds {money(u)}; may include designated/fixed assets)"])
    m = r / e * 12
    return FactorResult(interp(c["curve_months"], m), [f"Reserves {m:.1f} months of expenditure ({money(r)})"])


# ------------------------------------------------------------- 3. Filings
def score_filings(f: dict, c: dict) -> FactorResult:
    status = _v(f.get("reporting_status"))
    late = _v(f.get("late_count"))
    if status is None and _v(f.get("point_in_time")):
        # Reconstruct status from due/received dates.
        if _v(f.get("pit_double_default")):
            status = "Submission Double Default"
        elif _v(f.get("pit_overdue")):
            status = "Submission Overdue"
        elif _v(f.get("pit_latest_late")):
            status = "Submission Received Late"
    if status is None and late is None:
        return FactorResult(None, ["No filing history"])
    res = FactorResult(0.0)
    s_status = float(c["status_score"].get(status, 0)) if status else 0.0
    if status in c["status_score"]:
        label = {"Submission Double Default": "Double default: two consecutive annual returns missing",
                 "Submission Overdue": "Annual return currently overdue",
                 "Submission Received Late": "Latest annual return received late"}.get(status, status)
        res.reasons.append(label)
    elif status == "Suppressed":
        res.reasons.append("Reporting suppressed by the Commission (scored under regulatory)")
    s_hist = 0.0
    if late:
        s_hist = step_score(c["late_count_score"], int(late))
        res.reasons.append(f"{int(late)} of last {int(_v(f.get('cycles_seen')) or late)} annual returns late or missing")
    res.score = max(s_status, s_hist)
    if not res.reasons:
        res.reasons.append("Filings up to date")
    if status == "Submission Double Default" and c.get("high_floor_on_double_default"):
        res.floors.append(("High", "Double default on annual returns"))
    return res


# ---------------------------------------------------------- 4. Regulatory
def score_regulatory(f: dict, c: dict) -> FactorResult:
    as_of = _v(f.get("as_of"))
    parts: list[tuple[float, str]] = []
    if _v(f.get("insolvent")):
        parts.append((c["insolvent_score"], "Marked insolvent on the register"))
    if _v(f.get("in_administration")):
        parts.append((c["administration_score"], "Marked in administration on the register"))
    if _v(f.get("cio_dissolution_notice")) or _v(f.get("cio_is_dissolved")):
        parts.append((c["cio_dissolution_notice_score"], "CIO dissolution notice/dissolved"))
    if _v(f.get("reporting_status")) == "Suppressed":
        parts.append((c["suppressed_reporting_score"], "Reporting suppressed by the Commission"))
    ys = years_list(f)
    if ys and ys[0].get("qualified"):
        parts.append((c["qualified_accounts_score"], "Latest accounts qualified by auditor/examiner"))
    elif any(y.get("qualified") for y in ys[1:]):
        parts.append((c["qualified_accounts_older_score"], "Qualified accounts in an earlier year"))
    reps = _v(f.get("reports"))
    for rep in list(reps) if reps is not None else []:
        rep = dict(rep)
        name, pub = rep.get("name"), _v(rep.get("published"))
        base = float(c["report_score"].get(name, 0))
        if not base:
            continue
        recent = True
        if as_of and pub:
            age = (as_of - pub).days / 365.25 if isinstance(pub, dt.date) else 0
            recent = age <= c["report_lookback_years"]
        sc = base if recent else base * c["older_report_multiplier"]
        parts.append((sc, f"{name.title()} published {pub.isoformat() if pub else ''}".strip()))
    snapshot_known = not _v(f.get("point_in_time"))
    if not parts:
        return FactorResult(0.0, ["No regulatory flags in the register extract"
                                  + ("" if snapshot_known else " (historical flags not available)")])
    score = max(p[0] for p in parts)
    res = FactorResult(float(score), [p[1] for p in sorted(parts, key=lambda p: -p[0])])
    if score >= c["severe_floor_min_score"]:
        res.floors.append(("Severe", res.reasons[0]))
    elif score >= c["high_floor_min_score"]:
        res.floors.append(("High", res.reasons[0]))
    return res


# ------------------------------------------------------------ 5. Trustees
def score_trustees(f: dict, c: dict) -> FactorResult:
    n = _v(f.get("n_trustees"))
    if _v(f.get("point_in_time")):
        return FactorResult(None, ["Trustee history not available point-in-time"])
    if n is None or n == 0:
        return FactorResult(float(c["none_listed_score"]), ["No trustees listed on the register"])
    n = int(n)
    parts = []
    if n < c["min_trustees"]:
        if _v(f.get("has_corporate_trustee")):
            parts.append((c["corporate_trustee_under_min_score"], f"Only {n} trustee(s), including a corporate trustee"))
        else:
            parts.append((c["under_min_score"], f"Only {n} trustee(s) (fewer than {c['min_trustees']})"))
    recent = int(_v(f.get("n_recent")) or 0)
    share = recent / n
    if n >= c["turnover_min_board"] and recent:
        s = interp(c["turnover_curve"], share)
        parts.append((s, f"{recent} of {n} trustees ({share:.0%}) appointed in last {c['turnover_window_months']} months"))
    if not parts:
        return FactorResult(0.0, [f"{n} trustees; {recent} appointed in last {c['turnover_window_months']} months"])
    return FactorResult(float(max(p[0] for p in parts)), [p[1] for p in sorted(parts, key=lambda p: -p[0])])


# ------------------------------------------------------ 6. Income decline
def score_income_decline(f: dict, c: dict) -> FactorResult:
    ys = years_list(f)
    if len(ys) < 2 or ys[1]["income"] <= 0:
        return FactorResult(None, ["Fewer than two years of income"])
    yoy = (ys[0]["income"] / ys[1]["income"] - 1) * 100
    s1 = interp(c["yoy_fall_curve"], -yoy)
    reasons = [f"Income {'down' if yoy < 0 else 'up'} {abs(yoy):.0f}% on prior year"]
    s3, trend = 0.0, None
    if len(ys) >= 4 and ys[3]["income"] > 0:
        trend = (ys[0]["income"] / ys[3]["income"] - 1) * 100
        s3 = interp(c["trend_fall_curve"], -trend)
        reasons.append(f"Income {'down' if trend < 0 else 'up'} {abs(trend):.0f}% over 3 years")
    score = max(s1, s3)
    t = c["persistent_threshold"]
    if trend is not None and yoy <= -t and trend <= -t:
        score = min(100.0, score + c["persistent_bonus"])
        reasons.append("Decline is persistent (both 1-year and 3-year)")
    return FactorResult(score, reasons)


# --------------------------------------------------- 7a. Cost growth
def score_cost_growth(f: dict, c: dict) -> FactorResult:
    ys = years_list(f)
    if len(ys) < 4 or not ys[3]["income"] or not ys[3]["expenditure"] or ys[0]["expenditure"] is None:
        return FactorResult(None, ["Fewer than four years of income/expenditure"])
    gi = (ys[0]["income"] / ys[3]["income"] - 1) * 100
    ge = (ys[0]["expenditure"] / ys[3]["expenditure"] - 1) * 100
    gap = ge - gi
    if c.get("only_if_latest_deficit") and ys[0]["expenditure"] <= ys[0]["income"]:
        return FactorResult(0.0, ["Spending growth not scored (latest year in surplus)"])
    s = interp(c["curve"], gap)
    return FactorResult(s, [f"Spending {'+' if ge >= 0 else ''}{ge:.0f}% vs income {'+' if gi >= 0 else ''}{gi:.0f}% over 3 years"])


# ------------------------------------------------------- 7b. Liquidity
def score_liquidity(f: dict, c: dict) -> FactorResult:
    cash, cred = _v(f.get("assets_cash")), _v(f.get("creditors_1yr"))
    if cash is None or cred is None or abs(cred) < c["min_creditors"]:
        return FactorResult(None, ["Cash or short-term creditors not reported"])
    ratio = cash / abs(cred)
    return FactorResult(interp(c["curve"], ratio),
                        [f"Cash covers {ratio:.2f}x creditors due within a year ({money(cash)} vs {money(abs(cred))})"])


# ---------------------------------------------- 7c. Government dependency
def score_govt_dependency(f: dict, c: dict) -> FactorResult:
    g, inc = _v(f.get("govt_income")), _v(f.get("pa_income"))
    if g is None or not inc or inc <= 0:
        return FactorResult(None, ["Government income not reported"])
    share = min(g / inc, 1.0)
    return FactorResult(interp(c["curve"], share), [f"Government contracts/grants {share:.0%} of income"])


# -------------------------------------------------------------- 7d. Pension
def score_pension(f: dict, c: dict) -> FactorResult:
    p, funds = _v(f.get("db_pension")), _v(f.get("funds_total"))
    if p is None:
        return FactorResult(None, ["Pension position not reported"])
    if p >= 0:
        return FactorResult(0.0, ["No defined-benefit pension deficit reported"])
    if not funds or funds <= 0:
        return FactorResult(100.0, [f"Defined-benefit pension deficit {money(-p)} with nil or negative total funds"])
    share = -p / funds
    return FactorResult(interp(c["curve"], share), [f"Defined-benefit pension deficit {money(-p)} ({share:.0%} of total funds)"])


FACTORS: dict[str, Callable[[dict, dict], FactorResult]] = {
    "deficit": score_deficit,
    "reserves": score_reserves,
    "filings": score_filings,
    "regulatory": score_regulatory,
    "income_decline": score_income_decline,
    "liquidity": score_liquidity,
    "cost_growth": score_cost_growth,
    "trustees": score_trustees,
    "govt_dependency": score_govt_dependency,
    "pension": score_pension,
}

FACTOR_LABELS = {
    "deficit": "Deficits", "reserves": "Reserves", "filings": "Late/missing filings",
    "regulatory": "Regulatory", "income_decline": "Income decline", "liquidity": "Liquidity",
    "cost_growth": "Spending vs income", "trustees": "Trustees",
    "govt_dependency": "Government dependency", "pension": "Pension deficit",
}


def band_for(score: float, cfg: dict) -> str:
    b = cfg["bands"]
    if score >= b["severe"]:
        return "Severe"
    if score >= b["high"]:
        return "High"
    if score >= b["moderate"]:
        return "Moderate"
    return "Low"


def score_charity(f: dict, cfg: dict) -> dict:
    weights = cfg["weights"]
    results = {name: fn(f, cfg[name]) for name, fn in FACTORS.items()}
    avail = {k: r for k, r in results.items() if r.score is not None and weights.get(k, 0) > 0}
    wsum = sum(weights[k] for k in avail)
    weighted = sum(weights[k] * r.score for k, r in avail.items()) / wsum if wsum else 0.0
    missing = [k for k, r in results.items() if r.score is None]

    floors = [fl for r in results.values() for fl in r.floors]
    overall, band = weighted, band_for(weighted, cfg)
    floor_reason = None
    if floors:
        top = max(floors, key=lambda fl: BAND_ORDER.index(fl[0]))
        if BAND_ORDER.index(top[0]) > BAND_ORDER.index(band):
            overall = max(overall, float(cfg["bands"]["floor_score"][top[0]]))
            band = top[0]
            floor_reason = f"Band raised to {top[0]}: {top[1]}"

    # Summary: biggest weighted contributors first, then the floor reason.
    contrib = sorted(avail.items(), key=lambda kv: -weights[kv[0]] * kv[1].score)
    summary_bits = [r.reasons[0] for k, r in contrib if r.score >= 40 and r.reasons][:3]
    if floor_reason:
        summary_bits.insert(0, floor_reason)
    if not summary_bits:
        summary_bits = ["No factor scored above moderate"]

    out = {
        "overall_score": round(overall, 1),
        "weighted_score": round(weighted, 1),
        "band": band,
        "band_floor_reason": floor_reason,
        "summary": "; ".join(summary_bits),
        "missing_factors": missing,
    }
    for k, r in results.items():
        out[f"score_{k}"] = None if r.score is None else round(r.score, 1)
        out[f"reasons_{k}"] = r.reasons
    return out
