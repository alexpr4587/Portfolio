/* ==========================================================================
   Quant Lab — live Monte Carlo, Black-Litterman, sampled frontier, factor
   structure, return diagnostics and stress on the current book.
   Panels are exported for reuse inside Risk / Construction / Analytics /
   Journal / Overview so every surface shows the same calculations.
   ========================================================================== */

import { refresh } from "../actions.js";
import {
  clusterStrip,
  dumbbellChart,
  fanChart,
  hBars,
  histChart,
  multiSeriesChart,
  qqChart,
  qLegend,
  scatterChart,
  screeChart,
  sparkLine,
  stemBars,
  vGroupedBars,
} from "../components/quantCharts.js";
import { segmented, selectControl } from "../components/filters.js";
import { metric, metricGrid, pageHead, panel } from "../components/panel.js";
import { kvTable, recordsTable } from "../components/table.js";
import {
  emptyState,
  errorState,
  noticeStack,
} from "../components/status.js";
import { loadBlackLitterman } from "../data.js";
import { el } from "../dom.js";
import { number, pct, tone } from "../format.js";
import { Q, catVar, schemeColor, signColor } from "../palette.js";
import { mutate, state } from "../store.js";

const pct1 = (v) => pct(v, { decimals: 1 });
const pct1s = (v) => pct(v, { sign: true, decimals: 1 });
const pct0f = (v) => pct(v, { decimals: 0 });

function sliceState(key) {
  return state[key];
}

const QUANT_KEYS = [
  "quantMc", "quantBl", "quantFrontier", "quantFactors", "quantRiskCharts",
  "quantStress", "quantCov", "quantTail", "quantWf",
];

function unavailablePanel(title, sub, data, icon = "sigma") {
  if (!data) {
    // A failed slice must never spin forever: surface the loader error.
    const failed = QUANT_KEYS.map((k) => state.errors[k]).filter(Boolean);
    if (failed.length) {
      return panel({
        title,
        sub,
        body: errorState({
          title: "Panel unavailable",
          text: failed[0],
          retry: () => refresh(state.route),
        }),
      });
    }
    // Not loaded and nothing in flight (e.g. this panel's slice is not
    // part of the current route's loaders): say so instead of spinning.
    const anyLoading = QUANT_KEYS.some((k) => state.loading[k]);
    if (!anyLoading && state.booted) {
      return panel({
        title,
        sub,
        body: emptyState({
          icon,
          title: "Not loaded yet",
          text: "This panel's data was not requested for the current view. Press Refresh to load it.",
          actions: [
            el(
              "button",
              { class: "btn btn-sm", type: "button", on: { click: () => refresh(state.route) } },
              "Refresh",
            ),
          ],
        }),
      });
    }
    // Computing state is an explicit text card, never grey skeleton bars:
    // the slice is in flight (or queued in a small batch) and fills in
    // within seconds; Refresh retries if it stalls.
    return panel({
      title,
      sub,
      body: emptyState({
        icon,
        title: "Computing…",
        text: "Calculating on the current book — this panel fills in as soon as its data arrives.",
        actions: [
          el(
            "button",
            { class: "btn btn-sm", type: "button", on: { click: () => refresh(state.route) } },
            "Refresh",
          ),
        ],
      }),
    });
  }
  if (!data.available) {
    return panel({
      title,
      sub,
      body: emptyState({
        icon,
        title: "Needs more history",
        text: data.reason || data.message || "Overlapping daily returns for the held names are required.",
      }),
    });
  }
  return null;
}

/* ------------------------------------------------------------------ */
/* Monte Carlo                                                         */
/* ------------------------------------------------------------------ */
export function mcEngineData(data) {
  const engine = state.quantUi?.mcEngine || "cholesky";
  return { engine, block: data?.engines?.[engine] || data?.engines?.cholesky };
}

export function monteCarloPanel() {
  const data = sliceState("quantMc");
  const bad = unavailablePanel("Monte Carlo paths", "Current book held constant · seeded simulation", data);
  if (bad) return bad;
  const { engine, block } = mcEngineData(data);
  if (!block) return unavailablePanel("Monte Carlo paths", "Seeded simulation", data);
  const tools = [
    segmented({
      options: [
        { value: "cholesky", label: "Cholesky" },
        { value: "bootstrap", label: "Block bootstrap" },
      ],
      value: engine,
      ariaLabel: "Simulation engine",
      onChange: (value) => mutate((s) => { s.quantUi = { ...s.quantUi, mcEngine: value }; }),
    }),
  ];
  return panel({
    title: "Monte Carlo wealth paths",
    sub: `${number(data.n_sims)} paths · ${data.horizon_days}d horizon · alternating engine`,
    tools,
    body: [
      qLegend([
        { label: "Median", color: Q.sage },
        { label: "P25–P75", color: Q.sage },
        { label: "P05–P95", color: Q.sage },
        { label: "Sample paths", color: Q.muted },
      ]),
      fanChart({
        checkpoints: data.checkpoints,
        fan: block.fan,
        samplePaths: block.sample_paths,
        color: engine === "cholesky" ? Q.sage : Q.terracotta,
      }),
    ],
    foot: `${engine === "cholesky" ? "Correlated Gaussian asset shocks (Cholesky)." : "Circular block bootstrap (block 5) of joint daily rows."} Paths start at 1.00; dashed line = break-even.`,
  });
}

export function mcStatsPanel() {
  const data = sliceState("quantMc");
  const bad = unavailablePanel("Terminal distribution", "Horizon-end wealth", data);
  if (bad) return bad;
  const { engine, block } = mcEngineData(data);
  if (!block) return bad;
  const stats = block.stats || {};
  const rows = [];
  ["cholesky", "bootstrap"].forEach((name) => {
    const st = data.engines?.[name]?.stats || {};
    (["21d", "horizon"]).forEach((h) => {
      const s = st[h];
      if (!s) return;
      rows.push({
        engine: name === "cholesky" ? "Cholesky" : "Bootstrap",
        horizon: `${s.horizon_days}d`,
        median: s.median,
        p05: s.p05,
        p95: s.p95,
        prob_loss: s.prob_loss,
        var99: s.var99,
        es99: s.es99,
      });
    });
  });
  return recordsTable({
    title: "Simulation tail stats",
    sub: block?.stats?.max_drawdown
      ? `Path max drawdown (${engine}): median ${pct1s(block.stats.max_drawdown.median)} · 5th pct ${pct1s(block.stats.max_drawdown.p05)}`
      : "VaR / ES are positive losses",
    rows,
    columns: [
      { key: "engine", label: "Engine" },
      { key: "horizon", label: "Horizon" },
      { key: "median", label: "Median", align: "right", render: (r) => pct1s(r.median) },
      { key: "p05", label: "P05", align: "right", render: (r) => pct1s(r.p05) },
      { key: "p95", label: "P95", align: "right", render: (r) => pct1s(r.p95) },
      { key: "prob_loss", label: "P(loss)", align: "right", render: (r) => pct0f(r.prob_loss) },
      { key: "var99", label: "VaR 99", align: "right", render: (r) => pct(r.var99, { decimals: 1 }) },
      { key: "es99", label: "ES 99", align: "right", render: (r) => pct(r.es99, { decimals: 1 }) },
    ],
    maxRows: 8,
  });
}

export function mcTerminalPanel() {
  const data = sliceState("quantMc");
  const bad = unavailablePanel("Terminal wealth distribution", "Horizon-end simple return", data);
  if (bad) return bad;
  const { engine, block } = mcEngineData(data);
  if (!block) return bad;
  const st = block.stats?.horizon || {};
  return panel({
    title: "Terminal return distribution",
    sub: `${engine === "cholesky" ? "Cholesky" : "Block bootstrap"} · ${data.horizon_days}d`,
    body: histChart({
      bins: block.terminal_hist,
      markers: [
        { x: -st.var95, label: "VaR95", color: Q.ochre },
        { x: -st.var99, label: "VaR99", color: Q.terracotta },
      ],
      xFmt: pct1s,
    }),
    foot: "Terracotta bins sit beyond the 99% VaR cut. Distribution implied by the estimation window, not a forecast.",
  });
}

/* ------------------------------------------------------------------ */
/* Black-Litterman                                                     */
/* ------------------------------------------------------------------ */
const BL_FIELDS = [
  { key: "confidence", label: "View confidence", options: [[0.3, "30%"], [0.5, "50%"], [0.6, "60%"], [0.8, "80%"], [0.95, "95%"]] },
  { key: "tau", label: "τ (prior unc.)", options: [[0.01, "0.01"], [0.05, "0.05"], [0.10, "0.10"]] },
  { key: "risk_aversion", label: "δ risk aversion", options: [[1.5, "1.5"], [2.5, "2.5"], [4, "4.0"]] },
  { key: "view_spread", label: "View spread", options: [[0.02, "2% p.a."], [0.05, "5% p.a."], [0.08, "8% p.a."]] },
  { key: "max_weight", label: "Max weight", options: [[0.25, "25%"], [0.35, "35%"], [0.5, "50%"]] },
];

