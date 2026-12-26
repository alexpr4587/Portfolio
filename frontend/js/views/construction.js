/* ==========================================================================
   Construction (Phase 5) — live weighting schemes vs the actual book.
   ========================================================================== */

import { refresh } from "../actions.js";
import { metric, metricGrid, pageHead, panel } from "../components/panel.js";
import { dataTable, recordsTable } from "../components/table.js";
import {
  emptyState,
  errorState,
  loadingBlock,
  noticeStack,
} from "../components/status.js";
import { el } from "../dom.js";
import { number, pct } from "../format.js";
import { state } from "../store.js";
import {
  blackLittermanPanel,
  cardinalityPanel,
  covariancePanel,
  frontierPanel,
  meanEstimatesPanel,
  resampledPanel,
  wfCostPanel,
  wfNavPanel,
  wfStatsPanel,
} from "./quantlab.js";

function diagnosticsText(data) {
  const d = data?.diagnostics || {};
  const dates = d.snapshot_dates || [];
  const have = d.common_return_dates ?? data?.observations ?? 0;
  const need = d.required_common_return_dates ?? 60;
  const range = dates.length
    ? `${dates[0]} → ${dates[dates.length - 1]}`
    : "no dates";
  return (
    `${number(d.snapshots ?? dates.length)} snapshot(s) (${range}) · ` +
    `${number(have)} common return date(s), need ${number(need)} · ` +
    (data?.message || "Sync IBKR or wait for overlapping price history in DATABANK/cache.")
  );
}

function partialBookPanel(data) {
  const weights = data?.current?.weights || {};
  const symbols = Object.keys(weights).sort();
  if (!symbols.length) return null;
  const coverage = data.diagnostics?.history_coverage || {};
  return panel({
    title: "Book weights (partial)",
    sub: "Current book renormalised over available names — schemes need more history",
    flush: true,
    body: el(
      "div",
      { class: "table-wrap" },
      dataTable({
        columns: [
          { key: "symbol", label: "Symbol" },
          {
            key: "weight",
            label: "Book weight",
            align: "right",
            render: (r) => pct(r.weight, { decimals: 1 }),
          },
          {
            key: "points",
            label: "Price points",
            align: "right",
            render: (r) => number(coverage[r.symbol]?.points),
          },
          {
            key: "range",
            label: "Price history",
            render: (r) =>
              coverage[r.symbol]?.first
                ? `${coverage[r.symbol].first} → ${coverage[r.symbol].last}`
                : "none in DATABANK/cache",
          },
        ],
        rows: symbols.map((symbol) => ({ symbol, weight: weights[symbol] })),
      }),
    ),
    foot: diagnosticsText(data),
  });
}

function weightsMatrixPanel(data) {
  const schemes = data?.schemes || [];
  if (!schemes.length) return null;
  const symbols = data.symbols || [];
  const columns = [
    { key: "symbol", label: "Symbol" },
    {
      key: "book",
      label: "Book",
      align: "right",
      render: (row) => pct(row.book, { decimals: 1 }),
    },
    ...schemes.map((scheme) => ({
      key: scheme.key,
      label: scheme.label,
      align: "right",
      render: (row) => pct(row[scheme.key], { decimals: 1 }),
    })),
  ];
  const rows = symbols.map((symbol) => {
    const row = { symbol, book: data.current?.weights?.[symbol] };
    schemes.forEach((scheme) => {
      row[scheme.key] = scheme.weights?.[symbol];
    });
    return row;
  });
  return panel({
    title: "Weights by scheme",
    sub: `Same universe · ${number(data.observations)} common return dates`,
    flush: true,
    body: el(
      "div",
      { class: "table-wrap" },
      dataTable({ columns, rows }),
    ),
    foot:
      "Book weights are renormalised over the symbols that have overlapping history " +
      `(${pct(data.book_coverage?.included_share, { decimals: 1 })} of invested value) — ` +
      "they are not NAV weights.",
  });
}

