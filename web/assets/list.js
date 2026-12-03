import { BANDS, OVERDUE_ACCOUNTS_MONTHS, accountsAgeMonths, badge, csvDownload, el, failNotice, fmtDate, getJSON, header, lagNotice, money, normalise, overdueAccountsText, scoreScale } from "./common.js";
import { detailPanel } from "./breakdown.js";

const PER_PAGE = 50;
const $ = id => document.getElementById(id);
const params = new URLSearchParams(location.search);
let rows = [], causes = [], view = [], page = 0, meta;
const open = new Set();  // orgs whose detail row is expanded

function fill(select, values, current) {
  for (const v of values) select.append(el("option", { value: v }, v));
  if (current && values.includes(current)) select.value = current;
}

function apply() {
  const q = normalise($("q").value), qDigits = q.replace(/\D/g, ""), band = $("band").value, size = $("size").value,
        cause = $("cause").value, region = $("region").value, ci = causes.indexOf(cause);
  view = rows.filter(r =>
    (!q || r.key.includes(q) || (qDigits.length >= 4 && qDigits === q.replace(/\s/g, "") && String(r.regno) === qDigits)) &&
    (!band || r.band === band) && (!size || r.size === size) && (!region || r.region === region) &&
    (!cause || r.causes.includes(ci)));
  const p = new URLSearchParams();
  for (const k of ["q", "band", "size", "cause", "region"]) if ($(k).value) p.set(k, $(k).value);
  history.replaceState(null, "", p.toString() ? `?${p}` : location.pathname);
  page = 0; render();
}

// Flag only when the NEXT accounts are already overdue (see OVERDUE_ACCOUNTS_MONTHS); none on file is said plainly.
function accountsCell(r) {
  if (!r.fy_end) return el("td", { class: "small acct-none" }, "No accounts in extract");
  const months = accountsAgeMonths(r.fy_end, meta.extract_date);
  return el("td", { class: "small" }, fmtDate(r.fy_end),
    months > OVERDUE_ACCOUNTS_MONTHS ? el("span", { class: "overdue-acct", title: overdueAccountsText(months),
      "aria-label": `Overdue accounts. ${overdueAccountsText(months)}` }, "Overdue") : null);
}

function render() {
  const pages = Math.max(1, Math.ceil(view.length / PER_PAGE));
  page = Math.min(page, pages - 1);
  $("count").textContent = `${view.length.toLocaleString("en-GB")} of ${rows.length.toLocaleString("en-GB")} charities. ` +
    `Rank is the position among all ${rows.length.toLocaleString("en-GB")}, whatever the filters.`;
  $("page").textContent = `Page ${page + 1} of ${pages}`;
  $("prev").disabled = page === 0; $("next").disabled = page >= pages - 1;
  const trs = [];
  for (const r of view.slice(page * PER_PAGE, (page + 1) * PER_PAGE)) {
    const btn = el("button", { type: "button", class: "toggle", "aria-expanded": String(open.has(r.org)),
      "aria-controls": open.has(r.org) ? `d-${r.org}` : null, "aria-label": `${open.has(r.org) ? "Hide" : "Show"} key figures for ${r.name}`,
      title: "Key figures and score breakdown" },
      open.has(r.org) ? "−" : "+");
    const tr = el("tr", {},
      el("td", {}, btn),
      el("td", { class: "num" }, r.rank.toLocaleString("en-GB")),
      el("td", {}, el("a", { href: `charity.html?no=${r.regno}` }, r.name), el("div", { class: "muted small" }, `No. ${r.regno}`)),
      el("td", {}, badge(r.band)),
      el("td", { class: "num" }, r.score.toFixed(1)),
      el("td", { class: "num" }, money(r.income)),
      el("td", {}, r.region),
      accountsCell(r),
      el("td", { class: "reasons small" }, r.summary));
    btn.addEventListener("click", () => toggle(r, tr, btn));
    trs.push(tr);
    if (open.has(r.org)) trs.push(detailRow(r));
  }
  if (!view.length) {
    const reset = el("button", { type: "button" }, "Clear search and filters");
    reset.addEventListener("click", () => $("reset").click());
    trs.push(el("tr", { class: "empty-row" }, el("td", { colspan: "9" },
      el("p", {}, "No charities match. Check the spelling, or search by charity number."), reset)));
  }
  $("list").tBodies[0].replaceChildren(...trs);
}