export function blControls() {
  const current = state.quantBlParams || state.quantBl?.params || {};
  const selects = {};
  const fields = BL_FIELDS.map((field) => {
    const sel = selectControl({
      options: field.options.map(([v, l]) => ({ value: String(v), label: l })),
      value: String(current[field.key] ?? field.options[1]?.[0] ?? field.options[0][0]),
      ariaLabel: field.label,
      onChange: () => {},
    });
    selects[field.key] = sel;
    return el("div", { class: "field" }, el("span", { text: field.label }), sel);
  });
  const apply = el(
    "button",
    {
      class: "btn btn-primary btn-sm",
      type: "button",
      on: {
        click: () => {
          const params = {};
          BL_FIELDS.forEach((f) => { params[f.key] = Number(selects[f.key].value); });
          mutate((s) => { s.quantBlParams = params; });
          loadBlackLitterman(params, { force: true });
        },
      },
    },
    "Recompute BL",
  );
  return el("div", { class: "quant-controls" }, ...fields, apply);
}

export function blackLittermanPanel({ controls = false } = {}) {
  const data = sliceState("quantBl");
  const bad = unavailablePanel("Black-Litterman", "Equilibrium prior → posterior views", data);
  if (bad) return bad;
  const rows = [...(data.rows || [])].sort((a, b) => b.posterior_return - a.posterior_return);
  const dumbbell = dumbbellChart({
    rows: rows.map((r) => ({
      label: r.symbol,
      prior: r.equilibrium_return,
      posterior: r.posterior_return,
      bandLo: r.posterior_return - 1.96 * r.posterior_std,
      bandHi: r.posterior_return + 1.96 * r.posterior_std,
      color: Q.terracotta,
    })),
  });
  return panel({
    title: "Black-Litterman: equilibrium → posterior",
    sub: data.view?.label || "Mechanical momentum view",
    body: [
      controls ? blControls() : null,
      qLegend([
        { label: "Equilibrium Π (book prior)", color: Q.slate },
        { label: "Posterior mean", color: Q.terracotta },
        { label: "±1.96σ posterior band", color: Q.slate },
      ]),
      dumbbell,
      el(
        "div",
        { class: "quant-note", text: `View: top ${data.view?.top?.join(", ")} minus bottom ${data.view?.bottom?.join(", ")} · Q = ${pct1(data.view?.q_annual_excess)} p.a. excess · confidence ${pct0f(data.view?.confidence)} · τ = ${data.params?.tau} · δ = ${data.params?.risk_aversion} · rf ${pct1(data.risk_free)} (${data.rf_source || ""}).` },
      ),
    ],
    foot: "Posterior band = ±1.96√diag(posterior covariance), clamped to the plotted range (full values in tooltips). Slate dot = Π = rf + δΣw_book (book-weight prior, not a market-cap equilibrium prior).",
  });
}

export function blWeightsPanel() {
  const data = sliceState("quantBl");
  const bad = unavailablePanel("BL-optimal weights", "Posterior max-Sharpe vs book", data);
  if (bad) return bad;
  const rows = [...(data.rows || [])]
    .sort((a, b) => Math.abs(b.book_weight - b.bl_weight) - Math.abs(a.book_weight - a.bl_weight))
    .slice(0, 12)
    .map((r) => ({
      label: r.symbol,
      values: { book: r.book_weight, bl: r.bl_weight, minvar: r.minvar_weight },
    }));
  return panel({
    title: "Weights: book vs BL-optimal",
    sub: data.bl_portfolio
      ? `BL vol ${pct1(data.bl_portfolio.volatility_annual)} · turnover ${pct1(data.bl_portfolio.turnover_vs_book)} vs book vol ${pct1(data.book_portfolio?.volatility_annual)}`
      : "Posterior max-Sharpe weights",
    body: [
      qLegend([
        { label: "Book", color: Q.sage },
        { label: "BL max-Sharpe", color: Q.terracotta },
        { label: "Min variance", color: Q.plum },
      ]),
      hBars({
        rows,
        series: [
          { key: "book", label: "Book", color: Q.sage },
          { key: "bl", label: "BL-optimal", color: Q.terracotta },
          { key: "minvar", label: "Min-var", color: Q.plum },
        ],
      }),
    ],
    foot: "Long-only, capped at the BL max-weight parameter; turnover is one-way versus the book on the same universe.",
  });
}

/* ------------------------------------------------------------------ */
/* Frontier                                                            */
/* ------------------------------------------------------------------ */
export function frontierPanel() {
  const data = sliceState("quantFrontier");
  const bad = unavailablePanel("Efficient frontier (sampled)", "Deterministic Dirichlet cloud · in-sample means", data);
  if (bad) return bad;
  const markers = (data.markers || []).map((m) => ({
    x: m.volatility_annual,
    y: m.expected_return,
    label: m.label,
    color: schemeColor(m.key),
    detail: m.sharpe != null ? number(m.sharpe, 2) : null,
  }));
  const best = data.best_sample;
  return panel({
    title: "Efficient frontier",
    sub: `${number(data.n_samples)} sampled portfolios · envelope is the Pareto frontier`,
    body: [
      qLegend([
        { label: "Sampled portfolios", color: Q.sage },
        { label: "Pareto envelope", color: Q.terracotta },
        { label: "Book", color: Q.sage },
        { label: "Min variance", color: Q.plum },
        { label: "Risk parity", color: Q.ochre },
        { label: "HRP", color: Q.rose },
        { label: "Equal weight", color: Q.slate },
      ]),
      scatterChart({
        cloud: (data.cloud || []).map((p) => ({ x: p.vol, y: p.ret })),
        envelope: (data.envelope || []).map((p) => ({ x: p.vol, y: p.ret })),
        markers: [
          ...(best ? [{ x: best.vol, y: best.ret, label: "Best sampled", color: Q.terracotta, r: 5.5, detail: number(best.sharpe, 2) }] : []),
          ...markers,
        ],
        xFmt: pct1,
        yFmt: pct1,
      }),
    ],
    foot: `Expected returns are trailing-window in-sample means (rf ${pct1(data.risk_free)}); the cloud inherits their estimation error. Best sampled Sharpe ${best ? number(best.sharpe, 2) : "—"}.`,
  });
}

/* ------------------------------------------------------------------ */
/* Factors: scree / loadings / rolling / regimes / clusters            */
/* ------------------------------------------------------------------ */
export function screePanel() {
  const data = sliceState("quantFactors");
  const bad = unavailablePanel("PCA scree", "Variance explained by component", data);
  if (bad) return bad;
  const pca = data.pca || {};
  return panel({
    title: "PCA variance explained",
    sub: `Effective rank ${number(pca.effective_rank, 2)} · ${number(pca.n_components_80pct)} components for 80%`,
    body: screeChart({ components: pca.components || [] }),
    foot: "Bars = share per component (PC1 in terracotta); slate line = cumulative share.",
  });
}

export function loadingsPanel() {
  const data = sliceState("quantFactors");
  const bad = unavailablePanel("PCA loadings PC1 × PC2", "Correlation-matrix eigenvectors", data);
  if (bad) return bad;
  const rows = data.pca?.loadings || [];
  return panel({
    title: "Factor loadings (PC1 × PC2)",
    sub: "Each holding projected on the first two components",
    body: scatterChart({
      markers: rows.map((r) => ({
        x: r.pc1, y: r.pc2, label: r.symbol,
        color: catVar((r.cluster || 1) - 1),
      })),
      xFmt: (v) => number(v, 2),
      yFmt: (v) => number(v, 2),
    }),
    foot: "Colour = correlation cluster. Symbols far along PC1 drive the dominant common factor.",
  });
}

