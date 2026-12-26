/* ==========================================================================
   Application bootstrap: shell, navigation, rendering, auto-refresh.
   ========================================================================== */

import { openImport, refresh, runSync } from "./actions.js";
import { brandMark, iconEl } from "./icons.js";
import { applyPreferences, prefs, savePrefs } from "./preferences.js";
import { NAV_GROUPS, ROUTES, startRouter } from "./router.js";
import { loadRoute, loadTopbar } from "./data.js";
import { state, subscribe } from "./store.js";
import { relative, syncKind, syncLabel } from "./format.js";
import { errorState } from "./components/status.js";
import { el } from "./dom.js";

import { renderOverview } from "./views/overview.js";
import { renderPortfolio } from "./views/portfolio.js";
import { renderAnalytics } from "./views/analytics.js";
import { renderRisk } from "./views/risk.js";
import { renderResearch } from "./views/research.js";
import { renderConstruction } from "./views/construction.js";
import { renderJournal } from "./views/journal.js";
import { renderQuantLab } from "./views/quantlab.js";
import { renderData } from "./views/data.js";
import { renderSettings } from "./views/settings.js";

const VIEWS = {
  overview: renderOverview,
  portfolio: renderPortfolio,
  analytics: renderAnalytics,
  risk: renderRisk,
  research: renderResearch,
  construction: renderConstruction,
  journal: renderJournal,
  quantlab: renderQuantLab,
  data: renderData,
  settings: renderSettings,
};

const dom = {
  nav: document.getElementById("nav"),
  content: document.getElementById("content"),
  menuBtn: document.getElementById("menu-btn"),
  collapseBtn: document.getElementById("collapse-btn"),
  scrim: document.getElementById("scrim"),
  brandMark: document.getElementById("brand-mark"),
  accountName: document.getElementById("account-name"),
  accountSub: document.getElementById("account-sub"),
  connStatus: document.getElementById("conn-status"),
  connDot: document.getElementById("conn-dot"),
  connText: document.getElementById("conn-text"),
  lastSync: document.getElementById("last-sync"),
  currency: document.getElementById("currency-chip"),
  refreshBtn: document.getElementById("refresh-btn"),
  syncBtn: document.getElementById("sync-btn"),
  importBtn: document.getElementById("import-btn"),
  settingsLink: document.getElementById("settings-link"),
  footMeta: document.getElementById("foot-meta"),
};

let pendingRender = false;
let lastAuto = Date.now();

function isEditing() {
  const active = document.activeElement;
  if (!active || !dom.content.contains(active)) return false;
  if (active.isContentEditable) return true;
  if (active.tagName === "TEXTAREA") return true;
  if (active.tagName === "INPUT") {
    return ["text", "search", "number", "email", "password", "url"].includes(
      active.type,
    );
  }
  return false;
}

function mountIcons() {
  dom.menuBtn?.replaceChildren(iconEl("menu", 16));
  dom.collapseBtn?.replaceChildren(iconEl("collapse", 15));
  dom.refreshBtn?.replaceChildren(iconEl("refresh", 14));
  dom.importBtn?.replaceChildren(iconEl("upload", 14));
  dom.settingsLink?.replaceChildren(iconEl("settings", 15));
  if (dom.brandMark) dom.brandMark.replaceChildren(brandMark(22));
}

function buildNav() {
  const fragment = document.createDocumentFragment();
  NAV_GROUPS.forEach((group) => {
    fragment.appendChild(
      el("div", { class: "nav-group-label", text: group.label }),
    );
    group.items.forEach((item) => {
      const anchor = el(
        "a",
        {
          class: "nav-item",
          href: `#/${item.id}`,
          dataset: { route: item.id },
          attrs: { title: item.label },
        },
        el("span", { class: "nav-icon" }, iconEl(item.icon, 16)),
        el("span", { class: "nav-label", text: item.label }),
        item.badge ? el("span", { class: "nav-badge", text: item.badge }) : null,
      );
      anchor.addEventListener("click", closeSidebar);
      fragment.appendChild(anchor);
    });
  });
  dom.nav.replaceChildren(fragment);
}

function paintNav(route) {
  dom.nav.querySelectorAll(".nav-item").forEach((item) => {
    const active = item.dataset.route === route;
    item.classList.toggle("active", active);
    if (active) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  });
}

