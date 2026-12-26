/* ==========================================================================
   Quant charts — dependency-free SVG in the notebook palette.
   Colours come from css/tokens.css (--q-* / --cat-*) via frontend/js/
   palette.js, so every chart below matches the research notebooks and the
   rest of the terminal in both themes.
   ========================================================================== */

import { el, s } from "../dom.js";
import { dateShort, pct as pctFmtValue } from "../format.js";
import { Q, catVar } from "../palette.js";

export { Q, catVar };

const pct1 = (v) => (Number.isFinite(v) ? `${(v * 100).toFixed(1)}%` : "—");
const pct0 = (v) => (Number.isFinite(v) ? `${(v * 100).toFixed(0)}%` : "—");
const num2 = (v) => (Number.isFinite(v) ? Number(v).toFixed(2) : "—");

function lin(domain, range) {
  const [d0, d1] = domain;
  const [r0, r1] = range;
  const span = d1 - d0 || 1;
  const f = (v) => r0 + ((v - d0) / span) * (r1 - r0);
  f.invert = (px) => d0 + ((px - r0) / (r1 - r0 || 1)) * span;
  return f;
}

function padDomain(lo, hi, frac = 0.08) {
  const span = hi - lo || Math.abs(hi) * 0.02 || 1;
  return [lo - span * frac, hi + span * frac];
}

function makeShell(label) {
  const shell = el("div", { class: "chart-shell" });
  const tooltip = el("div", { class: "chart-tooltip", style: { display: "none" } });
  shell.appendChild(tooltip);
  shell._label = label;
  return { shell, tooltip };
}

function svgEl(width, height, label) {
  return s("svg", {
    viewBox: `0 0 ${width} ${height}`,
    width,
    height,
    class: "chart-svg",
    role: "img",
    "aria-label": label || "Quant chart",
  });
}

function gridY(svg, { L, R, T, plotH }, ticks, fmt) {
  const grid = s("g", { class: "chart-grid" });
  const axis = s("g", { class: "chart-axis" });
  ticks.forEach(({ value, y }) => {
    grid.appendChild(s("line", { x1: L, y1: y, x2: R, y2: y }));
    axis.appendChild(s("text", { x: L - 8, y: y + 3, "text-anchor": "end" }, fmt(value)));
  });
  svg.appendChild(grid);
  svg.appendChild(axis);
  return plotH;
}

function niceTicks(lo, hi, n = 4) {
  const ticks = [];
  for (let i = 0; i <= n; i += 1) ticks.push(lo + ((hi - lo) * i) / n);
  return ticks;
}

function showTip(shell, tooltip, px, py, dateLine, rows) {
  const rect = shell.getBoundingClientRect();
  if (!rect.width) return;
  const width = Number(shell._w || rect.width);
  const scale = rect.width / (width || rect.width);
  tooltip.replaceChildren(
    ...(dateLine ? [el("div", { class: "tt-row tt-date", text: dateLine })] : []),
    ...rows.map((r) =>
      el(
        "div",
        { class: "tt-row" },
        el("span", { class: "tt-key", text: r.k }),
        el("span", { class: "tt-val", text: r.v }),
      ),
    ),
  );
  const left = Math.max(66, Math.min(rect.width - 66, px * scale));
  const top = Math.max(30, py * scale);
  tooltip.style.left = `${left}px`;
  tooltip.style.top = `${top}px`;
  tooltip.classList.add("visible");
  tooltip.style.display = "block";
}

function hideTip(tooltip) {
  tooltip.classList.remove("visible");
  tooltip.style.display = "none";
}

/** Responsive rebuild: mirrors components/chart.js lineChart behaviour. */
function responsive(shell, build) {
  build();
  const observer = new ResizeObserver(() => {
    if (!shell.isConnected) {
      observer.disconnect();
      return;
    }
    const width = Math.round(shell.clientWidth || 0);
    if (width && Math.abs(width - (shell._w || 0)) > 2) build();
  });
  observer.observe(shell);
}

function box(shell, width, H) {
  const L = 52;
  const R = 14;
  const T = 14;
  const B = 28;
  return {
    width,
    H,
    L,
    R,
    T,
    B,
    plotW: width - L - R,
    plotH: H - T - B,
    right: width - R,
    bottom: H - B,
  };
}

function emptyChart(text) {
  return el("div", { class: "chart-empty", text });
}

/* ------------------------------------------------------------------ */
/* Legend                                                              */
/* ------------------------------------------------------------------ */
export function qLegend(items) {
  return el(
    "div",
    { class: "legend q-legend" },
    (items || []).map((item) =>
      el(
        "span",
        { class: "legend-item" },
        el("span", {
          class: `legend-swatch ${item.dash ? "dashed" : ""}`.trim(),
          style: {
            background: item.dash
              ? `repeating-linear-gradient(90deg, ${item.color} 0 5px, transparent 5px 8px)`
              : item.color,
          },
        }),
        el("span", { text: item.label }),
      ),
    ),
  );
}

