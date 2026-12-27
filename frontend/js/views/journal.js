/* ==========================================================================
   Journal (Phase 6) — advanced research diagnostics + written journal entries.
   ========================================================================== */

import { refresh } from "../actions.js";
import { metric, metricGrid, pageHead, panel } from "../components/panel.js";
import { recordsTable } from "../components/table.js";
import {
  emptyState,
  errorState,
  noticeStack,
} from "../components/status.js";
import { searchBox } from "../components/filters.js";
import { toast } from "../components/toast.js";
import { createJournalEntry, deleteJournalEntry, loadJournal } from "../data.js";
import { el } from "../dom.js";
import { date, number, pct } from "../format.js";
import { state } from "../store.js";
import {
  clusterPanel,
  clusterStabilityPanel,
  hmmPanel,
  mahalanobisPanel,
  regimePanel,
} from "./quantlab.js";

function pcaPanel(data) {
  const pca = data?.pca;
  if (!pca) return null;
  return recordsPanel({
    title: "PCA variance explained",
    sub: `Effective rank ${number(pca.effective_rank, 2)} · ${number(pca.n_components_80pct)} components for 80%`,
    rows: pca.components,
    columns: [
      { key: "component", label: "Component" },
      { key: "eigenvalue", label: "Eigenvalue", align: "right", render: (r) => number(r.eigenvalue, 3) },
      { key: "variance_explained", label: "EVR", align: "right", render: (r) => pct(r.variance_explained) },
      { key: "cumulative", label: "Cumulative", align: "right", render: (r) => pct(r.cumulative) },
    ],
  });
}

function recordsPanel(config) {
  return recordsTable({ ...config, maxRows: 8 });
}

function regimesPanel(data) {
  const regimes = data?.regimes;
  if (!regimes?.available) {
    return panel({
      title: "Regimes",
      sub: "Two-state Gaussian mixture on equal-weight book returns",
      body: emptyState({
        icon: "activity",
        title: "Regime detection needs history",
        text: regimes?.reason || "Not enough aligned returns yet.",
      }),
    });
  }
  return recordsTable({
    title: "Regimes",
    sub: `Current regime: ${regimes.current_regime} (${pct(regimes.current_probability, { decimals: 0 })} posterior)`,
    rows: regimes.states,
    columns: [
      { key: "regime", label: "Regime" },
      { key: "vol_annual", label: "Vol (ann.)", align: "right", render: (r) => pct(r.vol_annual) },
      { key: "mean_daily", label: "Mean (daily)", align: "right", render: (r) => pct(r.mean_daily, { sign: true, decimals: 3 }) },
      { key: "weight", label: "Share", align: "right", render: (r) => pct(r.weight, { decimals: 1 }) },
      { key: "days", label: "Days", align: "right", render: (r) => number(r.days, 0) },
    ],
  });
}

function clustersPanel(data) {
  const clusters = data?.clusters || [];
  if (!clusters.length) {
    return panel({
      title: "Clusters",
      sub: "Single-linkage correlation clusters",
      body: emptyState({
        icon: "layers",
        title: "No clusters yet",
        text: "They appear once returns are aligned across holdings.",
      }),
    });
  }
  const list = el("div", { class: "cluster-list" });
  clusters.forEach((cluster) => {
    list.appendChild(
      el(
        "div",
        { class: "cluster-row" },
        el("span", { class: "chip", text: `Cluster ${cluster.cluster}` }),
        el("span", { text: cluster.members.join(" · ") }),
      ),
    );
  });
  return panel({
    title: "Clusters",
    sub: "Single-linkage correlation clusters",
    body: list,
  });
}

function factorPanel(data) {
  const factor = data?.factor || {};
  return recordsTable({
    title: `Factor beta vs ${factor.benchmark || data?.benchmark || "SPY"}`,
    sub: "Equal-weight book basket regressed on the benchmark",
    rows: [
      factor.available
        ? {
            metric: "Beta",
            value: number(factor.beta, 3),
          }
        : { metric: "Status", value: "Unavailable" },
      factor.available
        ? { metric: "R²", value: number(factor.r2, 3) }
        : { metric: "Reason", value: factor.reason || "No overlapping benchmark data." },
      factor.available ? { metric: "Alpha (ann.)", value: pct(factor.alpha_annual, { sign: true }) } : null,
      factor.available ? { metric: "Observations", value: number(factor.n_obs) } : null,
    ].filter(Boolean),
    columns: [
      { key: "metric", label: "Metric" },
      { key: "value", label: "Value", align: "right" },
    ],
    maxRows: 6,
  });
}

