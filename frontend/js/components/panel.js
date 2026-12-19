/* ==========================================================================
   Layout primitives: page header, panel, metric tiles
   ========================================================================== */

import { el } from "../dom.js";

export function pageHead({ eyebrow, title, desc, actions }) {
  const head = el("div", { class: "page-head" });
  const main = el(
    "div",
    { class: "page-head-main" },
    eyebrow ? el("div", { class: "eyebrow", text: eyebrow }) : null,
    el("h1", { text: title }),
    desc ? el("p", { class: "page-desc", text: desc }) : null,
  );
  head.appendChild(main);
  if (actions && actions.length) {
    head.appendChild(el("div", { class: "page-actions" }, actions));
  }
  return head;
}

export function panel({
  title,
  sub,
  tools,
  body,
  foot,
  flush = false,
  className = "",
  bodyClass = "",
}) {
  const node = el("section", { class: `panel ${className}`.trim() });
  if (title || sub || tools) {
    const head = el("div", { class: "panel-head" });
    head.appendChild(
      el(
        "div",
        { class: "panel-head-left" },
        title ? el("div", { class: "panel-title", text: title }) : null,
        sub ? el("div", { class: "panel-sub", text: sub }) : null,
      ),
    );
    if (tools && tools.length) {
      head.appendChild(el("div", { class: "panel-tools" }, tools));
    }
    node.appendChild(head);
  }
  const bodyNode = el("div", {
    class: `panel-body ${flush ? "flush" : ""} ${bodyClass}`.trim(),
  });
  if (body) {
    if (Array.isArray(body)) body.forEach((b) => b && bodyNode.appendChild(b));
    else bodyNode.appendChild(body);
  }
  node.appendChild(bodyNode);
  if (foot) {
    node.appendChild(
      typeof foot === "string"
        ? el("div", { class: "panel-foot", text: foot })
        : el("div", { class: "panel-foot" }, foot),
    );
  }
  return node;
}

export function metric({ label, value, sub, delta, tone = "", chip, title }) {
  const labelRow = el("div", { class: "metric-label" });
  labelRow.appendChild(el("span", { text: label }));
  if (chip) labelRow.appendChild(chip);
  const valueNode = el("div", {
    class: `metric-value ${tone}`.trim(),
    text: value,
    title: title || String(value),
  });
  const children = [labelRow, valueNode];
  if (delta != null) {
    const deltaKids = [el("span", { text: delta.text })];
    if (delta.dot) deltaKids.unshift(el("span", { class: "delta-dot" }));
    children.push(
      el("div", {
        class: `metric-delta ${delta.tone || "flat"}`.trim(),
      }, ...deltaKids)
    );
  }
  if (sub) children.push(el("div", { class: "metric-sub", text: sub, title: sub }));
  const node = el("div", { class: "metric" }, ...children);
  return node;
}

export function metricGrid(items, className = "") {
  return el(
    "div",
    { class: `metric-grid ${className}`.trim() },
    items.map((item) => (item instanceof Node ? item : metric(item))),
  );
}