/* ------------------------------------------------------------------ */
/* Monte Carlo fan chart                                               */
/* ------------------------------------------------------------------ */
export function fanChart({ checkpoints, fan, samplePaths = [], height = 280, color = Q.sage }) {
  const { shell, tooltip } = makeShell("Monte Carlo fan chart");
  if (!fan?.median?.length) return emptyChart("No simulation paths to chart yet.");
  let view = null;
  let svg = null;
  let cross = null;

  function build() {
    const width = Math.max(300, Math.round(shell.clientWidth || 760));
    shell._w = width;
    const H = height;
    const b = box(shell, width, H);
    const allY = [...(fan.p05 || []), ...(fan.p95 || []), 1, ...(samplePaths.flat())].filter(Number.isFinite);
    const [yLo, yHi] = padDomain(Math.min(...allY), Math.max(...allY), 0.06);
    const xFor = lin([checkpoints[0], checkpoints[checkpoints.length - 1]], [b.L, b.right]);
    const yFor = lin([yLo, yHi], [b.bottom, b.T]);
    if (svg) svg.remove();
    svg = svgEl(width, H, "Monte Carlo wealth fan chart");
    gridY(svg, b, niceTicks(yLo, yHi).map((v) => ({ value: v, y: yFor(v) })), (v) => v.toFixed(2));

    const axis = s("g", { class: "chart-axis" });
    checkpoints.forEach((c, i) => {
      const anchor = i === 0 ? "start" : i === checkpoints.length - 1 ? "end" : "middle";
      axis.appendChild(s("text", { x: xFor(c), y: H - 8, "text-anchor": anchor }, `${c}d`));
    });
    svg.appendChild(axis);

    const band = (lo, hi, opacity, fillColor) => {
      if (!lo?.length || !hi?.length) return;
      const fwd = lo.map((v, i) => `${xFor(checkpoints[i]).toFixed(1)},${yFor(v).toFixed(1)}`);
      const rev = [...hi].reverse().map((v, j) => {
        const i = hi.length - 1 - j;
        return `${xFor(checkpoints[i]).toFixed(1)},${yFor(v).toFixed(1)}`;
      });
      svg.appendChild(
        s("path", {
          d: `M ${fwd.join(" L ")} L ${rev.join(" L ")} Z`,
          style: { fill: fillColor },
          "fill-opacity": opacity,
          stroke: "none",
        }),
      );
    };
    band(fan.p05, fan.p95, 0.14, color);
    band(fan.p25, fan.p75, 0.26, color);

    samplePaths.forEach((path) => {
      if (!path?.length) return;
      const pts = path
        .map((v, i) => (Number.isFinite(v) ? `${xFor(checkpoints[i]).toFixed(1)},${yFor(v).toFixed(1)}` : null))
        .filter(Boolean);
      if (pts.length < 2) return;
      svg.appendChild(
        s("path", {
          d: `M ${pts.join(" L ")}`,
          fill: "none",
          style: { stroke: Q.muted },
          "stroke-width": 0.7,
          "stroke-opacity": 0.28,
        }),
      );
    });

    svg.appendChild(
      s("line", {
        x1: b.L, y1: yFor(1), x2: b.right, y2: yFor(1),
        style: { stroke: Q.charcoal }, "stroke-width": 1, "stroke-dasharray": "4 4", "stroke-opacity": 0.6,
      }),
    );

    const medPts = fan.median.map((v, i) => `${xFor(checkpoints[i]).toFixed(1)},${yFor(v).toFixed(1)}`);
    svg.appendChild(
      s("path", {
        d: `M ${medPts.join(" L ")}`, fill: "none",
        style: { stroke: color }, "stroke-width": 2.2, "stroke-linejoin": "round",
      }),
    );
    cross = s("line", {
      class: "chart-crosshair", x1: 0, y1: b.T, x2: 0, y2: b.bottom, style: { display: "none" },
    });
    svg.appendChild(cross);
    shell.insertBefore(svg, tooltip);
    view = { b, xFor, yFor, checkpoints, fan };
  }

  shell.addEventListener("mousemove", (event) => {
    if (!view || !cross) return;
    const rect = shell.getBoundingClientRect();
    const px = Math.max(view.b.L, Math.min(view.b.right, event.clientX - rect.left));
    let best = 0;
    let bestDist = Infinity;
    view.checkpoints.forEach((c, i) => {
      const dist = Math.abs(view.xFor(c) - px);
      if (dist < bestDist) { bestDist = dist; best = i; }
    });
    const f = view.fan;
    const x = view.xFor(view.checkpoints[best]);
    cross.setAttribute("x1", x);
    cross.setAttribute("x2", x);
    cross.style.display = "";
    showTip(shell, tooltip, x, view.yFor(f.median[best]), `${view.checkpoints[best]} trading days`, [
      { k: "Median", v: num2(f.median[best]) },
      { k: "P25 – P75", v: `${num2(f.p25?.[best])} – ${num2(f.p75?.[best])}` },
      { k: "P05 – P95", v: `${num2(f.p05?.[best])} – ${num2(f.p95?.[best])}` },
    ]);
  });
  shell.addEventListener("mouseleave", () => hideTip(tooltip));
  responsive(shell, build);
  return shell;
}

/* ------------------------------------------------------------------ */
/* Histogram with normal overlay + VaR/ES markers                      */
/* ------------------------------------------------------------------ */
export function histChart({ bins, normalCurve = [], markers = [], height = 260, xFmt = pct1 }) {
  const { shell, tooltip } = makeShell("Return distribution histogram");
  if (!bins?.length) return emptyChart("No return distribution to chart yet.");
  let view = null;
  let svg = null;

  function build() {
    const width = Math.max(300, Math.round(shell.clientWidth || 760));
    shell._w = width;
    const H = height;
    const b = box(shell, width, H);
    const x0 = bins[0].x0;
    const x1 = bins[bins.length - 1].x1;
    const [dx0, dx1] = padDomain(x0, x1, 0.03);
    const yMax = Math.max(...bins.map((bin) => bin.count || 0), ...(normalCurve.map((p) => p.density_count || 0)), 1);
    const xFor = lin([dx0, dx1], [b.L, b.right]);
    const yFor = lin([0, yMax * 1.08], [b.bottom, b.T]);
    if (svg) svg.remove();
    svg = svgEl(width, H, "Return distribution");
    gridY(svg, b, niceTicks(0, yMax).map((v) => ({ value: v, y: yFor(v) })), (v) => String(Math.round(v)));

    const var99 = markers.find((m) => /99/.test(m.label))?.x;
    bins.forEach((bin) => {
      const inTail = var99 != null && Number.isFinite(Number(var99)) && bin.x1 <= Number(var99);
      const rect = s("rect", {
        x: xFor(bin.x0) + 0.5,
        y: yFor(bin.count),
        width: Math.max(1, xFor(bin.x1) - xFor(bin.x0) - 1),
        height: Math.max(0, b.bottom - yFor(bin.count)),
        rx: 1.5,
        style: { fill: inTail ? Q.terracotta : Q.sage },
        "fill-opacity": inTail ? 0.9 : 0.72,
      });
      rect.appendChild(s("title", {}, `${xFmt(bin.x0)} – ${xFmt(bin.x1)}: ${bin.count} days`));
      svg.appendChild(rect);
    });

    if (normalCurve.length > 1) {
      const pts = normalCurve.map((p) => `${xFor(p.x).toFixed(1)},${yFor(p.density_count).toFixed(1)}`);
      svg.appendChild(
        s("path", {
          d: `M ${pts.join(" L ")}`, fill: "none",
          style: { stroke: Q.terracotta }, "stroke-width": 1.8, "stroke-dasharray": "5 4",
        }),
      );
    }

    const axis = s("g", { class: "chart-axis" });
    niceTicks(dx0, dx1, 4).forEach((v, i) => {
      axis.appendChild(
        s("text", { x: xFor(v), y: H - 8, "text-anchor": i === 0 ? "start" : i === 4 ? "end" : "middle" }, xFmt(v)),
      );
    });
    markers.forEach((m) => {
      const x = xFor(m.x);
      if (x < b.L || x > b.right) return;
      svg.appendChild(
        s("line", {
          x1: x, y1: b.T + 12, x2: x, y2: b.bottom,
          style: { stroke: m.color || Q.terracotta }, "stroke-width": 1.6, "stroke-dasharray": m.dash === false ? "none" : "4 3",
        }),
      );
      const label = s(
        "text",
        { x: Math.max(b.L + 24, Math.min(b.right - 24, x)), y: b.T + 4, "text-anchor": "middle", class: "q-marker-label" },
        m.label,
      );
      svg.appendChild(label);
    });
    svg.appendChild(axis);
    shell.insertBefore(svg, tooltip);
    view = { b, xFor, bins, xFmt };
  }

  shell.addEventListener("mousemove", (event) => {
    if (!view) return;
    const rect = shell.getBoundingClientRect();
    const px = Math.max(view.b.L, Math.min(view.b.right, event.clientX - rect.left));
    const x = view.xFor.invert(px);
    const bin = view.bins.find((bin) => x >= bin.x0 && x <= bin.x1) || view.bins[view.bins.length - 1];
    if (!bin) return;
    showTip(shell, tooltip, view.xFor((bin.x0 + bin.x1) / 2), view.b.T + 26, null, [
      { k: "Bin", v: `${view.xFmt(bin.x0)} – ${view.xFmt(bin.x1)}` },
      { k: "Days", v: String(bin.count) },
    ]);
  });
  shell.addEventListener("mouseleave", () => hideTip(tooltip));
  responsive(shell, build);
  return shell;
}

