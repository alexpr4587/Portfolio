/* ==========================================================================
   Exposure rows: label + weight bar + percentage.
   ========================================================================== */

import { el } from "../dom.js";
import { pct } from "../format.js";

export function exposureBlock(title, rows, emptyText) {
  if (!rows || !rows.length) {
    return el(
      "div",
      { class: "exposure-block" },
      el("div", { class: "exposure-title", text: title }),
      el("div", { class: "muted small", text: emptyText || "No data." }),
    );
  }
  return el(
    "div",
    { class: "exposure-block" },
    el("div", { class: "exposure-title", text: title }),
    rows.map((row) =>
      el(
        "div",
        { class: "exposure-row" },
        el("span", { class: "exposure-label", text: row.label, title: row.label }),
        el(
          "div",
          { class: "weight-bar" },
          el("span", { style: { width: `${Math.min(100, row.weight * 100)}%` } }),
        ),
        el("span", { class: "exposure-val", text: pct(row.weight, { decimals: 1 }) }),
      ),
    ),
  );
}
