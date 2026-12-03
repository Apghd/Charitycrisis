// Monthly archive: view one month's ranking and factor scores, compare two months, download CSV.
// Files are gzipped JSON (data/archive/YYYY-MM.json.gz), unpacked in the browser.
import { BANDS, badge, csvDownload, el, failNotice, fmtDate, getJSON, header, normalise } from "./common.js";

const body = document.getElementById("body");
const PER_PAGE = 50;
const SHORT = { deficit: "Deficits", reserves: "Reserves", filings: "Filings", regulatory: "Regulatory",
  income_decline: "Income fall", liquidity: "Liquidity", cost_growth: "Spending vs income", trustees: "Trustees",
  govt_dependency: "Govt dependency", pension: "Pension (flag)" };
const cache = {};

async function loadMonth(entry) {
  if (cache[entry.month]) return cache[entry.month];
  const res = await fetch(`data/archive/${entry.file}`, { cache: "no-cache" });
  if (!res.ok) throw new Error(`${entry.file}: HTTP ${res.status}`);
  if (typeof DecompressionStream === "undefined") throw new Error("this browser cannot unpack the archive file; use the download link instead");
  const text = await new Response(res.body.pipeThrough(new DecompressionStream("gzip"))).text();
  const d = JSON.parse(text);
  const ix = Object.fromEntries(d.columns.map((c, i) => [c, i]));
  d.records = d.rows.map(r => Object.fromEntries(d.columns.map((c, i) => [c, r[i]])));
  d.byOrg = new Map(d.records.map(r => [r.org, r]));
  d.ix = ix;
  cache[entry.month] = d;
  return d;
}

const monthLabel = e => `${new Date(e.month + "-01T00:00:00").toLocaleDateString("en-GB", { month: "long", year: "numeric" })} (extract ${fmtDate(e.extract_date)})`;

function factorText(r) {
  return Object.keys(SHORT).filter(k => r[`score_${k}`] != null && r[`score_${k}`] > 0)
    .map(k => `${SHORT[k]} ${Math.round(r[`score_${k}`])}`).join(" · ") || "all factors 0";
}

const monthShort = e => new Date(e.month + "-01T00:00:00").toLocaleDateString("en-GB", { month: "long", year: "numeric" });

function select(id, entries, value) {
  const s = el("select", { id }, entries.map(e => el("option", { value: e.month }, monthShort(e))));
  if (value) s.value = value;
  return s;
}

function bandCounts(e) {
  return el("div", { class: "arch-counts" }, BANDS.filter(b => e.band_counts[b] != null).map(b =>
    el("span", {}, badge(b), ` ${e.band_counts[b].toLocaleString("en-GB")}`)));
}

