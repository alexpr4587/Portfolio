/* ==========================================================================
   Overview — Phase 1 live data only.
   ========================================================================== */

import { refresh, openImport, runSync } from "../actions.js";
import { lineChart, donutChart } from "../components/chart.js";
import { segmented, selectControl } from "../components/filters.js";
import { metric, metricGrid, pageHead, panel } from "../components/panel.js";
import {
  emptyState,
  errorState,
  loadingBlock,
  notice,
  statusLine,
} from "../components/status.js";
import { el } from "../dom.js";
import {
  assetLabel,
  compact,
  dateLong,
  dateTime,
  money,
  number,
  pct,
  syncKind,
  syncLabel,
  tone,
  truncate,
} from "../format.js";
import { prefs, setPref } from "../preferences.js";
import { loadPerformance } from "../data.js";
import { state } from "../store.js";
import { monthlyHeatPanel, quantSnapshotPanel } from "./quantlab.js";

let activityTab = "transactions";

const PERIODS = [
  { value: "1M", label: "1M" },
  { value: "3M", label: "3M" },
  { value: "6M", label: "6M" },
  { value: "YTD", label: "YTD" },
  { value: "1Y", label: "1Y" },
  { value: "ALL", label: "All" },
];

const BENCHMARKS = ["SPY", "QQQ", "ACWI", "IWM", "VTI", "URTH"];

function stat(key, value, kind = "") {
  return el(
    "div",
    { class: "chart-stat" },
    el("span", { class: "k", text: key }),
    el("span", { class: `v ${kind}`.trim(), text: value }),
  );
}

function metricItems(o, perf, currency) {
  const twr = perf?.metrics?.twr;
  const netliq = o?.net_liquidation;
  const invested = o?.invested_value;
  const cash = o?.cash;
  const unreal = o?.unrealized_pnl;
  const unrealPct = netliq && unreal != null ? unreal / netliq : null;
  const realized = o?.realized_pnl;

  return [
    metric({
      label: "Net liquidation",
      value: money(netliq, currency),
      delta:
        unreal != null
          ? {
              text: `${money(unreal, currency, { sign: true })}  ·  ${pct(unrealPct, {
                sign: true,
              })} of NAV`,
              tone: tone(unreal),
              dot: true,
            }
          : null,
      sub: o?.as_of ? `Snapshot ${dateLong(o.as_of)}` : "No snapshot yet",
      title: `Net liquidation ${money(netliq, currency)}`,
    }),
    metric({
      label: "Invested",
      value: money(invested, currency),
      sub: `${number(o?.positions_count ?? 0)} pos · futures ${compact(
        o?.futures_notional,
      )} notional`,
    }),
    metric({
      label: "Cash",
      value: money(cash, currency),
      sub:
        o?.accrued_cash != null
          ? `Accrued ${money(o.accrued_cash, currency)}`
          : "Settled cash",
    }),
    metric({
      label: "Unrealized P/L",
      value: money(unreal, currency, { sign: true }),
      delta:
        unrealPct != null
          ? { text: `${pct(unrealPct, { sign: true })} of NAV`, tone: tone(unreal), dot: true }
          : null,
      tone: tone(unreal),
      sub: "From latest snapshot",
    }),
    metric({
      label: "Realized P/L",
      value: money(realized, currency, { sign: true }),
      tone: tone(realized),
      sub: "From latest snapshot",
    }),
    metric({
      label: "Total return",
      value: pct(twr, { sign: true }),
      delta: twr != null ? { text: `TWR · ${prefs.period}`, tone: tone(twr), dot: true } : null,
      tone: tone(twr),
      sub: twr != null ? "Time-weighted return" : "Needs ≥ 2 snapshots",
      chip: el("span", { class: "chip", text: "TWR" }),
    }),
  ];
}

