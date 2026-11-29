import { badge, el, failNotice, fmtDate, getJSON, header, lagNotice, money, num, tableView } from "./common.js";
import { lineChart } from "./charts.js";

const main = document.getElementById("main");

function scoreCell(f) {
  if (f.score == null) return el("span", { class: "muted small" }, "no data");
  return el("div", { style: "display:flex;align-items:center;gap:8px" },
    el("span", { class: "scorebar", "aria-hidden": "true" }, el("span", { style: `width:${Math.min(100, f.score)}%` })),
    el("span", { style: "font-variant-numeric:tabular-nums" }, f.score.toFixed(0)));
}

(async () => {
  let meta;
  try { meta = await header(""); } catch (e) { failNotice(main, e); return; }
  const org = Number(new URLSearchParams(location.search).get("org"));
  if (!org) { main.replaceChildren(el("p", { class: "notice" }, "No charity selected. "), el("a", { href: "index.html" }, "Back to the ranked list")); return; }
  let c;
  try { c = (await getJSON(`data/detail/${org % meta.n_shards}.json`))[String(org)]; } catch (e) { failNotice(main, e); return; }
  if (!c) { main.replaceChildren(el("p", { class: "notice" }, "This charity is not in the current scope (registered, latest income over £500k)."),
                                 el("a", { href: "index.html" }, "Back to the ranked list")); return; }
  document.title = `${c.name} – Charity Risk Detail`;

  const pb = c.partb || {};
  const kv = (pairs) => el("dl", { class: "kv" }, pairs.flatMap(([k, v]) => [el("dt", {}, k), el("dd", {}, v)]));

  const head = el("div", {},
    el("p", { class: "small" }, el("a", { href: "index.html" }, "← Ranked list")),
    el("h1", {}, c.name),
    el("p", { class: "muted" }, `Charity number ${c.regno} · `, el("a", { href: c.register_url, rel: "noopener" }, "Official register entry ↗")),
    el("div", { class: "card", style: "display:flex;flex-wrap:wrap;gap:12px 32px;align-items:center" },
      el("div", {}, el("div", { class: "muted small" }, "Band"), el("div", { style: "font-size:18px" }, badge(c.band))),
      el("div", {}, el("div", { class: "muted small" }, "Overall score"), el("div", { style: "font-size:22px;font-weight:650" }, c.score.toFixed(1), el("span", { class: "muted small" }, " / 100"))),
      el("div", {}, el("div", { class: "muted small" }, "Rank"), el("div", { style: "font-size:18px" }, `${num(c.rank)} of ${num(meta.n_charities)}`)),
      el("div", { style: "flex:1;min-width:260px" }, el("div", { class: "muted small" }, "Why"), el("div", {}, c.summary))));
  const notes = [];
  if (c.floor) notes.push(el("li", {}, `${c.floor}. The weighted average alone is ${c.weighted_score.toFixed(1)}; band rules can raise, never lower, the band.`));
  if (c.missing.length) notes.push(el("li", {}, `No data for: ${c.missing.map(k => (c.factors.find(f => f.key === k) || {}).label || k).join(", ")}. Those factors are left out and the other weights re-scaled.`));
  if (c.region_source === "area") notes.push(el("li", {}, "Region is approximate (from the postcode area; the exact postcode could not be looked up)."));

  const facts = el("div", { class: "card" }, el("h2", { style: "margin-top:0" }, "Profile"), kv([
    ["Latest income", money(c.financials.at(-1)?.income)], ["Size band", c.size || "–"],
    ["Region (registered address)", c.region || "–"], ["Charity type", c.charity_type || "–"],
    ["Reporting status", c.reporting_status || "–"], ["Causes", c.causes.join("; ") || "–"],
    ["Trustees", c.trustees.n == null ? "–" : `${c.trustees.n} (${c.trustees.appointed_last_12m || 0} appointed in last 12 months)`]]));

  const factorRows = c.factors.map(f => el("tr", {},
    el("th", { scope: "row", style: "font-weight:400;white-space:normal" }, el("div", { style: "font-weight:600;color:var(--ink)" }, f.label),
      el("ul", { class: "muted small", style: "margin:2px 0 0;padding-left:18px" }, f.reasons.map(r => el("li", {}, r)))),
    el("td", { class: "num" }, f.weight ? `${Math.round(f.weight * 100)}%` : "flag only"),
    el("td", {}, scoreCell(f))));
  const factors = el("div", { class: "card" }, el("h2", { style: "margin-top:0" }, "Factor scores"),
    el("p", { class: "muted small" }, "Each factor is scored 0–100 (higher means more risk). The overall score is their weighted average, adjusted by band rules. See the methodology page."),
    el("div", { class: "table-scroll" }, el("table", { class: "data" },
      el("thead", {}, el("tr", {}, ["Factor and reasons", "Weight", "Score"].map((h, i) => el("th", { scope: "col", class: i === 1 ? "num" : null }, h)))),
      el("tbody", {}, factorRows))));

  const chartBox = el("div", {});
  const fin = c.financials;
  const finCard = el("div", { class: "card" }, el("h2", { style: "margin-top:0" }, "Income and expenditure, last five years"),
    el("p", { class: "muted small" }, "Gross income and expenditure as filed on the annual return (Part A). Gross income excludes investment gains. Years are shown by financial year end."),
    chartBox,
    tableView("Income and expenditure by financial year end",
      [{ label: "Year end" }, { label: "Income", num: true }, { label: "Expenditure", num: true }, { label: "Surplus / (deficit)", num: true }],
      fin.map(y => [fmtDate(y.fy_end), money(y.income), money(y.expenditure), y.expenditure == null ? "–" : money(y.income - y.expenditure)])));

  const bal = el("div", { class: "card" }, el("h2", { style: "margin-top:0" }, "Balance sheet (Part B of latest return)"),
    pb.fy_end ? kv([
      ["Financial year end", fmtDate(pb.fy_end)],
      ["Free reserves (as reported)", money(pb.free_reserves)],
      ["Unrestricted funds", money(pb.unrestricted)],
      ["Total funds", money(pb.total_funds)],
      ["Cash", money(pb.cash)],
      ["Creditors due within one year", money(pb.creditors_1yr)],
      ["Defined-benefit pension (negative = deficit)", money(pb.db_pension)],
      ["Employees", num(pb.employees)],
      ["Accounts basis", pb.consolidated ? "Consolidated (group)" : "Charity only"]])
      : el("p", { class: "muted" }, "No Part B return on file."),
    el("p", { class: "muted small" }, "Free reserves are as declared by the charity. Where the declared figure is higher than unrestricted funds (impossible under the Commission's definition), the score uses unrestricted funds instead."));

  main.replaceChildren(head, lagNotice(meta),
    notes.length ? el("ul", { class: "small muted" }, notes) : "",
    factors, el("div", { class: "grid2" }, finCard, el("div", {}, bal, facts)),
    el("p", { class: "muted small" }, "This is an automated analysis of published register data. It is not a finding about the charity's conduct or solvency. Check the charity's filed accounts on the register before relying on any figure."));
  if (fin.length) {
    lineChart(chartBox, {
      label: "Income and expenditure by year",
      categories: fin.map(y => (y.fy_end || "").slice(0, 7)),
      series: [{ name: "Income", short: "income", color: "--series-1", values: fin.map(y => y.income) },
               { name: "Expenditure", short: "spend", color: "--series-2", values: fin.map(y => y.expenditure) }],
      yFormat: money,
    });
  } else chartBox.append(el("p", { class: "muted" }, "No financial history on file."));
})();
