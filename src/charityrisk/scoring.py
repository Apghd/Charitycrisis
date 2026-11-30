"""Pure scoring rules: one charity's features (a dict) -> factor scores, reasons, band.

Each factor returns FactorResult(score 0-100 or None if no data, plain-English reasons,
band floors). No I/O here, so every rule is unit-tested in tests/test_scoring.py.
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass, field
from typing import Any, Callable

BANDS = ["Low", "Moderate", "High", "Severe", "Insolvent"]


@dataclass
class FactorResult:
    score: float | None
    reasons: list[str] = field(default_factory=list)
    floors: list[tuple[str, str]] = field(default_factory=list)  # (band, reason)


# ----------------------------------------------------------------- helpers
def val(x: Any) -> Any:
    """Normalise pandas/numpy values: missing -> None, arrays -> lists, numpy scalars -> python."""
    if x is None:
        return None
    if hasattr(x, "tolist") and getattr(x, "ndim", 0) >= 1:
        return x.tolist()
    if isinstance(x, float) and math.isnan(x):
        return None
    if str(x) in ("NaT", "nan", "<NA>"):
        return None
    if hasattr(x, "item") and not isinstance(x, (list, dict, str)):
        try:
            return x.item()
        except (ValueError, AttributeError):
            return x
    return x


def interp(curve, x: float) -> float:
    pts = sorted(curve)
    if x <= pts[0][0]:
        return float(pts[0][1])
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x <= x1:
            return float(y1 if x1 == x0 else y0 + (y1 - y0) * (x - x0) / (x1 - x0))
    return float(pts[-1][1])


def step(table: dict, n: int) -> float:
    return max([float(s) for k, s in table.items() if n >= int(k)], default=0.0)


def money(x: float | None) -> str:
    """Accounting style: negatives in brackets, e.g. (£1.2m). Units chosen AFTER rounding, so
    £999,600 shows as £1.0m, never £1000k."""
    if x is None:
        return "n/a"
    a = abs(x)
    if round(a / 1e6, 1) >= 1000:
        s = f"£{a / 1e9:.2f}bn"
    elif round(a / 1e3) >= 1000:
        s = f"£{a / 1e6:.1f}m"
    elif round(a) >= 1000:
        s = f"£{a / 1e3:.0f}k"
    else:
        s = f"£{a:.0f}"
    return f"({s})" if x < 0 and round(a) > 0 else s


def years(f: dict) -> list[dict]:
    out = []
    for y in val(f.get("years")) or []:
        y = {k: val(v) for k, v in dict(y).items()}
        if y.get("income") is not None:
            out.append(y)
    return out


def fund_split_missing(f: dict) -> bool:
    """True when unrestricted funds are reported as 0 but the fund split is evidently not filled in:
    restricted + endowment funds don't account for total funds (or the whole split is blank)."""
    u, tot = val(f.get("funds_unrestricted")), val(f.get("funds_total"))
    if u != 0 or not tot or tot <= 0:
        return False
    other = (val(f.get("funds_restricted")) or 0) + (val(f.get("funds_endowment")) or 0)
    return other < 0.99 * tot


def free_reserves(f: dict, cfg_reserves: dict) -> tuple[float | None, bool]:
    """(reserves used for scoring, capped?). Declared free reserves cannot exceed unrestricted funds
    (Commission definition), so they are capped there. Exception: where unrestricted funds are 0
    only because the fund split was not filled in, the cap is total funds instead."""
    r, u = val(f.get("reserves")), val(f.get("funds_unrestricted"))
    if r is None:
        return None, False
    if not cfg_reserves.get("cap_at_unrestricted") or u is None:
        return r, False
    limit = (val(f.get("funds_total")) or 0) if fund_split_missing(f) else max(u, 0.0)
    if r > limit:
        return max(limit, 0.0), True
    return r, False


def reserve_months(f: dict, cfg_reserves: dict) -> float | None:
    r, _ = free_reserves(f, cfg_reserves)
    e = val(f.get("pb_expenditure"))
    if r is None or not e or e <= 0:
        return None
    return r / e * 12


