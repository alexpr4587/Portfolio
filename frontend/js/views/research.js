/* ==========================================================================
   Research (Phase 4) — holding quality measured from the book of record.
   ========================================================================== */

import { refresh } from "../actions.js";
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
import { assetLabel, compact, money, number, pct, tone } from "../format.js";
import { state } from "../store.js";

function sourcesPanel(data) {
  const sources = data?.sources || {};
  const rows = Object.entries(sources)
    .filter(([key]) => key !== "statement_metrics")
    .map(([key, value]) => ({
      source: key.replaceAll("_", " "),
      status: value.available ? "available" : "unavailable",
      detail: value.available
        ? value.detail || value.path || "ready"
        : value.reason || "not wired",
    }));
  const metrics = data?.statement_metrics || {};
  const assumptions = metrics.assumptions || {};
  const footMetrics = metrics.available
    ? [
        "Computed from DATABANK SEC bronze (latest annual filing):",
        assumptions.roic ? `ROIC — ${assumptions.roic}.` : "",
        assumptions.period ? `${assumptions.period}.` : "",
        assumptions.reverse_dcf ? `Reverse DCF — ${assumptions.reverse_dcf}.` : "",
      ]
        .filter(Boolean)
        .join(" ")
    : "Disabled until a source is wired: " +
      ((metrics.disabled_fields || ["ROIC", "margins", "FCF", "reverse-DCF"]).join(" · ")) +
      ". No score is invented; cost-basis, weight and dividend metrics still come from the book of record.";
  return panel({
    title: "Fundamentals coverage",
    sub: "Statement data sources for quality and valuation metrics",
    flush: true,
    body: el(
      "div",
      { class: "table-wrap" },
      dataTable({
        columns: [
          { key: "source", label: "Source" },
          {
            key: "status",
            label: "Status",
            render: (r) =>
              el("span", {
                class: `chip ${r.status === "available" ? "chip-pos" : "chip-flat"}`,
                text: r.status,
              }),
          },
          { key: "detail", label: "Detail" },
        ],
        rows,
      }),
    ),
    foot: `${footMetrics} ETFs and tickers absent from SEC bronze show an explicit N/A in the table below.`,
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
          { key: "quantity", label: "Qty", align: "right", render: (r) => number(r.quantity, 2) },
          {
            key: "avg_cost",
            label: "Avg cost",
            align: "right",
            render: (r) => money(r.avg_cost, r.currency || currency),
          },
          {
            key: "market_price",
            label: "Price",
            align: "right",
            render: (r) => money(r.market_price, r.currency || currency),
          },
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
            key: "unrealized_return",
            label: "Return",
            align: "right",
            render: (r) =>
              r.unrealized_return != null
                ? el("span", { class: tone(r.unrealized_return), text: pct(r.unrealized_return, { sign: true, decimals: 1 }) })
                : "—",
          },
          {
            key: "dividends_received",
            label: "Dividends",
            align: "right",
            render: (r) => money(r.dividends_received, r.currency || currency),
          },
          {
            key: "statement_status",
            label: "SEC bronze",
            render: (r) => {
              const st = r.statement_status;
              let text = "—";
              let cls = "chip chip-flat";
              if (st === "ok") {
                const year = (r.statement?.fiscal_end || "").slice(0, 4);
                text = year ? `FY${year}` : "covered";
                cls = "chip chip-pos";
              } else if (st === "etf_na") {
                text = "ETF — N/A";
              } else if (st === "not_in_bronze" || st === "missing_concepts") {
                text = "N/A (not in SEC bronze)";
              } else if (st === "no_cik_mapping") {
                text = "N/A (no CIK)";
              }
              return el("span", { class: cls, text });
            },
          },
          {
            key: "roic",
            label: "ROIC",
            align: "right",
            render: (r) => pct(r.roic, { decimals: 1 }),
          },
          {
            key: "operating_margin",
            label: "Op. margin",
            align: "right",
            render: (r) => pct(r.operating_margin, { decimals: 1 }),
          },
          {
            key: "net_margin",
            label: "Net margin",
            align: "right",
            render: (r) => pct(r.net_margin, { decimals: 1 }),
          },
          {
            key: "free_cash_flow",
            label: "FCF",
            align: "right",
            render: (r) =>
              r.free_cash_flow == null ? "—" : `$${compact(r.free_cash_flow)}`,
          },
          {
            key: "reverse_dcf_implied_growth",
            label: "Rev. DCF g (10y)",
            align: "right",
            render: (r) => pct(r.reverse_dcf_implied_growth, { sign: true, decimals: 1 }),
          },
        ],
        rows: holdings,
      }),
    ),
    foot: "Return is price vs average cost (sign-adjusted for shorts). ROIC, margins, FCF and reverse-DCF g come from the latest annual SEC bronze filing; see Fundamentals coverage for the exact definitions.",
  });
}