// ---------------------------------------------------------------- one month's ranking
function rankingView(d, entry) {
  const q = el("input", { type: "search", id: "arch-q", autocomplete: "off" });
  const band = el("select", { id: "arch-band" }, el("option", { value: "" }, "All bands"), BANDS.map(b => el("option", { value: b }, b)));
  const dl = el("button", { type: "button" }, "Download this month (CSV)");
  const count = el("p", { class: "muted small", "aria-live": "polite" });
  const tbody = el("tbody", {});
  const prev = el("button", { type: "button" }, "Previous"), next = el("button", { type: "button" }, "Next"), pg = el("span", { class: "muted small" });
  let view = d.records, page = 0;
  const render = () => {
    const pages = Math.max(1, Math.ceil(view.length / PER_PAGE)); page = Math.min(page, pages - 1);
    count.textContent = `${view.length.toLocaleString("en-GB")} of ${d.records.length.toLocaleString("en-GB")} charities in ${monthLabel(entry)}.`;
    pg.textContent = `Page ${page + 1} of ${pages}`; prev.disabled = page === 0; next.disabled = page >= pages - 1;
    const rows = view.slice(page * PER_PAGE, (page + 1) * PER_PAGE).map(r => el("tr", {},
      el("td", { class: "num" }, r.rank.toLocaleString("en-GB")),
      el("td", {}, el("a", { href: `charity.html?no=${r.regno}` }, r.name), el("div", { class: "muted small" }, `No. ${r.regno}`)),
      el("td", {}, badge(r.band)),
      el("td", { class: "num" }, Number(r.score).toFixed(1)),
      el("td", { class: "small muted" }, factorText(r))));
    tbody.replaceChildren(...(rows.length ? rows : [el("tr", {}, el("td", { colspan: "5" }, "No charities match."))]));
  };
  const apply = () => {
    const n = normalise(q.value), digits = n.replace(/\D/g, "");
    view = d.records.filter(r => (!band.value || r.band === band.value) &&
      (!n || normalise(r.name).includes(n) || (digits.length >= 4 && String(r.regno) === digits)));
    page = 0; render();
  };
  let t; q.addEventListener("input", () => { clearTimeout(t); t = setTimeout(apply, 150); });
  band.addEventListener("change", apply);
  prev.addEventListener("click", () => { page--; render(); });
  next.addEventListener("click", () => { page++; render(); });
  dl.addEventListener("click", () => csvDownload(`charity-risk-archive-${entry.month}.csv`, d.columns, d.rows));
  render();
  return el("section", { class: "card" },
    el("h2", { style: "margin-top:0" }, "Ranking"),
    el("p", { class: "muted small" }, `Scoring method ${entry.config_version}. Each row shows the overall score and every factor that scored above 0 (0–100, higher = more risk). The link opens today's detail for that charity, not the archived month.`),
    bandCounts(entry),
    el("form", { class: "filters", onsubmit: "return false" },
      el("label", {}, "Search name or charity number", q), el("label", {}, "Band", band), dl),
    count,
    el("div", { class: "table-scroll" }, el("table", { class: "data", id: "arch-table" },
      el("thead", {}, el("tr", {}, [["Rank", 1], ["Charity", 0], ["Band", 0], ["Score", 1], ["Factor scores", 0]].map(([h, n]) =>
        el("th", { scope: "col", class: n ? "num" : null }, h)))), tbody)),
    el("div", { class: "pager" }, prev, pg, next));
}

// ---------------------------------------------------------------- compare two months
function compareView(a, ea, b, eb) {
  // a = later month, b = earlier month
  const both = a.records.filter(r => b.byOrg.has(r.org)).map(r => ({ r, p: b.byOrg.get(r.org), d: r.score - b.byOrg.get(r.org).score }));
  const entered = a.records.filter(r => !b.byOrg.has(r.org));
  const left = b.records.filter(r => !a.byOrg.has(r.org));
  const up = both.filter(x => BANDS.indexOf(x.r.band) > BANDS.indexOf(x.p.band)).length;
  const down = both.filter(x => BANDS.indexOf(x.r.band) < BANDS.indexOf(x.p.band)).length;
  const matrix = el("table", { class: "data compact" },
    el("caption", { class: "muted small", style: "text-align:left;caption-side:top" }, `Rows: band in ${eb.month}. Columns: band in ${ea.month}.`),
    el("thead", {}, el("tr", {}, el("th", { scope: "col" }, ""), BANDS.map(x => el("th", { scope: "col", class: "num" }, x)))),
    el("tbody", {}, BANDS.map(fr => el("tr", {}, el("th", { scope: "row" }, fr),
      BANDS.map(to => { const n = both.filter(x => x.p.band === fr && x.r.band === to).length;
        return el("td", { class: "num" + (fr === to ? " muted" : "") }, n ? n.toLocaleString("en-GB") : "–"); })))));
  const moveTable = (list, caption) => el("div", { class: "table-scroll" }, el("table", { class: "data compact" },
    el("caption", { class: "muted small", style: "text-align:left;caption-side:top" }, caption),
    el("thead", {}, el("tr", {}, ["Charity", "Band", "Score", "Change"].map((h, i) => el("th", { scope: "col", class: i > 1 ? "num" : null }, h)))),
    el("tbody", {}, list.length ? list.map(x => el("tr", {},
      el("td", {}, el("a", { href: `charity.html?no=${x.r.regno}` }, x.r.name)),
      el("td", {}, x.p.band === x.r.band ? badge(x.r.band) : el("span", {}, badge(x.p.band), " → ", badge(x.r.band))),
      el("td", { class: "num" }, `${Number(x.p.score).toFixed(1)} → ${Number(x.r.score).toFixed(1)}`),
      el("td", { class: "num" }, `${x.d > 0 ? "+" : ""}${x.d.toFixed(1)}`))) : [el("tr", {}, el("td", { colspan: "4" }, "None."))])));
  const risers = both.filter(x => x.d > 0).sort((x, y) => y.d - x.d).slice(0, 25);
  const fallers = both.filter(x => x.d < 0).sort((x, y) => x.d - y.d).slice(0, 25);
  const scopeList = (list, caption) => el("details", { class: "tableview" }, el("summary", {}, caption),
    el("ul", { class: "small" }, list.slice(0, 200).map(r => el("li", {}, `${r.name} (No. ${r.regno}) · `, badge(r.band), ` ${Number(r.score).toFixed(1)}`))),
    list.length > 200 ? el("p", { class: "muted small" }, `…and ${list.length - 200} more (see the CSV download).`) : null);
  return el("div", {},
    ea.config_version !== eb.config_version ? el("p", { class: "notice notice-warn" }, el("strong", {}, "Scoring method changed. "),
      `${eb.month} used ${eb.config_version}; ${ea.month} used ${ea.config_version}. Part of any change between these months comes from the method, not the charities. See the methodology page.`) : null,
    el("div", { class: "stats" },
      [["Moved up a band", up], ["Moved down a band", down], ["Same band", both.length - up - down],
       ["New in scope", entered.length], ["Left scope", left.length]].map(([k, v]) =>
        el("div", { class: "stat" }, el("div", { class: "stat-label" }, k), el("div", { class: "stat-value" }, v.toLocaleString("en-GB"))))),
    el("h3", {}, "Band movements"), el("div", { class: "table-scroll" }, matrix),
    el("div", { class: "grid2" }, moveTable(risers, `Biggest rises (top ${risers.length})`), moveTable(fallers, `Biggest falls (top ${fallers.length})`)),
    scopeList(entered, `Charities new in scope in ${ea.month} (${entered.length}): income rose above £500k or newly registered`),
    scopeList(left, `Charities that left scope by ${ea.month} (${left.length}): income fell to £500k or below, or removed from the register`));
}

