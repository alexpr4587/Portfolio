/* ==========================================================================
   Hash router + navigation model
   ========================================================================== */

export const NAV_GROUPS = [
  {
    label: "Monitor",
    items: [
      { id: "overview", label: "Overview", icon: "overview" },
      { id: "portfolio", label: "Portfolio", icon: "portfolio" },
    ],
  },
  {
    label: "Analysis",
    items: [
      { id: "analytics", label: "Analytics", icon: "analytics", badge: "P2" },
      { id: "risk", label: "Risk", icon: "risk", badge: "P3" },
      { id: "research", label: "Research", icon: "research", badge: "P4" },
      { id: "construction", label: "Construction", icon: "layers", badge: "P5" },
      { id: "journal", label: "Journal", icon: "flask", badge: "P6" },
      { id: "quantlab", label: "Quant Lab", icon: "sigma", badge: "Σ" },
    ],
  },
  {
    label: "System",
    items: [
      { id: "data", label: "Data & Integrations", icon: "data" },
      { id: "settings", label: "Settings", icon: "settings" },
    ],
  },
];

export const ROUTES = {
  overview: { title: "Overview" },
  portfolio: { title: "Portfolio" },
  analytics: { title: "Analytics" },
  risk: { title: "Risk" },
  research: { title: "Research" },
  construction: { title: "Construction" },
  journal: { title: "Journal" },
  quantlab: { title: "Quant Lab" },
  data: { title: "Data & Integrations" },
  settings: { title: "Settings" },
};

export function currentRoute() {
  const raw = window.location.hash.replace(/^#\/?/, "").split("?")[0];
  return ROUTES[raw] ? raw : "overview";
}

export function navigate(id) {
  if (!ROUTES[id]) return;
  window.location.hash = `#/${id}`;
}

export function startRouter(onChange) {
  window.addEventListener("hashchange", () => onChange(currentRoute()));
}