def streak(ys: list[dict]) -> int:
    n = 0
    for y in ys:
        if y.get("expenditure") is not None and y["expenditure"] > y["income"]:
            n += 1
        else:
            break
    return n


# ----------------------------------------------------------------- 1. deficits
def score_deficit(f: dict, c: dict, cr: dict) -> FactorResult:
    ys = years(f)
    if not ys or ys[0].get("expenditure") is None or ys[0]["income"] <= 0:
        return FactorResult(None, ["No usable income/expenditure for the latest year"])
    y0 = ys[0]
    deficit = y0["expenditure"] - y0["income"]
    pct = deficit / y0["income"] * 100
    if deficit <= 0:
        return FactorResult(0.0, [f"Surplus of {money(-deficit)} ({-pct:.0f}% of income) in latest year"])
    n = streak(ys)
    res = FactorResult(interp(c["curve"], pct), [f"Deficit of {money(deficit)} ({pct:.0f}% of income) in latest year"])
    if n >= 2:
        res.score = max(res.score, step(c["streak_score"], n))
        res.reasons.append(f"Deficit in each of the last {n} years" + (" (all years available)" if n == len(ys) else ""))
    r, _ = free_reserves(f, cr)
    if r is not None and r / deficit >= c["mitigation_cover_years"]:
        res.score *= c["mitigation_multiplier"]
        res.reasons.append(f"Mitigated: free reserves cover {r / deficit:.1f} years of this deficit")
    if not c.get("enable_floors", True) or n < c["high_floor_streak"]:
        return res
    rm = reserve_months(f, cr)
    u = val(f.get("funds_unrestricted"))
    if val(f.get("reserves")) == 0 and u is not None and u > 0:
        rm = None  # nil reserves with positive unrestricted funds: likely unfilled, treat as unknown
    cum_pct = sum(y["expenditure"] - y["income"] for y in ys[:n]) / y0["income"] * 100
    if n >= c["severe_floor_streak"] and rm is not None and rm < c["severe_floor_max_reserve_months"]:
        res.floors.append(("Severe", f"{n} consecutive deficits with free reserves of {rm:.1f} months"))
        return res
    if not c.get("streak_high_floors", True):
        return res
    if n >= c["severe_floor_streak"]:
        res.floors.append(("High", f"{n} consecutive deficits"))
    elif (rm is not None and rm < c["high_floor_max_reserve_months"]) or cum_pct >= c["high_floor_min_cum_deficit_pct"]:
        why = f"free reserves of {rm:.1f} months" if rm is not None and rm < c["high_floor_max_reserve_months"] \
            else f"cumulative deficits of {cum_pct:.0f}% of income"
        res.floors.append(("High", f"{n} consecutive deficits with {why}"))
    return res


# ----------------------------------------------------------------- 2. reserves
def score_reserves(f: dict, c: dict) -> FactorResult:
    u, e, raw = val(f.get("funds_unrestricted")), val(f.get("pb_expenditure")), val(f.get("reserves"))
    if u is not None and u < 0:
        return FactorResult(float(c["negative_unrestricted_score"]), [f"Unrestricted funds are negative: {money(u)}"],
                            [(c["negative_unrestricted_floor"], f"Unrestricted funds are negative: {money(u)}")])
    if raw is None or not e or e <= 0:
        return FactorResult(None, ["Free reserves or expenditure not reported in Part B"])
    if raw == 0:
        if u is None or u <= 0:
            return FactorResult(float(c["nil_and_no_unrestricted_score"]), ["Free reserves nil and no unrestricted funds"])
        return FactorResult(float(c["nil_reserves_score"]),
                            [f"Free reserves reported as nil (unrestricted funds {money(u)}, which may be designated or fixed assets)"])
    r, capped = free_reserves(f, c)
    m = r / e * 12
    reason = f"Free reserves {m:.1f} months of expenditure ({money(r)})"
    if capped and fund_split_missing(f):
        reason += f"; declared {money(raw)} capped at total funds (fund split not filled in)"
    elif capped and u == 0:
        reason += f"; declared {money(raw)} conflicts with the balance sheet, which shows no unrestricted funds"
    elif capped:
        reason += f"; declared {money(raw)} capped at unrestricted funds"
    res = FactorResult(interp(c["curve_months"], m), [reason])
    if c.get("thin_floor_max_months", 0) and m < c["thin_floor_max_months"]:
        res.floors.append((c["thin_floor_band"], f"Free reserves of only {m:.1f} months"))
    return res


