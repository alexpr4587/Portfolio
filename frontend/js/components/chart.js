/* ==========================================================================
   Dependency-free SVG charts: indexed line chart + allocation donut.
   ========================================================================== */

import { el, s } from "../dom.js";
import { dateLong, dateShort } from "../format.js";

function toTime(iso) {
  return Date.parse(`${String(iso).slice(0, 10)}T00:00:00Z`);
}

function cleanSeries(points) {
  if (!Array.isArray(points)) return [];
  return points
    .map((p) => ({ date: p.date, value: Number(p.value ?? p.index) }))
    .filter((p) => p.date && Number.isFinite(p.value) && Number.isFinite(toTime(p.date)))
    .sort((a, b) => toTime(a.date) - toTime(b.date));
}

function changeText(value, baseline) {
  if (!Number.isFinite(value)) return "—";
  const delta = value - baseline;
  return `${delta >= 0 ? "+" : ""}${delta.toFixed(2)}%`;
}

export function lineChart({
  series,
  benchmark,
  height = 240,
  baseline = 100,
  primaryLabel = "Portfolio",
  benchmarkLabel = "Benchmark",
}) {
  const shell = el("div", { class: "chart-shell" });
  const tooltip = el("div", {
    class: "chart-tooltip",
    style: { display: "none" },
  });
  shell.appendChild(tooltip);

  const primary = cleanSeries(series);
  const bench = cleanSeries(benchmark);
  const all = [...primary, ...bench];

  if (all.length < 2) {
    shell.appendChild(
      el("div", {
        class: "chart-empty",
        text:
          primary.length === 1
            ? "One data point so far. The chart builds as snapshots accumulate."
            : "No performance series available for this period.",
      }),
    );
    return shell;
  }

  const t0 = Math.min(...all.map((p) => toTime(p.date)));
  const t1 = Math.max(...all.map((p) => toTime(p.date)));
  const values = all.map((p) => p.value);
  let yMin = Math.min(...values);
  let yMax = Math.max(...values);
  const span = yMax - yMin || Math.abs(yMax) * 0.02 || 1;
  yMin -= span * 0.08;
  yMax += span * 0.08;

  let view = null;
  let svg = null;
  let cross = null;
  let dot = null;

  function build() {
    const width = Math.max(300, Math.round(shell.clientWidth || 760));
    const H = height;
    const L = 46;
    const R = 12;
    const T = 12;
    const B = 26;
    const plotW = width - L - R;
    const plotH = H - T - B;

    const xFor = (time) =>
      t1 === t0 ? L + plotW / 2 : L + ((time - t0) / (t1 - t0)) * plotW;
    const yFor = (value) => T + ((yMax - value) / (yMax - yMin)) * plotH;

    if (svg) svg.remove();
    svg = s("svg", {
      viewBox: `0 0 ${width} ${H}`,
      width,
      height: H,
      class: "chart-svg",
      role: "img",
      "aria-label": "Indexed performance chart",
    });

    const grid = s("g", { class: "chart-grid" });
    const axis = s("g", { class: "chart-axis" });
    for (let i = 0; i <= 4; i += 1) {
      const value = yMax - ((yMax - yMin) * i) / 4;
      const y = yFor(value);
      grid.appendChild(
        s("line", { x1: L, y1: y, x2: width - R, y2: y }),
      );
      axis.appendChild(
        s(
          "text",
          { x: L - 8, y: y + 3, "text-anchor": "end" },
          changeText(value, baseline),
        ),
      );
    }

    const xTicks = [
      { t: t0, anchor: "start" },
      { t: t0 + (t1 - t0) / 2, anchor: "middle" },
      { t: t1, anchor: "end" },
    ];
    xTicks.forEach((tick) => {
      axis.appendChild(
        s(
          "text",
          {
            x: xFor(tick.t),
            y: H - 7,
            "text-anchor": tick.anchor,
          },
          dateShort(new Date(tick.t).toISOString()),
        ),
      );
    });

    svg.appendChild(grid);
    svg.appendChild(axis);

    if (primary.length >= 2) {
      const linePts = primary.map((p) => `${xFor(toTime(p.date))},${yFor(p.value)}`);
      const areaD = `M ${xFor(toTime(primary[0].date))} ${T + plotH} L ${linePts.join(
        " L ",
      )} L ${xFor(toTime(primary[primary.length - 1].date))} ${T + plotH} Z`;
      svg.appendChild(s("path", { d: areaD, class: "chart-area" }));
      svg.appendChild(
        s("path", {
          d: `M ${linePts.join(" L ")}`,
          class: "chart-line primary",
        }),
      );
    }

    if (bench.length >= 2) {
      const linePts = bench.map((p) => `${xFor(toTime(p.date))},${yFor(p.value)}`);
      svg.appendChild(
        s("path", {
          d: `M ${linePts.join(" L ")}`,
          class: "chart-line secondary",
        }),
      );
    }

    cross = s("line", {
      class: "chart-crosshair",
      x1: 0,
      y1: T,
      x2: 0,
      y2: T + plotH,
      style: { display: "none" },
    });
    dot = s("circle", {
      class: "chart-dot",
      r: 3,
      cx: 0,
      cy: 0,
      style: { display: "none" },
    });
    svg.appendChild(cross);
    svg.appendChild(dot);

    shell.insertBefore(svg, tooltip);

    view = {
      width,
      H,
      L,
      T,
      plotW,
      plotH,
      t0,
      t1,
      xFor,
      yFor,
      primary,
      bench,
    };
  }

  function nearest(list, time) {
    let best = null;
    let bestDist = Infinity;
    for (const point of list) {
      const dist = Math.abs(toTime(point.date) - time);
      if (dist < bestDist) {
        bestDist = dist;
        best = point;
      }
    }
    return best;
  }

  function onMove(event) {
    if (!view || !cross || !dot) return;
    const rect = shell.getBoundingClientRect();
    if (!rect.width) return;
    const px = Math.max(view.L, Math.min(view.width - 12, event.clientX - rect.left));
    const time =
      view.t1 === view.t0
        ? view.t0
        : view.t0 + ((px - view.L) / view.plotW) * (view.t1 - view.t0);

    const primaryPoint = nearest(view.primary, time);
    const benchPoint = nearest(view.bench, time);
    const anchor = primaryPoint || benchPoint;
    if (!anchor) return;

    const ax = view.xFor(toTime(anchor.date));
    const ay = view.yFor(anchor.value);
    const scale = rect.width / view.width;

    cross.setAttribute("x1", ax);
    cross.setAttribute("x2", ax);
    cross.style.display = "";
    dot.setAttribute("cx", ax);
    dot.setAttribute("cy", ay);
    dot.style.display = "";

    tooltip.replaceChildren(
      el("div", { class: "tt-row tt-date", text: dateLong(anchor.date) }),
      el(
        "div",
        { class: "tt-row" },
        el("span", { class: "tt-key", text: primaryLabel }),
        el("span", {
          class: "tt-val",
          text: primaryPoint ? changeText(primaryPoint.value, baseline) : "—",
        }),
      ),
      el(
        "div",
        { class: "tt-row" },
        el("span", { class: "tt-key", text: benchmarkLabel }),
        el("span", {
          class: "tt-val",
          text: benchPoint ? changeText(benchPoint.value, baseline) : "—",
        }),
      ),
    );
    const left = Math.max(66, Math.min(rect.width - 66, ax * scale));
    const top = Math.max(28, ay * scale);
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${top}px`;
    tooltip.classList.add("visible");
    tooltip.style.display = "block";
  }

  function onLeave() {
    if (cross) cross.style.display = "none";
    if (dot) dot.style.display = "none";
    tooltip.classList.remove("visible");
    tooltip.style.display = "none";
  }

  shell.addEventListener("mousemove", onMove);
  shell.addEventListener("mouseleave", onLeave);

  build();

  const observer = new ResizeObserver(() => {
    if (!shell.isConnected) {
      observer.disconnect();
      return;
    }
    const width = Math.round(shell.clientWidth || 0);
    if (width && view && Math.abs(width - view.width) > 2) build();
  });
  observer.observe(shell);

  return shell;
}

export function heatmap({ labels, matrix, cell = 30 }) {
  const labelsArr = labels || [];
  if (!labelsArr.length) {
    return el("div", { class: "chart-empty", text: "No series for a heatmap." });
  }
  const left = 46;
  const top = 44;
  const size = cell * labelsArr.length;
  const width = left + size + 6;
  const height = top + size + 6;
  const svg = s("svg", {
    viewBox: `0 0 ${width} ${height}`,
    width,
    height,
    class: "heatmap-svg",
    role: "img",
    "aria-label": "Correlation heatmap",
  });

  labelsArr.forEach((label, i) => {
    svg.appendChild(
      s(
        "text",
        { x: left + i * cell + cell / 2, y: top - 28, "text-anchor": "start", transform: `rotate(-45 ${left + i * cell + cell / 2} ${top - 28})` },
        label,
      ),
    );
    svg.appendChild(
      s(
        "text",
        { x: left - 8, y: top + i * cell + cell / 2 + 3, "text-anchor": "end" },
        label,
      ),
    );
  });

  matrix.forEach((row, i) => {
    row.forEach((value, j) => {
      const x = left + j * cell;
      const y = top + i * cell;
      const known = value !== null && value !== undefined && Number.isFinite(Number(value));
      const v = known ? Number(value) : 0;
      const rect = s("rect", {
        x,
        y,
        width: cell - 2,
        height: cell - 2,
        rx: 3,
        class: known
          ? `heat-cell ${v >= 0 ? "heat-pos" : "heat-neg"}`
          : "heat-cell heat-na",
        style: known ? { opacity: String(0.15 + 0.85 * Math.abs(v)) } : undefined,
      });
      rect.appendChild(s("title", {}, `${labelsArr[i]} × ${labelsArr[j]}: ${known ? v.toFixed(3) : "n/a"}`));
      svg.appendChild(rect);
      if (known && cell >= 26) {
        svg.appendChild(
          s(
            "text",
            {
              x: x + (cell - 2) / 2,
              y: y + (cell - 2) / 2 + 3,
              "text-anchor": "middle",
              class: "heat-label",
              // Strong cells are saturated sage/terracotta: dark text reads
              // on both; pale cells keep the theme text colour.
              style: Math.abs(v) > 0.55 ? { fill: "#17201c" } : undefined,
            },
            v.toFixed(2),
          ),
        );
      }
    });
  });

  return el("div", { class: "heatmap-wrap" }, svg);
}

export function donutChart({
  segments,
  size = 170,
  thickness = 20,
  centerValue = "",
  centerLabel = "Invested",
}) {
  const total = (segments || []).reduce((sum, seg) => sum + Math.max(0, Number(seg.value) || 0), 0);
  if (!total) {
    return el("div", {
      class: "chart-empty",
      text: "No allocation data available.",
    });
  }

  const shell = el("div", {
    class: "donut-shell",
    style: { width: `${size}px`, height: `${size}px` },
  });
  const radius = (size - thickness) / 2;
  const cx = size / 2;
  const cy = size / 2;
  const circumference = 2 * Math.PI * radius;
  const svg = s("svg", {
    viewBox: `0 0 ${size} ${size}`,
    width: size,
    height: size,
    class: "donut-svg",
    role: "img",
    "aria-label": "Allocation breakdown",
  });

  svg.appendChild(
    s("circle", {
      cx,
      cy,
      r: radius,
      fill: "none",
      stroke: "var(--surface-3)",
      "stroke-width": thickness,
    }),
  );

  const group = s("g", { transform: `rotate(-90 ${cx} ${cy})` });
  let offset = 0;
  segments.forEach((seg, index) => {
    const value = Math.max(0, Number(seg.value) || 0);
    if (!value) return;
    const fraction = value / total;
    const length = Math.max(fraction * circumference - 2, 0.5);
    group.appendChild(
      s("circle", {
        cx,
        cy,
        r: radius,
        fill: "none",
        style: { stroke: seg.color || `var(--cat-${(index % 7) + 1})` },
        "stroke-width": thickness,
        "stroke-dasharray": `${length} ${circumference - length}`,
        "stroke-dashoffset": -offset,
      }),
    );
    offset += fraction * circumference;
  });
  svg.appendChild(group);
  shell.appendChild(svg);

  shell.appendChild(
    el(
      "div",
      { class: "donut-center" },
      el("div", { class: "dc-value", text: centerValue }),
      el("div", { class: "dc-label", text: centerLabel }),
    ),
  );
  return shell;
}
