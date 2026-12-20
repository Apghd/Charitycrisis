// Shared helpers. All data-derived text is inserted with textContent (charity names are untrusted).
export const BANDS = ["Low", "Moderate", "High", "Severe", "Insolvent"];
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

// Accounting style, same rules as the pipeline: negatives in brackets, e.g. (£1.2m); units are
// chosen after rounding so £999,600 shows as £1.0m (never £1000k).
export const money = x => {
  if (x == null || isNaN(x)) return "–";
  const a = Math.abs(x);
  const s = Math.round(a / 1e5) / 10 >= 1000 ? `£${(a / 1e9).toFixed(2)}bn`
          : Math.round(a / 1e3) >= 1000 ? `£${(a / 1e6).toFixed(1)}m`
          : Math.round(a) >= 1000 ? `£${Math.round(a / 1e3)}k` : `£${Math.round(a)}`;
  return x < 0 && Math.round(a) > 0 ? `(${s})` : s;
};

// Search matching that survives phone keyboards: curly quotes, accents, repeated spaces, case.
export const normalise = s => String(s ?? "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "")
  .replace(/[\u2018\u2019\u201b\u02bc\u0060\u00b4]/g, "'").replace(/[\u201c\u201d\u201f]/g, '"')
  .replace(/[\u2013\u2014]/g, "-").replace(/\s+/g, " ").trim().toLowerCase();

export const SITE = "Charity Risk Dashboard";
export const PARTNER = { name: "Eastside People", url: "https://eastsidepeople.org" };

// Overdue accounts: charities must file within 10 months of year end, so the NEXT accounts fall due
// 22 months after the year end of the latest set. Older than that means newer accounts are overdue.
// One constant, used by the ranked list and the charity page, so they cannot disagree.
export const OVERDUE_ACCOUNTS_MONTHS = 22;
export const accountsAgeMonths = (fyEnd, extractDate) => (Date.parse(extractDate) - Date.parse(fyEnd)) / (30.44 * 864e5);
export const overdueAccountsText = months =>
  `Latest accounts are ${Math.floor(months)} months old. Charities must file within 10 months of year end, so newer accounts should already have been filed.`;
export const setTitle = page => { document.title = `${page} · ${SITE}`; };
export const num = (x, d = 0) => x == null || isNaN(x) ? "–" : Number(x).toLocaleString("en-GB", { maximumFractionDigits: d, minimumFractionDigits: d });
export const pct = (x, d = 1) => x == null || isNaN(x) ? "–" : `${Number(x).toFixed(d)}%`;
export const fmtDate = s => s ? new Date(s + "T00:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "–";

export function badge(band) {
  return el("span", { class: `badge band-${band}` }, el("i", { "aria-hidden": "true" }), band || "–");
}

export function registerUrl(org) {
  return `https://register-of-charities.charitycommission.gov.uk/en/charity-search/-/charity-details/${org}/charity-overview`;
}

// Pages that name individual charities (the ranked list, risers, archives and charity pages, which pass active = "").
// Aggregate pages (sector trends, methodology) carry no notice.
const NAMED_PAGES = new Set(["index.html", "risers.html", "archives.html", ""]);

export async function header(active) {
  const pages = [["index.html", "Ranked list"], ["trends.html", "Sector trends"], ["risers.html", "Monthly risers"], ["archives.html", "Archives"],
                 ["methodology.html", "Methodology & limitations"]];
  const nav = el("nav", { class: "main", "aria-label": "Main" },
    pages.map(([href, t]) => el("a", { href, "aria-current": href === active ? "page" : null }, t)));
  const stamp = el("span", { class: "stamp" });
  const brand = el("a", { class: "brand", href: PARTNER.url, rel: "noopener", title: `${PARTNER.name}: ${PARTNER.url}` },
    el("img", { src: "assets/eastside-people-logo.png", alt: `${PARTNER.name} logo`, width: "160", height: "39" }));
  const h = el("header", { class: "site" }, el("div", { class: "wrap" },
    el("a", { class: "title", href: "index.html" }, SITE), nav, stamp, brand));
  document.body.prepend(h);
  const foot = el("footer", { class: "site" }, el("div", { class: "wrap" },
    "Source: Charity Commission for England and Wales, register of charities data extract (Open Government Licence v3.0). ",
    "Scores are an analytical aid, not a finding about any charity. ",
    el("a", { href: "methodology.html" }, "Method and limitations"), ".",
    el("br", {}), `A project of ${PARTNER.name}, experts in charity change and transformation: `,
    el("a", { href: PARTNER.url, rel: "noopener" }, PARTNER.url.replace("https://", "")), "."));
  document.body.append(foot);
  if (NAMED_PAGES.has(active)) {
    // Placed after the header, not inside <main>, because some pages (charity.html) replace main's contents once data loads.
    h.after(el("div", { class: "wrap internal-notice" }, el("p", { class: "notice", id: "internal-notice" },
      el("strong", {}, "Internal use only. "),
      "These scores are indicative, not a finding about any charity. Please do not share this page, or quote or cite its scores, outside the team.")));
  }
  scrollReveal();
  try {
    const m = await getJSON("data/meta.json");
    stamp.textContent = `Register extract ${fmtDate(m.extract_date)} · scoring ${m.config_version}`;
    const ageDays = (Date.now() - Date.parse(m.generated_utc)) / 864e5;
    if (ageDays > 35) {   // monthly update (1st, retried 2nd-3rd): older than this means it has not run
      document.querySelector("main")?.prepend(el("p", { class: "notice notice-warn", role: "alert" },
        el("strong", {}, "Out of date. "),
        `This data was last updated ${fmtDate(m.generated_utc.slice(0, 10))}; the monthly update (due on the 1st) has not run since. Figures may have changed on the register.`));
    }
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

// Score scale shown at the top of the dashboard; ranges come from the live config (meta.bands).
export function scoreScale(meta) {
  const b = meta.bands, ins = (meta.thresholds || {}).insolvent || {};
  const top = ins.other_max_score ?? 99.9;
  const rows = [["Low", `0–${(b.moderate - 0.1).toFixed(1)}`], ["Moderate", `${b.moderate}–${(b.high - 0.1).toFixed(1)}`],
                ["High", `${b.high}–${(b.severe - 0.1).toFixed(1)}`], ["Severe", `${b.severe}–${top}`]];
  if (ins.enabled) rows.push(["Insolvent", String(ins.score)]);
  return el("section", { class: "scale", "aria-label": "How to read the risk score" },
    el("p", { class: "scale-head" }, el("strong", {}, "Risk score: "), "0 is very low risk; 100 is insolvent",
      ins.enabled ? " (the Charity Commission register shows the charity as insolvent or in administration)." : "."),
    el("ol", { class: "scale-bands" }, rows.map(([band, range]) => el("li", {}, badge(band), el("span", { class: "scale-range" }, range)))));
}

// Scroll reveal: blocks and table rows below the fold rise out of a soft blur as they scroll into view.
// Only elements still off-screen are hidden, so nothing visible on load ever flickers.
// No IntersectionObserver, or the reader prefers reduced motion: nothing is hidden.
// The classes are removed after the transition, so the elements' own hover transitions come back.
const REVEAL = "main > *, #body > *, .grid2 > *, table.data > tbody > tr:not(.detail-row), footer.site";
function scrollReveal() {
  if (!("IntersectionObserver" in window) || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const show = (t, i) => {
    const delay = Math.min(i, 5) * 90;
    io.unobserve(t);
    t.style.transitionDelay = `${delay}ms`;
    t.classList.add("sr-in");
    setTimeout(() => { t.classList.remove("sr", "sr-in"); t.style.transitionDelay = ""; }, 1250 + delay);
  };
  const io = new IntersectionObserver(entries => entries.filter(e => e.isIntersecting).forEach((e, i) => show(e.target, i)),
    { rootMargin: "0px 0px -12% 0px" });
  // The last items on a page may never get 12% above the bottom edge: at the bottom, show whatever is on screen.
  let ticking = false;
  addEventListener("scroll", () => {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(() => {
      ticking = false;
      if (scrollY + innerHeight < document.documentElement.scrollHeight - 4) return;
      [...document.querySelectorAll(".sr:not(.sr-in)")].filter(n => n.getBoundingClientRect().top < innerHeight).forEach(show);
    });
  }, { passive: true });
  const scan = root => {
    if (!(root instanceof Element)) return;
    const found = [root, ...root.querySelectorAll(REVEAL)].filter(n =>
      n.matches(REVEAL) && !n.classList.contains("sr") && !n.querySelector(REVEAL)    // containers: their children reveal instead
      && !n.closest("details:not([open])"));                                        // collapsed "view as table" stays as it is
    const below = found.filter(n => n.getBoundingClientRect().top >= innerHeight);     // measure all first, then write
    below.forEach(n => { n.classList.add("sr"); io.observe(n); });
  };
  scan(document.body);
  // Most pages build their content after fetching data, so watch for blocks added later.
  new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(scan)))
    .observe(document.body, { childList: true, subtree: true });
}
