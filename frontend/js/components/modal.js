/* ==========================================================================
   Statement import modal
   ========================================================================== */

import { importStatement } from "../data.js";
import { el } from "../dom.js";
import { iconEl } from "../icons.js";
import { notice } from "./status.js";
import { toast } from "./toast.js";

let closeActive = null;

export function openImportModal({ onComplete } = {}) {
  if (closeActive) closeActive();

  let file = null;
  let busy = false;

  const overlay = el("div", {
    class: "modal-overlay",
    attrs: {
      role: "dialog",
      "aria-modal": "true",
      "aria-label": "Import IBKR Activity Statement",
    },
  });
  const modal = el("div", { class: "modal" });

  const close = () => {
    overlay.remove();
    document.removeEventListener("keydown", onKey);
    closeActive = null;
  };
  const onKey = (event) => {
    if (event.key === "Escape") close();
  };

  const head = el(
    "div",
    { class: "modal-head" },
    el("div", { class: "modal-title", text: "Import IBKR Activity Statement" }),
    el(
      "button",
      {
        class: "btn btn-ghost btn-icon",
        type: "button",
        attrs: { "aria-label": "Close" },
        on: { click: close },
      },
      iconEl("x", 15),
    ),
  );

  const fileInput = el("input", {
    type: "file",
    accept: ".csv,text/csv",
    on: {
      change: (event) => {
        if (event.target.files && event.target.files[0]) setFile(event.target.files[0]);
      },
    },
  });

  const fileName = el("div", {
    class: "dz-hint",
    text: "CSV Activity Statement · max 25 MB",
  });

  const dropzone = el(
    "div",
    {
      class: "dropzone",
      attrs: { role: "button", tabindex: "0" },
      on: {
        click: () => fileInput.click(),
        keydown: (event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            fileInput.click();
          }
        },
        dragover: (event) => {
          event.preventDefault();
          dropzone.classList.add("dragging");
        },
        dragleave: () => dropzone.classList.remove("dragging"),
        drop: (event) => {
          event.preventDefault();
          dropzone.classList.remove("dragging");
          const dropped = event.dataTransfer?.files?.[0];
          if (dropped) setFile(dropped);
        },
      },
    },
    el("span", { class: "notice-icon" }, iconEl("upload", 18)),
    el("span", { text: "Drop a CSV here or click to choose a file" }),
    fileName,
    fileInput,
  );

  const accountInput = el("input", {
    class: "input",
    type: "text",
    placeholder: "Optional — auto-detect from statement",
    attrs: { "aria-label": "Account ID override" },
  });

  const feedback = el("div", { class: "import-result" });

  const body = el(
    "div",
    { class: "modal-body" },
    el(
      "div",
      { class: "notice info" },
      el("span", { class: "notice-icon" }, iconEl("info", 14)),
      el("span", {
        text:
          "Statements fill cash flows, transactions and historical NAV. " +
          "Imports are idempotent and never modify positions from IBKR sync.",
      }),
    ),
    dropzone,
    el(
      "div",
      { class: "field" },
      el("label", { text: "Account override" }),
      accountInput,
    ),
    feedback,
  );

  const cancelBtn = el("button", {
    class: "btn",
    type: "button",
    text: "Cancel",
    on: { click: close },
  });

  const submitBtn = el(
    "button",
    { class: "btn btn-primary", type: "button", disabled: true },
    iconEl("upload", 14),
    "Import statement",
  );

  const foot = el("div", { class: "modal-foot" }, cancelBtn, submitBtn);

  function setFile(selected) {
    file = selected;
    fileName.textContent = `${selected.name} · ${(selected.size / 1024).toFixed(1)} KB`;
    submitBtn.disabled = false;
  }

  function setBusy(value) {
    busy = value;
    submitBtn.disabled = value || !file;
    submitBtn.classList.toggle("is-busy", value);
    submitBtn.replaceChildren(
      iconEl(value ? "refresh" : "upload", 14),
      value ? "Importing…" : "Import statement",
    );
  }

  submitBtn.addEventListener("click", async () => {
    if (!file || busy) return;
    feedback.replaceChildren();
    setBusy(true);
    try {
      const result = await importStatement(file, accountInput.value.trim() || null);
      const inserted = result.inserted || {};
      const parsed = result.parsed || {};
      const summary = [
        `Snapshots ${inserted.snapshots ?? 0}/${parsed.snapshots ?? 0}`,
        `Positions ${inserted.positions ?? 0}/${parsed.positions ?? 0}`,
        `Transactions ${inserted.transactions ?? 0}/${parsed.transactions ?? 0}`,
        `Cash flows ${inserted.cash_flows ?? 0}/${parsed.cash_flows ?? 0}`,
      ].join(" · ");

      feedback.replaceChildren(
        notice(`Imported ${result.account_id || "account"} — ${summary}`, "info", "check"),
        ...(result.warnings || []).map((w) => notice(w, "warn")),
      );
      toast("Statement imported", "ok");
      setBusy(false);
      submitBtn.replaceChildren(iconEl("check", 14), "Imported");
      submitBtn.disabled = true;
      cancelBtn.textContent = "Close";
      if (onComplete) onComplete(result);
    } catch (err) {
      feedback.replaceChildren(notice(err.message || "Import failed", "err"));
      toast(err.message || "Import failed", "err");
      setBusy(false);
    }
  });

  modal.appendChild(head);
  modal.appendChild(body);
  modal.appendChild(foot);
  overlay.appendChild(modal);
  overlay.addEventListener("click", (event) => {
    if (event.target === overlay) close();
  });
  document.addEventListener("keydown", onKey);
  document.body.appendChild(overlay);
  closeActive = close;
  window.setTimeout(() => fileInput.focus(), 30);
  return close;
}