function detailRow(r) {
  const td = el("td", { colspan: "9" }, el("div", { class: "detail-panel muted small" }, "Loading figures…"));
  const tr = el("tr", { class: "detail-row", id: `d-${r.org}` }, td);
  getJSON(`data/detail/${r.org % meta.n_shards}.json`)
    .then(d => td.replaceChildren(d[String(r.org)] ? detailPanel(d[String(r.org)]) : el("div", { class: "detail-panel" }, "No detail available.")))
    .catch(e => td.replaceChildren(el("div", { class: "detail-panel" }, `Could not load figures (${e.message}).`)));
  return tr;
}

function toggle(r, tr, btn) {
  if (open.has(r.org)) {
    open.delete(r.org);
    document.getElementById(`d-${r.org}`)?.remove();
  } else {
    open.add(r.org);
    tr.after(detailRow(r));
  }
  const on = open.has(r.org);
  btn.setAttribute("aria-expanded", String(on));
  if (on) btn.setAttribute("aria-controls", `d-${r.org}`); else btn.removeAttribute("aria-controls");
  btn.setAttribute("aria-label", `${on ? "Hide" : "Show"} key figures for ${r.name}`);
  btn.textContent = on ? "−" : "+";
}

(async () => {
  try { meta = await header("index.html"); } catch (e) { failNotice(document.querySelector("main"), e); return; }
  $("scale").replaceWith(scoreScale(meta));
  $("lag").replaceWith(lagNotice(meta));
  try {
    const d = await getJSON("data/charities.json");
    const ix = Object.fromEntries(d.columns.map((c, i) => [c, i]));
    causes = d.causes;
    rows = d.rows.map((r, i) => ({ rank: i + 1, org: r[ix.org], regno: r[ix.regno], name: r[ix.name], key: normalise(r[ix.name]), band: r[ix.band],
      score: r[ix.score], size: r[ix.size], region: r[ix.region], causes: r[ix.causes], fy_end: r[ix.fy_end],
      income: r[ix.income], summary: r[ix.summary] }));
  } catch (e) { failNotice(document.querySelector("main"), e); return; }
  fill($("band"), BANDS, params.get("band"));
  const sizes = Object.keys(meta.size_bands || {});
  if (rows.some(r => r.size === "Not known")) sizes.push("Not known");
  fill($("size"), sizes, params.get("size"));
  fill($("cause"), causes, params.get("cause"));
  fill($("region"), [...new Set(rows.map(r => r.region))].sort(), params.get("region"));
  $("q").value = params.get("q") || "";
  let t;
  $("q").addEventListener("input", () => { clearTimeout(t); t = setTimeout(apply, 150); });
  for (const id of ["band", "size", "cause", "region"]) $(id).addEventListener("change", apply);
  $("reset").addEventListener("click", () => { for (const id of ["q", "band", "size", "cause", "region"]) $(id).value = ""; apply(); });
  $("prev").addEventListener("click", () => { page--; render(); scrollTo(0, 0); });
  $("next").addEventListener("click", () => { page++; render(); scrollTo(0, 0); });
  $("csv").addEventListener("click", () => csvDownload(`charity-risk-${meta.extract_date}.csv`,
    ["rank", "charity_number", "name", "band", "score", "latest_income", "size", "region", "accounts_to", "main_reasons", "register_url"],
    view.map(r => [r.rank, r.regno, r.name, r.band, r.score, r.income, r.size, r.region, r.fy_end, r.summary,
                   `https://register-of-charities.charitycommission.gov.uk/en/charity-search/-/charity-details/${r.org}/charity-overview`])));
  apply();
})();
