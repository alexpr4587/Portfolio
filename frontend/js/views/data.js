/* ==========================================================================
   Data & Integrations — diagnostics for IBKR, Yahoo, SQLite and DATABANK.
   ========================================================================== */

import { refresh, runSync } from "../actions.js";
import { probeGateway, loadBenchmarkStatus } from "../data.js";
import { pageHead, panel } from "../components/panel.js";
import {
  emptyState,
  errorState,
  loadingBlock,
  notice,
  statusLine,
  statusPill,
} from "../components/status.js";
import { el } from "../dom.js";
import { iconEl } from "../icons.js";
import {
  dateTime,
  number,
  relative,
  syncKind,
  syncLabel,
  truncate,
} from "../format.js";
import { prefs } from "../preferences.js";
import { state } from "../store.js";
import { toast } from "../components/toast.js";

const EXPORTS = [
  { key: "snapshots", label: "Snapshots" },
  { key: "positions", label: "Positions" },
  { key: "transactions", label: "Transactions" },
  { key: "cashflows", label: "Cash flows" },
  { key: "benchmarks", label: "Benchmarks" },
];

function diagRows(rows) {
  const list = el("div", { class: "diag-list" });
  rows.forEach(([key, value]) => {
    list.appendChild(
      el(
        "div",
        { class: "diag-row" },
        el("span", { class: "k", text: key }),
        el("span", { class: "v", text: value ?? "—", title: value ?? "—" }),
      ),
    );
  });
  return list;
}

function integrationCard({
  icon,
  title,
  sub,
  kind,
  statusText,
  rows,
  bodyExtra,
  foot,
}) {
  return el(
    "section",
    { class: "integration-card" },
    el(
      "div",
      { class: "integration-head" },
      el(
        "div",
        { class: "integration-id" },
        el("div", { class: "integration-icon" }, iconEl(icon, 15)),
        el(
          "div",
          { class: "integration-title" },
          el("strong", { text: title }),
          el("span", { text: sub }),
        ),
      ),
      statusPill(statusText, kind),
    ),
    el(
      "div",
      { class: "integration-body" },
      diagRows(rows),
      bodyExtra || null,
    ),
    foot ? el("div", { class: "integration-foot" }, foot) : null,
  );
}

async function probe(button) {
  button.disabled = true;
  button.classList.add("is-busy");
  try {
    await probeGateway();
    const ib = state.status?.ibkr || {};
    if (ib.connected) {
      toast(
        `Gateway reachable · ${ib.account_id || "account"} · server ${ib.server_version ?? "?"}`,
        "ok",
      );
    } else {
      toast(ib.error || "Gateway probe failed", "err", 7000);
    }
  } catch (err) {
    toast(err?.message || "Gateway probe failed", "err", 7000);
  } finally {
    button.disabled = false;
    button.classList.remove("is-busy");
  }
}

