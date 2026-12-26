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
    // force: Refresh must issue fresh requests, aborting any in-flight
    // load for the same slice instead of awaiting a stale promise.
    await Promise.allSettled([
      loadTopbar({ force: true }),
      loadRoute(route, { force: true }),
    ]);
    const failed = Object.values(state.errors).filter(Boolean);
    if (!silent) {
      if (failed.length) toast(`Refresh finished with errors: ${failed[0]}`, "err", 5000);
      else toast("Data refreshed", "ok", 1800);
    }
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
    await Promise.allSettled([
      loadTopbar({ force: true }),
      loadRoute(state.route, { force: true }),
    ]);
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
      Promise.allSettled([
        loadTopbar({ force: true }),
        loadRoute(state.route, { force: true }),
      ]);
    },
  });
}
