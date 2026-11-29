import { el, failNotice, header } from "./common.js";

const $ = id => document.getElementById(id);
const DESC = {
  reserves: t => `Free reserves as months of expenditure (capped at unrestricted funds). Under ${t.reserves.thin_floor_max_months} month raises the band; negative unrestricted funds is the top score.`,
  filings: t => `Current reporting status (double default ${t.filings.status_score["Submission Double Default"]}, overdue ${t.filings.status_score["Submission Overdue"]}, latest filed late ${t.filings.status_score["Submission Received Late"]}) and late or missing returns in the last ${t.filings.history_cycles} cycles.`,
  income_decline: t => `Fall in income on the prior year and over three years, scored more highly when the fall persists over both.`,
  deficit: t => `Latest-year deficit as a share of income; repeated deficits set a minimum score. Reduced when free reserves cover ${t.deficit.mitigation_cover_years}+ years of the deficit.`,
  regulatory: t => `Insolvent or in administration, CIO dissolution, reporting suppressed, qualified accounts, and currently active published reports (interim manager, statutory inquiry, official warning); reports older than ${t.regulatory.report_lookback_years} years count half.`,
  liquidity: t => `Cash divided by creditors due within one year.`,
  trustees: t => `Fewer than ${t.trustees.min_trustees} trustees (softened if one is a corporate trustee), or over a third of a board of ${t.trustees.turnover_min_board}+ appointed in the last ${t.trustees.turnover_window_months} months.`,
  govt_dependency: t => `Government contracts and grants above 75% of income.`,
  cost_growth: t => `Spending growing faster than income over three years.`,
  pension: t => `Defined-benefit pension deficit relative to total funds. Shown as a flag only: it showed no predictive value.`,
};
const LABEL = { deficit: "Deficits", reserves: "Reserves", filings: "Late or missing filings", regulatory: "Regulatory",
  income_decline: "Income decline", liquidity: "Liquidity", cost_growth: "Spending vs income", trustees: "Trustees",
  govt_dependency: "Government dependency", pension: "Pension deficit" };

(async () => {
  let m;
  try { m = await header("methodology.html"); } catch (e) { failNotice(document.querySelector("main"), e); return; }
  const t = m.thresholds, b = m.bands;
  $("ver").textContent = `scoring configuration ${m.config_version}`;
  $("cuts").textContent = `Low below ${b.moderate}; Moderate ${b.moderate}–${b.high}; High ${b.high}–${b.severe}; Severe ${b.severe} and above`;
  const order = Object.entries(m.weights).sort((x, y) => y[1] - x[1]);
  $("factors").tBodies[0].replaceChildren(...order.map(([k, w]) => el("tr", {},
    el("th", { scope: "row" }, LABEL[k] || k), el("td", { class: "num" }, w ? `${Math.round(w * 100)}%` : "flag only"),
    el("td", { class: "small" }, DESC[k] ? DESC[k](t) : ""))));
  const fl = [
    ["Severe", "Negative unrestricted funds."],
    ["Severe", `${t.deficit.severe_floor_streak} or more consecutive deficit years with free reserves under ${t.deficit.severe_floor_max_reserve_months} month.`],
    ["Severe", `Insolvent, in administration, CIO dissolution notice, or interim manager appointed (regulatory score ${t.regulatory.severe_floor_min_score}+).`],
    ["High", `Free reserves under ${t.reserves.thin_floor_max_months} month of expenditure.`],
    ["High", `Statutory inquiry or official warning published in the last ${t.regulatory.report_lookback_years} years (regulatory score ${t.regulatory.high_floor_min_score}+).`],
    ["High", "Double default: annual returns missing for two consecutive years."],
  ];
  if (t.deficit.streak_high_floors) fl.push(["High", "Repeated deficits (see configuration)."]);
  $("floors").replaceChildren(...fl.map(([band, txt]) => el("li", {}, el("strong", {}, `At least ${band}: `), txt)));
})();