export function renderResearch(container) {
  const data = state.fundamentals;
  const summary = data?.summary || {};
  const currency = data?.currency || "USD";

  container.appendChild(
    pageHead({
      eyebrow: "Research",
      title: "Quality compounder research",
      desc:
        "Per-holding quality, cost basis and income from the book of record, plus ROIC, margins, free cash flow and reverse-DCF from DATABANK SEC bronze where covered — explicit N/A inside.",
      actions: [
        el("span", {
          class: "chip",
          text: data?.as_of ? `As of ${data.as_of}` : "No snapshot",
        }),
        el(
          "button",
          { class: "btn btn-sm", type: "button", on: { click: () => refresh("research") } },
          "Refresh",
        ),
      ],
    }),
  );

  if (state.errors.fundamentals && !data) {
    container.appendChild(
      errorState({
        title: "Research view unavailable",
        text: state.errors.fundamentals,
        retry: () => refresh("research"),
      }),
    );
    return;
  }
  if (!data) {
    if (state.loading.fundamentals) container.appendChild(loadingBlock(6));
    else
      container.appendChild(
        errorState({
          title: "Research not loaded",
          text: state.errors.fundamentals || "No fundamentals payload received. Press Refresh to retry.",
          retry: () => refresh("research"),
        }),
      );
    return;
  }
  if (!data.has_data) {
    container.appendChild(
      emptyState({
        icon: "research",
        title: "No book yet",
        text: data.message || "Press Sync to pull the IBKR book.",
      }),
    );
    return;
  }

  container.appendChild(
    metricGrid([
      metric({
        label: "Cost basis",
        value: money(summary.cost_basis, currency),
        sub: `${number(summary.positions)} positions · NAV ${money(data.net_liquidation, currency)}`,
      }),
      metric({
        label: "Unrealized P/L",
        value: money(summary.unrealized_pnl, currency, { sign: true }),
        sub: `Return on cost ${pct(summary.unrealized_return_on_cost, { sign: true })}`,
        tone: tone(summary.unrealized_pnl),
      }),
      metric({
        label: "Winners / losers",
        value: `${number(summary.winners)} / ${number(summary.losers)}`,
        sub: "Positions with positive / negative P&L",
      }),
      metric({
        label: "Dividends received",
        value: money(summary.dividends_received, currency),
        sub: `Yield on cost ${pct(summary.yield_on_cost)}`,
      }),
    ], "cols-4"),
  );

  const grid = el("div", { class: "grid split-main" });
  grid.appendChild(
    panel({
      title: "Exposure",
      sub: "Invested market value",
      body: el(
        "div",
        { class: "exposure-blocks" },
        exposureBlock("By sector", data.exposures?.sector, "No sector metadata yet."),
      ),
    }),
  );
  grid.appendChild(sourcesPanel(data));
  container.appendChild(grid);

  container.appendChild(holdingsPanel(data, currency));

  if (data.coverage?.warnings?.length) {
    container.appendChild(noticeStack(data.coverage.warnings));
  }
}
