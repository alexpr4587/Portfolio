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

async function request(path, options = {}) {
  let res;
  try {
    res = await fetch(path, options);
  } catch (err) {
    throw new ApiError(
      "Cannot reach Portfolio OS. Check the local service.",
      0,
      err?.message || String(err),
    );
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

export function get(path) {
  return request(path, { headers: { Accept: "application/json" } });
}

export function post(path, body) {
  return request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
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
