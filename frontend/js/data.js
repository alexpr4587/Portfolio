/* ==========================================================================
   Data loaders. Each loader owns one slice of state + its loading/error flags.
   ========================================================================== */

import { get, post, postForm } from "./api.js";
import { prefs } from "./preferences.js";
import { mutate, setError, setLoading, state } from "./store.js";

const inflight = new Map();

function load(key, fetcher, { silent = false, force = false } = {}) {
  if (!force && inflight.has(key)) return inflight.get(key);
  if (!silent) setLoading(key, true);
  setError(key, null);

  const promise = fetcher()
    .then((data) => {
      mutate((s) => {
        s[key] = data;
      });
      return data;
    })
    .catch((err) => {
      setError(key, err?.message || String(err));
      throw err;
    })
    .finally(() => {
      setLoading(key, false);
      inflight.delete(key);
    });

  inflight.set(key, promise);
  return promise;
}

export function loadOverview(opts) {
  return load("overview", () => get("/api/overview"), opts);
}

export function loadPositions(opts) {
  return load("positions", () => get("/api/positions"), opts);
}

export function loadPerformance(opts) {
  const benchmark = encodeURIComponent(prefs.benchmark || "SPY");
  const period = encodeURIComponent(prefs.period || "ALL");
  return load(
    "performance",
    () => get(`/api/performance?benchmark=${benchmark}&period=${period}`),
    opts,
  );
}

export function loadMeta(opts) {
  return load("meta", () => get("/api/meta"), opts);
}

export function loadStatus({ probe = false, ...opts } = {}) {
  return load(
    "status",
    () => get(`/api/status${probe ? "?probe=true" : ""}`),
    { ...opts, force: Boolean(opts.force || probe) },
  );
}

export function loadDatabank(opts) {
  return load("databank", () => get("/api/databank/status"), opts);
}

export function loadTransactions(opts) {
  return load("transactions", () => get("/api/transactions?limit=50"), opts);
}

export function loadCashflows(opts) {
  return load("cashflows", () => get("/api/cashflows?limit=50"), opts);
}

export function loadBenchmarkStatus(symbol = prefs.benchmark || "SPY", days = 30) {
  return load("benchmarkStatus", () =>
    get(
      `/api/benchmarks/status?symbol=${encodeURIComponent(symbol)}&days=${days}`,
    ),
  );
}

export function loadTopbar() {
  return Promise.allSettled([loadStatus(), loadMeta()]);
}

export function loadRoute(route) {
  switch (route) {
    case "overview":
      return Promise.allSettled([
        loadOverview(),
        loadPositions(),
        loadPerformance(),
        loadTransactions(),
        loadCashflows(),
        loadDatabank(),
      ]);
    case "portfolio":
      return Promise.allSettled([loadOverview(), loadPositions()]);
    case "data":
      return Promise.allSettled([
        loadMeta(),
        loadStatus(),
        loadDatabank(),
        loadBenchmarkStatus(),
      ]);
    case "settings":
      return Promise.allSettled([loadMeta(), loadStatus()]);
    default:
      return Promise.resolve([]);
  }
}

export async function syncNow() {
  const result = await post("/api/sync");
  return result;
}

export async function probeGateway() {
  return loadStatus({ probe: true });
}

export async function importStatement(file, accountId) {
  const form = new FormData();
  form.append("file", file);
  if (accountId) form.append("account_id", accountId);
  return postForm("/api/import/statement", form);
}

export function currentRouteDataLoaded(route) {
  if (route === "overview") return Boolean(state.overview);
  if (route === "portfolio") return Boolean(state.positions);
  if (route === "data") return Boolean(state.meta);
  if (route === "settings") return Boolean(state.meta);
  return true;
}