export function rollingPanel() {
  const data = sliceState("quantFactors");
  const bad = unavailablePanel("Rolling risk (63d)", "Volatility · beta · average correlation", data);
  if (bad) return bad;
  const r = data.rolling || {};
  const bench = data.benchmark || "SPY";
  return panel({
    title: "Rolling volatility, beta and correlation",
    sub: `63 trading days · book-weighted proxy vs ${bench}`,
    body: [
      qLegend([
        { label: "Realised vol 63d", color: Q.sage },
        { label: "EWMA vol (λ=0.94)", color: Q.terracotta },
        { label: `Beta vs ${bench}`, color: Q.slate },
        { label: "Avg pairwise corr", color: Q.plum },
      ]),
      multiSeriesChart({
        dates: r.dates,
        series: [
          { label: "Vol 63d", values: r.vol63, color: Q.sage },
          { label: "EWMA vol", values: r.ewma_vol, color: Q.terracotta, dash: true },
        ],
        yFmt: pct1,
      }),
      multiSeriesChart({
        dates: r.dates,
        series: [
          { label: `Beta vs ${bench}`, values: r.beta63, color: Q.slate },
          { label: "Avg corr 63d", values: r.avg_corr63, color: Q.plum, dash: true },
        ],
        yFmt: (v) => number(v, 2),
      }),
    ],
    foot: "Correlations spike in stress (avg pairwise ρ → 1) exactly when diversification is needed most.",
  });
}

export function regimePanel() {
  const data = sliceState("quantFactors");
  const bad = unavailablePanel("Regimes", "Two-state Gaussian mixture on portfolio returns", data);
  if (bad) return bad;
  const reg = data.regimes || {};
  if (!reg.available) {
    return panel({
      title: "Regimes",
      sub: "Two-state Gaussian mixture",
      body: emptyState({ icon: "activity", title: "Regime detection needs history", text: reg.reason || "Not enough aligned returns yet." }),
    });
  }
  return panel({
    title: "Regime posterior (high-vol)",
    sub: `Book-weighted returns · now: ${reg.current_regime} (${pct0f(reg.current_probability)} posterior)`,
    body: multiSeriesChart({
      dates: data.rolling?.dates,
      series: [{ label: "P(high-vol)", values: reg.posterior_high_vol, color: Q.terracotta, fill: true }],
      yDomain: [0, 1],
      yFmt: pct0f,
    }),
    foot: (reg.states || []).map((s) => `${s.regime}: vol ${pct1(s.vol_annual)} · weight ${pct1(s.weight)}`).join(" · "),
  });
}

export function clusterPanel() {
  const data = sliceState("quantFactors");
  const bad = unavailablePanel("Correlation clusters", "HRP quasi-diagonal order", data);
  if (bad) return bad;
  const cl = data.clusters || {};
  return panel({
    title: "HRP cluster order",
    sub: "Single-linkage order, coloured by cluster",
    body: [
      clusterStrip({ order: cl.order, clusterOf: cl.cluster_of }),
      el(
        "div",
        { class: "quant-note", text: (cl.clusters || []).map((c) => `Cluster ${c.cluster}: ${c.members.join(", ")}`).join(" · ") },
      ),
    ],
    foot: "Neighbouring blocks are the most correlated holdings — HRP splits capital recursively along this order.",
  });
}

/* ------------------------------------------------------------------ */
/* Diagnostics: distribution / QQ / underwater                         */
/* ------------------------------------------------------------------ */
export function distributionPanel() {
  const data = sliceState("quantRiskCharts");
  const bad = unavailablePanel("Return distribution", "Daily book-proxy returns vs fitted normal", data);
  if (bad) return bad;
  const tail99 = (data.tail || []).find((t) => t.confidence === 0.99);
  const tail95 = (data.tail || []).find((t) => t.confidence === 0.95);
  return panel({
    title: "Return distribution",
    sub: `Skew ${number(data.moments?.skew, 2)} · excess kurtosis ${number(data.moments?.excess_kurtosis, 2)}`,
    body: histChart({
      bins: data.histogram,
      normalCurve: data.normal_curve,
      markers: [
        tail95?.historical_var != null ? { x: -tail95.historical_var, label: "VaR95", color: Q.ochre } : null,
        tail99?.historical_var != null ? { x: -tail99.historical_var, label: "VaR99", color: Q.terracotta } : null,
      ].filter(Boolean),
    }),
    foot: "Sage bars = empirical days; terracotta bins breach the 99% VaR cut; dashed curve = fitted normal. Fat left tail vs normal = tail risk the Gaussian misses.",
  });
}

export function qqPanel() {
  const data = sliceState("quantRiskCharts");
  const bad = unavailablePanel("Normal QQ plot", "Empirical vs Gaussian quantiles", data);
  if (bad) return bad;
  return panel({
    title: "Normal QQ",
    sub: "Left-tail points below the 45° line = heavier losses than Gaussian",
    body: qqChart({ points: data.qq }),
    foot: "Both axes share one scale so the 45° reference is honest.",
  });
}

export function underwaterPanel() {
  const data = sliceState("quantRiskCharts");
  const bad = unavailablePanel("Underwater curve", "Drawdown from running peak", data);
  if (bad) return bad;
  const pts = data.underwater || [];
  return panel({
    title: "Drawdown (underwater)",
    sub: "Book-proxy wealth vs its running peak",
    body: multiSeriesChart({
      dates: pts.map((p) => p.date),
      series: [{ label: "Drawdown", values: pts.map((p) => p.value), color: Q.terracotta, fill: true }],
      yFmt: pct1s,
    }),
    foot: "Depth and duration are the realised cost of staying invested; compare with the MC path-max-drawdown distribution.",
  });
}

/* ------------------------------------------------------------------ */
/* Stress                                                              */
/* ------------------------------------------------------------------ */
export function stressPanel() {
  const data = sliceState("quantStress");
  const bad = unavailablePanel("Stress scenarios", "Beta-repriced shocks", data);
  if (bad) return bad;
  const bench = data.benchmark || "SPY";
  const categories = (data.scenarios || [])
    .filter((sc) => sc.kind === "hypothetical" || sc.benchmark_return != null)
    .map((sc) => ({
      label: sc.scenario.replace("Benchmark ", ""),
      values: [
        { label: bench, value: sc.benchmark_return, color: Q.slate },
        { label: "Portfolio", value: sc.portfolio_return, color: signColor(sc.portfolio_return) },
      ],
    }));
  return panel({
    title: "Stress: benchmark vs portfolio",
    sub: `Portfolio β ${number(data.portfolio_beta, 2)} vs ${bench} · first-order repricing`,
    body: [
      qLegend([
        { label: bench, color: Q.slate },
        { label: "Portfolio (estimate)", color: Q.terracotta },
      ]),
      vGroupedBars({ categories }),
    ],
    foot: "Asset shock = βᵢ × benchmark shock. Historical windows replay the benchmark through today's beta — not the book held then.",
  });
}

export function stressContributionsPanel() {
  const data = sliceState("quantStress");
  const bad = unavailablePanel("Stress contributions (−20%)", "Per-holding P&L contribution", data);
  if (bad) return bad;
  const rows = [...(data.contributions_minus20 || [])].map((r) => ({
    label: r.symbol,
    values: { contrib: r.contribution },
  }));
  return panel({
    title: "Contribution to a −20% shock",
    sub: `β ${number(data.portfolio_beta, 2)} · sorted worst first`,
    body: hBars({
      rows,
      series: [{ key: "contrib", label: "Contribution", color: Q.terracotta, colorFor: (v) => signColor(v) }],
      fmt: pct1s,
    }),
    foot: "Contribution = weight × βᵢ × (−20%). Biggest bars are where beta and weight compound.",
  });
}

/* ------------------------------------------------------------------ */
/* Covariance lab                                                      */
/* ------------------------------------------------------------------ */
const ESTIMATOR_COLORS = {
  sample: Q.slate,
  oas: Q.sage,
  ledoit_wolf: Q.terracotta,
  factor_1f: Q.plum,
};
const ESTIMATOR_LABELS = {
  sample: "Sample",
  oas: "OAS",
  ledoit_wolf: "Ledoit-Wolf",
  factor_1f: "1-factor",
};

export function covariancePanel() {
  const data = sliceState("quantCov");
  const bad = unavailablePanel("Covariance estimators", "Annualised vol by estimator", data);
  if (bad) return bad;
  const rows = data.vol_by_estimator || [];
  const present = Object.keys(ESTIMATOR_COLORS).filter((k) => rows.some((r) => r[k] != null));
  const est = data.estimators || {};
  const condNote = present
    .map((k) => `${ESTIMATOR_LABELS[k]} κ=${est[k]?.condition_number != null ? number(est[k].condition_number, 0) : "—"}${k === "ledoit_wolf" && est[k]?.ledoit_wolf_intensity != null ? ` (δ=${number(est[k].ledoit_wolf_intensity, 2)})` : ""}${k === "oas" && est[k]?.oas_shrinkage != null ? ` (δ=${number(est[k].oas_shrinkage, 2)})` : ""}`)
    .join(" · ");
  return panel({
    title: "Covariance estimators: vols & conditioning",
    sub: "Per-asset annualised volatility under four estimators",
    body: [
      qLegend(present.map((k) => ({ label: ESTIMATOR_LABELS[k], color: ESTIMATOR_COLORS[k] }))),
      hBars({
        rows: rows.map((r) => ({
          label: r.symbol,
          values: Object.fromEntries(present.map((k) => [k, r[k]])),
        })),
        series: present.map((k) => ({ key: k, label: ESTIMATOR_LABELS[k], color: ESTIMATOR_COLORS[k] })),
      }),
      el("div", { class: "quant-note", text: `Condition numbers: ${condNote}. κ ≫ 100 warns the covariance is near-singular and inverses are unstable.` }),
    ],
    foot: "Shrinkage targets pull vols toward the scaled-identity mean; the 1-factor model imposes benchmark structure with diagonal residuals.",
  });
}

