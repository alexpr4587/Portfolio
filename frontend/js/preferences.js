/* ==========================================================================
   Local preferences (theme, density, defaults). Stored in localStorage.
   ========================================================================== */

const KEY = "portfolio-os:prefs:v1";

const DEFAULTS = {
  theme: "dark",
  density: "comfortable",
  sidebarCollapsed: false,
  benchmark: "SPY",
  period: "ALL",
  autoRefresh: 30,
  restoreView: true,
  lastRoute: "overview",
};

function read() {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return { ...DEFAULTS };
    const parsed = JSON.parse(raw);
    return { ...DEFAULTS, ...parsed };
  } catch {
    return { ...DEFAULTS };
  }
}

export const prefs = read();

export function savePrefs() {
  try {
    localStorage.setItem(KEY, JSON.stringify(prefs));
  } catch {
    /* storage unavailable — preferences remain in-memory */
  }
}

export function applyPreferences() {
  const root = document.documentElement;
  root.dataset.theme = prefs.theme === "light" ? "light" : "dark";
  document.body.dataset.density =
    prefs.density === "compact" ? "compact" : "comfortable";
  document.body.classList.toggle(
    "sidebar-collapsed",
    Boolean(prefs.sidebarCollapsed),
  );
}

export function setPref(key, value, { persist = true } = {}) {
  prefs[key] = value;
  if (persist) savePrefs();
}

export function resetPreferences() {
  Object.assign(prefs, DEFAULTS);
  savePrefs();
  applyPreferences();
}
