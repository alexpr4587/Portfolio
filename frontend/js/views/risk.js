/* ==========================================================================
   Risk (Phase 3) — live volatility, drawdown, tail risk and beta of the book.
   ========================================================================== */

import { refresh } from "../actions.js";
import { lineChart } from "../components/chart.js";
import { metric, metricGrid, pageHead, panel } from "../components/panel.js";
import { kvTable, recordsTable } from "../components/table.js";
import {
  emptyState,
  errorState,
  loadingBlock,
  noticeStack,
} from "../components/status.js";
import { el } from "../dom.js";
import { number, pct, tone } from "../format.js";
import { state } from "../store.js";
import {
  cumExceedPanel,
  decompPanel,
  distributionPanel,
  monthlyHeatPanel,
  tailPanel,
  tailTablePanel,
  underwaterPanel,
} from "./quantlab.js";

function diagnosticsText(data) {
  const d = data?.diagnostics || {};
  const dates = d.snapshot_dates || [];
  const range = dates.length ? `${dates[0]} → ${dates[dates.length - 1]}` : "no dates";
  const navReturns = d.nav_returns ?? Math.max((d.snapshots ?? dates.length) - 1, 0);
  const proxy = d.basis === "holdings_proxy" || data?.coverage?.basis === "holdings_proxy";
  return (
    `${number(d.snapshots ?? dates.length)} NAV snapshot(s) (${range}) · ` +
    `${number(navReturns)} NAV return(s), need ${number(d.min_returns ?? 30)} for NAV-basis risk` +
    (proxy
      ? " · holdings proxy active (current weights over trailing-year prices)"
      : "") +
    (data?.message ? ` · ${data.message}` : "")
  );
}

function varTable(rows) {
  const horizons = [...new Set((rows || []).map((r) => r.horizon_days))].filter(
    (h) => h != null,
  );
  const horizonText = horizons.length === 1 ? `${horizons[0]}-day` : "one snapshot interval";
  return recordsTable({
    title: "Value at Risk & Expected Shortfall",
    sub: `${horizonText} horizon · positive numbers are losses`,
    rows: rows || [],
    columns: [
      { key: "method", label: "Method" },
      { key: "confidence", label: "Confidence", align: "right", render: (r) => pct(r.confidence, { decimals: 0 }) },
      { key: "var", label: "VaR", align: "right", render: (r) => pct(r.var, { decimals: 2 }) },
      { key: "es", label: "ES", align: "right", render: (r) => pct(r.es, { decimals: 2 }) },
      { key: "status", label: "Status" },
      { key: "detail", label: "Detail" },
    ],
    maxRows: 12,
    emptyText: "No VaR rows yet.",
  });
}

function drawdownPanel(data) {
  return recordsTable({
    title: "Drawdown episodes",
    sub: data?.drawdowns?.total_episodes
      ? `${data.drawdowns.total_episodes} episodes · worst first`
      : "Peak → trough → recovery",
    rows: data?.drawdowns?.episodes || [],
    columns: [
      { key: "peak", label: "Peak" },
      { key: "trough", label: "Trough" },
      { key: "recovery", label: "Recovery", render: (r) => r.recovery || "open" },
      { key: "depth", label: "Depth", align: "right", render: (r) => pct(r.depth, { sign: true }) },
      { key: "peak_to_trough_days", label: "Peak→Trough (d)", align: "right" },
      { key: "trough_to_recovery_days", label: "Trough→Recovery (d)", align: "right" },
    ],
    emptyText: "No drawdowns measured yet.",
  });
}

