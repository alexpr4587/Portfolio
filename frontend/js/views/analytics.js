/* ==========================================================================
   Analytics (Phase 2) — live exposures, concentration and correlation.
   ========================================================================== */

import { refresh } from "../actions.js";
import { donutChart, heatmap } from "../components/chart.js";
import { exposureBlock } from "../components/exposure.js";
import { metric, metricGrid, pageHead, panel } from "../components/panel.js";
import { dataTable } from "../components/table.js";
import {
  emptyState,
  errorState,
  loadingBlock,
  noticeStack,
} from "../components/status.js";
import { el } from "../dom.js";
import { assetLabel, money, number, pct, tone } from "../format.js";
import { state } from "../store.js";
import {
  covariancePanel,
  eigenPanel,
  factorExposurePanel,
  loadingsPanel,
  oosCovPanel,
  pcaStabilityPanel,
  rollingCorrPanel,
  rollingFactorPanel,
  rollingPanel,
  screePanel,
} from "./quantlab.js";

function exposuresPanel(data, currency) {
  const exposures = data?.exposures || {};
  const assetRows = (exposures.asset_class || []).map((row) => ({
    label: row.label,
    value: row.value,
  }));
  return panel({
    title: "Exposures",
    sub: "Share of invested market value",
    body: el(
      "div",
      { class: "exposure-layout" },
      el(
        "div",
        { class: "exposure-donut" },
        donutChart({
          segments: assetRows,
          size: 150,
          thickness: 18,
          centerValue: money(data?.invested_value, currency, { decimals: 0 }),
          centerLabel: "Invested",
        }),
      ),
      el(
        "div",
        { class: "exposure-blocks" },
        exposureBlock("By asset class", exposures.asset_class, "No invested positions."),
        exposureBlock("By sector", exposures.sector, "No sector metadata yet."),
        exposureBlock("By currency", exposures.currency, "No currency data."),
      ),
    ),
    foot: data?.futures_notional
      ? `Futures notional ${money(data.futures_notional, currency)} is tracked separately.`
      : "Weights use absolute market value of invested positions.",
  });
}

function concentrationPanel(data) {
  const company = data?.concentration?.company;
  const sector = data?.concentration?.sector;
  const rows = [
    ["Company", company],
    ["Sector", sector],
  ].filter(([, stats]) => stats);
  const body = rows.length
    ? el(
        "div",
        { class: "table-wrap" },
        dataTable({
          columns: [
            { key: "dimension", label: "Dimension" },
            { key: "hhi", label: "HHI", align: "right", render: (r) => number(r.hhi, 3) },
            { key: "n", label: "Effective N", align: "right", render: (r) => number(r.effective_n, 2) },
            { key: "top1", label: "Top 1", align: "right", render: (r) => pct(r.top1, { decimals: 1 }) },
            { key: "top5", label: "Top 5", align: "right", render: (r) => pct(r.top5, { decimals: 1 }) },
            { key: "top10", label: "Top 10", align: "right", render: (r) => pct(r.top10, { decimals: 1 }) },
          ],
          rows: rows.map(([dimension, stats]) => ({ dimension, ...stats })),
        }),
      )
    : emptyState({
        icon: "layers",
        title: "No concentration stats",
        text: "They appear once invested positions exist.",
      });
  return panel({
    title: "Concentration",
    sub: "HHI = Σ w² · Effective N = 1 / HHI",
    flush: rows.length > 0,
    body,
  });
}

function holdingsPanel(data, currency) {
  const holdings = data?.holdings || [];
  if (!holdings.length) {
    return panel({
      title: "Holdings",
      body: emptyState({
        icon: "portfolio",
        title: "No invested holdings",
        text: "Sync IBKR or import a statement to populate the book.",
      }),
    });
  }
  return panel({
    title: "Holdings",
    sub: `${holdings.length} invested positions`,
    flush: true,
    body: el(
      "div",
      { class: "table-wrap" },
      dataTable({
        columns: [
          { key: "symbol", label: "Symbol" },
          {
            key: "name",
            label: "Name",
            render: (r) =>
              el("span", { class: "sym-name", text: r.name || "—", title: r.name || "No instrument_meta name" }),
          },
          {
            key: "sector",
            label: "Sector",
            render: (r) =>
              r.sector
                ? el(
                    "span",
                    {},
                    r.sector,
                    r.subsector ? el("span", { class: "cell-sub", text: r.subsector }) : null,
                  )
                : "Unclassified",
          },
          { key: "asset_class", label: "Class", render: (r) => assetLabel(r.asset_class) },
          {
            key: "market_value",
            label: "Value",
            align: "right",
            render: (r) => money(r.market_value, r.currency || currency),
          },
          {
            key: "weight",
            label: "Weight",
            align: "right",
            render: (r) => (r.weight != null ? pct(r.weight, { decimals: 1 }) : "—"),
          },
          {
            key: "unrealized_pnl",
            label: "Unrealized",
            align: "right",
            render: (r) =>
              r.unrealized_pnl != null
                ? el("span", {
                    class: tone(r.unrealized_pnl),
                    text: money(r.unrealized_pnl, r.currency || currency, { sign: true }),
                  })
                : "—",
          },
        ],
        rows: holdings,
      }),
    ),
    foot: "Weights are share of invested market value, not of NAV.",
  });
}

