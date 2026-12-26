/* ==========================================================================
   Settings — local preferences + read-only connection reference.
   ========================================================================== */

import { openImport, refresh, runSync } from "../actions.js";
import { loadPerformance } from "../data.js";
import { selectControl } from "../components/filters.js";
import { pageHead, panel } from "../components/panel.js";
import { kvList, notice } from "../components/status.js";
import { el } from "../dom.js";
import { iconEl } from "../icons.js";
import { dateTime, number } from "../format.js";
import {
  applyPreferences,
  prefs,
  resetPreferences,
  setPref,
} from "../preferences.js";
import { state } from "../store.js";
import { toast } from "../components/toast.js";

const BENCHMARKS = ["SPY", "QQQ", "ACWI", "IWM", "VTI", "URTH"];
const PERIODS = ["1M", "3M", "6M", "YTD", "1Y", "ALL"];
const REFRESH_OPTIONS = [
  { value: "0", label: "Off" },
  { value: "30", label: "30 seconds" },
  { value: "60", label: "60 seconds" },
  { value: "120", label: "2 minutes" },
  { value: "300", label: "5 minutes" },
];

function settingRow(name, desc, control) {
  return el(
    "div",
    { class: "setting-row" },
    el(
      "div",
      { class: "setting-text" },
      el("span", { class: "st-name", text: name }),
      el("span", { class: "st-desc", text: desc }),
    ),
    el("div", { class: "setting-control" }, control),
  );
}

function themeToggle() {
  const wrap = el("div", { class: "theme-toggle" });
  const buttons = {};

  function paint() {
    Object.entries(buttons).forEach(([value, btn]) => {
      btn.classList.toggle("active", prefs.theme === value);
      btn.setAttribute("aria-pressed", prefs.theme === value ? "true" : "false");
    });
  }

  [
    { value: "dark", label: "Dark", icon: "moon" },
    { value: "light", label: "Light", icon: "sun" },
  ].forEach((opt) => {
    const btn = el(
      "button",
      {
        type: "button",
        on: {
          click: () => {
            setPref("theme", opt.value);
            applyPreferences();
            paint();
          },
        },
      },
      iconEl(opt.icon, 13),
      opt.label,
    );
    buttons[opt.value] = btn;
    wrap.appendChild(btn);
  });
  paint();
  return wrap;
}