/* ------------------------------------------------------------------ */
/* Normal QQ plot                                                      */
/* ------------------------------------------------------------------ */
export function qqChart({ points, height = 260 }) {
  const { shell, tooltip } = makeShell("Normal QQ plot");
  if (!points?.length) return emptyChart("No QQ points yet.");
  const { shell: sh, tooltip: tip } = { shell, tooltip };
  let view = null;
  let svg = null;

  function build() {
    const width = Math.max(300, Math.round(shell.clientWidth || 520));
    shell._w = width;
    const H = height;
    const b = box(shell, width, H);
    const vals = points.flatMap((p) => [p.theoretical, p.empirical]).filter(Number.isFinite);
    const [lo, hi] = padDomain(Math.min(...vals), Math.max(...vals), 0.06);
    const xFor = lin([lo, hi], [b.L, b.right]);
    const yFor = lin([lo, hi], [b.bottom, b.T]);
    if (svg) svg.remove();
    svg = svgEl(width, H, "Normal QQ plot");
    gridY(svg, b, niceTicks(lo, hi).map((v) => ({ value: v, y: yFor(v) })), (v) => pct1(v));
    const axis = s("g", { class: "chart-axis" });
    niceTicks(lo, hi).forEach((v, i) => {
      axis.appendChild(
        s("text", { x: xFor(v), y: H - 8, "text-anchor": i === 0 ? "start" : i === 4 ? "end" : "middle" }, pct1(v)),
      );
    });
    svg.appendChild(axis);
    svg.appendChild(
      s("line", {
        x1: xFor(lo), y1: yFor(lo), x2: xFor(hi), y2: yFor(hi),
        style: { stroke: Q.terracotta }, "stroke-width": 1.4, "stroke-dasharray": "5 4",
      }),
    );
    points.forEach((p) => {
      svg.appendChild(
        s("circle", {
          cx: xFor(p.theoretical), cy: yFor(p.empirical), r: 2.6,
          style: { fill: Q.slate }, "fill-opacity": 0.85,
        }),
      );
    });
    shell.insertBefore(svg, tip);
    view = { b, xFor, yFor, points };
  }

  shell.addEventListener("mousemove", (event) => {
    if (!view) return;
    const rect = shell.getBoundingClientRect();
    const px = event.clientX - rect.left;
    const py = event.clientY - rect.top;
    let best = null;
    let bestDist = Infinity;
    view.points.forEach((p) => {
      const dist = Math.hypot(view.xFor(p.theoretical) - px, view.yFor(p.empirical) - py);
      if (dist < bestDist) { bestDist = dist; best = p; }
    });
    if (!best) return;
    showTip(shell, tip, view.xFor(best.theoretical), view.yFor(best.empirical), null, [
      { k: "Normal", v: pct1(best.theoretical) },
      { k: "Empirical", v: pct1(best.empirical) },
    ]);
  });
  shell.addEventListener("mouseleave", () => hideTip(tip));
  responsive(shell, build);
  return shell;
}

