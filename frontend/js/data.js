/* ==========================================================================
   Data loaders. Each loader owns one slice of state + its loading/error flags.
   ========================================================================== */

import { del, get, post, postForm } from "./api.js";
import { prefs } from "./preferences.js";
import { mutate, setError, setLoading, state } from "./store.js";

const inflight = new Map();
const controllers = new Map();

function load(key, fetcher, { silent = false, force = false } = {}) {
  if (!force && inflight.has(key)) return inflight.get(key);
  if (force && controllers.has(key)) {
    // A forced refresh supersedes any in-flight load for the same slice:
    // abort it so Refresh never waits on (or returns) a stale promise.
    controllers.get(key).abort();
  }
  const controller = new AbortController();
  controllers.set(key, controller);
  if (!silent) setLoading(key, true);
  setError(key, null);

  const promise = Promise.resolve()
    .then(() => fetcher(controller.signal))
    .then((data) => {
      if (controller.signal.aborted) return data;
      mutate((s) => {
        s[key] = data;
      });
      return data;
    })
    .catch((err) => {
      if (!controller.signal.aborted) setError(key, err?.message || String(err));
      throw err;
    })
    .finally(() => {
      if (controllers.get(key) === controller) {
        controllers.delete(key);
        setLoading(key, false);
      }
      if (inflight.get(key) === promise) inflight.delete(key);
    });

  inflight.set(key, promise);
  return promise;
}

export function loadOverview(opts) {
  return load("overview", (signal) => get("/api/overview", { signal }), opts);
}

export function loadPositions(opts) {
  return load("positions", (signal) => get("/api/positions", { signal }), opts);
}

export function loadPerformance(opts) {
  const benchmark = encodeURIComponent(prefs.benchmark || "SPY");
  const period = encodeURIComponent(prefs.period || "ALL");
  return load(
    "performance",
    (signal) => get(`/api/performance?benchmark=${benchmark}&period=${period}`, { signal }),
    opts,
  );
}

export function loadMeta(opts) {
  return load("meta", (signal) => get("/api/meta", { signal }), opts);
}

export function loadAnalytics(opts) {
  const benchmark = encodeURIComponent(prefs.benchmark || "SPY");
  return load("analytics", (signal) => get(`/api/analytics?benchmark=${benchmark}`, { signal }), opts);
}

export function loadRisk(opts) {
  const benchmark = encodeURIComponent(prefs.benchmark || "SPY");
  const period = encodeURIComponent(prefs.period || "ALL");
  return load("risk", (signal) => get(`/api/risk?benchmark=${benchmark}&period=${period}`, { signal }), opts);
}

export function loadFundamentals(opts) {
  return load("fundamentals", (signal) => get("/api/fundamentals", { signal }), opts);
}

export function loadConstruction(opts) {
  return load("construction", (signal) => get("/api/construction", { signal }), opts);
}

export function loadAdvanced(opts) {
  const benchmark = encodeURIComponent(prefs.benchmark || "SPY");
  return load("advanced", (signal) => get(`/api/advanced?benchmark=${benchmark}`, { signal }), opts);
}

const BL_DEFAULTS = {
  risk_aversion: 2.5,
  tau: 0.05,
  confidence: 0.6,
  view_spread: 0.05,
  max_weight: 0.35,
};

export function loadMonteCarlo(opts) {
  const benchmark = encodeURIComponent(prefs.benchmark || "SPY");
  return load("quantMc", (signal) => get(`/api/quant/montecarlo?benchmark=${benchmark}`, { signal }), opts);
}

export function loadBlackLitterman(params = {}, opts) {
  const merged = { ...BL_DEFAULTS, ...params };
  const qs = new URLSearchParams(
    Object.fromEntries(Object.entries(merged).map(([k, v]) => [k, String(v)])),
  );
  const benchmark = encodeURIComponent(prefs.benchmark || "SPY");
  return load(
    "quantBl",
    (signal) => get(`/api/quant/black-litterman?benchmark=${benchmark}&${qs.toString()}`, { signal }),
    opts,
  );
}

export function loadFrontier(opts) {
  const benchmark = encodeURIComponent(prefs.benchmark || "SPY");
  return load("quantFrontier", (signal) => get(`/api/quant/frontier?benchmark=${benchmark}`, { signal }), opts);
}

export function loadFactors(opts) {
  const benchmark = encodeURIComponent(prefs.benchmark || "SPY");
  return load("quantFactors", (signal) => get(`/api/quant/factors?benchmark=${benchmark}`, { signal }), opts);
}

export function loadRiskCharts(opts) {
  const benchmark = encodeURIComponent(prefs.benchmark || "SPY");
  return load("quantRiskCharts", (signal) => get(`/api/quant/riskcharts?benchmark=${benchmark}`, { signal }), opts);
}

export function loadStress(opts) {
  const benchmark = encodeURIComponent(prefs.benchmark || "SPY");
  return load("quantStress", (signal) => get(`/api/quant/stress?benchmark=${benchmark}`, { signal }), opts);
}

export function loadCovariance(opts) {
  const benchmark = encodeURIComponent(prefs.benchmark || "SPY");
  return load("quantCov", (signal) => get(`/api/quant/covariance?benchmark=${benchmark}`, { signal }), opts);
}