# ----------------------------------------------------------------- 3. filings
STATUS_TEXT = {"Submission Double Default": "Double default: annual returns missing for two consecutive years",
               "Submission Overdue": "Annual return currently overdue",
               "Submission Received Late": "Latest annual return received late"}


def score_filings(f: dict, c: dict) -> FactorResult:
    status, late = val(f.get("reporting_status")), val(f.get("late_count"))
    if status is None and val(f.get("point_in_time")):
        status = ("Submission Double Default" if val(f.get("pit_double_default")) else
                  "Submission Overdue" if val(f.get("pit_overdue")) else
                  "Submission Received Late" if val(f.get("pit_latest_late")) else None)
    if status is None and late is None:
        return FactorResult(None, ["No filing history"])
    res = FactorResult(float(c["status_score"].get(status, 0)) if status else 0.0)
    if status in STATUS_TEXT:
        res.reasons.append(STATUS_TEXT[status])
    elif status == "Suppressed":
        res.reasons.append("Reporting suppressed by the Commission (scored under Regulatory)")
    if late:
        res.score = max(res.score, step(c["late_count_score"], int(late)))
        res.reasons.append(f"{int(late)} of the last {int(val(f.get('cycles_seen')) or late)} annual returns late or missing")
    if not res.reasons:
        res.reasons.append("Filings up to date")
    floor = c.get("status_floor", {}).get(status)
    if floor:
        res.floors.append((floor, STATUS_TEXT.get(status, status)))
    return res


# ----------------------------------------------------------------- 4. regulatory
def score_regulatory(f: dict, c: dict) -> FactorResult:
    parts = []
    if val(f.get("insolvent")):
        parts.append((c["insolvent_score"], "Marked insolvent on the register"))
    if val(f.get("in_administration")):
        parts.append((c["administration_score"], "Marked in administration on the register"))
    if val(f.get("cio_is_dissolved")):
        parts.append((c["cio_dissolution_score"], "CIO dissolution notice issued"))
    if val(f.get("reporting_status")) == "Suppressed":
        parts.append((c["suppressed_reporting_score"], "Reporting suppressed by the Commission"))
    ys = years(f)
    if ys and ys[0].get("qualified"):
        parts.append((c["qualified_latest_score"], "Latest accounts carry a qualified opinion"))
    elif any(y.get("qualified") for y in ys[1:]):
        parts.append((c["qualified_earlier_score"], "Qualified accounts in an earlier year"))
    as_of = val(f.get("as_of"))
    for rep in val(f.get("reports")) or []:
        rep = dict(rep)
        name, pub = rep.get("name"), val(rep.get("published"))
        base = float(c["report_score"].get(name, 0))
        if not base:
            continue
        old = bool(as_of and isinstance(pub, dt.date) and (as_of - pub).days / 365.25 > c["report_lookback_years"])
        parts.append((base * (c["older_report_multiplier"] if old else 1), f"{name.title()} published {pub}"))
    if not parts:
        tail = "" if not val(f.get("point_in_time")) else " (current-only flags not available historically)"
        return FactorResult(0.0, ["No regulatory flags in the register extract" + tail])
    parts.sort(key=lambda p: -p[0])
    res = FactorResult(float(parts[0][0]), [p[1] for p in parts])
    if res.score >= c["severe_floor_min_score"]:
        res.floors.append(("Severe", parts[0][1]))
    elif res.score >= c["high_floor_min_score"]:
        res.floors.append(("High", parts[0][1]))
    return res