/* ------------------------------------------------------------------ */
/* Generic scatter: frontier cloud / PCA loadings                      */
/* ------------------------------------------------------------------ */
export function scatterChart({
  cloud = [],
  envelope = [],
  markers = [],
  height = 300,
  xFmt = pct1,
  yPromFmt = pct1,
  xFmtFn,
  yFmt,
  showLabels = true,
}) {
  const { shell, tooltip } = makeShell("Scatter chart");
  const fmtX = xFmtFn || xFmt;
  const fmtY = yFmt || yPromFmt;
  const pts = [...cloud, ...envelope, ...markers].filter((p) => Number.isFinite(p.x) && Number.isFinite(p.y));
  if (!pts.length) return emptyChart("No points to chart yet.");
  let view = null;
  let svg = null;

  function build() {
    const width = Math.max(300, Math.round(shell.clientWidth || 760));
    shell._w = width;
    const H = height;
    const b = box(shell, width, H);
    const [xLo, xHi] = padDomain(Math.min(...pts.map((p) => p.x)), Math.max(...pts.map((p) => p.x)), 0.07);
    const [yLo, yHi] = padDomain(Math.min(...pts.map((p) => p.y)), Math.max(...pts.map((p) => p.y)), 0.07);
    const xFor = lin([xLo, xHi], [b.L, b.right]);
    const yFor = lin([yLo, yHi], [b.bottom, b.T]);
    if (svg) svg.remove();
    svg = svgEl(width, H, "Scatter chart");
    gridY(svg, b, niceTicks(yLo, yHi).map((v) => ({ value: v, y: yFor(v) })), fmtY);
    const axis = s("g", { class: "chart-axis" });
    niceTicks(xLo, xHi).forEach((v, i) => {
      axis.appendChild(
        s("text", { x: xFor(v), y: H - 8, "text-anchor": i === 0 ? "start" : i === 4 ? "end" : "middle" }, fmtX(v)),
      );
    });
    svg.appendChild(axis);

    if (xLo < 0 && xHi > 0) {
      svg.appendChild(s("line", { x1: xFor(0), y1: b.T, x2: xFor(0), y2: b.bottom, class: "chart-crosshair" }));
    }
    if (yLo < 0 && yHi > 0) {
      svg.appendChild(s("line", { x1: b.L, y1: yFor(0), x2: b.right, y2: yFor(0), class: "chart-crosshair" }));
    }

    cloud.forEach((p) => {
      if (!Number.isFinite(p.x) || !Number.isFinite(p.y)) return;
      svg.appendChild(
        s("circle", {
          cx: xFor(p.x), cy: yFor(p.y), r: p.r || 1.7,
          style: { fill: p.color || Q.sage }, "fill-opacity": p.opacity ?? 0.3, stroke: "none",
        }),
      );
    });

    if (envelope.length > 1) {
      const sorted = [...envelope].sort((a, b2) => a.x - b2.x);
      const d = sorted.map((p, i) => `${i === 0 ? "M" : "L"} ${xFor(p.x).toFixed(1)} ${yFor(p.y).toFixed(1)}`).join(" ");
      svg.appendChild(
        s("path", { d, fill: "none", style: { stroke: Q.terracotta }, "stroke-width": 2, "stroke-linejoin": "round" }),
      );
    }

    markers.forEach((m, i) => {
      const color = m.color || catVar(i);
      svg.appendChild(
        s("circle", {
          cx: xFor(m.x), cy: yFor(m.y), r: m.r || 5,
          style: { fill: color, stroke: "var(--surface)" }, "stroke-width": 2,
        }),
      );
      if (showLabels && m.label) {
        const anchorEnd = xFor(m.x) > b.right - 90;
        const stagger = [-8, -19, 13, -15][i % 4];
        svg.appendChild(
          s(
            "text",
            {
              x: xFor(m.x) + (anchorEnd ? -9 : 9), y: yFor(m.y) + stagger,
              "text-anchor": anchorEnd ? "end" : "start", class: "q-marker-label",
            },
            m.label,
          ),
        );
      }
    });
    shell.insertBefore(svg, tooltip);
    view = { b, xFor, yFor, markers, cloud };
  }

  shell.addEventListener("mousemove", (event) => {
    if (!view) return;
    const rect = shell.getBoundingClientRect();
    const px = event.clientX - rect.left;
    const py = event.clientY - rect.top;
    let best = null;
    let bestDist = Infinity;
    const consider = (p, isMarker) => {
      const dist = Math.hypot(view.xFor(p.x) - px, view.yFor(p.y) - py);
      if (dist < bestDist) { bestDist = dist; best = { p, isMarker }; }
    };
    view.markers.forEach((m) => consider(m, true));
    if (!best) view.cloud.forEach((p) => consider(p, false));
    if (!best || bestDist > 90) return;
    const p = best.p;
    showTip(shell, tooltip, view.xFor(p.x), view.yFor(p.y), p.label || null, [
      { k: "x", v: fmtX(p.x) },
      { k: "y", v: fmtY(p.y) },
      ...(p.detail ? [{ k: "Sharpe", v: p.detail }] : []),
    ]);
  });
  shell.addEventListener("mouseleave", () => hideTip(tooltip));
  responsive(shell, build);
  return shell;
}

