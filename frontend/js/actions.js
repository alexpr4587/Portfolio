/* ==========================================================================
   Shared user actions used by the topbar and page headers.
   ========================================================================== */

import { loadRoute, loadTopbar, syncNow } from "./data.js";
import { mutate, state } from "./store.js";
import { openImportModal } from "./components/modal.js";
import { toast } from "./components/toast.js";

export async function refresh(route = state.route, { silent = false } = {}) {
  if (state.refreshing) return;
  mutate((s) => {
    s.refreshing = true;
  });
  try {
    await Promise.allSettled([loadTopbar(), loadRoute(route)]);
    if (!silent) toast("Data refreshed", "ok", 1800);
  } finally {
    mutate((s) => {
      s.refreshing = false;
    });
  }
}

export async function runSync() {
  if (state.syncing) return;
  mutate((s) => {
    s.syncing = true;
  });
  try {
    const result = await syncNow();
    const count = result?.positions_count ?? result?.positions ?? 0;
    toast(`IBKR sync complete · ${count} positions`, "ok");
    await Promise.allSettled([loadTopbar(), loadRoute(state.route)]);
  } catch (err) {
    toast(err?.message || "IBKR sync failed", "err", 7000);
  } finally {
    mutate((s) => {
      s.syncing = false;
    });
  }
}

export function openImport() {
  openImportModal({
    onComplete: () => {
      Promise.allSettled([loadTopbar(), loadRoute(state.route)]);
    },
  });
}
