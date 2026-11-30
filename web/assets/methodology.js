import { el, failNotice, getJSON, header } from "./common.js";

const $ = id => document.getElementById(id);
const DESC = {
  reserves: t => `Free reserves as months of expenditure (capped at unrestricted funds). Under ${t.reserves.thin_floor_max_months} month raises the band; negative unrestricted funds is the top score.`,
  filings: t => `Current reporting status (double default ${t.filings.status_score["Submission Double Default"]}, overdue ${t.filings.status_score["Submission Overdue"]}, latest filed late ${t.filings.status_score["Submission Received Late"]}) and late or missing returns in the last ${t.filings.history_cycles} cycles.`,
  income_decline: t => `Fall in income on the prior year and over three years, scored more highly when the fall persists over both.`,
  deficit: t => `Latest-year deficit as a share of income; repeated deficits set a minimum score. Reduced when free reserves cover ${t.deficit.mitigation_cover_years}+ years of the deficit.`,
  regulatory: t => `Insolvent or in administration, CIO dissolution, reporting suppressed, qualified accounts, and currently active published reports (interim manager, statutory inquiry, official warning); reports older than ${t.regulatory.report_lookback_years} years count half.`,
  liquidity: t => `Cash divided by creditors due within one year.`,
  trustees: t => `${t.trustees.min_resignations} or more trustees resigning in the last ${t.trustees.window_months} months, and/or a board of ${t.trustees.max_board} or fewer trustees. Resignations are measured from this site's own monthly trustee snapshots (the register only lists current trustees), which began on 29 Nov 2026, so the 12-month count builds up over the first year.`,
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
  const ins = t.insolvent || {};
  $("cuts").textContent = `Low below ${b.moderate}; Moderate ${b.moderate}–${b.high}; High ${b.high}–${b.severe}; Severe ${b.severe}–${ins.other_max_score ?? 99.9}` +
    (ins.enabled ? `; Insolvent = ${ins.score} (a separate category, set by the register's insolvency or administration flag)` : "");
  const order = Object.entries(m.weights).sort((x, y) => y[1] - x[1]);
  $("factors").tBodies[0].replaceChildren(...order.map(([k, w]) => el("tr", {},
    el("th", { scope: "row" }, LABEL[k] || k), el("td", { class: "num" }, w ? `${Math.round(w * 100)}%` : "flag only"),
    el("td", { class: "small" }, DESC[k] ? DESC[k](t) : ""))));
  const fl = [
    ["Severe", "Negative unrestricted funds."],
    ["Severe", `${t.deficit.severe_floor_streak} or more consecutive deficit years with free reserves under ${t.deficit.severe_floor_max_reserve_months} month.`],
    ["Severe", `CIO dissolution notice, or interim manager appointed (regulatory score ${t.regulatory.severe_floor_min_score}+). Insolvency and administration have their own Insolvent category, above.`],
    ["High", `Free reserves under ${t.reserves.thin_floor_max_months} month of expenditure.`],
    ["High", `Statutory inquiry or official warning published in the last ${t.regulatory.report_lookback_years} years (regulatory score ${t.regulatory.high_floor_min_score}+).`],
  ];
  for (const [status, band] of Object.entries(t.filings.status_floor || {}))
    fl.push([band, status === "Submission Double Default" ? "Double default: annual returns missing for two consecutive years."
                     : status === "Submission Overdue" ? "Annual return currently overdue." : `${status}.`]);
  fl.sort((a, b) => (a[0] === "Severe" ? 0 : 1) - (b[0] === "Severe" ? 0 : 1));
  if (ins.enabled) fl.unshift([`${ins.band} (score ${ins.score})`, ins.note]);
  if (t.deficit.streak_high_floors) fl.push(["High", "Repeated deficits (see configuration)."]);
  renderBacktest(m);
  $("floors").replaceChildren(...fl.map(([band, txt]) => el("li", {}, el("strong", {}, band.startsWith(ins.band || "Insolvent") ? `${band}: ` : `At least ${band}: `), txt)));
})();

// Back-test figures come from docs/validation/live_backtest.json (copied to data/backtest.json by the
// pipeline), produced for the config in use; a mismatch is stated rather than hidden.
async function renderBacktest(m) {
  let bt;
  try { bt = await getJSON("data/backtest.json"); } catch { $("bt-auc").textContent = "Back-test figures unavailable."; return; }
  const p = bt.primary, f = (x, d = 1) => Number(x).toFixed(d);
  $("bt-table").tBodies[0].replaceChildren(...p.by_band.map(b => el("tr", {},
    el("td", {}, b.band), el("td", { class: "num" }, b.n.toLocaleString("en-GB")), el("td", { class: "num" }, `${f(b.failure_pct, 2)}%`),
    el("td", { class: "num" }, `${f(b.lift)}×`), el("td", { class: "num" }, `${f(b.not_removed_pct)}%`))));
  const sev = p.by_band.find(b => b.band === "Severe");
  $("sev-not-removed").textContent = `about ${Math.round(sev.not_removed_pct)}%`;
  $("sev-not-failed").textContent = `about ${Math.round(100 - sev.failure_pct)}%`;
  $("bt-auc").replaceChildren(el("strong", {}, "Ranking power: "),
    `AUC ${f(p.auc, 2)} (95% CI ${f(p.auc_ci[0], 2)}–${f(p.auc_ci[1], 2)}) on the 2023–24 cohorts, and ${f(bt.out_of_sample.auc, 2)} on an independent 2025 cohort over 12 months (0.5 = chance, 1.0 = perfect). That is useful for prioritising, but far from certain. Base failure rate: ${f(p.base_failure_pct, 2)}%.`);
  $("bt-cover").replaceChildren(el("strong", {}, "Coverage: "),
    `High plus Severe covers ${f(p.high_plus_share_pct, 0)}% of charities and contained ${f(p.high_plus_capture_pct, 0)}% of later failures.`);
  $("bt-sample").replaceChildren(el("strong", {}, "Small samples: "),
    `${p.failures} failures among ${p.n.toLocaleString("en-GB")} charity-years in the main test. Small differences between bands or factors are not meaningful.`);
  if (bt.config_version !== m.config_version)
    $("bt-auc").append(el("div", { class: "notice notice-warn" }, `These figures are for scoring ${bt.config_version}, not the live ${m.config_version}.`));
}
