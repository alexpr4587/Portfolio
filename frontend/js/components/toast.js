/* ==========================================================================
   Transient notifications
   ========================================================================== */

import { el } from "../dom.js";
import { iconEl } from "../icons.js";

let stack = null;

function ensureStack() {
  if (stack && stack.isConnected) return stack;
  stack = el("div", {
    class: "toast-stack",
    attrs: { role: "status", "aria-live": "polite" },
  });
  document.body.appendChild(stack);
  return stack;
}

export function toast(message, kind = "info", timeout = 4400) {
  const icons = { ok: "check", err: "alert", info: "info" };
  const node = el(
    "div",
    { class: `toast ${kind}`.trim(), attrs: { role: "status" } },
    el("span", { class: "toast-icon" }, iconEl(icons[kind] || "info", 14)),
    el("span", { text: message }),
  );
  const remove = () => node.remove();
  node.addEventListener("click", remove);
  ensureStack().appendChild(node);
  if (timeout > 0) window.setTimeout(remove, timeout);
  return node;
}