/* ------------------------------------------------------------------ */
/* Black-Litterman dumbbell: equilibrium → posterior with band         */
/* ------------------------------------------------------------------ */
export function dumbbellChart({ rows, height, fmt = pct1 }) {
  const { shell, tooltip } = makeShell("Black-Litterman prior to posterior");
  if (!rows?.length) return emptyChart("No Black-Litterman rows yet.");
  const H = height || Math.max(180, rows.length * 34 + 56);
  let svg = null;
  let view = null;

  function build() {
    const width = Math.max(320, Math.round(shell.clientWidth || 760));
    shell._w = width;
    const L = 66;
    const R = 52;
    const T = 20;
    const B = 30;
    const plotW = width - L - R;
    const plotH = H - T - B;
    // Domain from prior/posterior only: ±1.96σ bands are routinely far wider
    // than the view shift and would crush the dumbbells. Bands are clamped
    // to the plot box instead (full values stay in the tooltip).
    const vals = rows.flatMap((r) => [r.prior, r.posterior]).filter(Number.isFinite);
    const [xLo, xHi] = padDomain(Math.min(...vals), Math.max(...vals), 0.22);
    const xFor = lin([xLo, xHi], [L, L + plotW]);
    const rowH = plotH / rows.length;
    if (svg) svg.remove();
    svg = svgEl(width, H, "Equilibrium to posterior returns");
    shell.insertBefore(svg, tooltip);

    const grid = s("g", { class: "chart-grid" });
    const axis = s("g", { class: "chart-axis" });
    niceTicks(xLo, xHi).forEach((v) => {
      grid.appendChild(s("line", { x1: xFor(v), y1: T, x2: xFor(v), y2: T + plotH }));
      axis.appendChild(s("text", { x: xFor(v), y: H - 10, "text-anchor": "middle" }, fmt(v)));
    });
    svg.appendChild(grid);
    svg.appendChild(axis);

    rows.forEach((r, i) => {
      const cy = T + rowH * (i + 0.5);
      svg.appendChild(s("text", { x: L - 10, y: cy + 3, "text-anchor": "end", class: "q-marker-label" }, r.label));
      if (Number.isFinite(r.bandLo) && Number.isFinite(r.bandHi)) {
        const bx0 = Math.max(L, xFor(Math.min(r.bandLo, r.bandHi)));
        const bx1 = Math.min(L + plotW, xFor(Math.max(r.bandLo, r.bandHi)));
        if (bx1 > bx0) {
          svg.appendChild(
            s("rect", {
              x: bx0, y: cy - 2.5,
              width: Math.max(2, bx1 - bx0), height: 5, rx: 2.5,
              style: { fill: Q.slate }, "fill-opacity": 0.18,
            }),
          );
        }
      }
      const x1 = xFor(r.prior);
      const x2 = xFor(r.posterior);
      svg.appendChild(
        s("line", {
          x1, y1: cy, x2, y2: cy,
          style: { stroke: r.color || Q.terracotta }, "stroke-width": 2, "stroke-opacity": 0.75,
        }),
      );
      svg.appendChild(
        s("circle", { cx: x1, cy, r: 4, style: { fill: Q.slate, stroke: "var(--surface)" }, "stroke-width": 1.5 }),
      );
      svg.appendChild(
        s("circle", { cx: x2, cy, r: 4.5, style: { fill: r.color || Q.terracotta, stroke: "var(--surface)" }, "stroke-width": 1.5 }),
      );
      svg.appendChild(
        s(
          "text",
          {
            x: Math.max(L + 26, Math.min(L + plotW - 26, x2)), y: cy - 8,
            "text-anchor": "middle", class: "q-marker-label",
          },
          fmt(r.posterior),
        ),
      );
    });
    view = { rows, xFor, T, rowH, fmt };
  }

  shell.addEventListener("mousemove", (event) => {
    if (!view) return;
    const rect = shell.getBoundingClientRect();
    const py = event.clientY - rect.top;
    const i = Math.max(0, Math.min(view.rows.length - 1, Math.floor((py - view.T) / view.rowH)));
    const r = view.rows[i];
    if (!r) return;
    showTip(shell, tooltip, view.xFor(r.posterior), view.T + view.rowH * (i + 0.5), r.label, [
      { k: "Equilibrium Π", v: view.fmt(r.prior) },
      { k: "Posterior", v: view.fmt(r.posterior) },
      ...(Number.isFinite(r.bandLo) ? [{ k: "±1.96σ band", v: `${view.fmt(r.bandLo)} – ${view.fmt(r.bandHi)}` }] : []),
    ]);
  });
  shell.addEventListener("mouseleave", () => hideTip(tooltip));
  responsive(shell, build);
  return shell;
}

/* ------------------------------------------------------------------ */
/* Horizontal grouped bars (weights, contributions)                    */
/* ------------------------------------------------------------------ */
export function hBars({ rows, series, height, fmt = pct1, labelWidth = 64 }) {
  const { shell, tooltip } = makeShell("Grouped horizontal bars");
  if (!rows?.length || !series?.length) return emptyChart("No bars to chart yet.");
  const H = height || Math.max(170, rows.length * series.length * 17 + 52);
  let svg = null;
  let view = null;

  function build() {
    const width = Math.max(320, Math.round(shell.clientWidth || 760));
    shell._w = width;
    const L = labelWidth;
    const R = 56;
    const T = 18;
    const B = 28;
    const plotW = width - L - R;
    const plotH = H - T - B;
    const vals = rows.flatMap((r) => series.map((ser) => Number(r.values?.[ser.key]))).filter(Number.isFinite);
    const [xLo, xHi] = padDomain(Math.min(0, ...vals), Math.max(0, ...vals), 0.1);
    const xFor = lin([xLo, xHi], [L, L + plotW]);
    const groupH = plotH / rows.length;
    const barH = Math.max(5, Math.min(13, (groupH / series.length) * 0.52));
    if (svg) svg.remove();
    svg = svgEl(width, H, "Horizontal bars");
    shell.insertBefore(svg, tooltip);

    const grid = s("g", { class: "chart-grid" });
    const axis = s("g", { class: "chart-axis" });
    niceTicks(xLo, xHi).forEach((v) => {
      grid.appendChild(s("line", { x1: xFor(v), y1: T, x2: xFor(v), y2: T + plotH }));
      axis.appendChild(s("text", { x: xFor(v), y: H - 10, "text-anchor": "middle" }, fmt(v)));
    });
    svg.appendChild(grid);
    svg.appendChild(axis);
    if (xLo < 0) {
      svg.appendChild(
        s("line", {
          x1: xFor(0), y1: T, x2: xFor(0), y2: T + plotH,
          style: { stroke: Q.charcoal }, "stroke-width": 1.2,
        }),
      );
    }

    rows.forEach((r, i) => {
      const gy = T + groupH * i;
      svg.appendChild(
        s("text", { x: L - 10, y: gy + groupH / 2 + 3, "text-anchor": "end", class: "q-marker-label" }, r.label),
      );
      series.forEach((ser, j) => {
        const v = Number(r.values?.[ser.key]);
        if (!Number.isFinite(v)) return;
        const y = gy + groupH / 2 + (j - (series.length - 1) / 2) * (barH + 3) - barH / 2;
        const xStart = Math.min(xFor(0), xFor(v));
        const rect = s("rect", {
          x: xStart, y, width: Math.max(1, Math.abs(xFor(v) - xFor(0))), height: barH, rx: 3,
          style: { fill: ser.colorFor ? ser.colorFor(v) : ser.color },
          "fill-opacity": 0.88,
        });
        rect.appendChild(s("title", {}, `${r.label} · ${ser.label}: ${fmt(v)}`));
        svg.appendChild(rect);
        svg.appendChild(
          s(
            "text",
            {
              x: xFor(v) + (v >= 0 ? 6 : -6), y: y + barH / 2 + 3,
              "text-anchor": v >= 0 ? "start" : "end", class: "q-axis-small",
            },
            fmt(v),
          ),
        );
      });
    });
    view = { rows, series, xFor, T, groupH, fmt };
  }

  shell.addEventListener("mousemove", (event) => {
    if (!view) return;
    const rect = shell.getBoundingClientRect();
    const py = event.clientY - rect.top;
    const i = Math.max(0, Math.min(view.rows.length - 1, Math.floor((py - view.T) / view.groupH)));
    const r = view.rows[i];
    if (!r) return;
    showTip(
      shell, tooltip, view.xFor(0) + 40, view.T + view.groupH * (i + 0.5), r.label,
      view.series.map((ser) => ({ k: ser.label, v: view.fmt(Number(r.values?.[ser.key])) })),
    );
  });
  shell.addEventListener("mouseleave", () => hideTip(tooltip));
  responsive(shell, build);
  return shell;
}