export function renderData(container) {
  const status = state.status;
  const meta = state.meta;
  const databank = state.databank;
  const bench = state.benchmarkStatus;
  const counts = meta?.counts || status?.counts || {};
  const ib = status?.ibkr || {};
  const lastSync = status?.last_sync;
  const lastOk = status?.last_successful_sync;

  container.appendChild(
    pageHead({
      eyebrow: "System",
      title: "Data & Integrations",
      desc:
        "Connection state, data coverage, sync history and exports. All integrations are read-only for the book of record.",
      actions: [
        el("span", {
          class: "chip",
          text: lastSync?.finished_at
            ? `Last sync ${relative(lastSync.finished_at)}`
            : "No sync recorded",
        }),
        el(
          "button",
          {
            class: "btn btn-sm",
            type: "button",
            on: { click: () => refresh("data") },
          },
          iconEl("refresh", 13),
          "Refresh",
        ),
        el(
          "button",
          {
            class: "btn btn-sm",
            type: "button",
            on: { click: (event) => probe(event.currentTarget) },
          },
          iconEl("zap", 13),
          "Probe gateway",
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

  const ibkrKind = ib.probed
    ? ib.connected
      ? "ok"
      : "err"
    : syncKind(lastSync?.status);
  const ibkrText = ib.probed
    ? ib.connected
      ? "Connected"
      : "Unreachable"
    : lastSync
      ? syncLabel(lastSync.status)
      : "Not probed";

  const ibkrCard = integrationCard({
    icon: "server",
    title: "Interactive Brokers",
    sub: "TWS / Gateway · read-only",
    kind: ibkrKind,
    statusText: ibkrText,
    rows: [
      ["Host", ib.host || "—"],
      ["Port", ib.port != null ? String(ib.port) : "—"],
      ["Client ID", ib.client_id != null ? String(ib.client_id) : "—"],
      ["Paper required", ib.require_paper ? "Yes" : "No"],
      [
        "Probe",
        ib.probed
          ? ib.connected
            ? `Connected · server ${ib.server_version ?? "?"}`
            : ib.error || "Failed"
          : "Not run this session",
      ],
      ["Account", ib.account_id || status?.account?.account_id || "—"],
      [
        "Last attempt",
        lastSync?.finished_at
          ? `${syncLabel(lastSync.status)} · ${dateTime(lastSync.finished_at)}`
          : "Never",
      ],
      [
        "Last success",
        lastOk?.finished_at
          ? `${relative(lastOk.finished_at)} · ${dateTime(lastOk.finished_at)}`
          : "Never",
      ],
      [
        "Freshness",
        lastOk?.finished_at
          ? `Data at most ${relative(lastOk.finished_at).replace(" ago", "")} old`
          : "No successful sync yet",
      ],
    ],
    bodyExtra:
      ib.probed && !ib.connected && ib.error ? notice(ib.error, "err") : null,
    foot: el(
      "span",
      { class: "small muted", text: "No order or transfer endpoints are called." },
    ),
  });

  const benchKind = !bench
    ? "idle"
    : bench.source === "unavailable"
      ? "warn"
      : "ok";
  const yahooCard = integrationCard({
    icon: "globe",
    title: "Yahoo Finance",
    sub: "Benchmark fallback",
    kind: benchKind,
    statusText: bench?.source || "Not tested",
    rows: [
      ["Symbol", bench?.symbol || prefs.benchmark],
      ["Source", bench?.source || "—"],
      ["Points (30d test)", bench ? number(bench.points) : "—"],
      ["Range (30d test)", bench?.first ? `${bench.first} → ${bench.last}` : "—"],
      [
        "Cache (benchmark_prices)",
        bench?.cache_points != null
          ? `${number(bench.cache_points)} pts · ${bench.cache_first || "—"} → ${bench.cache_last || "—"}`
          : "SQLite benchmark_prices",
      ],
    ],
    bodyExtra: bench?.warning ? notice(bench.warning, "warn") : null,
    foot: el(
      "button",
      {
        class: "btn btn-sm",
        type: "button",
        on: {
          click: async (event) => {
            const btn = event.currentTarget;
            btn.disabled = true;
            btn.classList.add("is-busy");
            try {
              await loadBenchmarkStatus(prefs.benchmark, 30);
              toast(`Benchmark test complete · ${prefs.benchmark}`, "ok");
            } catch (err) {
              toast(err?.message || "Benchmark test failed", "err", 6000);
            } finally {
              btn.disabled = false;
              btn.classList.remove("is-busy");
            }
          },
        },
      },
      iconEl("refresh", 13),
      "Test 30 days",
    ),
  });

  const sqliteCard = integrationCard({
    icon: "hardDrive",
    title: "SQLite",
    sub: "Book of record",
    kind: meta || status ? "ok" : "idle",
    statusText: meta || status ? "Available" : "Unknown",
    rows: [
      ["Database", truncate(meta?.db_path || status?.db_path || "—", 42)],
      ["Snapshots", number(counts.account_snapshots)],
      ["Position rows", number(counts.positions)],
      ["Transactions", number(counts.transactions)],
      ["Cash flows", number(counts.cash_flows)],
      ["Sync runs", number(counts.sync_runs)],
    ],
    foot: el(
      "span",
      { class: "small muted", text: "Single-file database · local only" },
    ),
  });

  const layers = databank?.layers || {};
  const databankCard = integrationCard({
    icon: "data",
    title: "DATABANK",
    sub: "Read-only market lake",
    kind: databank?.available ? "ok" : "warn",
    statusText: databank?.available ? "Available" : "Unavailable",
    rows: [
      ["Root", truncate(databank?.root || "—", 42)],
      ["Silver", `${number(layers.silver?.parquet_files || 0)} parquet files`],
      ["Gold", `${number(layers.gold?.parquet_files || 0)} parquet files`],
      ["Bronze", `${number(layers.bronze?.parquet_files || 0)} parquet files`],
      ["Daily bars", databank?.daily_bars?.exists ? "Present" : "Missing"],
    ],
    bodyExtra: databank
      ? notice(
          "Coverage is sparse for some symbols; Yahoo Finance is used as a fallback when lake bars are absent.",
          "info",
        )
      : null,
    foot: el(
      "span",
      { class: "small muted", text: "Portfolio data is never written to the lake." },
    ),
  });

  container.appendChild(
    el(
      "div",
      { class: "integration-grid" },
      ibkrCard,
      yahooCard,
      sqliteCard,
      databankCard,
    ),
  );

  const historyPanel = (() => {
    if (state.loading.meta && !meta) {
      return panel({ title: "Sync history", body: loadingBlock(4) });
    }
    if (state.errors.meta && !meta) {
      return errorState({
        title: "Sync history unavailable",
        text: state.errors.meta,
        retry: () => refresh("data"),
      });
    }
    const history = meta?.sync_history || [];
    if (!history.length) {
      return panel({
        title: "Sync history",
        sub: "Last 10 runs",
        body: emptyState({
          icon: "clock",
          title: "No sync runs yet",
          text: "Run a sync to create the first audit entry.",
        }),
      });
    }

    const table = el(
      "table",
      { class: "data" },
      el(
        "thead",
        {},
        el(
          "tr",
          {},
          el("th", { text: "Started" }),
          el("th", { text: "Finished" }),
          el("th", { text: "Status" }),
          el("th", { class: "num", text: "Pos" }),
          el("th", { class: "num", text: "Tx" }),
          el("th", { class: "num", text: "Snaps" }),
          el("th", { text: "Message" }),
        ),
      ),
      el(
        "tbody",
        {},
        history.map((run) =>
          el(
            "tr",
            {},
            el("td", { class: "mono", text: dateTime(run.started_at) }),
            el("td", { class: "mono", text: dateTime(run.finished_at) }),
            el(
              "td",
              {},
              statusPill(
                syncLabel(run.status),
                syncKind(run.status),
              ),
            ),
            el("td", { class: "num", text: number(run.positions_count) }),
            el("td", { class: "num", text: number(run.tx_count) }),
            el("td", { class: "num", text: number(run.snapshots_count) }),
            el("td", {
              class: "truncate",
              text: run.message ? truncate(run.message, 44) : "—",
              title: run.message || "",
            }),
          ),
        ),
      ),
    );

    return panel({
      title: "Sync history",
      sub: "Last 10 runs",
      body: el("div", { class: "table-wrap" }, table),
      flush: true,
    });
  })();

  const warnings = [];
  if (lastSync?.status === "error" && lastSync.message) {
    warnings.push(notice(`Last sync failed: ${lastSync.message}`, "err"));
  }
  if (counts.cash_flows === 0) {
    warnings.push(
      notice(
        "No deposits/withdrawals imported (cash_flows = 0): TWR collapses to simple NAV change and MWR is unreliable/unavailable in Overview and Risk. Import an IBKR Activity Statement to fix.",
        "warn",
      ),
    );
  }
  if (bench?.warning) warnings.push(notice(`Benchmark: ${bench.warning}`, "warn"));
  if (databank && !databank.available) {
    warnings.push(notice("DATABANK directory is not available.", "warn"));
  }
  Object.entries(state.errors).forEach(([key, message]) => {
    if (message) warnings.push(notice(`${key}: ${message}`, "err"));
  });
  if (!warnings.length) {
    warnings.push(statusLine("ok", "No warnings", "all integrations responded"));
  }

  const warningsPanel = panel({
    title: "Warnings & errors",
    sub: "Live diagnostics",
    body: el("div", { class: "notice-stack" }, warnings),
  });

  const split = el("div", { class: "grid split-main" });
  split.appendChild(historyPanel);
  split.appendChild(warningsPanel);
  container.appendChild(split);

  const exportRow = el(
    "div",
    { class: "export-row" },
    EXPORTS.map((item) =>
      el(
        "a",
        {
          class: "btn btn-sm",
          href: `/api/export/${item.key}.csv`,
          download: `${item.key}.csv`,
        },
        iconEl("download", 13),
        item.label,
      ),
    ),
  );

  container.appendChild(
    panel({
      title: "Exports",
      sub: "CSV for notebooks",
      body: exportRow,
      foot: "Exports include headers even when a dataset is empty.",
    }),
  );
}
