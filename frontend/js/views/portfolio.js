/* ==========================================================================
   Portfolio — sortable, filterable holdings book.
   ========================================================================== */

import { refresh, openImport, runSync } from "../actions.js";
import { metricGrid, pageHead } from "../components/panel.js";
import { searchBox, selectControl } from "../components/filters.js";
import { emptyState, errorState, loadingBlock, notice } from "../components/status.js";
import { dataTable } from "../components/table.js";
import { el } from "../dom.js";
import { iconEl } from "../icons.js";
import {
  assetLabel,
  compact,
  dateLong,
  money,
  number,
  pct,
  qty,
  tone,
  truncate,
} from "../format.js";
import { state } from "../store.js";

let searchTerm = "";
let assetFilter = "all";
let sortKey = "market_value";
let sortDir = "desc";

const ASSET_OPTIONS = [
  { value: "all", label: "All assets" },
  { value: "stock", label: "Stocks" },
  { value: "etf", label: "ETFs" },
  { value: "option", label: "Options" },
  { value: "future", label: "Futures" },
  { value: "cash", label: "Cash" },
];

function sortValue(row, key) {
  if (key === "weight_of_nav") return row.weight_of_nav ?? -Infinity;
  if (key === "symbol" || key === "asset_class" || key === "currency") {
    return String(row[key] || "");
  }
  return Number(row[key] ?? -Infinity);
}

function applyView(rows, netliq) {
  const term = searchTerm.trim().toLowerCase();
  let filtered = rows.filter((p) => {
    if (assetFilter !== "all" && (p.asset_class || "").toLowerCase() !== assetFilter) {
      return false;
    }
    if (!term) return true;
    return [p.symbol, p.name, p.sec_type, p.asset_class, p.exchange]
      .filter(Boolean)
      .some((value) => String(value).toLowerCase().includes(term));
  });

  filtered = filtered.map((p) => ({
    ...p,
    weight_of_nav:
      p.weight_of_nav ??
      (netliq ? (p.market_value || 0) / netliq : null),
  }));

  filtered.sort((a, b) => {
    const av = sortValue(a, sortKey);
    const bv = sortValue(b, sortKey);
    if (typeof av === "string" || typeof bv === "string") {
      return sortDir === "asc"
        ? String(av).localeCompare(String(bv))
        : String(bv).localeCompare(String(av));
    }
    return sortDir === "asc" ? av - bv : bv - av;
  });
  return filtered;
}

function summary(o, positions, currency) {
  return metricGrid(
    [
      {
        label: "Net liquidation",
        value: money(o?.net_liquidation, currency),
        sub: o?.as_of ? `Snapshot ${dateLong(o.as_of)}` : "No snapshot",
      },
      {
        label: "Invested",
        value: money(o?.invested_value, currency),
        sub: `${number(positions.length)} positions`,
      },
      {
        label: "Gross exposure",
        value: money(o?.gross_position_value, currency),
        sub:
          o?.futures_notional > 0
            ? `${compact(o.futures_notional)} futures notional`
            : "Absolute position value",
      },
      {
        label: "Unrealized P/L",
        value: money(o?.unrealized_pnl, currency, { sign: true }),
        tone: tone(o?.unrealized_pnl),
        sub: "From latest snapshot",
      },
      {
        label: "Positions",
        value: number(o?.positions_count ?? positions.length),
        sub: `As of ${o?.as_of ? dateLong(o.as_of) : "—"}`,
      },
    ],
    "cols-5",
  );
}