function entryForm() {
  const today = new Date().toISOString().slice(0, 10);
  const fields = {};

  const dateInput = el("input", { class: "input", type: "date", value: today });
  fields.entry_date = dateInput;
  const titleInput = el("input", { class: "input", type: "text", placeholder: "What happened / what did you decide?" });
  fields.title = titleInput;
  const bodyInput = el("textarea", { class: "input", rows: 4, placeholder: "Reasoning, evidence, what would change your mind…" });
  fields.body = bodyInput;
  const tagsInput = el("input", { class: "input", type: "text", placeholder: "tags, comma separated" });
  fields.tags = tagsInput;
  const symbolsInput = el("input", { class: "input", type: "text", placeholder: "symbols, comma separated" });
  fields.symbols = symbolsInput;

  const submit = el(
    "button",
    {
      class: "btn btn-primary btn-sm",
      type: "button",
      on: {
        click: async () => {
          const payload = {
            entry_date: fields.entry_date.value,
            title: fields.title.value.trim(),
            body: fields.body.value,
            tags: fields.tags.value,
            symbols: fields.symbols.value,
          };
          if (!payload.title) {
            toast("A journal title is required", "err", 3000);
            return;
          }
          try {
            await createJournalEntry(payload);
            fields.title.value = "";
            fields.body.value = "";
            fields.tags.value = "";
            fields.symbols.value = "";
            // force: never reuse a load that started before the POST.
            await loadJournal({ force: true });
            toast("Journal entry saved", "ok", 2000);
          } catch (err) {
            toast(err?.message || "Could not save the entry", "err", 5000);
          }
        },
      },
    },
    "Save entry",
  );

  return panel({
    title: "New entry",
    sub: "Written by you, stored in the book of record",
    body: el(
      "div",
      { class: "journal-form" },
      el("div", { class: "journal-form-row" }, el("div", { class: "field" }, el("label", { text: "Date" }), dateInput), el("div", { class: "field" }, el("label", { text: "Tags" }), tagsInput), el("div", { class: "field" }, el("label", { text: "Symbols" }), symbolsInput)),
      el("div", { class: "field" }, el("label", { text: "Title" }), titleInput),
      el("div", { class: "field" }, el("label", { text: "Notes" }), bodyInput),
      el("div", { class: "journal-form-actions" }, submit),
    ),
  });
}

function entriesPanel(entries = []) {
  if (!entries.length) {
    return panel({
      title: "Entries",
      sub: "Your journal",
      body: emptyState({
        icon: "research",
        title: "No entries yet",
        text: "Write the first one above: a decision, a thesis, or what you learned.",
      }),
    });
  }
  const list = el("div", { class: "journal-list" });
  entries.forEach((entry) => {
    list.appendChild(
      el(
        "article",
        { class: "journal-entry" },
        el(
          "div",
          { class: "journal-entry-head" },
          el("span", { class: "journal-date mono", text: date(entry.entry_date) }),
          el("strong", { text: entry.title }),
          el(
            "span",
            { class: "journal-entry-tags" },
            (entry.symbols || "")
              .split(",")
              .filter(Boolean)
              .map((symbol) => el("span", { class: "chip", text: symbol.trim() })),
            (entry.tags || "")
              .split(",")
              .filter(Boolean)
              .map((tag) => el("span", { class: "chip chip-flat", text: tag.trim() })),
          ),
          el(
            "button",
            {
              class: "btn btn-ghost btn-icon",
              type: "button",
              attrs: { "aria-label": "Delete entry", title: "Delete entry" },
              on: {
                click: async () => {
                  try {
                    await deleteJournalEntry(entry.id);
                    await loadJournal({ force: true });
                    toast("Entry deleted", "ok", 1800);
                  } catch (err) {
                    toast(err?.message || "Could not delete the entry", "err", 4000);
                  }
                },
              },
            },
            "×",
          ),
        ),
        entry.body ? el("p", { class: "journal-body", text: entry.body }) : null,
      ),
    );
  });
  const noMatch = emptyState({
    icon: "search",
    title: "No matching entries",
    text: "No journal entry matches the current search.",
  });
  noMatch.style.display = "none";
  const search = searchBox({
    placeholder: "Search title, notes, tags or symbols",
    value: "",
    onInput: (value) => {
      const term = value.trim().toLowerCase();
      let visible = 0;
      list.querySelectorAll(".journal-entry").forEach((node) => {
        const match = !term || node.textContent.toLowerCase().includes(term);
        node.style.display = match ? "" : "none";
        if (match) visible += 1;
      });
      noMatch.style.display = visible ? "none" : "";
    },
  });
  return panel({
    title: "Entries",
    sub: `${entries.length} recorded`,
    tools: [search],
    body: el("div", {}, list, noMatch),
    flush: true,
  });
}

