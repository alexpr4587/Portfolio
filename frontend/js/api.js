/* ==========================================================================
   API client. Thin wrapper with consistent error handling.
   ========================================================================== */

export class ApiError extends Error {
  constructor(message, status = 0, detail = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function parseBody(res) {
  const type = res.headers.get("content-type") || "";
  if (type.includes("application/json")) {
    try {
      return await res.json();
    } catch {
      return null;
    }
  }
  return await res.text();
}

export const DEFAULT_TIMEOUT_MS = 60_000;

async function request(path, options = {}) {
  const { timeoutMs = DEFAULT_TIMEOUT_MS, signal, ...fetchOptions } = options;
  // Every request is bounded: a hung loader must surface an error state,
  // never an endless skeleton. An externally supplied signal (force
  // refresh aborting a superseded load) takes precedence when it fires.
  const controller = new AbortController();
  const timer = timeoutMs > 0 ? setTimeout(() => controller.abort(), timeoutMs) : null;
  const onExternalAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) controller.abort();
    else signal.addEventListener("abort", onExternalAbort, { once: true });
  }
  let res;
  try {
    res = await fetch(path, { ...fetchOptions, signal: controller.signal });
  } catch (err) {
    if (signal?.aborted) {
      throw new ApiError("Request superseded by a newer load.", 0, "aborted");
    }
    if (controller.signal.aborted) {
      throw new ApiError(
        `Request timed out after ${Math.round(timeoutMs / 1000)}s. Press Refresh to retry.`,
        0,
        "timeout",
      );
    }
    throw new ApiError(
      "Cannot reach Portfolio OS. Check the local service.",
      0,
      err?.message || String(err),
    );
  } finally {
    if (timer) clearTimeout(timer);
    if (signal) signal.removeEventListener("abort", onExternalAbort);
  }
  const body = await parseBody(res);
  if (!res.ok) {
    const detail =
      body && typeof body === "object" ? body.detail ?? body.message : body;
    throw new ApiError(
      detail || `Request failed (${res.status})`,
      res.status,
      detail,
    );
  }
  return body;
}

export function get(path, { signal, timeoutMs } = {}) {
  return request(path, {
    headers: { Accept: "application/json" },
    signal,
    timeoutMs,
  });
}

export function post(path, body, { signal, timeoutMs = 120_000 } = {}) {
  return request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
    timeoutMs,
  });
}

export function del(path) {
  return request(path, { method: "DELETE", headers: { Accept: "application/json" } });
}

export function postForm(path, formData) {
  return request(path, {
    method: "POST",
    headers: { Accept: "application/json" },
    body: formData,
  });
}

export function downloadUrl(dataset) {
  return `/api/export/${encodeURIComponent(dataset)}.csv`;
}
