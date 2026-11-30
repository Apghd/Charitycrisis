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
      yFormat: v => `${v.toFixed(1)} mo`, note: incNote });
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

  function renderCompare() {
    const dim = $("dim").value;
    const latestBand = [...new Set(bands.map(r => r.as_of))].sort().at(-1);
    $("cmp-note").textContent = `Each group's figures for FY${lastComplete} (the latest year at least 90% filed) and its risk bands as at ${fmtDate(latestBand)}. Groups with fewer than 10 charities are hidden. A charity with several causes counts in each.`;
    const rows = groupsFor(dim).map(g => {
      const f = fin.find(r => r.dimension === dim && r.group === g && r.fy_year === lastComplete);
      const b = bands.find(r => r.dimension === dim && r.group === g && r.as_of === latestBand);
      return [g, num(f?.n), pct(f?.pct_deficit), f?.median_reserve_months == null ? "–" : f.median_reserve_months.toFixed(1),
              b ? pct(b.pct_high + b.pct_severe) : "–", b ? pct(b.pct_severe) : "–"];
    });
    const heads = ["Group", `Charities FY${lastComplete}`, "Running a deficit", "Median free reserves (months)", "High or Severe", "Severe"];
    $("cmp").replaceChildren(el("table", { class: "data" },
      el("thead", {}, el("tr", {}, heads.map((h, i) => el("th", { scope: "col", class: i ? "num" : null }, h)))),
      el("tbody", {}, rows.map(r => el("tr", {}, r.map((c, i) => el("td", { class: i ? "num" : null }, c)))))));
  }

  function setDim() {
    const sel = $("group"); sel.replaceChildren(...groupsFor($("dim").value).map(g => el("option", { value: g }, g)));
    renderGroup(); renderCompare();
  }
  $("dim").addEventListener("change", setDim);
  $("group").addEventListener("change", renderGroup);
  setDim();
})();