/* ------------------------------------------------------------------ */
/* Vertical grouped bars (stress scenarios)                            */
/* ------------------------------------------------------------------ */
export function vGroupedBars({ categories, height = 280, fmt = pct1 }) {
  const { shell, tooltip } = makeShell("Scenario bars");
  if (!categories?.length) return emptyChart("No scenarios to chart yet.");
  let svg = null;
  let view = null;

  function build() {
    const width = Math.max(320, Math.round(shell.clientWidth || 760));
    shell._w = width;
    const H = height;
    const b = box(shell, width, H);
    const vals = categories.flatMap((c) => c.values.map((v) => v.value)).filter(Number.isFinite);
    const [yLo, yHi] = padDomain(Math.min(0, ...vals), Math.max(0, ...vals), 0.12);
    const yFor = lin([yLo, yHi], [b.bottom, b.T]);
    if (svg) svg.remove();
    svg = svgEl(width, H, "Scenario comparison");
    gridY(svg, b, niceTicks(yLo, yHi).map((v) => ({ value: v, y: yFor(v) })), fmt);
    const zeroY = yFor(0);
    svg.appendChild(
      s("line", { x1: b.L, y1: zeroY, x2: b.right, y2: zeroY, style: { stroke: Q.charcoal }, "stroke-width": 1.2 }),
    );
    const slot = b.plotW / categories.length;
    const nSeries = Math.max(...categories.map((c) => c.values.length));
    const barW = Math.min(26, (slot * 0.72) / nSeries);
    categories.forEach((c, i) => {
      const cx = b.L + slot * (i + 0.5);
      c.values.forEach((item, j) => {
        const v = item.value;
        const x = cx + (j - (nSeries - 1) / 2) * (barW + 3) - barW / 2;
        if (!Number.isFinite(v)) {
          svg.appendChild(
            s("text", { x: x + barW / 2, y: zeroY - 8, "text-anchor": "middle", class: "q-axis-small" }, "n/a"),
          );
          return;
        }
        const yTop = Math.min(zeroY, yFor(v));
        const rect = s("rect", {
          x, y: yTop, width: barW, height: Math.max(1, Math.abs(yFor(v) - zeroY)), rx: 3,
          style: { fill: item.color || Q.sage }, "fill-opacity": 0.88,
        });
        rect.appendChild(s("title", {}, `${c.label}: ${fmt(v)}`));
        svg.appendChild(rect);
        svg.appendChild(
          s(
            "text",
            {
              x: x + barW / 2, y: v >= 0 ? yFor(v) - 6 : yFor(v) + 13,
              "text-anchor": "middle", class: "q-axis-small",
            },
            fmt(v),
          ),
        );
      });
      const label = s(
        "text",
        { x: cx, y: H - 8, "text-anchor": "middle", class: "q-axis-small" },
        c.label,
      );
      svg.appendChild(label);
    });
    shell.insertBefore(svg, tooltip);
    view = { b, yFor, categories, fmt, slot };
  }

  shell.addEventListener("mousemove", (event) => {
    if (!view) return;
    const rect = shell.getBoundingClientRect();
    const px = event.clientX - rect.left;
    const i = Math.max(0, Math.min(view.categories.length - 1, Math.floor((px - view.b.L) / view.slot)));
    const c = view.categories[i];
    if (!c) return;
    showTip(shell, tooltip, view.b.L + view.slot * (i + 0.5), view.b.T + 24, c.label, [
      ...c.values.map((v) => ({ k: v.label, v: Number.isFinite(v.value) ? view.fmt(v.value) : "n/a" })),
    ]);
  });
  shell.addEventListener("mouseleave", () => hideTip(tooltip));
  responsive(shell, build);
  return shell;
}

