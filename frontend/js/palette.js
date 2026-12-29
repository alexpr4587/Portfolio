/* ==========================================================================
   Notebook palette — single source of truth for every visualisation.
   Hexes mirror research/notebooks/Phases/phase_utils.py (PALETTE /
   SERIES_PALETTE) and archive/Portfolio.ipynb (PORTFOLIO_COLORS / cozy_div).
   Components reference the --q-* / --cat-* CSS tokens defined in
   css/tokens.css so dark/light themes share hues (dark lightens the same
   hues for contrast) and theme switches restyle charts without a rebuild.
   ========================================================================== */

export const NOTEBOOK = {
  ink: "#2b2d42",
  charcoal: "#4a4e69",
  sage: "#3d7068",
  terracotta: "#d97757",
  ochre: "#c9a227",
  slate: "#6c8ebf",
  plum: "#8e6c88",
  rose: "#b56576",
  muted: "#8a817c",
  ivory: "#fbf7ef",
  sand: "#efe8d8",
  grid: "#e3dccb",
};

/** CSS-var colour references (usable in SVG style stroke/fill). */
export const Q = {
  ink: "var(--q-ink)",
  charcoal: "var(--q-charcoal)",
  sage: "var(--q-sage)",
  terracotta: "var(--q-terracotta)",
  ochre: "var(--q-ochre)",
  slate: "var(--q-slate)",
  plum: "var(--q-plum)",
  rose: "var(--q-rose)",
  muted: "var(--q-muted)",
  ivory: "var(--q-ivory)",
};

/** SERIES_PALETTE order: sage, terracotta, slate, ochre, plum, muted, ink. */
export function catVar(i) {
  const n = ((Math.trunc(Number(i) || 0) % 7) + 7) % 7;
  return `var(--cat-${n + 1})`;
}

/** PORTFOLIO_COLORS semantics from archive/Portfolio.ipynb, mapped to our schemes. */
export const SCHEME_COLORS = {
  book: Q.sage,
  current: Q.sage,
  bl_optimal: Q.terracotta,
  black_litterman: Q.terracotta,
  min_variance: Q.plum,
  minimum_variance: Q.plum,
  risk_parity: Q.ochre,
  hrp: Q.rose,
  equal_weight: Q.slate,
  max_sharpe_hist: Q.charcoal,
  max_sharpe: Q.charcoal,
  benchmark: Q.muted,
  spy: Q.muted,
};

export function schemeColor(key) {
  return SCHEME_COLORS[String(key || "").toLowerCase()] || Q.slate;
}

/** Sign colour under the notebook diverging scale (sage / terracotta). */
export function signColor(value) {
  const v = Number(value);
  if (!Number.isFinite(v) || v === 0) return Q.muted;
  return v > 0 ? Q.sage : Q.terracotta;
}