function betaPanel(data) {
  const beta = data?.beta || {};
  return kvTable({
    title: `Beta vs ${beta.benchmark || data?.benchmark || "SPY"}`,
    sub: beta.available
      ? `R² ${number(beta.r2, 3)} · alpha ${pct(beta.alpha_annual, { sign: true })} annualised`
      : "Regress portfolio returns on benchmark returns",
    entries: beta.available
      ? {
          Beta: number(beta.beta, 3),
          "R²": number(beta.r2, 3),
          "Alpha (annualised)": pct(beta.alpha_annual, { sign: true }),
          "Observations (days)": number(beta.n_obs),
          "Benchmark source": beta.benchmark_source || "—",
        }
      : {
          Benchmark: beta.benchmark || "SPY",
          Status: "Unavailable",
          Reason: beta.reason || "Not enough overlapping history.",
        },
  });
}

function stressPanel(data) {
  return recordsTable({
    title: "Historical stress replay",
    sub: "First-order estimate: beta × benchmark move",
    rows: data?.stress || [],
    columns: [
      { key: "scenario", label: "Scenario" },
      { key: "window", label: "Window" },
      { key: "benchmark_return", label: "Benchmark", align: "right", render: (r) => pct(r.benchmark_return, { sign: true }) },
      { key: "estimated_shock", label: "Estimated shock", align: "right", render: (r) => pct(r.estimated_shock, { sign: true }) },
      { key: "status", label: "Status", render: (r) => r.status.replaceAll("_", " ") },
    ],
    maxRows: 6,
  });
}

function contributionPanel(data) {
  const block = data?.risk_contribution;
  if (!block?.available) {
    return panel({
      title: "Risk contribution",
      sub: "Component VaR by position",
      body: emptyState({
        icon: "scale",
        title: "Component risk unavailable",
        text: block?.reason || "Needs overlapping return history for every holding.",
      }),
    });
  }
  return recordsTable({
    title: "Risk contribution",
    sub: `Portfolio vol ${pct(block.portfolio_vol_annual)} annualised · closure error ${number(block.closure_error, 6)}`,
    rows: block.rows,
    columns: [
      { key: "symbol", label: "Symbol" },
      { key: "weight", label: "Weight", align: "right", render: (r) => pct(r.weight, { decimals: 1 }) },
      { key: "component_share", label: "Risk share", align: "right", render: (r) => pct(r.component_share, { decimals: 1 }) },
      { key: "component_var_95", label: "Component VaR 95", align: "right", render: (r) => pct(r.component_var_95, { decimals: 2 }) },
      { key: "annual_vol", label: "Vol (ann.)", align: "right", render: (r) => pct(r.annual_vol, { decimals: 1 }) },
    ],
    maxRows: 20,
  });
}