export function eigenPanel() {
  const data = sliceState("quantCov");
  const bad = unavailablePanel("Correlation spectrum", "Eigenvalues of the sample correlation matrix", data);
  if (bad) return bad;
  const eig = data.corr_eigenvalues || [];
  return panel({
    title: "Correlation eigenvalues",
    sub: "Spectrum reveals factor concentration (λ₁ = market mode)",
    body: stemBars({
      labels: eig.map((_, i) => `λ${i + 1}`),
      values: eig,
      fmt: (v) => number(v, 2),
      colorPos: Q.slate,
    }),
    foot: "A dominant λ₁ means most co-movement is one common factor — diversification lives in the tail eigenvalues.",
  });
}

export function oosCovPanel() {
  const data = sliceState("quantCov");
  const bad = unavailablePanel("OOS covariance forecasts", "Expanding-window refits, monthly steps", data);
  if (bad) return bad;
  const rows = data.oos || [];
  if (!rows.length) {
    return panel({
      title: "OOS covariance forecasts",
      body: emptyState({ icon: "activity", title: "Not enough history for OOS evaluation", text: "Needs 252+ trailing days before the first forecast." }),
    });
  }
  const dates = [...new Set(rows.map((r) => r.date))].sort();
  const estimators = [...new Set(rows.map((r) => r.estimator))];
  const lookup = (est, field) => dates.map((d) => rows.find((r) => r.date === d && r.estimator === est)?.[field] ?? null);
  const realized = dates.map((d) => rows.find((r) => r.date === d)?.realized_vol ?? null);
  return panel({
    title: "OOS covariance forecasts vs realised",
    sub: "Forecast book vol (next month) by estimator · Frobenius distance below",
    body: [
      multiSeriesChart({
        dates,
        series: [
          { label: "Realised vol", values: realized, color: Q.ink, dash: true, width: 2 },
          ...estimators.map((e, i) => ({
            label: ESTIMATOR_LABELS[e] || e,
            values: lookup(e, "forecast_vol"),
            color: ESTIMATOR_COLORS[e] || catVar(i),
          })),
        ],
        yFmt: pct1,
      }),
      multiSeriesChart({
        dates,
        series: estimators.map((e, i) => ({
          label: `${ESTIMATOR_LABELS[e] || e} Frobenius`,
          values: lookup(e, "frobenius"),
          color: ESTIMATOR_COLORS[e] || catVar(i),
        })),
        yFmt: (v) => number(v, 0),
      }),
    ],
    foot: "Lower Frobenius distance (×10⁻³, daily covariance units) = closer to next month's realised covariance. Shrinkage usually wins in small samples.",
  });
}

export function cardinalityPanel() {
  const data = sliceState("quantCov");
  const bad = unavailablePanel("Cardinality: best subsets", "Exhaustive min-variance subsets", data);
  if (bad) return bad;
  const rows = (data.cardinality || []).map((c) => ({
    k: `k=${c.k}`,
    symbols: c.symbols.join(", "),
    vol: c.volatility_annual,
    saving: c.vol_saving_vs_full,
  }));
  return recordsTable({
    title: "Best-subset minimum variance",
    sub: `Full-universe min-var vol ${pct1(data.full_minvar_vol)}`,
    rows,
    columns: [
      { key: "k", label: "Size" },
      { key: "symbols", label: "Subset" },
      { key: "vol", label: "Vol (ann.)", align: "right", render: (r) => pct1(r.vol) },
      { key: "saving", label: "Vol saving vs full", align: "right", render: (r) => pct1s(r.saving) },
    ],
    maxRows: 10,
    footer: "Exhaustive search over combinations (analytic pre-rank, gradient-refined), 35% cap. Fewer names can win on vol — but concentrate idiosyncratic risk.",
  });
}

export function meanEstimatesPanel() {
  const data = sliceState("quantCov");
  const bad = unavailablePanel("Expected-return estimates", "Historical vs empirical-Bayes shrunk means", data);
  if (bad) return bad;
  const rows = (data.mean_estimates || []).map((r) => ({
    label: r.symbol,
    values: { hist: r.historical_ann, eb: r.eb_shrunk_ann },
  }));
  return panel({
    title: "Mean estimates: raw vs EB-shrunk",
    sub: "Annualised · shrinkage toward the cross-sectional grand mean",
    body: [
      qLegend([
        { label: "Historical mean", color: Q.sage },
        { label: "EB-shrunk mean", color: Q.terracotta },
      ]),
      hBars({
        rows,
        series: [
          { key: "hist", label: "Historical", color: Q.sage },
          { key: "eb", label: "EB shrunk", color: Q.terracotta },
        ],
        fmt: pct1s,
      }),
    ],
    foot: "Noisy extreme means are pulled in by τ²/(τ²+sampling var); optimisers fed raw means over-concentrate in estimation-error names.",
  });
}

/* ------------------------------------------------------------------ */
/* Tail (EVT)                                                          */
/* ------------------------------------------------------------------ */
export function tailPanel() {
  const data = sliceState("quantTail");
  const bad = unavailablePanel("EVT tail fit (POT/GPD)", "VaR99 extrapolation vs threshold", data);
  if (bad) return bad;
  const rows = data.thresholds || [];
  return panel({
    title: "POT tail: VaR99 / ES99 vs threshold",
    sub: `Selected q=${pct0f(data.selected_q)} · Hill index ${data.hill_index != null ? number(data.hill_index, 2) : "—"}`,
    body: [
      qLegend([
        { label: "VaR99 (POT)", color: Q.sage },
        { label: "ES99 (POT)", color: Q.terracotta },
        { label: "VaR95 (POT)", color: Q.ochre },
      ]),
      scatterChart({
        envelope: rows.filter((r) => r.var99_pot != null).map((r) => ({ x: r.q, y: r.var99_pot })),
        markers: [
          ...rows.filter((r) => r.es99_pot != null).map((r) => ({ x: r.q, y: r.es99_pot, color: Q.terracotta, r: 3.5 })),
          ...rows.filter((r) => r.var95_pot != null).map((r) => ({ x: r.q, y: r.var95_pot, color: Q.ochre, r: 3.5 })),
        ],
        showLabels: false,
        xFmt: pct0f,
        yFmt: pct1,
      }),
    ],
    foot: "Flat segments across thresholds = credible GPD fit. Compare with the historical row in the table panel.",
  });
}

export function tailTablePanel() {
  const data = sliceState("quantTail");
  const bad = unavailablePanel("Tail comparison", "POT vs historical vs normal", data);
  if (bad) return bad;
  return recordsTable({
    title: "VaR/ES: POT vs historical vs normal",
    sub: `Hill tail index ${data.hill_index != null ? number(data.hill_index, 2) : "—"} (→1 heavy, →0 light)`,
    rows: (data.comparison || []).map((r) => ({
      confidence: pct0f(r.confidence),
      "POT VaR": pct(r.pot_var, { decimals: 2 }),
      "POT ES": pct(r.pot_es, { decimals: 2 }),
      "Hist VaR": pct(r.historical_var, { decimals: 2 }),
      "Hist ES": pct(r.historical_es, { decimals: 2 }),
      "Normal VaR": pct(r.normal_var, { decimals: 2 }),
      "Normal ES": pct(r.normal_es, { decimals: 2 }),
    })),
    columns: [
      { key: "confidence", label: "Confidence" },
      { key: "POT VaR", label: "POT VaR", align: "right" },
      { key: "POT ES", label: "POT ES", align: "right" },
      { key: "Hist VaR", label: "Hist VaR", align: "right" },
      { key: "Hist ES", label: "Hist ES", align: "right" },
      { key: "Normal VaR", label: "Normal VaR", align: "right" },
      { key: "Normal ES", label: "Normal ES", align: "right" },
    ],
    maxRows: 4,
    footer: "POT/GPD (method of moments) extrapolates the tail beyond the worst observed day; normal understates fat tails by construction.",
  });
}