function performancePanel(perf, currency) {
  const tools = [
    segmented({
      options: PERIODS,
      value: prefs.period,
      ariaLabel: "Performance period",
      onChange: (value) => {
        setPref("period", value);
        loadPerformance({ force: true });
      },
    }),
    selectControl({
      options: BENCHMARKS.map((b) => ({ value: b, label: b })),
      value: prefs.benchmark,
      ariaLabel: "Benchmark",
      onChange: (value) => {
        setPref("benchmark", value);
        loadPerformance({ force: true });
      },
    }),
  ];

  let body;
  if (state.loading.performance && !perf) {
    body = loadingBlock(4);
  } else if (state.errors.performance && !perf) {
    body = errorState({
      title: "Performance unavailable",
      text: state.errors.performance,
      retry: () => loadPerformance(),
    });
  } else if (!perf || !perf.has_data) {
    body = emptyState({
      icon: "activity",
      title: "Performance builds with snapshots",
      text:
        perf?.notes?.[0] ||
        "Sync IBKR daily or import an Activity Statement to build NAV history.",
      actions: [
        el(
          "button",
          { class: "btn btn-sm", type: "button", on: { click: () => runSync() } },
          "Sync now",
        ),
        el(
          "button",
          { class: "btn btn-sm", type: "button", on: { click: () => openImport() } },
          "Import statement",
        ),
      ],
    });
  } else if ((perf.series || []).length < 2) {
    body = el(
      "div",
      { class: "perf-body" },
      emptyState({
        icon: "activity",
        title: "One snapshot so far",
        text:
          `${number(perf.metrics?.snapshots ?? perf.series?.length ?? 1)} snapshot(s)` +
          (perf.start ? ` (${perf.start} → ${perf.end})` : "") +
          " — returns and the benchmark chart build as daily snapshots accumulate (need ≥ 2). " +
          "Import an Activity Statement to backfill NAV history and cash flows for TWR/MWR.",
        actions: [
          el(
            "button",
            { class: "btn btn-sm", type: "button", on: { click: () => runSync() } },
            "Sync now",
          ),
          el(
            "button",
            { class: "btn btn-sm", type: "button", on: { click: () => openImport() } },
            "Import statement",
          ),
        ],
      }),
    );
  } else {
    const metrics = perf.metrics || {};
    const mwrValue = metrics.mwr ?? metrics.mwr_period;
    const mwrLabel = metrics.mwr != null ? "MWR (ann.)" : "MWR (period)";
    const stats = el(
      "div",
      { class: "chart-stats" },
      stat("TWR (period)", pct(metrics.twr, { sign: true }), tone(metrics.twr)),
      stat(mwrLabel, pct(mwrValue, { sign: true }), tone(mwrValue)),
      stat(
        perf.benchmark || "Benchmark",
        pct(metrics.benchmark_return, { sign: true }),
        tone(metrics.benchmark_return),
      ),
      stat(
        "Excess",
        pct(metrics.excess_return, { sign: true }),
        tone(metrics.excess_return),
      ),
    );

    const legend = el(
      "div",
      { class: "legend" },
      el(
        "span",
        { class: "legend-item" },
        el("span", { class: "legend-swatch" }),
        "Portfolio (TWR index)",
      ),
      el(
        "span",
        { class: "legend-item" },
        el("span", { class: "legend-swatch dashed" }),
        perf.benchmark || "Benchmark",
      ),
      metrics.benchmark_source
        ? el("span", { class: "chip", text: `Source · ${metrics.benchmark_source}` })
        : null,
    );

    body = el(
      "div",
      { class: "perf-body" },
      stats,
      legend,
      lineChart({
        series: perf.series,
        benchmark: perf.benchmark_series,
        baseline: 100,
        primaryLabel: "Portfolio",
        benchmarkLabel: perf.benchmark || "Benchmark",
      }),
      perf.warning ? notice(perf.warning, "warn") : null,
    );
  }

  return panel({
    title: "Performance",
    sub: `Indexed to 100 · ${perf?.benchmark || prefs.benchmark}`,
    tools,
    body,
    foot:
      perf?.notes?.[0] ||
      "TWR is the period time-weighted return (cash-flow neutral). MWR is money-weighted: annualised XIRR only for windows of at least 365 days, otherwise the cumulative period MWR. Excess = portfolio minus benchmark.",
  });
}

