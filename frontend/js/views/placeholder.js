/* ==========================================================================
   Phase 2–6 placeholders. Explicitly no fabricated metrics or charts.
   ========================================================================== */

import { pageHead, panel } from "../components/panel.js";
import { el } from "../dom.js";
import { iconEl } from "../icons.js";
import { state } from "../store.js";

const ROADMAP = [
  { phase: "Phase 1", label: "Portfolio tracker", state: "live" },
  { phase: "Phase 2", label: "Portfolio analytics", state: "planned" },
  { phase: "Phase 3", label: "Risk management", state: "planned" },
  { phase: "Phase 4", label: "Compounder research", state: "planned" },
  { phase: "Phase 5", label: "Portfolio construction", state: "planned" },
  { phase: "Phase 6", label: "Investment journal", state: "planned" },
];

function capability(item) {
  return el(
    "div",
    { class: "capability" },
    el("div", { class: "capability-icon" }, iconEl(item.icon, 15)),
    el("h3", { text: item.title }),
    el("p", { text: item.text }),
    el("span", { class: "chip", text: item.tag || "Planned" }),
  );
}

function roadmapPanel() {
  const list = el("div", { class: "roadmap" });
  ROADMAP.forEach((item) => {
    list.appendChild(
      el(
        "div",
        { class: "roadmap-item" },
        el("span", { class: "roadmap-phase", text: item.phase }),
        el("span", { class: "roadmap-label", text: item.label }),
        el("span", {
          class: `chip ${item.state === "live" ? "chip-pos" : "chip-flat"}`,
          text: item.state === "live" ? "Live" : "Planned",
        }),
      ),
    );
  });
  return panel({ title: "Roadmap", sub: "Phase 1 → 6", body: list, flush: true });
}

function inputsPanel(inputs) {
  const list = el("div", { class: "diag-list" });
  inputs.forEach((item) => {
    list.appendChild(
      el(
        "div",
        { class: "diag-row" },
        el("span", { class: "k", text: item.label }),
        el("span", { class: "v", text: item.value }),
      ),
    );
  });
  return panel({
    title: "Inputs & build targets",
    sub: "What this module will consume",
    body: list,
  });
}

export function renderPlaceholder(container, config) {
  container.appendChild(
    pageHead({
      eyebrow: config.eyebrow,
      title: config.title,
      desc: config.desc,
    }),
  );

  container.appendChild(
    el(
      "div",
      { class: "phase-banner" },
      el("div", { class: "phase-badge", text: `P${config.phase}` }),
      el(
        "div",
        { class: "phase-text" },
        el("h2", { text: `Phase ${config.phase} — ${config.phaseTitle}` }),
        el("p", { text: config.summary }),
      ),
    ),
  );

  const grid = el("div", { class: "capability-grid" });
  config.capabilities.forEach((item) => grid.appendChild(capability(item)));
  container.appendChild(grid);

  const split = el("div", { class: "placeholder-split" });
  split.appendChild(inputsPanel(config.inputs));
  split.appendChild(roadmapPanel());
  container.appendChild(split);

  if (config.footerNote) {
    container.appendChild(
      el(
        "div",
        { class: "notice info" },
        el("span", { class: "notice-icon" }, iconEl("info", 14)),
        el("span", { text: config.footerNote }),
      ),
    );
  }
}

export function renderAnalytics(container) {
  renderPlaceholder(container, {
    eyebrow: "Analytics",
    title: "Portfolio analytics",
    phase: 2,
    phaseTitle: "Portfolio Analytics",
    desc:
      "Return attribution, exposure decomposition and benchmark-relative analytics will live here.",
    summary:
      "This module is a designed placeholder. No attribution, rolling statistics or exposure metrics are calculated yet — the current dashboard only reports what the book of record contains.",
    capabilities: [
      {
        icon: "activity",
        title: "Return attribution",
        text: "Decompose TWR into contribution by position, asset class and sector.",
      },
      {
        icon: "layers",
        title: "Exposure analysis",
        text: "Gross and net exposure, sector weights, concentration and single-name risk.",
      },
      {
        icon: "chartBar",
        title: "Rolling analytics",
        text: "Rolling returns, volatility and drawdown windows over the snapshot history.",
      },
      {
        icon: "target",
        title: "Benchmark-relative",
        text: "Active return, tracking error and up/down capture versus the selected benchmark.",
      },
      {
        icon: "calendar",
        title: "Period matrix",
        text: "Monthly and annual return tables, plus a contribution bridge across periods.",
      },
      {
        icon: "flask",
        title: "Research hand-off",
        text: "Export clean series to notebooks for modelling without touching the book of record.",
      },
    ],
    inputs: [
      { label: "NAV snapshots", value: "account_snapshots" },
      { label: "Cash flows", value: "cash_flows (statement import)" },
      { label: "Benchmark series", value: "Yahoo / DATABANK" },
      { label: "Instrument metadata", value: "instrument_meta (unpopulated)" },
      { label: "Build target", value: "backend analytics module + notebook" },
    ],
    footerNote:
      "Phase 1 already provides TWR, MWR and a benchmark index on the Overview. Phase 2 adds the decomposition layer on top of that same data.",
  });
}