export function renderConstruction(container) {
  const data = state.construction;

  container.appendChild(
    pageHead({
      eyebrow: "Construction",
      title: "Portfolio construction",
      desc:
        "Equal weight, minimum variance, risk parity and HRP on the live covariance of the held names, compared with what the book actually holds.",
      actions: [
        el("span", {
          class: "chip",
          text: data?.as_of
            ? `As of ${data.as_of}`
            : `${number(data?.diagnostics?.snapshots ?? 0)} snapshots`,
        }),
        el(
          "button",
          { class: "btn btn-sm", type: "button", on: { click: () => refresh("construction") } },
          "Refresh",
        ),
      ],
    }),
  );

  if (state.errors.construction && !data) {
    container.appendChild(
      errorState({
        title: "Construction unavailable",
        text: state.errors.construction,
        retry: () => refresh("construction"),
      }),
    );
    return;
  }
  if (!data) {
    if (state.loading.construction) {
      container.appendChild(loadingBlock(6));
    } else {
      // Nothing in flight and no payload: never spin forever.
      container.appendChild(
        emptyState({
          icon: "layers",
          title: "Construction not loaded",
          text:
            state.errors.construction ||
            "No construction payload received. Press Refresh to load it (bounded request, retries from cache/DATABANK).",
          actions: [
            el(
              "button",
              { class: "btn btn-sm", type: "button", on: { click: () => refresh("construction") } },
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
        icon: "layers",
        title: "No snapshot yet",
        text: diagnosticsText(data),
        actions: [
          el(
            "button",
            { class: "btn btn-sm", type: "button", on: { click: () => refresh("construction") } },
            "Refresh",
          ),
        ],
      }),
    );
    return;
  }
  if (!(data.schemes || []).length) {
    container.appendChild(
      emptyState({
        icon: "layers",
        title: "Optimization needs more history",
        text: diagnosticsText(data),
        actions: [
          el(
            "button",
            { class: "btn btn-sm", type: "button", on: { click: () => refresh("construction") } },
            "Refresh",
          ),
        ],
      }),
    );
    const partial = partialBookPanel(data);
    if (partial) container.appendChild(partial);
    if (data.notes?.length) container.appendChild(noticeStack(data.notes));
    return;
  }

  container.appendChild(
    metricGrid([
      metric({
        label: "Observations",
        value: number(data.observations),
        sub: `${data.window?.start} → ${data.window?.end}`,
      }),
      metric({
        label: "Universe",
        value: number((data.symbols || []).length),
        sub: data.excluded?.length
          ? `${data.excluded.length} excluded (no history)`
          : "All held names",
      }),
      metric({
        label: "Shrinkage",
        value: number(data.covariance?.shrinkage, 3),
        sub: "OAS intensity",
      }),
      metric({
        label: "Condition number",
        value: number(data.covariance?.condition_number, 1),
        sub: "Covariance matrix",
      }),
      metric({
        label: "Held-subset vol (ann.)",
        value: pct(data.current?.volatility_annual, { decimals: 1 }),
        sub: `Effective N ${number(data.current?.effective_n, 2)}`,
      }),
      metric({
        label: "Universe coverage",
        value: pct(data.book_coverage?.included_share, { decimals: 1 }),
        sub: `${number(data.book_coverage?.holdings_included)} of ${number(
          data.book_coverage?.holdings_total,
        )} holdings by value`,
      }),
    ]),
  );

  container.appendChild(
    recordsTable({
      title: "Scheme comparison",
      sub: "Annualised volatility and diversification on the shared covariance",
      rows: data.schemes,
      columns: [
        { key: "label", label: "Scheme" },
        { key: "description", label: "Method" },
        {
          key: "volatility_annual",
          label: "Vol",
          align: "right",
          render: (r) => pct(r.volatility_annual, { decimals: 1 }),
        },
        {
          key: "diversification_ratio",
          label: "Diversification",
          align: "right",
          render: (r) => number(r.diversification_ratio, 2),
        },
        { key: "effective_n", label: "Effective N", align: "right", render: (r) => number(r.effective_n, 2) },
        { key: "max_weight", label: "Max weight", align: "right", render: (r) => pct(r.max_weight, { decimals: 1 }) },
        {
          key: "turnover_vs_book",
          label: "Turnover vs book",
          align: "right",
          render: (r) => pct(r.turnover_vs_book, { decimals: 1 }),
        },
      ],
      maxRows: 10,
    }),
  );

  const matrix = weightsMatrixPanel(data);
  if (matrix) container.appendChild(matrix);

  container.appendChild(frontierPanel());

  const robustGrid = el("div", { class: "grid split-main" });
  robustGrid.appendChild(resampledPanel());
  robustGrid.appendChild(cardinalityPanel());
  container.appendChild(robustGrid);

  container.appendChild(wfNavPanel());
  const wfGrid = el("div", { class: "grid split-main" });
  wfGrid.appendChild(wfStatsPanel());
  wfGrid.appendChild(wfCostPanel());
  container.appendChild(wfGrid);

  container.appendChild(covariancePanel());
  container.appendChild(meanEstimatesPanel());
  container.appendChild(blackLittermanPanel({ controls: false }));

  if (data.notes?.length) container.appendChild(noticeStack(data.notes));
}