export function renderRisk(container) {
  const data = state.risk;
  const summary = data?.summary || {};
  const var95 = (data?.var || []).find(
    (row) => row.method === "Historical" && row.confidence === 0.95,
  );

  container.appendChild(
    pageHead({
      eyebrow: "Risk",
      title: "Risk management",
      desc:
        "Volatility, drawdowns, tail risk and beta measured on the book. Measures appear only when their data requirement is met.",
      actions: [
        el("span", {
          class: "chip",
          text: data?.end
            ? `Window ${data.start} → ${data.end}`
            : `${number(data?.diagnostics?.snapshots ?? 0)} snapshots`,
        }),
        el(
          "button",
          { class: "btn btn-sm", type: "button", on: { click: () => refresh("risk") } },
          "Refresh",
        ),
      ],
    }),
  );

  if (state.errors.risk && !data) {
    container.appendChild(
      errorState({
        title: "Risk unavailable",
        text: state.errors.risk,
        retry: () => refresh("risk"),
      }),
    );
    return;
  }
  if (!data) {
    if (state.loading.risk) {
      container.appendChild(loadingBlock(6));
    } else {
      container.appendChild(
        emptyState({
          icon: "risk",
          title: "Risk not loaded",
          text:
            state.errors.risk ||
            "No risk payload received. Press Refresh to load it (bounded request, retries from cache/DATABANK).",
          actions: [
            el(
              "button",
              { class: "btn btn-sm", type: "button", on: { click: () => refresh("risk") } },
              "Refresh",
            ),
          ],
        }),
      );
    }
    return;
  }
  if (!data.has_data) {
    container.appendChild(
      emptyState({
        icon: "risk",
        title: "No snapshot yet",
        text: diagnosticsText(data),
        actions: [
          el(
            "button",
            { class: "btn btn-sm", type: "button", on: { click: () => refresh("risk") } },
            "Refresh",
          ),
        ],
      }),
    );
    return;
  }

  const warnings = data.coverage?.warnings || [];
  if (warnings.length) container.appendChild(noticeStack(warnings));

  container.appendChild(
    metricGrid([
      metric({
        label: "Annualised vol",
        value: pct(summary.annualized_vol, { decimals: 1 }),
        sub: `EWMA ${pct(summary.ewma_vol_annual, { decimals: 1 })}`,
      }),
      metric({
        label: "Max drawdown",
        value: pct(summary.max_drawdown, { sign: true, decimals: 1 }),
        sub: `Now ${pct(summary.current_drawdown, { sign: true, decimals: 1 })}`,
        tone: tone(summary.max_drawdown),
      }),
      metric({
        label: "VaR 95% (1d)",
        value: pct(var95?.var, { decimals: 2 }),
        sub: var95?.es != null ? `ES ${pct(var95.es, { decimals: 2 })}` : "Historical, insufficient data",
      }),
      metric({
        label: "Beta",
        value: data.beta?.available ? number(data.beta.beta, 2) : "—",
        sub: data.beta?.available
          ? `R² ${number(data.beta.r2, 2)} · ${data.beta.benchmark}`
          : data.beta?.reason || "No benchmark history",
      }),
      metric({
        label: "Snapshots",
        value: number(data.coverage?.snapshots),
        sub:
          data.coverage?.basis === "holdings_proxy"
            ? `${number(data.coverage?.returns)} proxy returns · yfinance 1y`
            : `${number(data.coverage?.returns)} returns · ${data.period}`,
      }),
    ], "cols-5"),
  );

  container.appendChild(
    panel({
      title: "TWR index",
      sub: "Flow-adjusted, from the book of record",
      body:
        (data.index || []).length >= 2
          ? lineChart({
              series: data.index.map((point) => ({
                date: point.date,
                index: point.value * 100,
              })),
              baseline: 100,
              primaryLabel: "TWR index",
            })
          : emptyState({
              icon: "activity",
              title: "Returns build with snapshots",
              text: `${diagnosticsText(data)}. At least two NAV snapshots are needed for one return.`,
            }),
      foot: "Same flow-adjusted index used by the Overview performance chart.",
    }),
  );

  const grid = el("div", { class: "grid split-main" });
  grid.appendChild(varTable(data.var));
  grid.appendChild(drawdownPanel(data));
  container.appendChild(grid);

  const lower = el("div", { class: "grid split-main" });
  lower.appendChild(betaPanel(data));
  lower.appendChild(stressPanel(data));
  container.appendChild(lower);

  container.appendChild(contributionPanel(data));

  const diagGrid = el("div", { class: "grid split-main" });
  diagGrid.appendChild(distributionPanel());
  diagGrid.appendChild(underwaterPanel());
  container.appendChild(diagGrid);

  const heatGrid = el("div", { class: "grid split-main" });
  heatGrid.appendChild(monthlyHeatPanel());
  heatGrid.appendChild(cumExceedPanel());
  container.appendChild(heatGrid);

  const decompGrid = el("div", { class: "grid split-main" });
  decompGrid.appendChild(decompPanel());
  container.appendChild(tailPanel());
  container.appendChild(tailTablePanel());
  container.appendChild(decompGrid);

  container.appendChild(
    el(
      "div",
      { class: "quant-note" },
      "Deeper tails, Monte Carlo paths, QQ diagnostics and stress: ",
      el("a", { href: "#/quantlab", class: "quant-link", text: "Open Quant Lab →" }),
    ),
  );
}