export function renderRisk(container) {
  const snapshots = state.overview?.snapshot_count;
  renderPlaceholder(container, {
    eyebrow: "Risk",
    title: "Risk management",
    phase: 3,
    phaseTitle: "Risk Management",
    desc:
      "Volatility, drawdown, factor exposure and stress testing will live here once enough history exists.",
    summary:
      `This module is a designed placeholder. No risk statistics are calculated.` +
      (snapshots != null
        ? ` The book currently has ${snapshots} snapshot${snapshots === 1 ? "" : "s"}; most risk measures need a longer daily history.`
        : ""),
    capabilities: [
      {
        icon: "activity",
        title: "Volatility & drawdown",
        text: "Realised volatility, maximum drawdown, recovery time and drawdown tables.",
      },
      {
        icon: "shieldCheck",
        title: "VaR & CVaR",
        text: "Parametric and historical tail-risk estimates at portfolio and position level.",
      },
      {
        icon: "scale",
        title: "Beta & factor risk",
        text: "Market beta, factor exposures and risk contribution by holding.",
      },
      {
        icon: "target",
        title: "Concentration",
        text: "HHI, top-name concentration, sector caps and liquidity flags.",
      },
      {
        icon: "zap",
        title: "Stress scenarios",
        text: "Historical and hypothetical shocks applied to the current book.",
      },
      {
        icon: "layers",
        title: "Correlation matrix",
        text: "Pairwise correlations and clustering across holdings and benchmarks.",
      },
    ],
    inputs: [
      { label: "Daily NAV history", value: "account_snapshots (needs history)" },
      { label: "Position snapshots", value: "positions" },
      { label: "Benchmark series", value: "Yahoo / DATABANK" },
      { label: "Sector / factor data", value: "instrument_meta + research models" },
      { label: "Build target", value: "backend risk module + notebooks" },
    ],
    footerNote:
      "Risk numbers will only appear when the underlying history is long enough. The UI will show data-coverage warnings rather than silently guessing.",
  });
}

export function renderResearch(container) {
  renderPlaceholder(container, {
    eyebrow: "Research",
    title: "Quality compounder research",
    phase: 4,
    phaseTitle: "Quality Compounder Research",
    desc:
      "A structured research workspace for theses, models and evidence — currently filesystem-first.",
    summary:
      "The research workspace already exists in the repository as notebooks, model templates and thesis templates. This in-app surface is a designed placeholder for the future research UI.",
    capabilities: [
      {
        icon: "terminal",
        title: "Notebook workspace",
        text: "Run and link research notebooks against DATABANK and exported portfolio data.",
        tag: "On disk",
      },
      {
        icon: "layers",
        title: "Model registry",
        text: "Versioned valuation and quality models with assumptions and outputs.",
        tag: "Template",
      },
      {
        icon: "research",
        title: "Thesis tracking",
        text: "Written theses, key assumptions, catalysts, risks and review dates.",
        tag: "Template",
      },
      {
        icon: "flask",
        title: "Experiment log",
        text: "Record hypotheses, data used, results and decisions for each experiment.",
      },
      {
        icon: "chartBar",
        title: "Signal backtests",
        text: "Test quality and valuation signals without writing into the portfolio database.",
      },
      {
        icon: "target",
        title: "In-app research UI",
        text: "A future surface to browse notes, models and linked holdings inside Portfolio OS.",
      },
    ],
    inputs: [
      { label: "Notebooks", value: "research/notebooks/" },
      { label: "Models", value: "research/models/" },
      { label: "Theses", value: "research/theses/" },
      { label: "Market data", value: "DATABANK (read-only)" },
      { label: "Build target", value: "research UI + notebook integration" },
    ],
    footerNote:
      "Open the repository's research/README.md and notebooks to work with the existing workspace. Nothing in research/ writes to the portfolio book of record.",
  });
}
