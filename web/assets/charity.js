import { OVERDUE_ACCOUNTS_MONTHS, accountsAgeMonths, badge, el, failNotice, fmtDate, getJSON, header, lagNotice, money, num, overdueAccountsText, setTitle, tableView } from "./common.js";
import { lineChart } from "./charts.js";
import { keyFigures, scoreBuildUp } from "./breakdown.js";

const main = document.getElementById("main");

(async () => {
  let meta;
  try { meta = await header(""); } catch (e) { failNotice(main, e); return; }
  // ?no=<registered charity number> is the public form; ?org=<Commission organisation number> is kept for older links.
  const q = new URLSearchParams(location.search);
  const no = Number(q.get("no")), byOrg = Number(q.get("org"));
  if (!no && !byOrg) { main.replaceChildren(el("p", { class: "notice" }, "No charity selected. "), el("a", { href: "index.html" }, "Back to the ranked list")); return; }
  let c;
  try {
    const org = no ? (await getJSON(`data/no/${no % meta.n_shards}.json`))[String(no)] : byOrg;
    c = org ? (await getJSON(`data/detail/${org % meta.n_shards}.json`))[String(org)] : undefined;
  } catch (e) { failNotice(main, e); return; }
  if (!c) { main.replaceChildren(el("p", { class: "notice" }, "This charity is not in the current scope (registered, latest income over £500k)."),
                                 el("a", { href: "index.html" }, "Back to the ranked list")); return; }
  setTitle(c.name);
  if (String(c.regno) !== q.get("no")) history.replaceState(null, "", `charity.html?no=${c.regno}${location.hash}`);  // show the charity number in the address bar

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
  if (c.band === "Insolvent") notes.push(el("li", { class: "warn-note" }, `${c.floor} Charities in the Insolvent category are given a score of 100; the weighted average of the factors alone is ${c.weighted_score.toFixed(1)}.`));
  else if (c.floor) notes.push(el("li", {}, `${c.floor}. The weighted average alone is ${c.weighted_score.toFixed(1)}; band rules can raise, never lower, the band.`));
  if (c.missing.length) notes.push(el("li", {}, `No data for: ${c.missing.map(k => (c.factors.find(f => f.key === k) || {}).label || k).join(", ")}. Those factors are left out and the other weights re-scaled.`));
  const fyEnd = c.metrics?.fy_end;
  if (!fyEnd) notes.push(el("li", { class: "warn-note" }, "No accounts for this charity remain in the register extract (its latest filing is too old to be included, or its finances are suppressed). Financial factors could not be scored; the band rests on the remaining evidence."));
  else {
    const months = accountsAgeMonths(fyEnd, meta.extract_date);
    if (months > OVERDUE_ACCOUNTS_MONTHS) notes.push(el("li", { class: "warn-note" },
      `Overdue accounts: the latest accounts on file are for the year to ${fmtDate(fyEnd)}. ${overdueAccountsText(months)}`));
  }
  if (c.region_source === "area") notes.push(el("li", {}, "Region is approximate (from the postcode area; the exact postcode could not be looked up)."));

  const facts = el("div", { class: "card" }, el("h2", { style: "margin-top:0" }, "Profile"), kv([
    ["Latest income", money(c.financials.at(-1)?.income)], ["Size band", c.size || "–"],
    ["Region (registered address)", c.region || "–"], ["Charity type", c.charity_type || "–"],
    ["Reporting status", c.reporting_status || "–"], ["Causes", c.causes.join("; ") || "–"],
    ["Trustees", c.trustees.n == null ? "–" : `${c.trustees.n} on the board · ${c.trustees.appointed_last_12m || 0} appointed in the last 12 months · ` +
      (c.trustees.tracking_since == null ? "resignations not yet measurable" :
        `${c.trustees.resigned_12m ?? 0} resigned since tracking began (${fmtDate(c.trustees.tracking_since)}; counts up to 12 months)`)]]));

  const factors = el("div", { class: "card" }, el("h2", { style: "margin-top:0" }, "How the score adds up"),
    el("p", { class: "muted small" }, "Each factor is scored 0–100 (higher means more risk) and weighted. See the methodology page for the rules."),
    scoreBuildUp(c, { allReasons: true }));
  const figures = el("div", { class: "card" }, el("h2", { style: "margin-top:0" }, "Key figures"), keyFigures(c));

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
    figures, factors, el("div", { class: "grid2" }, finCard, el("div", {}, bal, facts)),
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