/* ------------------------------------------------------------------ */
/* PCA scree: variance bars + cumulative line                          */
/* ------------------------------------------------------------------ */
export function screeChart({ components, height = 240 }) {
  const { shell, tooltip } = makeShell("PCA scree");
  if (!components?.length) return emptyChart("No PCA components yet.");
  let svg = null;
  let view = null;

  function build() {
    const width = Math.max(300, Math.round(shell.clientWidth || 620));
    shell._w = width;
    const H = height;
    const L = 52;
    const R = 52;
    const T = 14;
    const B = 28;
    const plotW = width - L - R;
    const plotH = H - T - B;
    const right = width - R;
    const bottom = H - B;
    const yMax = Math.max(...components.map((c) => c.variance_explained || 0), 0.01) * 1.15;
    const yFor = lin([0, yMax], [bottom, T]);
    const yCum = lin([0, 1], [bottom, T]);
    if (svg) svg.remove();
    svg = svgEl(width, H, "PCA scree plot");
    shell.insertBefore(svg, tooltip);
    const grid = s("g", { class: "chart-grid" });
    const axis = s("g", { class: "chart-axis" });
    niceTicks(0, yMax, 4).forEach((v) => {
      grid.appendChild(s("line", { x1: L, y1: yFor(v), x2: right, y2: yFor(v) }));
      axis.appendChild(s("text", { x: L - 8, y: yFor(v) + 3, "text-anchor": "end" }, pct0(v)));
      axis.appendChild(s("text", { x: right + 8, y: yCum(v / yMax) + 3, "text-anchor": "start" }, pct0(v / yMax)));
    });
    svg.appendChild(grid);
    svg.appendChild(axis);
    const slot = plotW / components.length;
    const barW = Math.min(34, slot * 0.62);
    components.forEach((c, i) => {
      const cx = L + slot * (i + 0.5);
      const v = c.variance_explained || 0;
      svg.appendChild(
        s("rect", {
          x: cx - barW / 2, y: yFor(v), width: barW, height: Math.max(1, bottom - yFor(v)), rx: 3,
          style: { fill: i === 0 ? Q.terracotta : Q.sage }, "fill-opacity": 0.85,
        }),
      );
      svg.appendChild(
        s("text", { x: cx, y: H - 8, "text-anchor": "middle", class: "q-axis-small" }, c.component || `PC${i + 1}`),
      );
    });
    const cumPts = components.map(
      (c, i) => `${(L + slot * (i + 0.5)).toFixed(1)},${yCum(c.cumulative || 0).toFixed(1)}`,
    );
    svg.appendChild(
      s("path", {
        d: `M ${cumPts.join(" L ")}`, fill: "none",
        style: { stroke: Q.slate }, "stroke-width": 2, "stroke-linejoin": "round",
      }),
    );
    components.forEach((c, i) => {
      svg.appendChild(
        s("circle", {
          cx: L + slot * (i + 0.5), cy: yCum(c.cumulative || 0), r: 3,
          style: { fill: Q.slate, stroke: "var(--surface)" }, "stroke-width": 1.5,
        }),
      );
    });
    view = { components, L, slot, T, plotH };
  }

  shell.addEventListener("mousemove", (event) => {
    if (!view) return;
    const rect = shell.getBoundingClientRect();
    const px = event.clientX - rect.left;
    const i = Math.max(0, Math.min(view.components.length - 1, Math.floor((px - view.L) / view.slot)));
    const c = view.components[i];
    if (!c) return;
    showTip(shell, tooltip, view.L + view.slot * (i + 0.5), view.T + 20, c.component, [
      { k: "Variance explained", v: pct1(c.variance_explained) },
      { k: "Cumulative", v: pct1(c.cumulative) },
      { k: "Eigenvalue", v: num2(c.eigenvalue) },
    ]);
  });
  shell.addEventListener("mouseleave", () => hideTip(tooltip));
  responsive(shell, build);
  return shell;
}

/* ------------------------------------------------------------------ */
/* Multi-series time chart (rolling stats, regimes, underwater)        */
/* ------------------------------------------------------------------ */
export function multiSeriesChart({ dates, series, height = 240, yFmt = num2, yDomain = null }) {
  const { shell, tooltip } = makeShell("Time series");
  const clean = (series || []).filter((ser) => (ser.values || []).some((v) => Number.isFinite(Number(v))));
  if (!dates?.length || !clean.length) return emptyChart("No series to chart yet.");
  let svg = null;
  let view = null;
  let cross = null;

  function build() {
    const width = Math.max(300, Math.round(shell.clientWidth || 760));
    shell._w = width;
    const H = height;
    const b = box(shell, width, H);
    const all = clean.flatMap((ser) => ser.values).filter((v) => v != null && Number.isFinite(Number(v)));
    if (!all.length) return;
    const [yLo, yHi] = yDomain || padDomain(Math.min(...all), Math.max(...all), 0.08);
    const xFor = lin([0, Math.max(1, dates.length - 1)], [b.L, b.right]);
    const yFor = lin([yLo, yHi], [b.bottom, b.T]);
    if (svg) svg.remove();
    svg = svgEl(width, H, "Rolling series");
    gridY(svg, b, niceTicks(yLo, yHi).map((v) => ({ value: v, y: yFor(v) })), yFmt);
    const axis = s("g", { class: "chart-axis" });
    [0, Math.floor((dates.length - 1) / 2), dates.length - 1].forEach((idx, k) => {
      axis.appendChild(
        s(
          "text",
          { x: xFor(idx), y: H - 8, "text-anchor": k === 0 ? "start" : k === 2 ? "end" : "middle" },
          dateShort(dates[idx]),
        ),
      );
    });
    svg.appendChild(axis);
    if (yLo < 0 && yHi > 0) {
      svg.appendChild(
        s("line", {
          x1: b.L, y1: yFor(0), x2: b.right, y2: yFor(0),
          style: { stroke: Q.charcoal }, "stroke-width": 1, "stroke-dasharray": "4 4", "stroke-opacity": 0.7,
        }),
      );
    }
    clean.forEach((ser) => {
      const pts = [];
      ser.values.forEach((v, i) => {
        if (v != null && Number.isFinite(Number(v))) pts.push(`${xFor(i).toFixed(1)},${yFor(Number(v)).toFixed(1)}`);
      });
      if (ser.fill && pts.length > 1) {
        const firstI = ser.values.findIndex((v) => v != null && Number.isFinite(Number(v)));
        const lastI = ser.values.length - 1 - [...ser.values].reverse().findIndex((v) => v != null && Number.isFinite(Number(v)));
        const zeroY = yLo < 0 && yHi > 0 ? yFor(0) : b.bottom;
        const d = `M ${xFor(firstI).toFixed(1)} ${zeroY.toFixed(1)} L ${pts.join(" L ")} L ${xFor(lastI).toFixed(1)} ${zeroY.toFixed(1)} Z`;
        svg.appendChild(s("path", { d, style: { fill: ser.color || Q.sage }, "fill-opacity": 0.22, stroke: "none" }));
      }
      if (pts.length > 1) {
        svg.appendChild(
          s("path", {
            d: `M ${pts.join(" L ")}`, fill: "none",
            style: { stroke: ser.color || Q.sage },
            "stroke-width": ser.width || 1.7, "stroke-linejoin": "round",
            ...(ser.dash ? { "stroke-dasharray": "5 4" } : {}),
          }),
        );
      }
    });
    cross = s("line", {
      class: "chart-crosshair", x1: 0, y1: b.T, x2: 0, y2: b.bottom, style: { display: "none" },
    });
    svg.appendChild(cross);
    shell.insertBefore(svg, tooltip);
    view = { b, xFor, yFor, dates, series: clean, yFmt };
  }

  shell.addEventListener("mousemove", (event) => {
    if (!view || !cross) return;
    const rect = shell.getBoundingClientRect();
    const px = Math.max(view.b.L, Math.min(view.b.right, event.clientX - rect.left));
    const idx = Math.max(0, Math.min(view.dates.length - 1, Math.round(view.xFor.invert(px))));
    const x = view.xFor(idx);
    cross.setAttribute("x1", x);
    cross.setAttribute("x2", x);
    cross.style.display = "";
    const rows = view.series
      .map((ser) => ({ k: ser.label, v: ser.values[idx] != null ? view.yFmt(Number(ser.values[idx])) : "—" }))
      .filter((r) => r.v !== "—");
    showTip(shell, tooltip, x, view.b.T + 22, dateShort(view.dates[idx]), rows.length ? rows : [{ k: "Warm-up", v: "—" }]);
  });
  shell.addEventListener("mouseleave", () => hideTip(tooltip));
  responsive(shell, build);
  return shell;
}