function renderTopbar() {
  const status = state.status;
  const account = status?.account;
  const last = status?.last_sync;
  const ib = status?.ibkr || {};

  if (account) {
    const broker = account.broker || "IBKR";
    const mode = account.is_paper ? "Paper" : "Live";
    dom.accountName.textContent = `${broker} ${mode}`.trim();
    dom.accountSub.textContent = account.account_id || "—";
  } else {
    dom.accountName.textContent = "No account";
    dom.accountSub.textContent = "Not connected";
  }

  let kind = "idle";
  let label = "Not synced";
  if (!status && state.errors.status) {
    kind = "err";
    label = "Offline";
  } else if (ib.probed) {
    kind = ib.connected ? "ok" : "err";
    label = ib.connected ? "Connected" : "Unreachable";
  } else if (last) {
    kind = syncKind(last.status);
    label = syncLabel(last.status);
  }
  dom.connDot.className = `dot dot-${kind}`;
  dom.connText.textContent = label;
  dom.connStatus.title = last?.finished_at
    ? `Last sync ${relative(last.finished_at)} · open Data & Integrations`
    : "Open Data & Integrations";

  dom.lastSync.textContent = last?.finished_at
    ? `Sync ${relative(last.finished_at)}`
    : "Never synced";

  dom.currency.textContent = account?.currency || status?.currency || "USD";

  dom.syncBtn.disabled = state.syncing;
  dom.syncBtn.classList.toggle("is-busy", state.syncing);
  dom.syncBtn.replaceChildren(
    iconEl("refresh", 13),
    state.syncing ? "Syncing…" : "Sync",
  );
  dom.refreshBtn.classList.toggle("is-busy", state.refreshing);
  dom.refreshBtn.disabled = state.refreshing;

  dom.footMeta.textContent = status?.db_path
    ? `SQLite · ${status.db_path}`
    : "Read-only · local";
}

function renderActive({ force = false } = {}) {
  if (!force && isEditing()) {
    pendingRender = true;
    return;
  }
  pendingRender = false;
  const route = state.route;
  dom.content.replaceChildren();
  try {
    VIEWS[route](dom.content);
  } catch (err) {
    console.error("view render failed", err);
    dom.content.appendChild(
      errorState({
        title: "This section failed to render",
        text: err?.message || String(err),
        retry: () => renderActive({ force: true }),
      }),
    );
  }
  paintNav(route);
  document.title = `${ROUTES[route]?.title || "Overview"} · Portfolio OS`;
}

function closeSidebar() {
  document.body.classList.remove("sidebar-open");
  dom.menuBtn?.setAttribute("aria-expanded", "false");
}

function toggleSidebar() {
  const open = document.body.classList.toggle("sidebar-open");
  dom.menuBtn?.setAttribute("aria-expanded", open ? "true" : "false");
}

function toggleCollapse() {
  prefs.sidebarCollapsed = !prefs.sidebarCollapsed;
  savePrefs();
  applyPreferences();
}

function onRouteChange(route) {
  if (route === state.route) {
    renderActive({ force: true });
    return;
  }
  state.route = route;
  prefs.lastRoute = route;
  savePrefs();
  closeSidebar();
  window.scrollTo({ top: 0, behavior: "auto" });
  renderActive({ force: true });
  loadRoute(route);
}

function bind() {
  dom.menuBtn?.addEventListener("click", toggleSidebar);
  dom.collapseBtn?.addEventListener("click", toggleCollapse);
  dom.scrim?.addEventListener("click", closeSidebar);
  dom.refreshBtn?.addEventListener("click", () => refresh(state.route));
  dom.syncBtn?.addEventListener("click", () => runSync());
  dom.importBtn?.addEventListener("click", () => openImport());

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeSidebar();
  });

  document.addEventListener("focusout", () => {
    window.setTimeout(() => {
      if (pendingRender && !isEditing()) renderActive({ force: true });
    }, 0);
  });

  subscribe(() => {
    renderTopbar();
    if (!isEditing()) renderActive();
    else pendingRender = true;
  });
}

function setupAutoRefresh() {
  window.setInterval(() => {
    const seconds = Number(prefs.autoRefresh || 0);
    if (!seconds) {
      lastAuto = Date.now();
      return;
    }
    if (document.hidden) return;
    if (Date.now() - lastAuto >= seconds * 1000) {
      lastAuto = Date.now();
      if (!state.refreshing && !state.syncing) refresh(state.route, { silent: true });
    }
  }, 1000);
}

function boot() {
  state.booted = true;
  applyPreferences();
  mountIcons();
  buildNav();
  bind();

  const initial =
    prefs.restoreView && ROUTES[prefs.lastRoute] ? prefs.lastRoute : "overview";
  const raw = window.location.hash.replace(/^#\/?/, "").split("?")[0];
  let route = ROUTES[raw] ? raw : initial;
  if (!window.location.hash || !ROUTES[raw]) {
    history.replaceState(null, "", `#/${route}`);
  }
  state.route = route;

  startRouter(onRouteChange);
  renderTopbar();
  renderActive({ force: true });
  setupAutoRefresh();

  loadTopbar();
  loadRoute(state.route);
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", boot);
} else {
  boot();
}