function correlationPanel(data) {
  const corr = data?.correlation;
  if (!corr?.available) {
    return panel({
      title: "Correlation",
      sub: "Pairwise daily return correlation",
      body: emptyState({
        icon: "activity",
        title: "Correlation needs return history",
        text: corr?.reason || "Load the Analytics view to compute it.",
      }),
    });
  }
  return panel({
    title: "Correlation",
    sub: `Daily returns · ${corr.window?.start} → ${corr.window?.end} · median ${
      corr.median_observations ?? "—"
    } paired observations`,
    body: heatmap({ labels: corr.symbols, matrix: corr.matrix }),
    foot: `Pairs need ${corr.min_observations} overlapping observations; blank cells are unavailable.`,
  });
}

function relativePanel(data) {
  const rel = data?.benchmark_relative;
  const rows = rel?.available
    ? [
        { metric: "Beta", value: number(rel.beta, 3) },
        { metric: "Correlation", value: number(rel.correlation, 3) },
        { metric: "R²", value: number(rel.r2, 3) },
        { metric: "Observations (days)", value: number(rel.n_obs) },
        { metric: "Benchmark", value: rel.benchmark },
      ]
    : [
        { metric: "Benchmark", value: rel?.benchmark || "SPY" },
        { metric: "Status", value: "Unavailable" },
        { metric: "Reason", value: rel?.reason || "Not enough local price history." },
      ];
  return panel({
    title: "Benchmark relative",
    sub:
      rel?.weight_covered != null
        ? `Holdings-return proxy · ${pct(rel.weight_covered, { decimals: 0 })} of invested value`
        : "Holdings-return proxy, renormalised daily",
    flush: true,
    body: el(
      "div",
      { class: "table-wrap" },
      dataTable({
        columns: [
          { key: "metric", label: "Metric" },
          { key: "value", label: "Value", align: "right" },
        ],
        rows,
      }),
    ),
  });
}

export function renderAnalytics(container) {
  const data = state.analytics;
  const currency = data?.currency || "USD";
  const conc = data?.concentration?.company;
  const rel = data?.benchmark_relative;

  container.appendChild(
    pageHead({
      eyebrow: "Analytics",
      title: "Portfolio analytics",
      desc:
        "True exposures, concentration and return correlation measured on the current book of record.",
      actions: [
        el("span", {
          class: "chip",
          text: data?.as_of ? `As of ${data.as_of}` : "No snapshot",
        }),
        el(
          "button",
          { class: "btn btn-sm", type: "button", on: { click: () => refresh("analytics") } },
          "Refresh",
        ),
      ],
    }),
  );

  if (state.errors.analytics && !data) {
    container.appendChild(
      errorState({
        title: "Analytics unavailable",
        text: state.errors.analytics,
        retry: () => refresh("analytics"),
      }),
    );
    return;
  }
  if (!data) {
    if (state.loading.analytics) container.appendChild(loadingBlock(6));
    else
      container.appendChild(
        errorState({
          title: "Analytics not loaded",
          text: state.errors.analytics || "No analytics payload received. Press Refresh to retry.",
          retry: () => refresh("analytics"),
        }),
      );
    return;
  }
  if (!data.has_data) {
    container.appendChild(
      emptyState({
        icon: "analytics",
        title: "No book yet",
        text: data.message || "Press Sync to pull the IBKR book.",
      }),
    );
    return;
  }

  container.appendChild(
    metricGrid([
      metric({
        label: "Invested value",
        value: money(data.invested_value, currency),
        sub: `${number(data.positions_count)} positions · NAV ${money(data.net_liquidation, currency)}`,
      }),
      metric({
        label: "Top holding",
        value: pct(conc?.top1, { decimals: 1 }),
        sub: conc?.names ? `${conc.names} names` : "—",
      }),
      metric({
        label: "Effective N",
        value: number(conc?.effective_n, 2),
        sub: conc ? `HHI ${number(conc.hhi, 3)}` : "1 / HHI",
      }),
      metric({
        label: rel?.benchmark ? `Beta vs ${rel.benchmark}` : "Beta",
        value: rel?.available ? number(rel.beta, 2) : "—",
        sub: rel?.available
          ? `R² ${number(rel.r2, 2)} · ${number(rel.n_obs)} days`
          : rel?.reason || "No benchmark history",
      }),
    ], "cols-4"),
  );

  const grid = el("div", { class: "grid split-main" });
  grid.appendChild(exposuresPanel(data, currency));
  grid.appendChild(concentrationPanel(data));
  container.appendChild(grid);

  container.appendChild(holdingsPanel(data, currency));

  const second = el("div", { class: "grid split-main" });
  second.appendChild(correlationPanel(data));
  second.appendChild(relativePanel(data));
  container.appendChild(second);

  const factorGrid = el("div", { class: "grid split-main" });
  factorGrid.appendChild(screePanel());
  factorGrid.appendChild(loadingsPanel());
  container.appendChild(factorGrid);
  container.appendChild(rollingPanel());
  container.appendChild(rollingCorrPanel());

  const exposureGrid = el("div", { class: "grid split-main" });
  exposureGrid.appendChild(factorExposurePanel());
  exposureGrid.appendChild(rollingFactorPanel());
  container.appendChild(exposureGrid);

  container.appendChild(pcaStabilityPanel());
  container.appendChild(covariancePanel());
  const covGrid = el("div", { class: "grid split-main" });
  covGrid.appendChild(eigenPanel());
  covGrid.appendChild(oosCovPanel());
  container.appendChild(covGrid);

  if (data.coverage?.warnings?.length) {
    container.appendChild(noticeStack(data.coverage.warnings));
  }
}
