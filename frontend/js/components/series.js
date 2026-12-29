/* ==========================================================================
   Series normalisation shared by SVG charts.
   ========================================================================== */

function toTime(iso) {
  return Date.parse(`${String(iso).slice(0, 10)}T00:00:00Z`);
}

export function cleanSeries(points) {
  if (!Array.isArray(points)) return [];
  return points
    .map((p) => ({ date: p.date, value: Number(p.index ?? p.value) }))
    .filter((p) => p.date && Number.isFinite(p.value) && Number.isFinite(toTime(p.date)))
    .sort((a, b) => toTime(a.date) - toTime(b.date));
}