export function renderJournal(container) {
  const data = state.advanced;
  const entries = state.journal?.entries || [];

  container.appendChild(
    pageHead({
      eyebrow: "Journal",
      title: "Investment journal",
      desc:
        "Advanced research diagnostics on the book (factor structure, regimes, clusters) plus the written decision log.",
      actions: [
        el("span", {
          class: "chip",
          text: data?.as_of ? `As of ${data.as_of}` : "No snapshot",
        }),
        el(
          "button",
          { class: "btn btn-sm", type: "button", on: { click: () => refresh("journal") } },
          "Refresh",
        ),
      ],
    }),
  );

  container.appendChild(entryForm());
  if (state.errors.journal) {
    container.appendChild(
      errorState({
        title: "Journal entries unavailable",
        text: state.errors.journal,
        retry: () => loadJournal({ force: true }),
      }),
    );
  }
  container.appendChild(entriesPanel(entries));

  if (state.errors.advanced && !data) {
    container.appendChild(
      errorState({
        title: "Advanced research unavailable",
        text: state.errors.advanced,
        retry: () => refresh("journal"),
      }),
    );
    return;
  }
  if (!data) {
    if (state.loading.advanced) {
      // Explicit text card instead of grey bars below the entries list:
      // the diagnostics slice is computing and lands a few seconds later.
      container.appendChild(
        panel({
          title: "Advanced diagnostics",
          sub: "Factor structure, regimes and clusters on the book",
          body: emptyState({
            icon: "flask",
            title: "Diagnostics computing…",
            text: "PCA, regimes and clusters are being calculated on the book. Your journal entries above are unaffected.",
          }),
        }),
      );
    }
    else
      container.appendChild(
        emptyState({
          icon: "flask",
          title: "Advanced diagnostics not loaded",
          text:
            state.errors.advanced ||
            "Journal entries above still save and list normally. Press Refresh to load the diagnostics.",
          actions: [
            el(
              "button",
              { class: "btn btn-sm", type: "button", on: { click: () => refresh("journal") } },
              "Refresh",
            ),
          ],
        }),
      );
    return;
  }
  if (!data.has_data) {
    container.appendChild(
      emptyState({
        icon: "flask",
        title: "No book yet",
        text: data.message || "Press Sync to pull the IBKR book.",
      }),
    );
    return;
  }

  container.appendChild(
    metricGrid([
      metric({
        label: "Observations",
        value: number(data.observations),
        sub: `${(data.symbols || []).length} symbols with history`,
      }),
      metric({
        label: "PC1 variance",
        value: pct(data.pca?.components?.[0]?.variance_explained),
        sub: data.pca ? `Effective rank ${number(data.pca.effective_rank, 2)}` : "PCA unavailable",
      }),
      metric({
        label: "Current regime",
        value: data.regimes?.current_regime || "—",
        sub: data.regimes?.available
          ? `${pct(data.regimes.current_probability, { decimals: 0 })} posterior`
          : data.regimes?.reason || "Unavailable",
      }),
      metric({
        label: "Clusters",
        value: number((data.clusters || []).length),
        sub: (data.clusters || []).map((c) => c.members.length).join(" / ") || "None",
      }),
    ], "cols-4"),
  );

  const grid = el("div", { class: "grid split-main" });
  const pca = pcaPanel(data);
  if (pca) grid.appendChild(pca);
  grid.appendChild(regimesPanel(data));
  container.appendChild(grid);

  const lower = el("div", { class: "grid split-main" });
  lower.appendChild(clustersPanel(data));
  lower.appendChild(factorPanel(data));
  container.appendChild(lower);

  const quantGrid = el("div", { class: "grid split-main" });
  quantGrid.appendChild(hmmPanel());
  quantGrid.appendChild(regimePanel());
  container.appendChild(quantGrid);

  const quantGrid2 = el("div", { class: "grid split-main" });
  quantGrid2.appendChild(clusterPanel());
  quantGrid2.appendChild(clusterStabilityPanel());
  container.appendChild(quantGrid2);

  container.appendChild(mahalanobisPanel());

  if (data.message || data.excluded?.length) {
    const notes = [...(data.message ? [data.message] : [])];
    if (data.excluded?.length) notes.push(`Excluded (no history): ${data.excluded.join(", ")}`);
    container.appendChild(noticeStack(notes));
  }
}
