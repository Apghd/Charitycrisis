// Shared helpers. All data-derived text is inserted with textContent (charity names are untrusted).
export const BANDS = ["Low", "Moderate", "High", "Severe"];
const cache = {};

export async function getJSON(path) {
  if (!cache[path]) cache[path] = fetch(path, { cache: "no-cache" }).then(r => {
    if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
    return r.json();
  });
  return cache[path];
}

export function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null) continue;
    if (k === "class") e.className = v;
    else if (k === "text") e.textContent = v;
    else e.setAttribute(k, v);
  }
  for (const k of kids.flat()) if (k != null) e.append(k instanceof Node ? k : document.createTextNode(String(k)));
  return e;
}

export const money = x => {
  if (x == null || isNaN(x)) return "–";
  const s = x < 0 ? "-" : "", a = Math.abs(x);
  return a >= 1e9 ? `${s}£${(a / 1e9).toFixed(2)}bn` : a >= 1e6 ? `${s}£${(a / 1e6).toFixed(a >= 1e8 ? 0 : 1)}m`
       : a >= 1e3 ? `${s}£${Math.round(a / 1e3)}k` : `${s}£${Math.round(a)}`;
};
export const num = (x, d = 0) => x == null || isNaN(x) ? "–" : Number(x).toLocaleString("en-GB", { maximumFractionDigits: d, minimumFractionDigits: d });
export const pct = (x, d = 1) => x == null || isNaN(x) ? "–" : `${Number(x).toFixed(d)}%`;
export const fmtDate = s => s ? new Date(s + "T00:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "–";

export function badge(band) {
  return el("span", { class: `badge band-${band}` }, el("i", { "aria-hidden": "true" }), band || "–");
}

export function registerUrl(org) {
  return `https://register-of-charities.charitycommission.gov.uk/en/charity-search/-/charity-details/${org}/charity-overview`;
}

export async function header(active) {
  const pages = [["index.html", "Ranked list"], ["trends.html", "Sector trends"], ["risers.html", "Monthly risers"],
                 ["methodology.html", "Methodology & limitations"]];
  const nav = el("nav", { class: "main", "aria-label": "Main" },
    pages.map(([href, t]) => el("a", { href, "aria-current": href === active ? "page" : null }, t)));
  const stamp = el("span", { class: "stamp" });
  const h = el("header", { class: "site" }, el("div", { class: "wrap" },
    el("a", { class: "title", href: "index.html" }, "Charity Risk Dashboard"), nav, stamp));
  document.body.prepend(h);
  const foot = el("footer", { class: "site" }, el("div", { class: "wrap" },
    "Source: Charity Commission for England and Wales, register of charities data extract (Open Government Licence v3.0). ",
    "Scores are an analytical aid, not a finding about any charity. ",
    el("a", { href: "methodology.html" }, "Method and limitations"), "."));
  document.body.append(foot);
  try {
    const m = await getJSON("data/meta.json");
    stamp.textContent = `Register extract ${fmtDate(m.extract_date)} · scoring ${m.config_version}`;
    return m;
  } catch (e) {
    stamp.textContent = "Data unavailable";
    throw e;
  }
}

export function lagNotice(meta) {
  const share = meta && meta.share_latest_accounts_over_12m_old != null ? Math.round(meta.share_latest_accounts_over_12m_old * 100) : null;
  return el("p", { class: "notice", role: "note" },
    el("strong", {}, "Accounts lag. "),
    "Charities file accounts up to 10 months after their year end, so scores describe the recent past, not today. ",
    meta ? `The median latest accounts on file end ${fmtDate(meta.median_latest_fy_end)}` : "",
    share != null ? `; ${share}% of charities' latest accounts ended more than 12 months before the extract.` : ".");
}

export function tableView(caption, headers, rows) {
  const t = el("table", { class: "data" }, el("caption", { class: "muted small", style: "text-align:left;caption-side:top" }, caption),
    el("thead", {}, el("tr", {}, headers.map(h => el("th", { class: h.num ? "num" : null, scope: "col" }, h.label)))),
    el("tbody", {}, rows.map(r => el("tr", {}, r.map((c, i) => el("td", { class: headers[i].num ? "num" : null }, c))))));
  return el("details", { class: "tableview" }, el("summary", {}, "Show as table"), el("div", { class: "table-scroll" }, t));
}

export function csvDownload(filename, headers, rows) {
  const esc = v => { const s = v == null ? "" : String(v); return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
  const blob = new Blob(["﻿" + [headers, ...rows].map(r => r.map(esc).join(",")).join("\n")], { type: "text/csv" });
  const a = el("a", { href: URL.createObjectURL(blob), download: filename });
  document.body.append(a); a.click(); a.remove();
}

export function failNotice(container, err) {
  container.replaceChildren(el("p", { class: "notice" }, `Could not load data (${err.message}).`));
}
