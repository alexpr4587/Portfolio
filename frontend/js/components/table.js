/* ==========================================================================
   Generic data table with sortable headers
   ========================================================================== */

import { el } from "../dom.js";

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
