/* ==========================================================================
   Formatting helpers. All money/percent output is tabular-numeral friendly.
   ========================================================================== */

const moneyCache = new Map();

function moneyFormatter(currency, decimals) {
  const key = `${currency}:${decimals}`;
  if (moneyCache.has(key)) return moneyCache.get(key);
  let fmt;
  try {
    fmt = new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: currency || "USD",
      currencyDisplay: "narrowSymbol",
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    });
  } catch {
    fmt = new Intl.NumberFormat("en-US", {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    });
  }
  moneyCache.set(key, fmt);
  return fmt;
}

export function isNum(value) {
  return value !== null && value !== undefined && value !== "" && !Number.isNaN(Number(value));
}

export function money(value, currency = "USD", opts = {}) {
  if (!isNum(value)) return "—";
  const decimals = opts.decimals ?? 2;
  const fmt = moneyFormatter(currency, decimals);
  const text = fmt.format(Number(value));
  if (opts.sign && Number(value) > 0) return `+${text}`;
  return text;
}

export function number(value, decimals = 0) {
  if (!isNum(value)) return "—";
  return new Intl.NumberFormat("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(Number(value));
}

export function qty(value) {
  if (!isNum(value)) return "—";
  const n = Number(value);
  const abs = Math.abs(n);
  const decimals = abs >= 1000 ? 0 : abs >= 1 ? 2 : 4;
  return new Intl.NumberFormat("en-US", {
    minimumFractionDigits: 0,
    maximumFractionDigits: decimals,
  }).format(n);
}

export function pct(value, opts = {}) {
  if (!isNum(value)) return "—";
  const fraction = opts.fraction !== false;
  const n = fraction ? Number(value) * 100 : Number(value);
  const decimals = opts.decimals ?? 2;
  const text = `${n.toFixed(decimals)}%`;
  if (opts.sign && n > 0) return `+${text}`;
  return text;
}

export function compact(value) {
  if (!isNum(value)) return "—";
  const n = Number(value);
  if (Math.abs(n) >= 1_000_000_000) return `${(n / 1_000_000_000).toFixed(2)}B`;
  if (Math.abs(n) >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
  if (Math.abs(n) >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return number(n, 0);
}

export function date(iso) {
  if (!iso) return "—";
  return String(iso).slice(0, 10);
}

export function dateShort(iso) {
  if (!iso) return "—";
  const d = new Date(`${String(iso).slice(0, 10)}T00:00:00`);
  if (Number.isNaN(d.getTime())) return String(iso).slice(0, 10);
  return new Intl.DateTimeFormat("en-GB", {
    day: "2-digit",
    month: "short",
  }).format(d);
}

export function dateLong(iso) {
  if (!iso) return "—";
  const d = new Date(`${String(iso).slice(0, 10)}T00:00:00`);
  if (Number.isNaN(d.getTime())) return String(iso).slice(0, 10);
  return new Intl.DateTimeFormat("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  }).format(d);
}

export function dateTime(iso) {
  if (!iso) return "—";
  const raw = String(iso).replace("T", " ");
  return raw.slice(0, 16);
}

export function relative(iso) {
  if (!iso) return "never";
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return dateTime(iso);
  const diff = Date.now() - then;
  if (diff < 0) return "just now";
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 30) return `${days}d ago`;
  return dateTime(iso).slice(0, 10);
}

export function tone(value) {
  if (!isNum(value)) return "flat";
  const n = Number(value);
  if (n > 0) return "pos";
  if (n < 0) return "neg";
  return "flat";
}

export function titleCase(value) {
  if (!value) return "";
  return String(value)
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase());
}

export function assetLabel(assetClass, secType) {
  const cls = (assetClass || "").toLowerCase();
  if (cls === "stock") return "Stock";
  if (cls === "etf") return "ETF";
  if (cls === "option") return "Option";
  if (cls === "future") return "Future";
  if (cls === "cash") return "Cash";
  return titleCase(secType || assetClass || "—");
}

export function plural(count, singular, pluralWord) {
  return `${number(count)} ${Number(count) === 1 ? singular : pluralWord || `${singular}s`}`;
}

export function truncate(value, max = 40) {
  if (!value) return "";
  const s = String(value);
  return s.length > max ? `${s.slice(0, max - 1)}…` : s;
}

export function syncKind(status) {
  if (!status) return "idle";
  const value = String(status).toLowerCase();
  if (value === "ok" || value === "success" || value === "completed") return "ok";
  if (value === "error" || value === "failed") return "err";
  return "warn";
}

export function syncLabel(status) {
  if (!status) return "Not synced";
  const value = String(status).toLowerCase();
  if (value === "ok" || value === "success" || value === "completed") return "Synced";
  if (value === "error" || value === "failed") return "Error";
  if (value === "running") return "Running";
  return titleCase(status);
}
