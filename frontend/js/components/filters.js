/* ==========================================================================
   Filter controls
   ========================================================================== */

import { el } from "../dom.js";
import { iconEl } from "../icons.js";

export function searchBox({ placeholder = "Search", value = "", onInput }) {
  const input = el("input", {
    class: "input",
    type: "search",
    placeholder,
    value,
    attrs: { "aria-label": placeholder },
    on: {
      input: (event) => onInput?.(event.target.value),
    },
  });
  return el(
    "div",
    { class: "search-field" },
    iconEl("search", 14),
    input,
  );
}

export function segmented({ options, value, onChange, ariaLabel }) {
  const node = el("div", {
    class: "segmented",
    attrs: { role: "group", "aria-label": ariaLabel || "Options" },
  });
  options.forEach((opt) => {
    const active = String(opt.value) === String(value);
    node.appendChild(
      el("button", {
        type: "button",
        class: active ? "active" : "",
        text: opt.label,
        attrs: { "aria-pressed": active ? "true" : "false" },
        on: { click: () => onChange?.(opt.value) },
      }),
    );
  });
  return node;
}

export function selectControl({ options, value, onChange, ariaLabel }) {
  const select = el("select", {
    class: "select",
    attrs: { "aria-label": ariaLabel || "Select" },
    on: { change: (event) => onChange?.(event.target.value) },
  });
  options.forEach((opt) => {
    select.appendChild(
      el("option", {
        value: opt.value,
        text: opt.label,
        selected: String(opt.value) === String(value),
      }),
    );
  });
  return select;
}
