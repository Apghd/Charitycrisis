// Minimal SVG charts: line chart (crosshair + tooltip) and horizontal 100% stacked bars (per-segment tooltip).
// Text from data is always set with textContent.
import { el } from "./common.js";

const NS = "http://www.w3.org/2000/svg";
const svgEl = (tag, attrs = {}) => {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v != null) e.setAttribute(k, v);
  return e;
};
const css = v => `var(${v})`;

// Clean axis: a "nice" step (1, 2, 2.5 or 5 x 10^k) and a max that is a whole number of steps.
function niceScale(v, ticks = 4) {
  if (!(v > 0)) return { max: 1, step: 0.25 };
  const raw = v / ticks, p = Math.pow(10, Math.floor(Math.log10(raw))), n = raw / p;
  const step = (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
  return { max: Math.ceil(v / step - 1e-9) * step, step };
}

function legend(items, kind) {
  return el("div", { class: "legend" }, items.map(it =>
    el("span", {}, el("i", { class: kind, style: `background:${css(it.color)}`, "aria-hidden": "true" }), it.name)));
}

function tooltip(box) {
  const t = el("div", { class: "tip", role: "status" });
  box.append(t);
  return {
    show(x, y, title, rows) {
      t.replaceChildren(el("div", {}, title), ...rows.map(r =>
        el("div", { class: "row" }, r.color ? el("i", { style: `background:${css(r.color)}` }) : null, el("b", {}, r.value), r.name)));
      t.style.display = "block";
      const bw = box.clientWidth, tw = t.offsetWidth;
      t.style.left = `${Math.min(Math.max(0, x + 12), bw - tw)}px`;
      t.style.top = `${Math.max(0, y - t.offsetHeight - 8)}px`;
    },
    hide() { t.style.display = "none"; },
  };
}

/**
 * opts: { categories: [str], series: [{name, color: '--series-1', values: [num|null]}],
 *         yFormat: fn, height, hollow: Set(index) (incomplete points), note,
 *         yMin: number (optional lower bound for quantities that never approach zero; moves down if data goes below it,
 *               so no point is ever clipped, and the chart states that the axis does not start at zero) }
 */
export function lineChart(container, opts) {
  const box = el("div", { class: "chart" });
  container.replaceChildren();
  if (opts.series.length > 1) container.append(legend(opts.series, "line"));
  container.append(box);
  const tip = tooltip(box);
  const fmt = opts.yFormat || (v => String(v));
  const H = opts.height || 240, m = { t: 14, r: 24, b: 28, l: 56 };
  // Right margin sized to the longest direct end-label so it is never clipped (mono ~7.4px/char at 11-12px).
  const endLabel = s => { const v = [...s.values].reverse().find(x => x != null);
    return v == null ? "" : (opts.yFormat || String)(v) + (opts.series.length > 1 ? ` ${s.short || s.name}` : ""); };
  m.r = Math.max(24, Math.ceil(Math.max(...opts.series.map(s => endLabel(s).length)) * 7.4) + 14);
  const all = opts.series.flatMap(s => s.values).filter(v => v != null);
  let sc, yMax, yMin;
  if (opts.yMin != null && all.length) {
    yMin = Math.min(opts.yMin, Math.floor(Math.min(...all)));
    sc = niceScale(Math.max(...all) - yMin); yMax = yMin + sc.max;
  } else {
    sc = niceScale(Math.max(...all, 0)); yMax = sc.max;
    yMin = Math.min(0, ...all) < 0 ? -Math.ceil(-Math.min(...all) / sc.step) * sc.step : 0;
  }

  function draw() {
    const W = Math.max(280, box.clientWidth);
    const iw = W - m.l - m.r, ih = H - m.t - m.b, n = opts.categories.length;
    const x = i => m.l + (n === 1 ? iw / 2 : (i * iw) / (n - 1));
    const y = v => m.t + ih - ((v - yMin) / (yMax - yMin)) * ih;
    const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img", "aria-label": opts.label || "" });
    for (let v = yMin; v <= yMax + 1e-9; v += sc.step) {
      const yy = y(v);
      svg.append(svgEl("line", { x1: m.l, x2: W - m.r, y1: yy, y2: yy, stroke: css(Math.abs(v - yMin) < 1e-9 && yMin >= 0 ? "--axis" : "--grid"), "stroke-width": 1 }));
      const t = svgEl("text", { x: m.l - 8, y: yy + 4, "text-anchor": "end" }); t.textContent = fmt(v); svg.append(t);
    }
    if (yMin < 0) svg.append(svgEl("line", { x1: m.l, x2: W - m.r, y1: y(0), y2: y(0), stroke: css("--axis") }));
    // Avoid colliding x labels: shorten (FY2024 -> FY24, 2024-03 -> Mar 24) when tight, then thin to every other.
    const space = n > 1 ? iw / (n - 1) : iw, longest = Math.max(...opts.categories.map(c => c.length)) * 7;
    const short = c => c.replace(/^FY20(\d\d)$/, "FY$1").replace(/^20(\d\d)-(\d\d)$/, (m, y, mo) =>
      `${["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][+mo - 1]} ${y}`);
    const useShort = space < longest + 8, every = space < (useShort ? 44 : longest + 8) ? 2 : 1;
    opts.categories.forEach((c, i) => {
      if ((n - 1 - i) % every) return;  // keep the last label, thin backwards
      const t = svgEl("text", { x: x(i), y: H - 8, "text-anchor": "middle" }); t.textContent = useShort ? short(c) : c; svg.append(t);
    });
    for (const s of opts.series) {
      let d = "", pen = false;
      s.values.forEach((v, i) => { if (v == null) { pen = false; return; } d += `${pen ? "L" : "M"}${x(i)},${y(v)}`; pen = true; });
      svg.append(svgEl("path", { d, fill: "none", stroke: css(s.color), "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }));
      s.values.forEach((v, i) => {
        if (v == null) return;
        const hollow = opts.hollow && opts.hollow.has(i);
        svg.append(svgEl("circle", { cx: x(i), cy: y(v), r: 4, fill: hollow ? css("--surface") : css(s.color),
          stroke: hollow ? css(s.color) : css("--surface"), "stroke-width": 2 }));
      });
      const li = s.values.map((v, i) => (v == null ? -1 : i)).filter(i => i >= 0).pop();
      if (li != null && li >= 0) {   // direct end label (value + name when several series)
        const t = svgEl("text", { x: x(li) + 8, y: y(s.values[li]) + 4, class: "lbl" });
        t.textContent = fmt(s.values[li]) + (opts.series.length > 1 ? ` ${s.short || s.name}` : "");
        svg.append(t);
      }
    }
    const cross = svgEl("line", { y1: m.t, y2: m.t + ih, stroke: css("--axis"), "stroke-width": 1, visibility: "hidden" });
    svg.append(cross);
    const hit = svgEl("rect", { x: m.l - 10, y: m.t, width: iw + 20, height: ih, fill: "transparent", tabindex: 0,
      "aria-label": "Chart values; use arrow keys" });
    let cur = n - 1;
    const show = i => {
      cur = i;
      cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.setAttribute("visibility", "visible");
      const rows = opts.series.map(s => ({ name: s.name, color: s.color, value: s.values[i] == null ? "–" : fmt(s.values[i]) }));
      const title = opts.categories[i] + (opts.hollow && opts.hollow.has(i) ? " (incomplete)" : "");
      tip.show(x(i), m.t + 20, title, rows);
    };
    hit.addEventListener("pointermove", e => {
      const r = svg.getBoundingClientRect(), px = ((e.clientX - r.left) / r.width) * W;
      show(Math.max(0, Math.min(n - 1, Math.round(((px - m.l) / iw) * (n - 1)))));
    });
    hit.addEventListener("pointerleave", () => { tip.hide(); cross.setAttribute("visibility", "hidden"); });
    hit.addEventListener("focus", () => show(cur));
    hit.addEventListener("blur", () => { tip.hide(); cross.setAttribute("visibility", "hidden"); });
    hit.addEventListener("keydown", e => {
      if (e.key === "ArrowRight") show(Math.min(n - 1, cur + 1));
      if (e.key === "ArrowLeft") show(Math.max(0, cur - 1));
    });
    svg.append(hit);
    box.querySelector("svg")?.remove();
    box.prepend(svg);
  }
  draw();
  new ResizeObserver(() => draw()).observe(box);
  const axisNote = yMin > 0 ? `The vertical axis starts at ${fmt(yMin)}, not zero, so differences look larger than they would on a zero-based axis.` : "";
  const note = [axisNote, opts.note].filter(Boolean).join(" ");
  if (note) container.append(el("p", { class: "muted small" }, note));
}

/**
 * Horizontal 100% stacked bars. opts: { rows: [{label, sub, n}], segments: [{name, color, ink, values: [pct]}] }
 */
export function stackedBars(container, opts) {
  container.replaceChildren(legend(opts.segments, "rect"));
  const box = el("div", { class: "chart" });
  container.append(box);
  const tip = tooltip(box);
  const bar = 24, gap = 14, labW = 150, padR = 8;
  function draw() {
    const W = Math.max(300, box.clientWidth), H = opts.rows.length * (bar + gap) + 6;
    const iw = W - labW - padR;
    const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img", "aria-label": opts.label || "" });
    opts.rows.forEach((row, ri) => {
      const y0 = ri * (bar + gap) + 2;
      const t = svgEl("text", { x: 0, y: y0 + 11, class: "lbl" }); t.textContent = row.label; svg.append(t);
      if (row.sub) { const s = svgEl("text", { x: 0, y: y0 + 25 }); s.textContent = row.sub; svg.append(s); }
      let x0 = labW;
      opts.segments.forEach((seg, si) => {
        const v = seg.values[ri] || 0, w = (v / 100) * iw;
        if (w <= 0) return;
        const segW = Math.max(0, w - (si < opts.segments.length - 1 ? 2 : 0));  // 2px surface gap
        const r = svgEl("rect", { x: x0, y: y0, width: segW, height: bar, fill: css(seg.color), tabindex: 0,
          rx: si === opts.segments.length - 1 ? 4 : 0 });
        const txt = `${v.toFixed(1)}%`;
        const showTip = () => tip.show(x0 + segW / 2, y0, `${row.label}${row.n ? ` · ${row.n.toLocaleString("en-GB")} charities` : ""}`,
          [{ name: seg.name, value: txt }]);
        r.addEventListener("pointermove", showTip); r.addEventListener("focus", showTip);
        r.addEventListener("pointerleave", () => tip.hide()); r.addEventListener("blur", () => tip.hide());
        svg.append(r);
        if (segW > txt.length * 7 + 10) {
          const l = svgEl("text", { x: x0 + segW / 2, y: y0 + 16, "text-anchor": "middle", style: `fill:${css(seg.ink)};pointer-events:none` });
          l.textContent = txt; svg.append(l);
        }
        x0 += w;
      });
    });
    box.querySelector("svg")?.remove();
    box.prepend(svg);
  }
  draw();
  new ResizeObserver(() => draw()).observe(box);
}