export function renderPortfolio(container) {
  const positionsData = state.positions;
  const positions = positionsData?.positions || [];
  const o = state.overview;
  const currency = o?.currency || state.status?.account?.currency || "USD";

  container.appendChild(
    pageHead({
      eyebrow: "Portfolio",
      title: "Holdings",
      desc:
        "Every position in the latest snapshot. Sort by any column, filter by asset class, or search by symbol and name.",
      actions: [
        el(
          "button",
          {
            class: "btn btn-sm",
            type: "button",
            on: { click: () => refresh("portfolio") },
          },
          iconEl("refresh", 13),
          "Refresh",
        ),
        el(
          "a",
          {
            class: "btn btn-sm",
            href: "/api/export/positions.csv",
            download: "positions.csv",
          },
          iconEl("download", 13),
          "Export CSV",
        ),
        el(
          "button",
          {
            class: "btn btn-sm btn-primary",
            type: "button",
            on: { click: () => runSync() },
          },
          "Sync now",
        ),
      ],
    }),
  );

  if (state.errors.positions && !positionsData) {
    container.appendChild(
      errorState({
        title: "Positions unavailable",
        text: state.errors.positions,
        retry: () => refresh("portfolio"),
      }),
    );
    return;
  }

  container.appendChild(summary(o, positions, currency));

  const panelNode = el("section", { class: "panel" });
  const head = el("div", { class: "panel-head" });
  const search = searchBox({
    placeholder: "Search symbol or name",
    value: searchTerm,
    onInput: (value) => {
      searchTerm = value;
      drawTable();
    },
  });
  const assetSelect = selectControl({
    options: ASSET_OPTIONS,
    value: assetFilter,
    ariaLabel: "Filter by asset class",
    onChange: (value) => {
      assetFilter = value;
      drawTable();
    },
  });
  head.appendChild(
    el(
      "div",
      { class: "panel-head-left" },
      el("div", { class: "panel-title", text: "Positions" }),
      el("div", {
        class: "panel-sub",
        text: positionsData?.as_of ? `as of ${dateLong(positionsData.as_of)}` : "latest snapshot",
      }),
    ),
  );
  head.appendChild(
    el(
      "div",
      { class: "panel-tools" },
      search,
      assetSelect,
      el(
        "a",
        {
          class: "btn btn-sm btn-icon",
          href: "/api/export/positions.csv",
          download: "positions.csv",
          attrs: { title: "Export positions CSV", "aria-label": "Export positions CSV" },
        },
        iconEl("download", 13),
      ),
    ),
  );

  const tableHost = el("div", { class: "panel-body flush" });
  const foot = el("div", { class: "table-note" });
  panelNode.appendChild(head);
  panelNode.appendChild(tableHost);
  panelNode.appendChild(foot);

  const columns = [
    {
      key: "symbol",
      label: "Symbol",
      sortable: true,
      render: (p) =>
        el(
          "div",
          { class: "sym-cell" },
          el("span", { class: "sym", text: p.symbol }),
          el("span", {
            class: "sym-name",
            text: p.name || "—",
            title: p.name || "No instrument_meta name",
          }),
        ),
    },
    {
      key: "asset_class",
      label: "Asset",
      sortable: true,
      render: (p) =>
        el(
          "span",
          {},
          assetLabel(p.asset_class, p.sec_type),
          p.exchange ? el("span", { class: "cell-sub", text: p.exchange }) : null,
        ),
    },
    {
      key: "quantity",
      label: "Qty",
      align: "right",
      sortable: true,
      render: (p) => qty(p.quantity),
    },
    {
      key: "market_price",
      label: "Price",
      align: "right",
      sortable: true,
      render: (p) => money(p.market_price, p.currency || currency),
    },
    {
      key: "market_value",
      label: "Market value",
      align: "right",
      sortable: true,
      render: (p) => money(p.market_value, p.currency || currency),
    },
    {
      key: "avg_cost",
      label: "Avg cost",
      align: "right",
      sortable: true,
      render: (p) => money(p.avg_cost, p.currency || currency),
    },
    {
      key: "unrealized_pnl",
      label: "Unrealized P/L",
      align: "right",
      sortable: true,
      render: (p) =>
        el("span", {
          class: tone(p.unrealized_pnl),
          text: money(p.unrealized_pnl, p.currency || currency, { sign: true }),
        }),
    },
    {
      key: "weight_of_nav",
      label: "Weight",
      align: "right",
      sortable: true,
      render: (p) =>
        el(
          "span",
          {},
          el("span", { class: "wbar" }, el("span", {
            style: { width: `${Math.min(100, Math.abs((p.weight_of_nav || 0) * 100))}%` },
          })),
          p.weight_of_nav != null ? pct(p.weight_of_nav) : "—",
        ),
    },
    {
      key: "currency",
      label: "CCY",
      sortable: true,
      render: (p) => p.currency || currency,
    },
  ];

  function drawTable() {
    const filtered = applyView(positions, o?.net_liquidation);
    const totalValue = filtered.reduce((sum, p) => sum + Math.abs(p.market_value || 0), 0);
    const totalUnreal = filtered.reduce((sum, p) => sum + (p.unrealized_pnl || 0), 0);
    const totalWeight = filtered.reduce((sum, p) => sum + (p.weight_of_nav || 0), 0);

    if (state.loading.positions && !positions.length) {
      tableHost.replaceChildren(loadingBlock(5));
      foot.textContent = "";
      return;
    }

    if (!positions.length) {
      tableHost.replaceChildren(
        emptyState({
          icon: "layers",
          title: "No positions synced",
          text: "Press Sync to connect to IBKR, or import an Activity Statement to seed the book.",
          actions: [
            el(
              "button",
              { class: "btn btn-sm btn-primary", type: "button", on: { click: () => runSync() } },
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
      foot.textContent = "";
      return;
    }

    if (!filtered.length) {
      tableHost.replaceChildren(
        emptyState({
          icon: "search",
          title: "No matching positions",
          text: "No positions match the current search and asset filter.",
          actions: [
            el(
              "button",
              {
                class: "btn btn-sm",
                type: "button",
                on: {
                  click: () => {
                    searchTerm = "";
                    assetFilter = "all";
                    const input = search.querySelector("input");
                    if (input) input.value = "";
                    assetSelect.value = "all";
                    drawTable();
                  },
                },
              },
              "Clear filters",
            ),
          ],
        }),
      );
      foot.textContent = "";
      return;
    }

    const isFiltered =
      searchTerm.trim() !== "" || assetFilter !== "all";
    const table = dataTable({
      columns,
      rows: filtered,
      sortKey,
      sortDir,
      onSort: (key) => {
        if (sortKey === key) {
          sortDir = sortDir === "asc" ? "desc" : "asc";
        } else {
          sortKey = key;
          sortDir = key === "symbol" || key === "asset_class" || key === "currency" ? "asc" : "desc";
        }
        drawTable();
      },
      footer: [
        { text: isFiltered ? "Total (filtered)" : "Total (gross)", colspan: 4 },
        { text: money(totalValue, currency), align: "right" },
        { text: "—", align: "right" },
        {
          text: money(totalUnreal, currency, { sign: true }),
          align: "right",
        },
        { text: pct(totalWeight), align: "right" },
        { text: "" },
      ],
    });

    tableHost.replaceChildren(el("div", { class: "table-wrap" }, table));

    const named = filtered.filter((p) => p.name).length;
    const summary = positionsData?.summary || {};
    const nav = summary.net_liquidation ?? o?.net_liquidation ?? null;
    const cash = summary.cash ?? o?.cash ?? null;
    const accrued = summary.accrued_cash ?? o?.accrued_cash ?? 0;
    const allInvested = positions.reduce(
      (sum, p) => sum + Math.abs(p.market_value || 0),
      0,
    );
    const residual =
      summary.residual ??
      (nav != null && cash != null ? nav - allInvested - cash - (accrued || 0) : null);
    const grossDiff = summary.gross_vs_invested_diff;
    let reconciliation = "";
    if (!isFiltered && nav != null && cash != null) {
      reconciliation =
        `Reconciliation: invested ${money(allInvested, currency)} ` +
        `(${pct(nav ? allInvested / nav : null)} of NAV ${money(nav, currency)}) + ` +
        `cash ${money(cash, currency)} (${pct(nav ? cash / nav : null)}) + ` +
        `accrued ${money(accrued || 0, currency)} + ` +
        `residual ${money(residual, currency, { sign: true })} ` +
        `(${pct(nav && residual != null ? residual / nav : null)}) = NAV. ` +
        `Residual = per-position rounding to cents plus IBKR snapshot capture timing` +
        (grossDiff != null
          ? `; IBKR gross_position_value differs from the summed market values by ${money(Math.abs(grossDiff), currency)}.`
          : ".") +
        " ";
    }
    foot.replaceChildren(
      iconEl("info", 13),
      el("span", {
        text:
          reconciliation +
          `${number(filtered.length)} of ${number(positions.length)} positions · ` +
          `Instrument names ${named ? `${named}/${filtered.length} populated` : "unpopulated (instrument_meta is empty)"} · ` +
          `Weights use net liquidation` +
          (o?.futures_notional > 0
            ? "; futures notional can push gross weight above 100%."
            : "."),
      }),
    );
  }

  drawTable();
  container.appendChild(panelNode);

  if (state.errors.positions && positionsData) {
    container.appendChild(notice(state.errors.positions, "warn"));
  }
}