function allocationPanel(o, currency) {
  const alloc = (o?.allocation || []).filter((a) => a.value > 0);
  const total = alloc.reduce((sum, a) => sum + a.value, 0);
  let body;

  if (!o) {
    body = loadingBlock(3);
  } else if (!total) {
    body = emptyState({
      icon: "chartBar",
      title: "No invested allocation",
      text: "Allocation appears once equity, ETF or option positions are synced.",
    });
  } else {
    const legend = el("div", { class: "alloc-legend" });
    alloc.forEach((item, index) => {
      legend.appendChild(
        el(
          "div",
          { class: "alloc-row" },
          el("span", {
            class: "alloc-dot",
            style: { background: `var(--cat-${(index % 7) + 1})` },
          }),
          el(
            "div",
            { class: "alloc-main" },
            el("span", { class: "alloc-name", text: item.label }),
            el("span", {
              class: "alloc-pct",
              text: pct(item.value / total),
            }),
          ),
          el("span", { class: "alloc-val", text: money(item.value, currency) }),
        ),
      );
    });

    body = el(
      "div",
      { class: "donut-wrap" },
      donutChart({
        segments: alloc,
        centerValue: money(total, currency, { decimals: 0 }),
        centerLabel: "Invested",
      }),
      legend,
    );
  }

  return panel({
    title: "Allocation",
    sub: "Invested assets",
    body,
    foot:
      o?.futures_notional > 0
        ? `Futures notional ${money(o.futures_notional, currency)} shown separately.`
        : "Based on absolute market value of invested positions.",
  });
}

function holdingsPanel(positions, o, currency) {
  const top = positions.slice(0, 5);
  let body;
  if (state.loading.positions && !positions.length) {
    body = loadingBlock(4);
  } else if (!top.length) {
    body = emptyState({
      icon: "layers",
      title: "No positions",
      text: "Press Sync to pull the current IBKR book.",
      actions: [
        el(
          "button",
          { class: "btn btn-sm", type: "button", on: { click: () => runSync() } },
          "Sync now",
        ),
      ],
    });
  } else {
    const list = el("div", { class: "mini-list" });
    top.forEach((p) => {
      const weight =
        p.weight_of_nav ??
        (o?.net_liquidation ? (p.market_value || 0) / o.net_liquidation : null);
      const pnl = p.unrealized_pnl != null ? money(p.unrealized_pnl, p.currency || currency, { sign: true }) : "—";
      const pnlTone = p.unrealized_pnl != null ? tone(p.unrealized_pnl) : "flat";
      list.appendChild(
        el(
          "div",
          { class: "mini-row" },
          el(
            "div",
            { class: "mini-id" },
            el("span", { class: "sym", text: p.symbol }),
            el("span", {
              class: "mini-sub",
              text: p.name
                ? truncate(p.name, 34)
                : `${assetLabel(p.asset_class, p.sec_type)} · ${p.currency || currency}`,
            }),
          ),
          el("span", { class: "mini-val", text: money(p.market_value, p.currency || currency) }),
          el("span", { class: `mini-pnl ${pnlTone}`, text: pnl }),
          el(
            "div",
            { class: "mini-weight" },
            el("span", {
              class: "mini-val",
              text: weight != null ? pct(weight) : "—",
            }),
            el(
              "div",
              { class: "weight-bar" },
              el("span", {
                style: {
                  width: `${Math.min(100, Math.abs((weight || 0) * 100))}%`,
                },
              }),
            ),
          ),
        ),
      );
    });
    body = list;
  }

  return panel({
    title: "Top holdings",
    sub: `${number(o?.positions_count ?? positions.length)} positions`,
    body,
    flush: true,
    foot: el(
      "a",
      {
        href: "#/portfolio",
        class: "small",
        text: "View all positions →",
      },
    ),
  });
}