export function tailDepPanel() {
  const data = sliceState("quantTail");
  const bad = unavailablePanel("Tail dependence", "Empirical co-exceedance vs Gaussian benchmark", data);
  if (bad) return bad;
  const entries = {};
  (data.tail_dependence || []).forEach((t) => {
    entries[`λ(q=${pct0f(t.q)}) empirical`] = t.empirical_lambda != null ? number(t.empirical_lambda, 3) : "—";
    entries[`λ(q=${pct0f(t.q)}) Gaussian`] = t.gaussian_lambda != null ? number(t.gaussian_lambda, 3) : "—";
    entries[`λ(q=${pct0f(t.q)}) max pair`] = t.max_empirical_pair != null ? number(t.max_empirical_pair, 3) : "—";
  });
  return kvTable({
    title: "Lower-tail dependence",
    sub: "Mean pairwise P(j in tail | i in tail)",
    entries: Object.keys(entries).length ? entries : { Status: "Unavailable" },
    footer: "Empirical above Gaussian ⇒ joint crashes are stronger than correlations imply — covariance-based risk understates crisis co-movement.",
  });
}

/* ------------------------------------------------------------------ */
/* Diagnostics: monthly heat, exceedances, decomp, ACF, seasonality    */
/* ------------------------------------------------------------------ */
export function monthlyHeatPanel() {
  const data = sliceState("quantRiskCharts");
  const bad = unavailablePanel("Monthly returns heatmap", "Book-proxy compounded monthly returns", data);
  if (bad) return bad;
  const rows = data.monthly || [];
  if (!rows.length) return bad;
  const years = [...new Set(rows.map((r) => r.year))].sort();
  const byKey = new Map(rows.map((r) => [`${r.year}-${r.month_num}`, r.ret]));
  const maxAbs = Math.max(0.01, ...rows.map((r) => Math.abs(r.ret)));
  const monthNames = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const head = el("tr", {}, el("th", { text: "" }), ...monthNames.map((m) => el("th", { text: m, class: "num" })));
  const bodyRows = years.map((y) => {
    const cells = [el("td", { class: "mono", text: String(y) })];
    for (let m = 1; m <= 12; m += 1) {
      const v = byKey.get(`${y}-${m}`);
      if (v == null) {
        cells.push(el("td", { class: "num heat-na-cell", text: "·" }));
      } else {
        const intensity = Math.round(12 + 78 * (Math.min(Math.abs(v) / maxAbs, 1)));
        cells.push(
          el("td", {
            class: "num",
            style: {
              background: `color-mix(in srgb, ${v >= 0 ? "var(--q-sage)" : "var(--q-terracotta)"} ${intensity}%, transparent)`,
              color: "var(--text)",
              fontWeight: 600,
            },
            text: pct1s(v),
          }),
        );
      }
    }
    return el("tr", {}, ...cells);
  });
  return panel({
    title: "Monthly return heatmap",
    sub: "Sage = up months · terracotta = down months (intensity ∝ |return|)",
    body: el("div", { class: "table-wrap month-heat" }, el("table", { class: "data" }, el("thead", {}, head), el("tbody", {}, ...bodyRows))),
    foot: "Calendar pattern at a glance: persistent red columns are seasonal drawdown windows in this sample.",
  });
}

export function cumExceedPanel() {
  const data = sliceState("quantRiskCharts");
  const bad = unavailablePanel("VaR exceptions (cumulative)", "Rolling 60d VaR95 backtest", data);
  if (bad) return bad;
  const cum = data.cum_exceedances || {};
  if (!cum.available) {
    return panel({
      title: "VaR exceptions (cumulative)",
      body: emptyState({ icon: "activity", title: "Backtest needs history", text: "Rolling 60-day VaR95 needs 70+ returns." }),
    });
  }
  return panel({
    title: "Cumulative VaR exceptions",
    sub: "Actual breaches vs 5% expected path",
    body: [
      qLegend([
        { label: "Actual exceptions", color: Q.terracotta },
        { label: "Expected (5%)", color: Q.charcoal },
      ]),
      multiSeriesChart({
        dates: cum.dates,
        series: [
          { label: "Actual", values: cum.actual_cum, color: Q.terracotta },
          { label: "Expected", values: cum.expected_cum, color: Q.charcoal, dash: true },
        ],
        yFmt: (v) => number(v, 0),
      }),
    ],
    foot: "Actual tracking above expected ⇒ the book lost more often than the rolling VaR priced in (regime change or fat tails).",
  });
}

export function decompPanel() {
  const data = sliceState("quantRiskCharts");
  const bad = unavailablePanel("Drawdown decomposition", "Worst episode attribution", data);
  if (bad) return bad;
  const dd = data.drawdown_decomp || {};
  const rows = (dd.rows || []).map((r) => ({ label: r.symbol, values: { contrib: r.contribution } }));
  return panel({
    title: "Worst drawdown decomposition",
    sub: dd.peak_date ? `${dd.peak_date} → ${dd.trough_date} · depth ${pct1s(dd.depth)}` : "Buy-and-hold attribution",
    body: hBars({
      rows,
      series: [{ key: "contrib", label: "Contribution", color: Q.terracotta, colorFor: (v) => signColor(v) }],
      fmt: pct1s,
    }),
    foot: (dd.by_sector || []).length
      ? `By sector: ${(dd.by_sector || []).map((s) => `${s.sector} ${pct1s(s.contribution)}`).join(" · ")}. Buy-and-hold growth over the episode × starting weights.`
      : "Buy-and-hold growth over the episode × starting weights.",
  });
}

export function periodContribPanel() {
  const data = sliceState("quantRiskCharts");
  const bad = unavailablePanel("Period attribution", "Buy-and-hold contribution over the window", data);
  if (bad) return bad;
  const rows = (data.drawdown_decomp?.period_rows || []).map((r) => ({
    label: r.symbol,
    values: { contrib: r.contribution },
  }));
  return panel({
    title: "Period return attribution",
    sub: "Weight × buy-and-hold asset return over the full window",
    body: hBars({
      rows,
      series: [{ key: "contrib", label: "Contribution", color: Q.sage, colorFor: (v) => signColor(v) }],
      fmt: pct1s,
    }),
    foot: "Sums to the buy-and-hold book return (daily-rebalanced book differs by compounding).",
  });
}

export function acfPanel() {
  const data = sliceState("quantRiskCharts");
  const bad = unavailablePanel("Autocorrelation", "Portfolio-return ACF with 95% bands", data);
  if (bad) return bad;
  const acf = data.acf || {};
  return panel({
    title: "Return autocorrelation",
    sub: `Dashed = ±1.96/√n (${acf.band95 != null ? number(acf.band95, 3) : "—"})`,
    body: stemBars({
      labels: (acf.lags || []).map((l) => String(l)),
      values: acf.values,
      band: acf.band95,
      fmt: (v) => number(v, 3),
    }),
    foot: "Spikes outside the band suggest momentum/mean-reversion structure the i.i.d. Monte Carlo ignores.",
  });
}

export function seasonalityPanel() {
  const data = sliceState("quantRiskCharts");
  const bad = unavailablePanel("Seasonality", "Mean daily return by weekday and month", data);
  if (bad) return bad;
  const s = data.seasonality || {};
  return panel({
    title: "Seasonality",
    sub: "Mean daily return · sage positive / terracotta negative",
    body: [
      el("div", { class: "panel-sub", text: "By weekday" }),
      stemBars({ labels: s.weekday_labels, values: s.weekday_mean, fmt: (v) => pct(v, { sign: true, decimals: 3 }) }),
      el("div", { class: "panel-sub", text: "By month of year" }),
      stemBars({ labels: s.month_labels, values: s.month_mean, fmt: (v) => pct(v, { sign: true, decimals: 3 }) }),
    ],
    foot: "Descriptive only — calendar effects in a ~1y window are mostly noise; do not trade them without multi-year samples.",
  });
}

export function rollingMomentsPanel() {
  const data = sliceState("quantRiskCharts");
  const bad = unavailablePanel("Rolling moments (63d)", "Skewness and excess kurtosis drift", data);
  if (bad) return bad;
  const rm = data.rolling_moments || {};
  return panel({
    title: "Rolling skew & kurtosis (63d)",
    sub: "Tail shape through time",
    body: [
      qLegend([
        { label: "Skewness", color: Q.slate },
        { label: "Excess kurtosis", color: Q.terracotta },
      ]),
      multiSeriesChart({
        dates: rm.dates,
        series: [
          { label: "Skew 63d", values: rm.skew63, color: Q.slate },
          { label: "Ex. kurtosis 63d", values: rm.exkurt63, color: Q.terracotta, dash: true },
        ],
        yFmt: (v) => number(v, 2),
      }),
    ],
    foot: "Rising kurtosis with negative skew = crash-risk regimes: left tail fattens before drawdowns deepen.",
  });
}