(async () => {
  let idx;
  try { await header("archives.html"); idx = await getJSON("data/archive/index.json"); }
  catch (e) { failNotice(body, e); return; }
  const months = [...idx.months].sort((x, y) => y.month.localeCompare(x.month));   // newest first
  if (!months.length) { body.replaceChildren(el("p", { class: "notice" }, "No months archived yet. The first archive is saved by the monthly update on the 1st.")); return; }
  const pick = select("arch-month", months, months[0].month);
  const holder = el("div", {}), cmpHolder = el("div", {});
  const cmpPick = select("arch-compare", months, (months[1] || months[0]).month);
  const showMonth = async () => {
    const e = months.find(m => m.month === pick.value);
    holder.replaceChildren(el("p", { class: "muted" }, "Loading month…"));
    try { holder.replaceChildren(rankingView(await loadMonth(e), e)); } catch (err) {
      holder.replaceChildren(el("p", { class: "notice" }, `Could not open ${e.month} (${err.message}). `, el("a", { href: `data/archive/${e.file}`, download: e.file }, "Download the file")));
    }
  };
  const showCompare = async () => {
    const ea = months.find(m => m.month === pick.value), eb = months.find(m => m.month === cmpPick.value);
    if (months.length < 2) { cmpHolder.replaceChildren(el("p", { class: "muted" }, "Comparison needs two archived months. The next month is added on the 1st.")); return; }
    if (ea.month === eb.month) { cmpHolder.replaceChildren(el("p", { class: "muted" }, "Choose two different months to compare.")); return; }
    const [later, earlier] = ea.month > eb.month ? [ea, eb] : [eb, ea];
    cmpHolder.replaceChildren(el("p", { class: "muted" }, "Comparing…"));
    try { cmpHolder.replaceChildren(compareView(await loadMonth(later), later, await loadMonth(earlier), earlier)); }
    catch (err) { cmpHolder.replaceChildren(el("p", { class: "notice" }, `Could not compare (${err.message}).`)); }
  };
  pick.addEventListener("change", () => { showMonth(); showCompare(); });
  cmpPick.addEventListener("change", showCompare);
  body.replaceChildren(
    el("form", { class: "filters", onsubmit: "return false" }, el("label", {}, "Month", pick), el("label", {}, "Compare with", cmpPick)),
    el("p", { class: "muted small" }, `${months.length} month${months.length === 1 ? "" : "s"} archived. Each file is about ${(months[0].size_bytes / 1e6).toFixed(1)} MB.`),
    holder,
    el("section", { class: "card" }, el("h2", { style: "margin-top:0" }, "Compare months"), cmpHolder));
  showMonth(); showCompare();
})();