function activityPanel(txData, cfData, currency) {
  const tabs = el("div", { class: "tabs" });
  const body = el("div", { class: "panel-body flush" });

  const tabDefs = [
    { id: "transactions", label: "Transactions", count: txData?.count },
    { id: "cashflows", label: "Cash flows", count: cfData?.count },
  ];

  function drawTabs() {
    tabs.replaceChildren(
      ...tabDefs.map((tab) =>
        el(
          "button",
          {
            class: `tab ${activityTab === tab.id ? "active" : ""}`.trim(),
            type: "button",
            on: {
              click: () => {
                activityTab = tab.id;
                drawTabs();
                drawBody();
              },
            },
          },
          tab.label,
          tab.count != null ? el("span", { class: "count", text: number(tab.count) }) : null,
        ),
      ),
    );
  }

  function drawBody() {
    if (activityTab === "transactions") {
      const rows = (txData?.transactions || []).slice(0, 6);
      if (state.loading.transactions && !txData) {
        body.replaceChildren(loadingBlock(3));
        return;
      }
      if (!rows.length) {
        body.replaceChildren(
          emptyState({
            icon: "activity",
            title: "No transactions",
            text: "Executions arrive from IBKR sync or an imported statement.",
            actions: [
              el(
                "button",
                { class: "btn btn-sm", type: "button", on: { click: () => openImport() } },
                "Import statement",
              ),
            ],
          }),
        );
        return;
      }
      body.replaceChildren(
        el(
          "div",
          { class: "table-wrap" },
          el(
            "table",
            { class: "data" },
            el(
              "thead",
              {},
              el(
                "tr",
                {},
                el("th", { text: "Time" }),
                el("th", { text: "Symbol" }),
                el("th", { text: "Side" }),
                el("th", { class: "num", text: "Qty" }),
                el("th", { class: "num", text: "Price" }),
                el("th", { class: "num", text: "Net" }),
              ),
            ),
            el(
              "tbody",
              {},
              rows.map((t) =>
                el(
                  "tr",
                  {},
                  el("td", { class: "mono", text: dateTime(t.trade_time).slice(0, 10) }),
                  el("td", { class: "sym", text: t.symbol || "—" }),
                  el("td", { text: (t.side || "—").toUpperCase() }),
                  el("td", { class: "num", text: number(t.quantity, 2) }),
                  el("td", { class: "num", text: money(t.price, t.currency || currency) }),
                  el("td", {
                    class: `num ${tone(t.net_amount)}`,
                    text: money(t.net_amount, t.currency || currency, { sign: true }),
                  }),
                ),
              ),
            ),
          ),
        ),
      );
      return;
    }

    const rows = (cfData?.cashflows || []).slice(0, 6);
    if (state.loading.cashflows && !cfData) {
      body.replaceChildren(loadingBlock(3));
      return;
    }
    if (!rows.length) {
      body.replaceChildren(
        emptyState({
          icon: "wallet",
          title: "No cash flows",
          text: "Deposits, withdrawals and dividends come from imported statements.",
          actions: [
            el(
              "button",
              { class: "btn btn-sm", type: "button", on: { click: () => openImport() } },
              "Import statement",
            ),
          ],
        }),
      );
      return;
    }
    body.replaceChildren(
      el(
        "div",
        { class: "table-wrap" },
        el(
          "table",
          { class: "data" },
          el(
            "thead",
            {},
            el(
              "tr",
              {},
              el("th", { text: "Date" }),
              el("th", { text: "Type" }),
              el("th", { text: "Description" }),
              el("th", { class: "num", text: "Amount" }),
            ),
          ),
          el(
            "tbody",
            {},
            rows.map((f) =>
              el(
                "tr",
                {},
                el("td", { class: "mono", text: f.flow_date }),
                el("td", { text: (f.kind || "—").toUpperCase() }),
                el("td", {
                  class: "truncate",
                  text: truncate(f.description || f.symbol || "—", 40),
                }),
                el("td", {
                  class: `num ${tone(f.amount)}`,
                  text: money(f.amount, f.currency || currency, { sign: true }),
                }),
              ),
            ),
          ),
        ),
      ),
    );
  }

  drawTabs();
  drawBody();

  const node = el("section", { class: "panel" }, tabs, body);
  return node;
}