export function buyHoldPanel() {
  const data = sliceState("quantRiskCharts");
  const bad = unavailablePanel("Buy-and-hold vs rebalanced", "Compounding convention comparison", data);
  if (bad) return bad;
  const bh = data.buyhold_vs_rebalanced || {};
  return panel({
    title: "Buy-and-hold vs daily-rebalanced",
    sub: "Same starting weights, different compounding",
    body: [
      qLegend([
        { label: "Daily rebalanced", color: Q.sage },
        { label: "Buy-and-hold (drift)", color: Q.slate },
      ]),
      multiSeriesChart({
        dates: bh.dates,
        series: [
          { label: "Rebalanced", values: bh.rebalanced, color: Q.sage },
          { label: "Buy-and-hold", values: bh.buy_hold, color: Q.slate, dash: true },
        ],
        yFmt: (v) => number(v, 2),
      }),
    ],
    foot: "Gap = rebalancing premium/drag from the daily reset; the live book drifts (buy-and-hold) between trades.",
  });
}

/* ------------------------------------------------------------------ */
/* Factors extended: exposures, rolling betas, PCA stability, HMM      */
/* ------------------------------------------------------------------ */
export function factorExposurePanel() {
  const data = sliceState("quantFactors");
  const bad = unavailablePanel("Factor exposures", "Book vs equal-weight universe betas", data);
  if (bad) return bad;
  const rows = (data.factor_exposures || []).map((f) => ({
    label: f.factor,
    values: { port: f.portfolio_beta, ew: f.ew_beta },
  }));
  if (!rows.length) {
    return panel({
      title: "Factor exposures",
      body: emptyState({ icon: "activity", title: "No factor proxies aligned", text: "Needs overlapping history for QQQ/IWM/^TNX proxies." }),
    });
  }
  const tickers = (data.factor_exposures || []).map((f) => f.ticker).join(" · ");
  return panel({
    title: "Factor exposures (book vs universe)",
    sub: `Univariate betas vs ${tickers}`,
    body: [
      qLegend([
        { label: "Book (weighted)", color: Q.sage },
        { label: "Equal-weight universe", color: Q.slate },
      ]),
      hBars({
        rows,
        series: [
          { key: "port", label: "Book", color: Q.sage },
          { key: "ew", label: "EW universe", color: Q.slate },
        ],
        fmt: (v) => number(v, 2),
      }),
    ],
    foot: "Book β above the universe mean = the holdings tilt toward that factor vs a naive equal-weight basket. Rates β uses ^TNX yield changes.",
  });
}

export function rollingFactorPanel() {
  const data = sliceState("quantFactors");
  const bad = unavailablePanel("Rolling factor betas (126d)", "Portfolio beta drift per proxy", data);
  if (bad) return bad;
  const rf = data.rolling_factor_betas || {};
  const series = Object.entries(rf.series || {}).map(([label, values], i) => ({
    label,
    values,
    color: catVar(i),
  }));
  if (!series.length) {
    return panel({
      title: "Rolling factor betas (126d)",
      body: emptyState({ icon: "activity", title: "No rolling betas", text: "Factor proxies need 126+ aligned days." }),
    });
  }
  return panel({
    title: "Rolling factor betas (126d)",
    sub: "Book-proxy beta vs each proxy through time",
    body: [
      qLegend(series.map((s2) => ({ label: s2.label, color: s2.color }))),
      multiSeriesChart({ dates: rf.dates, series, yFmt: (v) => number(v, 2) }),
    ],
    foot: "Drifting betas mean the book's factor-identity rotates (e.g. growth tilt rising into a momentum run).",
  });
}

export function rollingCorrPanel() {
  const data = sliceState("quantFactors");
  const bad = unavailablePanel("Rolling correlations", "60d / 126d / EWMA average pairwise ρ", data);
  if (bad) return bad;
  const rc = data.rolling_corr || {};
  return panel({
    title: "Average pairwise correlation",
    sub: "60d vs 126d rolling vs EWMA (λ=0.94)",
    body: [
      qLegend([
        { label: "60d rolling", color: Q.terracotta },
        { label: "126d rolling", color: Q.sage },
        { label: "EWMA λ=0.94", color: Q.slate },
      ]),
      multiSeriesChart({
        dates: rc.dates,
        series: [
          { label: "60d", values: rc.corr60, color: Q.terracotta },
          { label: "126d", values: rc.corr126, color: Q.sage },
          { label: "EWMA", values: rc.ewma_corr, color: Q.slate, dash: true },
        ],
        yFmt: (v) => number(v, 2),
        yDomain: [0, 1],
      }),
    ],
    foot: "Stress signature: all windows converge upward as holdings crash together and diversification evaporates.",
  });
}

export function pcaStabilityPanel() {
  const data = sliceState("quantFactors");
  const bad = unavailablePanel("PCA stability (split-half)", "Train loadings on test data", data);
  if (bad) return bad;
  const ps = data.pca_stability || {};
  if (!ps.available) {
    return panel({
      title: "PCA stability (split-half)",
      body: emptyState({ icon: "activity", title: "Split-half PCA unavailable", text: ps.reason || "Needs 120+ observations." }),
    });
  }
  const rows = (ps.components || []).map((c) => ({
    label: c.component,
    values: { train: c.train_evr, test: c.test_evr_train_loadings },
  }));
  const align = (ps.alignment || []).map((a) => `${a.component} |cos|=${number(a.abs_cosine, 2)}`).join(" · ");
  return panel({
    title: "PCA split-half stability",
    sub: "Variance share: train fit vs train-loadings-on-test",
    body: [
      qLegend([
        { label: "Train EVR", color: Q.sage },
        { label: "Test EVR (train loadings)", color: Q.terracotta },
      ]),
      hBars({
        rows,
        series: [
          { key: "train", label: "Train", color: Q.sage },
          { key: "test", label: "Test (train loadings)", color: Q.terracotta },
        ],
      }),
      el("div", { class: "quant-note", text: `Loading alignment (train vs test): ${align}. Near-1 = stable factor structure.` }),
    ],
    foot: "PC1 is usually a stable market mode; higher PCs rotate freely and should not be traded as named factors.",
  });
}

export function hmmPanel() {
  const data = sliceState("quantFactors");
  const bad = unavailablePanel("HMM regimes (filtered)", "Causal 2-state Gaussian HMM", data);
  if (bad) return bad;
  const hmm = data.hmm || {};
  if (!hmm.available) {
    return panel({
      title: "HMM regimes (filtered)",
      body: emptyState({ icon: "activity", title: "HMM needs history", text: hmm.reason || "Not enough observations." }),
    });
  }
  const trans = hmm.transition || [];
  return panel({
    title: "HMM high-vol posterior (filtered)",
    sub: `Now: ${hmm.current_regime} (${pct0f(hmm.current_probability)} filtered)`,
    body: multiSeriesChart({
      dates: data.rolling?.dates,
      series: [{ label: "P(high-vol)", values: hmm.posterior_high_vol, color: Q.terracotta, fill: true }],
      yDomain: [0, 1],
      yFmt: pct0f,
    }),
    foot: trans.length === 2
      ? `Transition matrix [low→low ${number(trans[0][0], 2)}, low→high ${number(trans[0][1], 2)}; high→low ${number(trans[1][0], 2)}, high→high ${number(trans[1][1], 2)}]. Filtered probabilities use only past data (causal).`
      : "Filtered probabilities use only past data (causal).",
  });
}

export function mahalanobisPanel() {
  const data = sliceState("quantFactors");
  const bad = unavailablePanel("Anomaly distance (Mahalanobis)", "Rolling multivariate outlier score", data);
  if (bad) return bad;
  const top = (data.mahalanobis?.top || []).slice(0, 3).map((t) => `${t.date} (${number(t.distance, 1)})`).join(" · ");
  return panel({
    title: "Rolling Mahalanobis distance",
    sub: "Daily asset-return vector vs trailing 60d covariance",
    body: multiSeriesChart({
      dates: data.mahalanobis?.dates,
      series: [{ label: "Distance", values: data.mahalanobis?.values, color: Q.slate }],
      yFmt: (v) => number(v, 1),
    }),
    foot: top ? `Most extreme days: ${top}. Spikes = joint moves the trailing covariance did not expect (crash/outlier days).` : "Spikes = joint moves the trailing covariance did not expect.",
  });
}

