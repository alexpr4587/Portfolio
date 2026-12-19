/* ==========================================================================
   Tiny DOM builder. No framework, no innerHTML for user data.
   ========================================================================== */

const SVG_NS = "http://www.w3.org/2000/svg";

function append(node, child) {
  if (child === null || child === undefined || child === false) return;
  if (Array.isArray(child)) {
    child.forEach((c) => append(node, c));
    return;
  }
  if (child instanceof Node) {
    node.appendChild(child);
    return;
  }
  node.appendChild(document.createTextNode(String(child)));
}

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  applyProps(node, props);
  children.forEach((c) => append(node, c));
  return node;
}

export function s(tag, props = {}, ...children) {
  const node = document.createElementNS(SVG_NS, tag);
  applyProps(node, props, true);
  children.forEach((c) => append(node, c));
  return node;
}

function applyProps(node, props, isSvg = false) {
  if (!props || typeof props !== "object") return;
  for (const [key, value] of Object.entries(props)) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class" || key === "className") {
      node.setAttribute("class", value);
    } else if (key === "text") {
      node.textContent = value;
    } else if (key === "html") {
      node.innerHTML = value;
    } else if (key === "attrs") {
      for (const [a, v] of Object.entries(value)) {
        if (v !== null && v !== undefined && v !== false) {
          node.setAttribute(a, v === true ? "" : v);
        }
      }
    } else if (key === "dataset") {
      for (const [d, v] of Object.entries(value)) {
        if (v !== null && v !== undefined) node.dataset[d] = v;
      }
    } else if (key === "style" && typeof value === "object") {
      Object.assign(node.style, value);
    } else if (key === "on" && typeof value === "object") {
      for (const [event, handler] of Object.entries(value)) {
        if (typeof handler === "function") node.addEventListener(event, handler);
      }
    } else if (!isSvg && key in node) {
      node[key] = value;
    } else {
      node.setAttribute(key, value === true ? "" : value);
    }
  }
}

export function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
  return node;
}

export function replace(node, ...children) {
  clear(node);
  children.forEach((c) => append(node, c));
  return node;
}

export function frag(...children) {
  const f = document.createDocumentFragment();
  children.forEach((c) => append(f, c));
  return f;
}

export function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function qs(selector, root = document) {
  return root.querySelector(selector);
}

export function qsa(selector, root = document) {
  return Array.from(root.querySelectorAll(selector));
}