function healthStrip(o, perf) {
  const status = state.status;
  const meta = state.meta;
  const databank = state.databank;
  const lastSync = status?.last_sync;
  const ibkrKind = syncKind(lastSync?.status);

  const items = [
    {
      href: "#/data",
      kind: ibkrKind,
      name: "IBKR Gateway",
      detail: lastSync
        ? `${syncLabel(lastSync.status)} · ${dateTime(
            lastSync.finished_at || lastSync.started_at,
          )}`
        : `${status?.ibkr?.host || "127.0.0.1"}:${status?.ibkr?.port || "4002"}`,
    },
    {
      href: "#/data",
      kind: meta ? "ok" : "idle",
      name: "SQLite book",
      detail: meta
        ? `${number(meta.counts?.account_snapshots)} snapshots · ${number(
            meta.counts?.positions,
          )} position rows`
        : "Not loaded",
    },
    {
      href: "#/data",
      kind: databank?.available ? "ok" : "warn",
      name: "DATABANK",
      detail: databank?.available
        ? `Silver ${number(databank.layers?.silver?.parquet_files || 0)} parquet files`
        : "Unavailable",
    },
    {
      href: "#/data",
      kind:
        perf?.metrics?.benchmark_source &&
        perf.metrics.benchmark_source !== "unavailable"
          ? "ok"
          : "warn",
      name: "Benchmark feed",
      detail: perf?.metrics?.benchmark_source
        ? `${perf.benchmark || prefs.benchmark} · ${perf.metrics.benchmark_source}`
        : "Not tested",
    },
  ];

  return el(
    "div",
    { class: "health-strip" },
    items.map((item) =>
      el(
        "a",
        { href: item.href, class: "health-item" },
        statusLine(item.kind, item.name),
        el("div", { class: "health-text" }, el("span", { class: "health-detail", text: item.detail })),
      ),
    ),
  );
}

export function renderOverview(container) {
  const o = state.overview;
  const perf = state.performance;
  const positions = state.positions?.positions || [];
  const currency = o?.currency || state.status?.account?.currency || "USD";

  const refreshBtn = el(
    "button",
    {
      class: "btn btn-sm",
      type: "button",
      on: { click: () => refresh("overview") },
    },
    "Refresh",
  );
  const syncBtn = el(
    "button",
    {
      class: "btn btn-sm btn-primary",
      type: "button",
      on: { click: () => runSync() },
    },
    "Sync now",
  );

  container.appendChild(
    pageHead({
      eyebrow: "Overview",
      title: "Portfolio overview",
      desc:
        "Read-only view of the IBKR book of record. Every value comes from the latest synced snapshot.",
      actions: [
        el("span", {
          class: "chip",
          text: o?.as_of ? `As of ${dateLong(o.as_of)}` : "No snapshot",
        }),
        refreshBtn,
        syncBtn,
      ],
    }),
  );

  if (state.errors.overview && !o) {
    container.appendChild(
      errorState({
        title: "Overview unavailable",
        text: state.errors.overview,
        retry: () => refresh("overview"),
      }),
    );
    return;
  }

  container.appendChild(metricGrid(metricItems(o, perf, currency)));

  const top = el("div", { class: "grid split-main" });
  top.appendChild(performancePanel(perf, currency));
  top.appendChild(allocationPanel(o, currency));
  container.appendChild(top);

  const middle = el("div", { class: "grid split-main" });
  middle.appendChild(holdingsPanel(positions, o, currency));
  middle.appendChild(activityPanel(state.transactions, state.cashflows, currency));
  container.appendChild(middle);

  const quantRow = el("div", { class: "grid split-main" });
  quantRow.appendChild(quantSnapshotPanel());
  quantRow.appendChild(monthlyHeatPanel());
  container.appendChild(quantRow);

  container.appendChild(healthStrip(o, perf));

  if (o?.last_sync?.message && o.last_sync.status !== "ok") {
    container.appendChild(notice(o.last_sync.message, "warn"));
  }
  (o?.currency_warnings || []).forEach((warning) => {
    container.appendChild(notice(warning, "warn"));
  });
}