/* ------------------------------------------------------------------ */
/* Stem bars (ACF, seasonality, eigenvalues)                           */
/* ------------------------------------------------------------------ */
export function stemBars({ labels, values, band = null, height = 200, fmt = num2, colorPos, colorNeg }) {
  const { shell, tooltip } = makeShell("Stem bars");
  const clean = (values || []).map((v) => (v != null && Number.isFinite(Number(v)) ? Number(v) : null));
  if (!clean.some((v) => v != null) || !labels?.length) return emptyChart("No bars to chart yet.");
  let svg = null;
  let view = null;

  function build() {
    const width = Math.max(300, Math.round(shell.clientWidth || 620));
    shell._w = width;
    const H = height;
    const b = box(shell, width, H);
    const finite = clean.filter((v) => v != null);
    const lo = Math.min(0, ...finite, band != null ? -band : 0);
    const hi = Math.max(0, ...finite, band != null ? band : 0);
    const [yLo, yHi] = padDomain(lo, hi, 0.12);
    const yFor = lin([yLo, yHi], [b.bottom, b.T]);
    if (svg) svg.remove();
    svg = svgEl(width, H, "Stem bars");
    gridY(svg, b, niceTicks(yLo, yHi).map((v) => ({ value: v, y: yFor(v) })), fmt);
    const axis = s("g", { class: "chart-axis" });
    const slot = b.plotW / labels.length;
    labels.forEach((label, i) => {
      axis.appendChild(
        s("text", { x: b.L + slot * (i + 0.5), y: H - 8, "text-anchor": "middle", class: "q-axis-small" }, label),
      );
    });
    svg.appendChild(axis);
    if (band != null) {
      [band, -band].forEach((v) => {
        if (v > yLo && v < yHi) {
          svg.appendChild(
            s("line", {
              x1: b.L, y1: yFor(v), x2: b.right, y2: yFor(v),
              style: { stroke: Q.terracotta }, "stroke-width": 1, "stroke-dasharray": "4 4", "stroke-opacity": 0.7,
            }),
          );
        }
      });
    }
    const zeroY = yFor(0);
    svg.appendChild(s("line", { x1: b.L, y1: zeroY, x2: b.right, y2: zeroY, style: { stroke: Q.charcoal }, "stroke-width": 1.1 }));
    clean.forEach((v, i) => {
      if (v == null) return;
      const cx = b.L + slot * (i + 0.5);
      const color = v >= 0 ? colorPos || Q.sage : colorNeg || Q.terracotta;
      svg.appendChild(
        s("line", {
          x1: cx, y1: zeroY, x2: cx, y2: yFor(v),
          style: { stroke: color }, "stroke-width": 2.2,
        }),
      );
      svg.appendChild(s("circle", { cx, cy: yFor(v), r: 2.8, style: { fill: color } }));
    });
    shell.insertBefore(svg, tooltip);
    view = { b, slot, labels, clean, fmt };
  }

  shell.addEventListener("mousemove", (event) => {
    if (!view) return;
    const rect = shell.getBoundingClientRect();
    const px = event.clientX - rect.left;
    const i = Math.max(0, Math.min(view.labels.length - 1, Math.floor((px - view.b.L) / view.slot)));
    const v = view.clean[i];
    showTip(shell, tooltip, view.b.L + view.slot * (i + 0.5), view.b.T + 24, String(view.labels[i]), [
      { k: "Value", v: v != null ? view.fmt(v) : "—" },
    ]);
  });
  shell.addEventListener("mouseleave", () => hideTip(tooltip));
  responsive(shell, build);
  return shell;
}

/* ------------------------------------------------------------------ */
/* Sparkline                                                           */
/* ------------------------------------------------------------------ */
export function sparkLine({ values, color = Q.sage, height = 38 }) {
  const vals = (values || []).filter((v) => v != null && Number.isFinite(Number(v)));
  if (vals.length < 2) return el("div", { class: "q-spark-empty", text: "—" });
  const W = 220;
  const [lo, hi] = padDomain(Math.min(...vals), Math.max(...vals), 0.12);
  const xFor = lin([0, vals.length - 1], [2, W - 2]);
  const yFor = lin([lo, hi], [height - 3, 3]);
  const pts = vals.map((v, i) => `${xFor(i).toFixed(1)},${yFor(Number(v)).toFixed(1)}`);
  const svg = svgEl(W, height, "Sparkline");
  svg.setAttribute("preserveAspectRatio", "none");
  svg.appendChild(
    s("path", {
      d: `M ${pts.join(" L ")}`, fill: "none",
      style: { stroke: color }, "stroke-width": 1.6, "stroke-linejoin": "round", "vector-effect": "non-scaling-stroke",
    }),
  );
  const node = el("div", { class: "q-spark" }, svg);
  return node;
}

/* ------------------------------------------------------------------ */
/* HRP cluster-order strip                                             */
/* ------------------------------------------------------------------ */
export function clusterStrip({ order, clusterOf }) {
  if (!order?.length) return emptyChart("No cluster order yet.");
  const wrap = el("div", { class: "cluster-strip", role: "img", "aria-label": "HRP cluster order" });
  order.forEach((symbol) => {
    const cluster = Number(clusterOf?.[symbol] || 1);
    const block = el(
      "div",
      {
        class: "cluster-chip",
        style: { background: catVar(cluster - 1) },
        attrs: { title: `${symbol} · cluster ${cluster}` },
      },
      el("span", { text: symbol }),
    );
    wrap.appendChild(block);
  });
  return wrap;
}

export const fmtPct = pct1;
export { pctFmtValue };