# ----------------------------------------------------------------- 5. trustees
def score_trustees(f: dict, c: dict) -> FactorResult:
    """2+ resignations in the last 12 months and/or a board of 5 or fewer (owner's rule)."""
    if val(f.get("point_in_time")):
        return FactorResult(None, ["Past trustee boards are not published"])
    n = val(f.get("n_trustees"))
    if not n:
        return FactorResult(float(c["none_listed_score"]), ["No trustees listed on the register"])
    n = int(n)
    resigned, since = val(f.get("trustees_resigned_12m")), val(f.get("trustee_tracking_since"))
    small = n <= c["max_board"]
    many_left = resigned is not None and resigned >= c["min_resignations"]
    period = (f"since tracking began on {since.day} {since:%b %Y}" if since and (val(f.get("as_of")) is None or
              (val(f.get("as_of")) - since).days < 365) else f"in the last {c['window_months']} months")
    reasons = []
    if many_left:
        reasons.append(f"{int(resigned)} trustees resigned {period}")
    if small:
        reasons.append(f"Board of {n} trustees ({c['max_board']} or fewer)")
    score = c["both_score"] if (small and many_left) else c["resignations_score"] if many_left else c["small_board_score"] if small else 0.0
    if not reasons:
        reasons.append(f"{n} trustees" + (f"; {int(resigned)} resigned {period}" if resigned is not None else ""))
    if resigned is None:
        reasons.append("Resignations not yet measurable: trustee tracking needs two snapshots")
    return FactorResult(float(score), reasons)


# ----------------------------------------------------------------- 6. income decline
def score_income_decline(f: dict, c: dict) -> FactorResult:
    ys = years(f)
    if len(ys) < 2 or ys[1]["income"] <= 0:
        return FactorResult(None, ["Fewer than two years of income"])
    yoy = (ys[0]["income"] / ys[1]["income"] - 1) * 100
    score = interp(c["yoy_fall_curve"], -yoy)
    reasons = [f"Income {'down' if yoy < 0 else 'up'} {abs(yoy):.0f}% on the prior year"]
    if len(ys) >= 4 and ys[3]["income"] > 0:
        tr = (ys[0]["income"] / ys[3]["income"] - 1) * 100
        score = max(score, interp(c["trend_fall_curve"], -tr))
        reasons.append(f"Income {'down' if tr < 0 else 'up'} {abs(tr):.0f}% over 3 years")
        if yoy <= -c["persistent_threshold"] and tr <= -c["persistent_threshold"]:
            score = min(100.0, score + c["persistent_bonus"])
            reasons.append("Decline is persistent (1-year and 3-year)")
    return FactorResult(score, reasons)


# ----------------------------------------------------------------- 7. extras
def score_cost_growth(f: dict, c: dict) -> FactorResult:
    ys = years(f)
    if len(ys) < 4 or not ys[3]["income"] or not ys[3].get("expenditure") or ys[0].get("expenditure") is None:
        return FactorResult(None, ["Fewer than four years of income and expenditure"])
    gi = (ys[0]["income"] / ys[3]["income"] - 1) * 100
    ge = (ys[0]["expenditure"] / ys[3]["expenditure"] - 1) * 100
    return FactorResult(interp(c["curve"], ge - gi), [f"Spending {ge:+.0f}% vs income {gi:+.0f}% over 3 years"])


def score_liquidity(f: dict, c: dict) -> FactorResult:
    cash, cred = val(f.get("assets_cash")), val(f.get("creditors_1yr"))
    if cash is None or cred is None or abs(cred) < c["min_creditors"]:
        return FactorResult(None, ["Cash or short-term creditors not reported"])
    ratio = cash / abs(cred)
    return FactorResult(interp(c["curve"], ratio),
                        [f"Cash covers {ratio:.2f}x creditors due within a year ({money(cash)} vs {money(abs(cred))})"])


def score_govt_dependency(f: dict, c: dict) -> FactorResult:
    g, inc = val(f.get("govt_income")), val(f.get("pa_income"))
    if g is None or not inc or inc <= 0:
        return FactorResult(None, ["Government income not reported"])
    share = min(g / inc, 1.0)
    return FactorResult(interp(c["curve"], share), [f"Government contracts and grants {share:.0%} of income"])


