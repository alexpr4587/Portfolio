/* ==========================================================================
   Status, empty, loading and error states
   ========================================================================== */

import { el } from "../dom.js";
import { iconEl } from "../icons.js";

export function dot(kind = "idle") {
  const map = { ok: "dot-ok", warn: "dot-warn", err: "dot-err", idle: "dot-idle" };
  return el("span", { class: `dot ${map[kind] || map.idle}`, attrs: { "aria-hidden": "true" } });
}

export function statusPill(text, kind = "") {
  return el("span", { class: `status-pill ${kind}`.trim(), text });
}

export function statusLine(kind, text, detail) {
  const node = el(
    "span",
    { class: "status-line" },
    dot(kind),
    el("strong", { text }),
  );
  if (detail) node.appendChild(el("span", { class: "muted", text: detail }));
  return node;
}

export function notice(text, kind = "info", iconName) {
  const icon = iconName || (kind === "warn" || kind === "err" ? "alert" : "info");
  return el(
    "div",
    { class: `notice ${kind}`.trim() },
    el("span", { class: "notice-icon" }, iconEl(icon, 14)),
    el("span", { text }),
  );
}

export function noticeStack(items) {
  return el(
    "div",
    { class: "notice-stack" },
    items.filter(Boolean).map((item) => (item instanceof Node ? item : notice(item))),
  );
}

export function emptyState({ icon = "inbox", title, text, actions }) {
  return el(
    "div",
    { class: "empty" },
    el("div", { class: "empty-icon" }, iconEl(icon, 17)),
    el("div", { class: "empty-title", text: title }),
    text ? el("div", { class: "empty-text", text }) : null,
    actions && actions.length
      ? el("div", { class: "empty-actions" }, actions)
      : null,
  );
}

export function errorState({ title = "Could not load data", text, retry }) {
  const actions = [];
  if (retry) {
    actions.push(
      el(
        "button",
        { class: "btn btn-sm", type: "button", on: { click: retry } },
        iconEl("refresh", 13),
        "Retry",
      ),
    );
  }
  return el(
    "div",
    { class: "panel error-state" },
    emptyState({
      icon: "alert",
      title,
      text: text || "The backend did not return a usable response.",
      actions,
    }),
  );
}

export function loadingBlock(lines = 3) {
  const widths = ["w-80", "w-60", "w-40"];
  return el(
    "div",
    { class: "loading", attrs: { "aria-busy": "true", "aria-label": "Loading" } },
    Array.from({ length: lines }, (_, i) =>
      el("div", { class: `skel ${widths[i % widths.length]}` }),
    ),
  );
}

export function kvList(rows) {
  const dl = el("dl", { class: "kv" });
  rows.forEach(([key, value]) => {
    dl.appendChild(el("dt", { text: key }));
    dl.appendChild(
      value instanceof Node
        ? el("dd", {}, value)
        : el("dd", { text: value ?? "—" }),
    );
  });
  return dl;
}