export function clusterStabilityPanel() {
  const data = sliceState("quantFactors");
  const bad = unavailablePanel("Cluster stability (ARI)", "Rolling single-linkage partitions", data);
  if (bad) return bad;
  const cs = data.cluster_stability || {};
  if (!cs.available) {
    return panel({
      title: "Cluster stability (ARI)",
      body: emptyState({ icon: "activity", title: "Stability needs history", text: cs.reason || "Needs 126+ days plus step." }),
    });
  }
  return panel({
    title: "Cluster stability (ARI)",
    sub: "Adjusted Rand index between consecutive 126d clusterings (21d step)",
    body: multiSeriesChart({
      dates: cs.dates,
      series: [{ label: "ARI vs previous", values: cs.ari, color: Q.sage }],
      yDomain: [0, 1],
      yFmt: (v) => number(v, 2),
    }),
    foot: "ARI → 1 means the correlation-cluster structure is stable; dips mark regime breaks where HRP trees would reshuffle.",
  });
}

/* ------------------------------------------------------------------ */
/* Walk-forward + resampled frontier                                   */
/* ------------------------------------------------------------------ */
const WF_COLORS = {
  equal_weight: Q.slate,
  min_variance: Q.plum,
  risk_parity: Q.ochre,
  hrp: Q.rose,
  max_sharpe: Q.charcoal,
  vol_target: Q.terracotta,
};

export function wfNavPanel() {
  const data = sliceState("quantWf");
  const bad = unavailablePanel("Walk-forward NAVs", "Causal monthly rebalance, net 10bps", data);
  if (bad) return bad;
  const series = Object.entries(data.navs || {}).map(([key, nav]) => ({
    label: key.replaceAll("_", " "),
    values: nav.slice(1),
    color: WF_COLORS[key] || Q.sage,
    width: key === "equal_weight" ? 1.4 : 1.8,
    dash: key === "equal_weight",
  }));
  return panel({
    title: "Walk-forward growth of 1.00",
    sub: `OOS ${data.oos_window?.start} → ${data.oos_window?.end} · train ${data.train_days}d · net of 10bps · cash earns rf`,
    body: [
      qLegend(series.map((s2) => ({ label: s2.label, color: s2.color, dash: s2.dash }))),
      multiSeriesChart({ dates: data.dates, series, yFmt: (v) => number(v, 2) }),
    ],
    foot:
      `Strictly trailing estimation and historical rf (${data.rf_source || "fallback"}); weights drift between rebalances and entry/rebalance turnover is charged. ` +
      (data.universe_basis === "current_book"
        ? "Universe = current book holdings held over history (selection-biased, not a clean OOS universe)."
        : "Universe = explicit symbol list.") +
      " Equal weight (dashed) is the hurdle net of costs.",
  });
}

export function wfStatsPanel() {
  const data = sliceState("quantWf");
  const bad = unavailablePanel("Walk-forward scorecard", "OOS risk/return by scheme", data);
  if (bad) return bad;
  const sig = new Map((data.significance || []).map((s) => [s.scheme, s]));
  return recordsTable({
    title: "Walk-forward scorecard (net 10bps)",
    sub: "CAGR · vol · Sharpe · max drawdown · turnover",
    rows: (data.stats || []).map((s) => ({
      ...s,
      sig_p: sig.get(s.key)?.p_holm ?? sig.get(s.key)?.p_value,
      sig_ann: sig.get(s.key)?.ann_diff,
    })),
    columns: [
      { key: "label", label: "Scheme" },
      { key: "cagr", label: "CAGR", align: "right", render: (r) => pct1s(r.cagr) },
      { key: "vol", label: "Vol", align: "right", render: (r) => pct1(r.vol) },
      { key: "sharpe", label: "Sharpe", align: "right", render: (r) => number(r.sharpe, 2) },
      { key: "max_dd", label: "Max DD", align: "right", render: (r) => pct1s(r.max_dd) },
      { key: "annual_turnover", label: "Turnover/yr", align: "right", render: (r) => pct1(r.annual_turnover) },
      {
        key: "sig_ann",
        label: "Δ vs EW (p Holm)",
        align: "right",
        render: (r) => (r.sig_ann != null ? `${pct1s(r.sig_ann)} (p=${number(r.sig_p, 2)})` : "—"),
      },
    ],
    maxRows: 10,
    footer: "Δ vs EW from paired block bootstrap (block 10, 2,000 reps), two-sided p-values Holm-adjusted across three comparisons; p<0.05 rejects no difference. Short OOS windows rarely reach significance — that is the honest answer.",
  });
}

export function wfCostPanel() {
  const data = sliceState("quantWf");
  const bad = unavailablePanel("Cost sensitivity", "CAGR across one-way cost assumptions", data);
  if (bad) return bad;
  const grid = data.cost_grid || [];
  const schemes = [...new Set(grid.map((g) => g.scheme))];
  const rows = schemes.map((scheme) => {
    const row = { scheme: scheme.replaceAll("_", " ") };
    [0, 10, 25, 50, 100].forEach((bps) => {
      const hit = grid.find((g) => g.scheme === scheme && g.cost_bps === bps);
      row[String(bps)] = hit?.cagr;
    });
    return row;
  });
  const columns = [
    { key: "scheme", label: "Scheme" },
    ...[0, 10, 25, 50, 100].map((bps) => ({
      key: String(bps),
      label: `${bps} bps`,
      align: "right",
      render: (r) => pct1s(r[String(bps)]),
    })),
  ];
  return recordsTable({
    title: "Cost grid: CAGR by cost assumption",
    sub: "Same causal weight paths replayed at 0–100bps one-way",
    rows,
    columns,
    maxRows: 10,
    footer: "High-turnover schemes (max-Sharpe) bleed fastest as costs rise; equal weight pays only the initial entry cost and then has zero turnover.",
  });
}

export function resampledPanel() {
  const data = sliceState("quantFrontier");
  const bad = unavailablePanel("Resampled frontier dispersion", "Michaud bootstrap weight stability", data);
  if (bad) return bad;
  const rows = [...(data.resampled?.rows || [])]
    .sort((a, b) => b.median - a.median)
    .map((r) => ({ label: r.symbol, values: { median: r.median, full: r.full_sample_weight } }));
  return panel({
    title: "Resampled max-Sharpe weights",
    sub: `Median over ${data.resampled?.n_resamples || "—"} row-bootstrap resamples vs full-sample optimum`,
    body: [
      qLegend([
        { label: "Resample median", color: Q.slate },
        { label: "Full-sample weight", color: Q.terracotta },
      ]),
      hBars({
        rows,
        series: [
          { key: "median", label: "Resample median", color: Q.slate },
          { key: "full", label: "Full sample", color: Q.terracotta },
        ],
      }),
    ],
    foot: "Names whose full-sample weight ≫ resample median are estimation-error artefacts — Michaud averaging shrinks them toward robustness.",
  });
}

/* ------------------------------------------------------------------ */
/* Overview mini-panel                                                 */
/* ------------------------------------------------------------------ */
export function quantSnapshotPanel() {
  const mc = sliceState("quantMc");
  const factors = sliceState("quantFactors");
  if (!mc?.available && !factors?.available) {
    return panel({
      title: "Quant snapshot",
      sub: "Monte Carlo + rolling risk",
      body: emptyState({
        icon: "sigma",
        title: "Computing…",
        text: "Monte Carlo and rolling-risk slices are being calculated on the current book.",
      }),
    });
  }
  const horizon = mc?.engines?.cholesky?.stats?.horizon;
  const volSeries = (factors?.rolling?.vol63 || []).filter((v) => v != null);
  return panel({
    title: "Quant snapshot",
    sub: "Live simulation & rolling risk",
    body: el(
      "div",
      { class: "stack-sm" },
      el(
        "div",
        { class: "chart-stats" },
        el("div", { class: "chart-stat" }, el("span", { class: "k", text: "MC MEDIAN 1Y" }), el("span", { class: "v", text: horizon ? pct1s(horizon.median) : "—" })),
        el("div", { class: "chart-stat" }, el("span", { class: "k", text: "P(LOSS) 1Y" }), el("span", { class: "v", text: horizon ? pct0f(horizon.prob_loss) : "—" })),
        el("div", { class: "chart-stat" }, el("span", { class: "k", text: "VAR99 1Y" }), el("span", { class: "v neg", text: horizon ? pct(horizon.var99, { decimals: 1 }) : "—" })),
      ),
      volSeries.length > 1
        ? el("div", {}, el("div", { class: "panel-sub", text: "Rolling 63d vol (ann.)" }), sparkLine({ values: volSeries, color: Q.terracotta }))
        : null,
      el("a", { href: "#/quantlab", class: "quant-link", text: "Open Quant Lab →" }),
    ),
    foot: mc?.notes?.[0] || "",
  });
}

