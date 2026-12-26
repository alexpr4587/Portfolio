/* ==========================================================================
   Central read-only-ish store. Views read state; loaders mutate via helpers.
   ========================================================================== */

export const state = {
  route: "overview",
  booted: false,
  refreshing: false,
  syncing: false,
  probing: false,

  overview: null,
  positions: null,
  performance: null,
  analytics: null,
  risk: null,
  fundamentals: null,
  construction: null,
  advanced: null,
  journal: null,
  meta: null,
  status: null,
  databank: null,
  transactions: null,
  cashflows: null,
  benchmarkStatus: null,

  quantMc: null,
  quantBl: null,
  quantFrontier: null,
  quantFactors: null,
  quantRiskCharts: null,
  quantStress: null,
  quantCov: null,
  quantTail: null,
  quantWf: null,
  quantUi: { mcEngine: "cholesky" },
  quantBlParams: null,

  loading: {},
  errors: {},
};

const listeners = new Set();

export function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

function emit() {
  for (const fn of [...listeners]) {
    try {
      fn(state);
    } catch (err) {
      console.error("store listener failed", err);
    }
  }
}

export function mutate(fn) {
  fn(state);
  emit();
}

export function set(partial) {
  Object.assign(state, partial);
  emit();
}

export function setLoading(key, value) {
  state.loading = { ...state.loading, [key]: value };
  emit();
}

export function setError(key, message) {
  state.errors = { ...state.errors, [key]: message || null };
  emit();
}

export function clearErrors() {
  state.errors = {};
  emit();
}