def score_pension(f: dict, c: dict) -> FactorResult:
    p, funds = val(f.get("db_pension")), val(f.get("funds_total"))
    if p is None:
        return FactorResult(None, ["Pension position not reported"])
    if p >= 0:
        return FactorResult(0.0, ["No defined-benefit pension deficit reported"])
    share = -p / funds if funds and funds > 0 else 1.0
    return FactorResult(interp(c["curve"], share), [f"Defined-benefit pension deficit {money(-p)} ({share:.0%} of total funds)"])


FACTOR_LABELS = {"deficit": "Deficits", "reserves": "Reserves", "filings": "Late/missing filings",
                 "regulatory": "Regulatory", "income_decline": "Income decline", "liquidity": "Liquidity",
                 "cost_growth": "Spending vs income", "trustees": "Trustees",
                 "govt_dependency": "Government dependency", "pension": "Pension deficit"}

FACTORS: dict[str, Callable[[dict, dict], FactorResult]] = {
    "deficit": lambda f, cfg: score_deficit(f, cfg["deficit"], cfg["reserves"]),
    "reserves": lambda f, cfg: score_reserves(f, cfg["reserves"]),
    "filings": lambda f, cfg: score_filings(f, cfg["filings"]),
    "regulatory": lambda f, cfg: score_regulatory(f, cfg["regulatory"]),
    "income_decline": lambda f, cfg: score_income_decline(f, cfg["income_decline"]),
    "liquidity": lambda f, cfg: score_liquidity(f, cfg["liquidity"]),
    "cost_growth": lambda f, cfg: score_cost_growth(f, cfg["cost_growth"]),
    "trustees": lambda f, cfg: score_trustees(f, cfg["trustees"]),
    "govt_dependency": lambda f, cfg: score_govt_dependency(f, cfg["govt_dependency"]),
    "pension": lambda f, cfg: score_pension(f, cfg["pension"]),
}


def band_for(score: float, cfg: dict) -> str:
    b = cfg["bands"]
    return "Severe" if score >= b["severe"] else "High" if score >= b["high"] else "Moderate" if score >= b["moderate"] else "Low"


def floored_score(weighted: float, band: str, cfg: dict) -> float:
    """Score for a charity whose band was raised by a floor.

    Placed inside the floor band in proportion to its weighted score, so floored charities
    are ranked by their other evidence instead of all tying at the floor value:
        score = floor + (band ceiling - floor) * weighted / 100, capped below the next band.
    """
    b = cfg["bands"]
    floor = float(b["floor_score"][band])
    ceiling = {"Moderate": b["high"], "High": b["severe"], "Severe": 100.0}[band]
    if band != "Severe":
        ceiling -= 0.1
    return min(floor + (ceiling - floor) * max(weighted, 0.0) / 100.0, ceiling)