export function loadTail(opts) {
  const benchmark = encodeURIComponent(prefs.benchmark || "SPY");
  return load("quantTail", (signal) => get(`/api/quant/tail?benchmark=${benchmark}`, { signal }), opts);
}

export function loadWalkforward(opts) {
  const benchmark = encodeURIComponent(prefs.benchmark || "SPY");
  return load("quantWf", (signal) => get(`/api/quant/walkforward?benchmark=${benchmark}`, { signal }), opts);
}

// Heavy quant endpoints are CPU-bound on a single worker: firing all nine
// at once made the slowest slices sit on the loading skeleton for tens of
// seconds (and time out the 60s client bound). Run them in small batches so
// each panel resolves within a few seconds, top-down.
async function loadBatched(factories, opts, batchSize = 2) {
  for (let i = 0; i < factories.length; i += batchSize) {
    await Promise.allSettled(factories.slice(i, i + batchSize).map((fn) => fn(opts)));
  }
  return [];
}

export function loadQuantAll(opts) {
  return loadBatched(
    [
      (o) => loadMonteCarlo(o),
      (o) => loadBlackLitterman(state.quantBlParams || {}, o),
      (o) => loadFrontier(o),
      (o) => loadFactors(o),
      (o) => loadRiskCharts(o),
      (o) => loadStress(o),
      (o) => loadCovariance(o),
      (o) => loadTail(o),
      (o) => loadWalkforward(o),
    ],
    opts,
  );
}

export function loadJournal(opts) {
  return load("journal", (signal) => get("/api/journal?limit=100", { signal }), opts);
}

export function createJournalEntry(payload) {
  return post("/api/journal", payload);
}

export function deleteJournalEntry(id) {
  return del(`/api/journal/${id}`);
}

export function loadStatus({ probe = false, ...opts } = {}) {
  return load(
    "status",
    (signal) => get(`/api/status${probe ? "?probe=true" : ""}`, { signal }),
    { ...opts, force: Boolean(opts.force || probe) },
  );
}

export function loadDatabank(opts) {
  return load("databank", (signal) => get("/api/databank/status", { signal }), opts);
}

export function loadTransactions(opts) {
  return load("transactions", (signal) => get("/api/transactions?limit=50", { signal }), opts);
}

export function loadCashflows(opts) {
  return load("cashflows", (signal) => get("/api/cashflows?limit=50", { signal }), opts);
}

export function loadBenchmarkStatus(symbol = prefs.benchmark || "SPY", days = 30, opts) {
  return load(
    "benchmarkStatus",
    (signal) =>
      get(`/api/benchmarks/status?symbol=${encodeURIComponent(symbol)}&days=${days}`, { signal }),
    opts,
  );
}

export function loadTopbar(opts) {
  return Promise.allSettled([loadStatus(opts), loadMeta(opts)]);
}

export function loadRoute(route, opts) {
  switch (route) {
    case "overview":
      return Promise.allSettled([
        loadOverview(opts),
        loadPositions(opts),
        loadPerformance(opts),
        loadTransactions(opts),
        loadCashflows(opts),
        loadDatabank(opts),
        loadMonteCarlo(opts),
        loadFactors(opts),
        loadRiskCharts(opts),
      ]);
    case "portfolio":
      return Promise.allSettled([loadOverview(opts), loadPositions(opts)]);
    case "analytics":
      // Main payload first: heavy quant slices below must not starve the
      // headline metrics (concurrent CPU-bound endpoints share one GIL).
      return Promise.allSettled([
        loadAnalytics(opts).finally(() =>
          loadBatched([(o) => loadFactors(o), (o) => loadCovariance(o)], opts),
        ),
      ]);
    case "risk":
      return Promise.allSettled([
        loadRisk(opts).finally(() =>
          loadBatched([(o) => loadRiskCharts(o), (o) => loadTail(o)], opts),
        ),
      ]);
    case "research":
      return Promise.allSettled([loadFundamentals(opts)]);
    case "construction":
      return Promise.allSettled([
        loadConstruction(opts).finally(() =>
          loadBatched(
            [
              (o) => loadFrontier(o),
              (o) => loadBlackLitterman(state.quantBlParams || {}, o),
              (o) => loadCovariance(o),
              (o) => loadWalkforward(o),
            ],
            opts,
          ),
        ),
      ]);
    case "journal":
      return Promise.allSettled([loadAdvanced(opts), loadJournal(opts), loadFactors(opts)]);
    case "quantlab":
      return loadQuantAll(opts);
    case "data":
      return Promise.allSettled([
        loadMeta(opts),
        loadStatus(opts),
        loadDatabank(opts),
        loadBenchmarkStatus(undefined, undefined, opts),
      ]);
    case "settings":
      return Promise.allSettled([loadMeta(opts), loadStatus(opts)]);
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
  if (route === "analytics") return Boolean(state.analytics);
  if (route === "risk") return Boolean(state.risk);
  if (route === "research") return Boolean(state.fundamentals);
  if (route === "construction") return Boolean(state.construction);
  if (route === "journal") return Boolean(state.advanced);
  if (route === "quantlab") return Boolean(state.quantMc);
  if (route === "data") return Boolean(state.meta);
  if (route === "settings") return Boolean(state.meta);
  return true;
}
