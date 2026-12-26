/* ==========================================================================
   Generic data table with sortable headers
   ========================================================================== */

import { el } from "../dom.js";
import { panel } from "./panel.js";
import { emptyState } from "./status.js";

export function dataTable({
  columns,
  rows,
  sortKey = null,
  sortDir = "desc",
  onSort,
  footer,
  className = "",
  rowClass,
}) {
  const table = el("table", { class: `data ${className}`.trim() });

  const thead = el("thead");
  const headRow = el("tr");
  columns.forEach((col) => {
    const align = col.align === "right" ? "num" : "";
    const sorted = sortKey && col.key === sortKey;
    const th = el("th", {
      class: [align, col.sortable ? "sortable" : "", sorted ? "sorted" : ""]
        .filter(Boolean)
        .join(" "),
      attrs: {
        scope: "col",
        tabindex: col.sortable ? "0" : undefined,
        style: col.width ? `width:${col.width}` : undefined,
        "aria-sort": sorted
          ? sortDir === "asc"
            ? "ascending"
            : "descending"
          : undefined,
      },
      on: col.sortable
        ? {
            click: () => onSort?.(col.key),
            keydown: (event) => {
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                onSort?.(col.key);
              }
            },
          }
        : undefined,
    });
    th.appendChild(el("span", { text: col.label }));
    if (col.sortable) {
      th.appendChild(
        el("span", {
          class: "sort-ind",
          text: sorted ? (sortDir === "asc" ? "▲" : "▼") : "↕",
        }),
      );
    }
    headRow.appendChild(th);
  });
  thead.appendChild(headRow);
  table.appendChild(thead);

  const tbody = el("tbody");
  rows.forEach((row, index) => {
    const tr = el("tr", {
      class: rowClass ? rowClass(row, index) : "",
    });
    columns.forEach((col) => {
      const td = el("td", {
        class: col.align === "right" ? "num" : "",
      });
      let value;
      if (col.render) value = col.render(row, index);
      else value = row[col.key];
      if (value instanceof Node) td.appendChild(value);
      else td.textContent = value === null || value === undefined ? "—" : String(value);
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  });
  table.appendChild(tbody);

  if (footer) {
    const tfoot = el("tfoot");
    if (footer instanceof Node) {
      tfoot.appendChild(footer);
    } else if (Array.isArray(footer)) {
      const tr = el("tr");
      footer.forEach((cell) => {
        tr.appendChild(
          el("td", {
            class: cell.align === "right" ? "num" : "",
            text: cell.text ?? "",
            attrs: cell.colspan ? { colspan: cell.colspan } : undefined,
          }),
        );
      });
      tfoot.appendChild(tr);
    }
    table.appendChild(tfoot);
  }

  return table;
}

export function cellText(value) {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "number") {
    if (Number.isInteger(value)) return String(value);
    return Number(value.toPrecision(6)).toString();
  }
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function autoColumns(rows) {
  const keys = [];
  rows.forEach((row) => {
    Object.keys(row).forEach((key) => {
      if (key !== "index" && !keys.includes(key)) keys.push(key);
    });
  });
  return keys.map((key) => ({
    key,
    label: key,
    align: rows.every(
      (row) => row[key] === null || row[key] === undefined || typeof row[key] === "number",
    )
      ? "right"
      : "left",
    render: (row) => cellText(row[key]),
  }));
}

export function recordsTable({
  title,
  sub,
  rows,
  columns = null,
  maxRows = 12,
  footer,
  emptyText = "No rows.",
}) {
  if (!rows || !rows.length) {
    return panel({
      title,
      sub,
      body: emptyState({ icon: "inbox", title: "Nothing to show", text: emptyText }),
    });
  }
  const trimmed = rows.slice(0, maxRows);
  return panel({
    title,
    sub,
    flush: true,
    body: el(
      "div",
      { class: "table-wrap" },
      dataTable({ columns: columns || autoColumns(trimmed), rows: trimmed }),
    ),
    foot:
      rows.length > maxRows
        ? `Showing ${maxRows} of ${rows.length} rows.`
        : footer,
  });
}

export function kvTable({ title, sub, entries, footer }) {
  const rows = Object.entries(entries || {}).map(([key, value]) => ({ key, value }));
  return recordsTable({
    title,
    sub,
    rows,
    columns: [
      { key: "key", label: "Metric" },
      {
        key: "value",
        label: "Value",
        align: "right",
        render: (row) => cellText(row.value),
      },
    ],
    footer,
  });
}