def score_charity(f: dict, cfg: dict) -> dict:
    w = cfg["weights"]
    res = {k: fn(f, cfg) for k, fn in FACTORS.items()}
    used = {k: r for k, r in res.items() if r.score is not None and w.get(k, 0) > 0}
    wsum = sum(w[k] for k in used)
    # Round once, here: the band is taken from the same 1-decimal score that is displayed,
    # so a score shown as 20.0 can never sit in the band below.
    weighted = round(sum(w[k] * r.score for k, r in used.items()) / wsum, 1) if wsum else 0.0
    overall, band, floor_reason = weighted, band_for(weighted, cfg), None
    floors = [fl for r in res.values() for fl in r.floors]
    if floors:
        top = max(floors, key=lambda fl: BANDS.index(fl[0]))
        if BANDS.index(top[0]) > BANDS.index(band):
            overall, band = floored_score(weighted, top[0], cfg), top[0]
            floor_reason = f"Band raised to {top[0]}: {top[1]}"
    ranked = sorted(used.items(), key=lambda kv: -w[kv[0]] * kv[1].score)
    bits = ([floor_reason] if floor_reason else []) + \
        [r.reasons[0] for _, r in ranked if r.score >= 40 and not (floor_reason and r.reasons[0] in floor_reason)][:3]
    summary = "; ".join(bits) or "No factor scored above moderate"
    ins = cfg.get("insolvent", {})
    if ins.get("enabled") and (val(f.get("insolvent")) or val(f.get("in_administration"))):
        # Insolvent category: fixed score, own band; the note leads the summary.
        overall, band, floor_reason = float(ins["score"]), ins["band"], ins["note"]
        rest = [b for b in bits if not b.startswith("Band raised to") and "insolvent" not in b.lower() and "administration" not in b.lower()]
        summary = ins["note"] + (" " + "; ".join(rest[:2]) if rest else "")   # note is a full sentence
    elif ins.get("enabled"):
        overall = min(overall, float(ins["other_max_score"]))
    out = {"overall_score": round(overall, 1), "weighted_score": round(weighted, 1), "band": band,
           "band_floor_reason": floor_reason, "summary": summary,
           "missing_factors": [k for k, r in res.items() if r.score is None and w.get(k, 0) > 0]}
    for k, r in res.items():
        out[f"score_{k}"] = None if r.score is None else round(r.score, 1)
        out[f"reasons_{k}"] = r.reasons
    return out


# ----------------------------------------------------------------- figures for display
def key_metrics(f: dict, cfg: dict) -> dict:
    """The figures behind a charity's score, computed with the same helpers the scoring uses,
    so what the website shows always matches what was scored. None = not available."""
    ys = years(f)
    y0 = ys[0] if ys else {}
    inc, exp = y0.get("income"), y0.get("expenditure")
    surplus = inc - exp if inc is not None and exp is not None else None

    def change(a, b):
        return (a / b - 1) * 100 if a is not None and b else None

    r_used, capped = free_reserves(f, cfg["reserves"])
    cash, cred = val(f.get("assets_cash")), val(f.get("creditors_1yr"))
    g, pa = val(f.get("govt_income")), val(f.get("pa_income"))
    out = {
        "fy_end": y0.get("end_date"), "income": inc, "expenditure": exp, "surplus": surplus,
        "surplus_pct": surplus / inc * 100 if surplus is not None and inc else None,
        "deficit_streak": streak(ys), "years_available": len(ys),
        "income_change_1y_pct": change(inc, ys[1]["income"]) if len(ys) > 1 else None,
        "income_change_3y_pct": change(inc, ys[3]["income"]) if len(ys) > 3 else None,
        "spending_change_3y_pct": change(exp, ys[3].get("expenditure")) if len(ys) > 3 else None,
        "free_reserves_reported": val(f.get("reserves")), "free_reserves_used": r_used, "reserves_capped": capped,
        "reserve_months": reserve_months(f, cfg["reserves"]),
        "unrestricted_funds": val(f.get("funds_unrestricted")), "total_funds": val(f.get("funds_total")),
        "partb_expenditure": val(f.get("pb_expenditure")), "partb_fy_end": val(f.get("pb_end")),
        "cash": cash, "creditors_1yr": cred,
        "cash_cover": cash / abs(cred) if cash is not None and cred else None,
        "govt_share_pct": min(g / pa, 1.0) * 100 if g is not None and pa else None,
        "db_pension": val(f.get("db_pension")),
        "late_returns": val(f.get("late_count")), "cycles_seen": val(f.get("cycles_seen")),
        "reporting_status": val(f.get("reporting_status")),
    }
    return out


def contributions(scored: dict, cfg: dict) -> dict:
    """Points each factor adds to the weighted score (weights re-normalised over factors with data).
    They sum to the weighted score."""
    w = cfg["weights"]
    used = {k: val(scored.get(f"score_{k}")) for k in FACTORS}   # val(): pandas NaN -> None
    used = {k: s for k, s in used.items() if s is not None and w.get(k, 0) > 0}
    wsum = sum(w[k] for k in used)
    return {k: (w[k] * s / wsum if wsum else 0.0) for k, s in used.items()}
