// Detailed figures behind a charity's score. Used by the expandable rows on the ranked list and
// by the charity page. All figures come pre-computed from the pipeline (same helpers as the scoring).
import { el, fmtDate, num } from "./common.js";

export { money as acct } from "./common.js";
import { money as acct } from "./common.js";
const signedPct = (x, d = 0) => x == null || isNaN(x) ? "–" : `${x > 0 ? "+" : x < 0 ? "−" : ""}${Math.abs(x).toFixed(d)}%`;

function stat(label, value, note, tone) {
  return el("div", { class: "stat" + (tone ? ` stat-${tone}` : "") },
    el("div", { class: "stat-label" }, label), el("div", { class: "stat-value" }, value),
    note ? el("div", { class: "stat-note" }, note) : null);
}

export function keyFigures(c) {
  const m = c.metrics || {};
  const items = [
    stat("Income", acct(m.income), m.income_change_1y_pct == null ? null :
      `${signedPct(m.income_change_1y_pct)} on prior year${m.income_change_3y_pct == null ? "" : ` · ${signedPct(m.income_change_3y_pct)} over 3 years`}`),
    stat("Expenditure", acct(m.expenditure), m.spending_change_3y_pct == null ? null : `${signedPct(m.spending_change_3y_pct)} over 3 years`),
    stat("Surplus / (deficit)", acct(m.surplus),
      [m.surplus_pct == null ? null : `${signedPct(m.surplus_pct, 1)} of income`,
       m.deficit_streak >= 2 ? `deficit in each of the last ${m.deficit_streak} years` : m.deficit_streak === 1 ? "deficit this year only" : null]
        .filter(Boolean).join(" · ") || null, m.surplus < 0 ? "neg" : null),
    stat("Free reserves", m.reserve_months == null ? acct(m.free_reserves_used) : `${m.reserve_months.toFixed(1)} months`,
      m.free_reserves_used == null ? null : `${acct(m.free_reserves_used)}${m.reserves_capped ? ` (declared ${acct(m.free_reserves_reported)}, capped at unrestricted funds)` : ""}`,
      m.reserve_months != null && m.reserve_months < 1 ? "neg" : null),
    stat("Unrestricted funds", acct(m.unrestricted_funds), m.total_funds == null ? null : `total funds ${acct(m.total_funds)}`,
      m.unrestricted_funds < 0 ? "neg" : null),
    stat("Cash vs creditors due < 1 year", m.cash_cover == null ? "–" : `${m.cash_cover.toFixed(2)}×`,
      m.cash == null ? null : `${acct(m.cash)} cash · ${acct(m.creditors_1yr)} creditors`, m.cash_cover != null && m.cash_cover < 1 ? "neg" : null),
    stat("Government funding", m.govt_share_pct == null ? "–" : `${m.govt_share_pct.toFixed(0)}% of income`, null),
    stat("Filing record", m.reporting_status || "–",
      m.late_returns == null ? null : `${m.late_returns} of last ${m.cycles_seen ?? m.late_returns} returns late or missing`,
      /Overdue|Default/.test(m.reporting_status || "") ? "neg" : null),
  ];
  if (m.db_pension != null && m.db_pension < 0) items.push(stat("Defined-benefit pension", acct(m.db_pension), "deficit (flag only, not scored)", "neg"));
  return el("div", {},
    el("p", { class: "muted small", style: "margin:0 0 8px" },
      `Accounts for the year to ${fmtDate(m.fy_end)}` + (m.partb_fy_end && m.partb_fy_end !== m.fy_end ? `; balance sheet figures for ${fmtDate(m.partb_fy_end)}` : "") +
      ". Figures in brackets are negative."),
    el("div", { class: "stats" }, items));
}

export function scoreBuildUp(c, { allReasons = false } = {}) {
  const contrib = c.contributions || {};
  const rows = [...c.factors].sort((a, b) => (contrib[b.key] || 0) - (contrib[a.key] || 0));
  const maxPts = Math.max(1, ...Object.values(contrib));
  const total = Object.values(contrib).reduce((a, b) => a + b, 0);
  const body = rows.map(f => el("tr", {},
    el("th", { scope: "row", style: "font-weight:400;white-space:normal" }, el("div", { style: "font-weight:600" }, f.label),
      (allReasons ? f.reasons : f.reasons.slice(0, 1)).length
        ? el("div", { class: "muted small" }, (allReasons ? f.reasons : f.reasons.slice(0, 1)).join("; ")) : null),
    el("td", { class: "num" }, f.score == null ? "no data" : f.score.toFixed(0)),
    el("td", { class: "num" }, f.weight ? `${Math.round(f.weight * 100)}%` : "flag only"),
    el("td", { class: "num" }, contrib[f.key] == null ? "–" : el("span", { style: "display:inline-flex;align-items:center;gap:6px" },
      el("span", { class: "scorebar", style: "width:60px", "aria-hidden": "true" },
        el("span", { style: `width:${(contrib[f.key] / maxPts) * 100}%` })),
      contrib[f.key].toFixed(1)))));
  const foot = [el("tr", {}, el("th", { scope: "row" }, "Weighted score"), el("td", {}), el("td", {}),
    el("td", { class: "num", style: "font-weight:600" }, total.toFixed(1)))];
  if (c.band === "Insolvent") foot.push(el("tr", {}, el("td", { colspan: "4", class: "small" },
    el("strong", {}, "Insolvent category: "), `${c.floor} Score set to 100 whatever the factors above; the weighted score alone would be ${c.weighted_score.toFixed(1)}.`)));
  else if (c.floor) foot.push(el("tr", {}, el("td", { colspan: "4", class: "small" },
    el("strong", {}, c.floor.replace(/^Band raised to (\w+):/, "Band rule → $1:")),
    ` The rule sets the band; within it the charity is placed by its weighted score, giving an overall score of ${c.score.toFixed(1)}.`)));
  else foot.push(el("tr", {}, el("td", { colspan: "4", class: "small muted" }, `No band rule applied: overall score = weighted score = ${c.score.toFixed(1)}.`)));
  const missing = c.factors.filter(f => f.score == null && f.weight > 0).map(f => f.label);
  return el("div", {},
    el("div", { class: "table-scroll" }, el("table", { class: "data compact" },
      el("thead", {}, el("tr", {}, ["Factor", "Score", "Weight", "Points"].map((h, i) =>
        el("th", { scope: "col", class: i ? "num" : null }, h)))),
      el("tbody", {}, body), el("tfoot", {}, foot))),
    el("p", { class: "muted small" }, "Score is 0–100 (higher = more risk). Points = score × weight, with weights re-scaled over the factors that have data. They sum to the weighted score.",
      missing.length ? ` No data for: ${missing.join(", ")}.` : ""));
}

export function detailPanel(c) {
  return el("div", { class: "detail-panel" },
    el("h2", { class: "panel-h", style: "margin-top:0" }, "Key figures"), keyFigures(c),
    el("h2", { class: "panel-h" }, "How the score adds up"), scoreBuildUp(c),
    el("p", { class: "small" }, el("a", { href: `charity.html?no=${c.regno}` }, "Full detail and 5-year chart →"), " · ",
      el("a", { href: c.register_url, rel: "noopener" }, "Official register entry ↗")));
}

export { num };