export function renderSettings(container) {
  const status = state.status;
  const meta = state.meta;
  const ib = status?.ibkr || {};
  const account = status?.account || meta?.account || null;
  const counts = meta?.counts || status?.counts || {};

  container.appendChild(
    pageHead({
      eyebrow: "System",
      title: "Settings",
      desc:
        "Local display preferences and read-only connection reference. Nothing here changes IBKR or the database schema.",
      actions: [
        el(
          "button",
          {
            class: "btn btn-sm",
            type: "button",
            on: { click: () => refresh("settings") },
          },
          iconEl("refresh", 13),
          "Refresh",
        ),
      ],
    }),
  );

  const appearance = panel({
    title: "Appearance",
    sub: "Stored in this browser",
    body: [
      settingRow("Theme", "Dark is the default institutional palette.", themeToggle()),
      settingRow(
        "Density",
        "Compact reduces row height and panel padding.",
        selectControl({
          options: [
            { value: "comfortable", label: "Comfortable" },
            { value: "compact", label: "Compact" },
          ],
          value: prefs.density,
          ariaLabel: "Density",
          onChange: (value) => {
            setPref("density", value);
            applyPreferences();
          },
        }),
      ),
      settingRow(
        "Sidebar",
        "Collapse to an icon rail on desktop.",
        selectControl({
          options: [
            { value: "expanded", label: "Expanded" },
            { value: "collapsed", label: "Collapsed" },
          ],
          value: prefs.sidebarCollapsed ? "collapsed" : "expanded",
          ariaLabel: "Sidebar default",
          onChange: (value) => {
            setPref("sidebarCollapsed", value === "collapsed");
            applyPreferences();
          },
        }),
      ),
      settingRow(
        "Restore last view",
        "Open the app on the last section you used.",
        selectControl({
          options: [
            { value: "on", label: "On" },
            { value: "off", label: "Off" },
          ],
          value: prefs.restoreView ? "on" : "off",
          ariaLabel: "Restore last view",
          onChange: (value) => setPref("restoreView", value === "on"),
        }),
      ),
    ],
  });

  const defaults = panel({
    title: "Data defaults",
    sub: "Performance controls",
    body: [
      settingRow(
        "Default benchmark",
        "Used by the Overview chart and benchmark tests.",
        selectControl({
          options: BENCHMARKS.map((b) => ({ value: b, label: b })),
          value: prefs.benchmark,
          ariaLabel: "Default benchmark",
          onChange: (value) => {
            setPref("benchmark", value);
            if (state.overview) loadPerformance();
          },
        }),
      ),
      settingRow(
        "Default period",
        "Initial window for the performance chart.",
        selectControl({
          options: PERIODS.map((p) => ({ value: p, label: p })),
          value: prefs.period,
          ariaLabel: "Default period",
          onChange: (value) => {
            setPref("period", value);
            if (state.overview) loadPerformance();
          },
        }),
      ),
      settingRow(
        "Auto-refresh",
        "Re-fetch the active section on an interval.",
        selectControl({
          options: REFRESH_OPTIONS,
          value: String(prefs.autoRefresh || 0),
          ariaLabel: "Auto-refresh interval",
          onChange: (value) => {
            setPref("autoRefresh", Number(value));
            toast(
              Number(value) ? `Auto-refresh every ${value}s` : "Auto-refresh off",
              "info",
              1800,
            );
          },
        }),
      ),
    ],
    foot: "Defaults apply immediately and persist in localStorage.",
  });

  const connection = panel({
    title: "Connection",
    sub: "Read-only reference",
    body: [
      kvList([
        ["IBKR host", ib.host || "—"],
        ["IBKR port", ib.port != null ? String(ib.port) : "—"],
        ["Client ID", ib.client_id != null ? String(ib.client_id) : "—"],
        ["Paper required", ib.require_paper ? "Yes" : "No"],
        ["Account", account ? `${account.label || "IBKR"} · ${account.account_id}` : "—"],
        ["Database", meta?.db_path || status?.db_path || "—"],
        ["DATABANK", meta?.databank_dir || status?.databank_dir || "—"],
      ]),
      notice(
        "Connection settings come from the backend environment. Edit .env and restart portfolio-os.service to change them.",
        "info",
      ),
    ],
  });

  const actions = panel({
    title: "Actions",
    sub: "Safe operations",
    body: el(
      "div",
      { class: "export-row" },
      el(
        "button",
        {
          class: "btn btn-sm",
          type: "button",
          on: { click: () => runSync() },
        },
        iconEl("refresh", 13),
        "Sync IBKR",
      ),
      el(
        "button",
        {
          class: "btn btn-sm",
          type: "button",
          on: { click: () => openImport() },
        },
        iconEl("upload", 13),
        "Import statement",
      ),
      el(
        "button",
        {
          class: "btn btn-sm",
          type: "button",
          on: {
            click: () => {
              if (
                window.confirm(
                  "Reset theme, density, sidebar, benchmark, period and auto-refresh to defaults?",
                )
              ) {
                resetPreferences();
                applyPreferences();
                toast("Preferences reset", "ok");
                window.location.reload();
              }
            },
          },
        },
        iconEl("x", 13),
        "Reset preferences",
      ),
    ),
    foot: "Sync is read-only and never sends orders.",
  });

  const about = panel({
    title: "About",
    sub: meta?.phase_label || "Phase 1",
    body: [
      kvList([
        ["Application", meta?.app || "Portfolio OS"],
        ["Phase", meta ? `Phase ${meta.phase}` : "Phase 1"],
        ["Account", account ? `${account.account_id}${account.is_paper ? " · paper" : ""}` : "—"],
        ["Last sync", status?.last_sync?.finished_at ? dateTime(status.last_sync.finished_at) : "—"],
        ["Snapshots", number(counts.account_snapshots)],
        ["Positions", number(counts.positions)],
      ]),
      notice(
        "Portfolio OS is read-only towards the broker. Analytics, risk, research, construction and journal modules compute from the local book of record.",
        "info",
      ),
    ],
  });

  const grid = el("div", { class: "settings-grid" });
  grid.appendChild(appearance);
  grid.appendChild(defaults);
  grid.appendChild(connection);
  grid.appendChild(actions);
  grid.appendChild(about);
  container.appendChild(grid);
}
