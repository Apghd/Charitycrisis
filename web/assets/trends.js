import { el, failNotice, fmtDate, getJSON, header, lagNotice, num, pct, tableView } from "./common.js";
import { lineChart, stackedBars } from "./charts.js";

const $ = id => document.getElementById(id);
const COMPLETE = 0.9;  // a financial year with fewer filings than 90% of the busiest year is shown as incomplete

(async () => {
  let meta, t;
  try { meta = await header("trends.html"); t = await getJSON("data/trends.json"); }
  catch (e) { failNotice(document.querySelector("main"), e); return; }
  $("lag").replaceWith(lagNotice(meta));
  const fin = t.financial, bands = t.bands;
  const groupsFor = dim => [...new Set(fin.filter(r => r.dimension === dim).map(r => r.group))]
    .sort((a, b) => dim === "Size" ? Object.keys(meta.size_bands).indexOf(a) - Object.keys(meta.size_bands).indexOf(b) : a.localeCompare(b));
  const years = [...new Set(fin.map(r => r.fy_year))].sort();
  const incomplete = new Set(years.map((y, i) => [y, i]).filter(([y]) => (fin.find(r => r.dimension === "All" && r.fy_year === y)?.completeness ?? 1) < COMPLETE).map(([, i]) => i));
  const lastComplete = years.filter((y, i) => !incomplete.has(i)).at(-1);
  const peak = years.indexOf(years.reduce((a, y) => ((fin.find(r => r.dimension === "All" && r.fy_year === y)?.n || 0) >
                                                      (fin.find(r => r.dimension === "All" && r.fy_year === a)?.n || 0) ? y : a), years[0]));
  const early = years.filter((y, i) => incomplete.has(i) && i < peak), late = years.filter((y, i) => incomplete.has(i) && i > peak);
  const incNote = [early.length ? `FY${early.join(", FY")} cover fewer charities, for two reasons: the extract keeps only about five or six returns per charity, and some charities now over £500k were below it then.` : "",
                   late.length ? `FY${late.join(", FY")}: most charities have not filed accounts for this year yet.` : ""]
    .filter(Boolean).join(" ") + (incomplete.size ? " Hollow points are incomplete years; treat them as provisional." : "");

  function renderGroup() {
    const dim = $("dim").value, g = $("group").value;
    const f = years.map(y => fin.find(r => r.dimension === dim && r.group === g && r.fy_year === y));
    const cats = years.map(y => `FY${y}`);
    lineChart($("c-deficit"), { label: "Share running a deficit", categories: cats, hollow: incomplete,
      series: [{ name: "Running a deficit", color: "--series-1", values: f.map(r => r?.pct_deficit ?? null) }],
      yFormat: v => `${Math.round(v)}%`, note: incNote });
    $("c-deficit").append(tableView("Share running a deficit", [{ label: "Accounts year" }, { label: "Charities", num: true }, { label: "Running a deficit", num: true }, { label: "Filed so far", num: true }],
      f.map((r, i) => [cats[i], num(r?.n), pct(r?.pct_deficit), r ? `${Math.round(r.completeness * 100)}%` : "–"])));
    lineChart($("c-reserves"), { label: "Median free reserves in months", categories: cats, hollow: incomplete,
      series: [{ name: "Median free reserves", color: "--series-1", values: f.map(r => r?.median_reserve_months ?? null) }],
      yFormat: v => `${v.toFixed(1)} mo`, yMin: 2, note: incNote });
    $("c-reserves").append(tableView("Median free reserves (months)", [{ label: "Accounts year" }, { label: "Months", num: true }],
      f.map((r, i) => [cats[i], r?.median_reserve_months == null ? "–" : r.median_reserve_months.toFixed(2)])));
    const b = bands.filter(r => r.dimension === dim && r.group === g).sort((x, y) => x.as_of.localeCompare(y.as_of));
    const segs = [["Low", "--band-low", "--band-ink-low"], ["Moderate", "--band-moderate", "--band-ink-moderate"], ["High", "--band-high", "--band-ink"], ["Severe", "--band-severe", "--band-ink"]]
      .map(([n, color, ink]) => ({ name: n, color, ink, values: b.map(r => r[`pct_${n.toLowerCase()}`]) }));
    stackedBars($("c-bands"), { label: "Risk band shares by date", segments: segs,
      rows: b.map(r => ({ label: fmtDate(r.as_of), sub: `mostly FY${r.typical_accounts_year} accounts`, n: r.n })) });
    $("c-bands").append(tableView("Risk band shares", [{ label: "As at" }, { label: "Typical accounts year" }, { label: "Charities", num: true },
      ...["Low", "Moderate", "High", "Severe"].map(x => ({ label: x, num: true }))],
      b.map(r => [fmtDate(r.as_of), `FY${r.typical_accounts_year}`, num(r.n), pct(r.pct_low), pct(r.pct_moderate), pct(r.pct_high), pct(r.pct_severe)])));
  }

  const MULTI = { Cause: "causes", Beneficiary: "beneficiary groups" };   // dimensions where a charity can be in several groups
  const MIN_SUMMARY_N = 100;                                              // groups smaller than this are left out of the written summary

  function renderCompare() {
    // With "All" selected there is nothing to compare, so the table falls back to the size bands rather than showing one row.
    const chosen = $("dim").value, dim = chosen === "All" ? "Size" : chosen;
    const latestBand = [...new Set(bands.map(r => r.as_of))].sort().at(-1);
    $("cmp-note").textContent = `Each group's figures for FY${lastComplete} (the latest year at least 90% filed) and its risk bands as at ${fmtDate(latestBand)}. Groups with fewer than 10 charities are hidden.` +
      (chosen === "All" ? " Showing size bands; choose another breakdown above to compare causes, beneficiary groups or regions." : "") +
      (MULTI[dim] ? ` A charity with several ${MULTI[dim]} counts in each, so the groups overlap and their rows cannot be added together.` : "");
    const figures = (d, g) => {
      const f = fin.find(r => r.dimension === d && r.group === g && r.fy_year === lastComplete);
      const b = bands.find(r => r.dimension === d && r.group === g && r.as_of === latestBand);
      return { n: f?.n, deficit: f?.pct_deficit, months: f?.median_reserve_months, hs: b ? b.pct_high + b.pct_severe : null, severe: b?.pct_severe };
    };
    const line = (g, x) => [g, num(x.n), pct(x.deficit), x.months == null ? "–" : x.months.toFixed(1),
                            x.hs == null ? "–" : pct(x.hs), x.severe == null ? "–" : pct(x.severe)];
    const all = figures("All", "All charities");
    const groups = groupsFor(dim).map(g => ({ g, ...figures(dim, g) }));
    const rows = groups.map(x => el("tr", {}, line(x.g, x).map((c, i) => el("td", { class: i ? "num" : null }, c))));
    if (dim !== "All") rows.push(el("tr", { class: "ref" }, line("All charities", all).map((c, i) => el("td", { class: i ? "num" : null }, c))));  // reference row
    const heads = ["Group", `Charities FY${lastComplete}`, "Running a deficit", "Median free reserves (months)", "High or Severe", "Severe"];
    $("cmp").replaceChildren(el("table", { class: "data" },
      el("thead", {}, el("tr", {}, heads.map((h, i) => el("th", { scope: "col", class: i ? "num" : null }, h)))),
      el("tbody", {}, rows)));
    $("cmp-extra").replaceChildren(...(dim === "Beneficiary" ? beneficiaryNotes(groups, all) : []));
  }

  // Written summary for the beneficiary view, computed from the same figures as the table (it never goes stale).
  function beneficiaryNotes(groups, all) {
    const big = groups.filter(x => (x.n || 0) >= MIN_SUMMARY_N);
    const metrics = [["Running a deficit", "deficit", v => pct(v), true], ["Median free reserves", "months", v => `${v.toFixed(1)} months`, false],
                     ["High or Severe", "hs", v => pct(v), true]];   // [label, key, format, is a percentage]
    const items = []; let widest = null;
    for (const [label, key, fmt, isPct] of metrics) {
      const ok = big.filter(x => x[key] != null);
      if (ok.length < 2 || all[key] == null) continue;
      const lo = ok.reduce((a, x) => x[key] < a[key] ? x : a), hi = ok.reduce((a, x) => x[key] > a[key] ? x : a);
      items.push(el("li", {}, el("strong", {}, `${label}: `), `${fmt(lo[key])} (${lo.g}) to ${fmt(hi[key])} (${hi.g}); all charities ${fmt(all[key])}.`));
      if (isPct) for (const x of ok) { const d = x[key] - all[key]; if (!widest || Math.abs(d) > Math.abs(widest.d)) widest = { d, x, label }; }
    }
    const out = [];
    if (items.length) out.push(el("h3", {}, "How far the beneficiary groups differ"), el("ul", { class: "small" }, items));
    if (widest) out.push(el("p", { class: "small" },
      `The widest gap from the all-charities figure on a percentage measure is ${Math.abs(widest.d).toFixed(1)} percentage points: ${widest.x.g} on “${widest.label}”, ` +
      `${widest.d > 0 ? "above" : "below"} the all-charities figure (${num(widest.x.n)} charities). Groups with fewer than ${MIN_SUMMARY_N} charities are left out of this summary. ` +
      "These are differences between groups of charities, not explanations of them."));
    const c = t.beneficiary;
    out.push(el("p", { class: "muted small" }, (c ? `${c.with_any_pct}% of charities in scope declare at least one beneficiary group (${c.avg_groups} on average); the rest are not shown. ` : "") +
      "Charities choose their own groups when they register, so the classification is self-declared: “The general public/mankind” covers charities that serve everyone, and “Other defined groups” those serving a group not listed."));
    return out;
  }

  function setDim() {
    const sel = $("group"); sel.replaceChildren(...groupsFor($("dim").value).map(g => el("option", { value: g }, g)));
    renderGroup(); renderCompare();
  }
  $("dim").addEventListener("change", setDim);
  $("group").addEventListener("change", renderGroup);
  setDim();
})();