/* ------------------------------------------------------------------ */
/* Page                                                                */
/* ------------------------------------------------------------------ */
export function renderQuantLab(container) {
  const mc = state.quantMc;
  const bl = state.quantBl;
  const frontier = state.quantFrontier;
  const factors = state.quantFactors;

  container.appendChild(
    pageHead({
      eyebrow: "Quant Lab",
      title: "Quantitative research lab",
      desc:
        "Live Monte Carlo, Black-Litterman views, the sampled efficient frontier, factor structure and stress — all computed from the current book in the notebook palette.",
      actions: [
        el("span", {
          class: "chip",
          text: mc?.as_of ? `Book ${mc.as_of} · ${mc.window?.start} → ${mc.window?.end}` : "No book yet",
        }),
        el("button", { class: "btn btn-sm", type: "button", on: { click: () => refresh("quantlab") } }, "Refresh"),
      ],
    }),
  );

  if (state.errors.quantMc && !mc) {
    container.appendChild(
      errorState({ title: "Quant Lab unavailable", text: state.errors.quantMc, retry: () => refresh("quantlab") }),
    );
    return;
  }
  if (!mc && !bl && !frontier && !factors && !state.quantCov && !state.quantTail && !state.quantWf) {
    const anyErr = QUANT_KEYS.map((k) => state.errors[k]).find(Boolean);
    if (anyErr) {
      container.appendChild(
        errorState({ title: "Quant Lab unavailable", text: anyErr, retry: () => refresh("quantlab") }),
      );
      return;
    }
    container.appendChild(
      panel({
        title: "Quant Lab",
        sub: "Live quant research on the current book",
        body: emptyState({
          icon: "sigma",
          title: "Computing quant data…",
          text: "Monte Carlo, frontier, factors and tail risk are being calculated in small batches. Each panel fills in as its slice arrives.",
        }),
      }),
    );
    return;
  }

  const horizon = mc?.engines?.cholesky?.stats?.horizon;
  const pc1 = factors?.pca?.components?.[0]?.variance_explained;
  container.appendChild(
    metricGrid([
      metric({
        label: "MC median (1Y)",
        value: horizon ? pct1s(horizon.median) : "—",
        sub: horizon ? `P(loss) ${pct0f(horizon.prob_loss)}` : "Cholesky engine",
        tone: tone(horizon?.median),
      }),
      metric({
        label: "MC VaR 99 (1Y)",
        value: horizon ? pct(horizon.var99, { decimals: 1 }) : "—",
        sub: horizon ? `ES ${pct(horizon.es99, { decimals: 1 })}` : "Positive = loss",
        tone: "neg",
      }),
      metric({
        label: "BL posterior spread",
        value: bl?.rows?.length
          ? pct1s(Math.max(...bl.rows.map((r) => r.posterior_return)) - Math.min(...bl.rows.map((r) => r.posterior_return)))
          : "—",
        sub: bl?.view ? `Top−bottom posterior gap` : "Momentum view",
      }),
      metric({
        label: "Best sampled Sharpe",
        value: frontier?.best_sample ? number(frontier.best_sample.sharpe, 2) : "—",
        sub: frontier?.best_sample ? `Vol ${pct1(frontier.best_sample.vol)}` : "In-sample means",
      }),
      metric({
        label: "PC1 variance",
        value: pc1 != null ? pct1(pc1) : "—",
        sub: factors?.pca ? `Eff. rank ${number(factors.pca.effective_rank, 2)}` : "Correlation PCA",
      }),
      metric({
        label: "Regime now",
        value: factors?.regimes?.current_regime?.replace("_", "-") || "—",
        sub: factors?.regimes?.available ? `${pct0f(factors.regimes.current_probability)} posterior` : factors?.regimes?.reason || "GMM diagnostic",
      }),
    ]),
  );

  container.appendChild(monteCarloPanel());

  const mcGrid = el("div", { class: "grid split-main" });
  mcGrid.appendChild(mcTerminalPanel());
  mcGrid.appendChild(mcStatsPanel());
  container.appendChild(mcGrid);

  container.appendChild(blackLittermanPanel({ controls: true }));

  const blGrid = el("div", { class: "grid split-main" });
  blGrid.appendChild(blWeightsPanel());
  if (bl?.available) {
    blGrid.appendChild(
      kvTable({
        title: "BL view & portfolios",
        sub: "Parameters echoed from the calculation",
        entries: {
          View: bl.view?.label || "—",
          "Top tercile": (bl.view?.top || []).join(", "),
          "Bottom tercile": (bl.view?.bottom || []).join(", "),
          "Q (annual excess)": pct1(bl.view?.q_annual_excess),
          Confidence: pct0f(bl.view?.confidence),
          "τ / δ": `${bl.params?.tau} / ${bl.params?.risk_aversion}`,
          "BL-portfolio vol": pct1(bl.bl_portfolio?.volatility_annual),
          "Book vol": pct1(bl.book_portfolio?.volatility_annual),
          Turnover: pct1(bl.bl_portfolio?.turnover_vs_book),
        },
      }),
    );
  }
  container.appendChild(blGrid);

  container.appendChild(frontierPanel());

  const resGrid = el("div", { class: "grid split-main" });
  resGrid.appendChild(resampledPanel());
  resGrid.appendChild(cardinalityPanel());
  container.appendChild(resGrid);

  container.appendChild(wfNavPanel());
  const wfGrid = el("div", { class: "grid split-main" });
  wfGrid.appendChild(wfStatsPanel());
  wfGrid.appendChild(wfCostPanel());
  container.appendChild(wfGrid);

  const factorGrid = el("div", { class: "grid split-main" });
  factorGrid.appendChild(screePanel());
  factorGrid.appendChild(loadingsPanel());
  container.appendChild(factorGrid);

  container.appendChild(rollingPanel());
  container.appendChild(rollingCorrPanel());
  container.appendChild(rollingFactorPanel());

  const regimeGrid = el("div", { class: "grid split-main" });
  regimeGrid.appendChild(hmmPanel());
  regimeGrid.appendChild(regimePanel());
  container.appendChild(regimeGrid);

  const clusterGrid = el("div", { class: "grid split-main" });
  clusterGrid.appendChild(clusterPanel());
  clusterGrid.appendChild(clusterStabilityPanel());
  container.appendChild(clusterGrid);

  const stabGrid = el("div", { class: "grid split-main" });
  stabGrid.appendChild(pcaStabilityPanel());
  stabGrid.appendChild(mahalanobisPanel());
  container.appendChild(stabGrid);

  const exposureGrid = el("div", { class: "grid split-main" });
  exposureGrid.appendChild(factorExposurePanel());
  container.appendChild(exposureGrid);

  container.appendChild(covariancePanel());
  const covGrid = el("div", { class: "grid split-main" });
  covGrid.appendChild(eigenPanel());
  covGrid.appendChild(oosCovPanel());
  container.appendChild(covGrid);
  container.appendChild(meanEstimatesPanel());

  const diagGrid = el("div", { class: "grid split-main" });
  diagGrid.appendChild(distributionPanel());
  diagGrid.appendChild(qqPanel());
  container.appendChild(diagGrid);

  const heatGrid = el("div", { class: "grid split-main" });
  heatGrid.appendChild(monthlyHeatPanel());
  heatGrid.appendChild(cumExceedPanel());
  container.appendChild(heatGrid);

  const decompGrid = el("div", { class: "grid split-main" });
  decompGrid.appendChild(decompPanel());
  decompGrid.appendChild(periodContribPanel());
  container.appendChild(decompGrid);

  const seasGrid = el("div", { class: "grid split-main" });
  seasGrid.appendChild(acfPanel());
  seasGrid.appendChild(seasonalityPanel());
  container.appendChild(seasGrid);

  const momGrid = el("div", { class: "grid split-main" });
  momGrid.appendChild(rollingMomentsPanel());
  momGrid.appendChild(buyHoldPanel());
  container.appendChild(momGrid);

  container.appendChild(underwaterPanel());

  container.appendChild(tailPanel());
  const tailGrid = el("div", { class: "grid split-main" });
  tailGrid.appendChild(tailTablePanel());
  tailGrid.appendChild(tailDepPanel());
  container.appendChild(tailGrid);

  const stressGrid = el("div", { class: "grid split-main" });
  stressGrid.appendChild(stressPanel());
  stressGrid.appendChild(stressContributionsPanel());
  container.appendChild(stressGrid);

  const notes = [mc, bl, frontier, factors]
    .flatMap((d) => (d?.available ? d.notes || [] : []))
    .slice(0, 2);
  if (notes.length) container.appendChild(noticeStack(notes));
}
