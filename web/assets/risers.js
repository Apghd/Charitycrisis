import { badge, el, failNotice, fmtDate, getJSON, header } from "./common.js";

const body = document.getElementById("body");

function table(list, names) {
  if (!list.length) return el("p", { class: "muted" }, "No charity's score rose in this period.");
  return el("div", { class: "table-scroll" }, el("table", { class: "data" },
    el("thead", {}, el("tr", {}, ["Charity", "Band", "Score", "Change", "What changed"].map((h, i) =>
      el("th", { scope: "col", class: i === 2 || i === 3 ? "num" : null }, h)))),
    el("tbody", {}, list.map(r => el("tr", {},
      el("td", {}, el("a", { href: `charity.html?no=${r.registered_charity_number}` }, names[r.organisation_number] || `Charity ${r.registered_charity_number}`),
         el("div", { class: "muted small" }, `No. ${r.registered_charity_number}`)),
      el("td", {}, r.band_change > 0 ? el("span", {}, badge(r.band_prev), " → ", badge(r.band)) : badge(r.band)),
      el("td", { class: "num" }, `${r.overall_score_prev.toFixed(1)} → ${r.overall_score.toFixed(1)}`),
      el("td", { class: "num" }, `+${r.delta.toFixed(1)}`),
      el("td", { class: "reasons small" }, r.drivers))))));
}

(async () => {
  let meta, rz, d;
  try { meta = await header("risers.html"); [rz, d] = await Promise.all([getJSON("data/risers.json"), getJSON("data/charities.json")]); }
  catch (e) { failNotice(body, e); return; }
  const oi = d.columns.indexOf("org"), ni = d.columns.indexOf("name");
  const names = Object.fromEntries(d.rows.map(r => [r[oi], r[ni]]));
  if (rz.status !== "ok") {
    body.replaceChildren(el("p", { class: "notice" },
      `History is still building. The site has ${rz.snapshots.length} dated snapshot${rz.snapshots.length === 1 ? "" : "s"} so far `,
      rz.snapshots.length ? `(first: ${fmtDate(rz.snapshots[0])}). ` : ". ",
      "Risers appear once there are two monthly snapshots to compare. The site updates on the 1st of each month."));
    return;
  }
  const parts = [el("h2", {}, "Since the previous monthly update"),
    el("p", { class: "muted small" }, `Snapshot of ${fmtDate(rz.from)} compared with ${fmtDate(rz.to)}. Charities moving up a band are listed first, then by size of rise (top 100).`,
      rz.partial_window && rz.rolling.length ? " There is not yet a snapshot a full month earlier, so this compares with the earliest one under the current scoring method." : ""),
    rz.rolling.length ? table(rz.rolling, names) : el("p", { class: "notice" }, rz.rolling_message || "No comparable snapshots yet.")];
  if (rz.months.length) {
    const sel = el("select", { id: "month" }, [...rz.months].reverse().map((m, i) => el("option", { value: String(rz.months.length - 1 - i) }, m.month)));
    const holder = el("div", {});
    const show = () => { const m = rz.months[Number(sel.value)];
      if (m.method_changed) { holder.replaceChildren(el("p", { class: "notice" }, el("strong", {}, "Scoring method changed. "),
        `Between ${fmtDate(m.from)} (${m.method_from}) and ${fmtDate(m.to)} (${m.method_to}) the scoring method changed, so scores from before and after cannot be compared and no list is shown for ${m.month}. See the changelog on the methodology page.`)); return; }
      holder.replaceChildren(el("p", { class: "muted small" }, `Last snapshot of the previous month (${fmtDate(m.from)}) compared with the last snapshot of ${m.month} (${fmtDate(m.to)}).`), table(m.risers, names)); };
    sel.addEventListener("change", show);
    parts.push(el("h2", {}, "Earlier months"), el("div", { class: "filters" }, el("label", {}, "Month", sel)), holder);
    show();
  }
  parts.push(el("p", { class: "muted small" }, "Scores are only compared between snapshots made with the same scoring method. When the method changes, the affected period shows no list rather than rises caused by the change itself. See the changelog on the methodology page."));
  body.replaceChildren(...parts);
})();
