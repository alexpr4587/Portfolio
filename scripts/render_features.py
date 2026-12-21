#!/usr/bin/env python3
"""Render features_status.yaml into a committed generated feature map."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
FEATURES_FILE = ROOT / "features_status.yaml"
OUT_DIR = ROOT / "research" / "docs"
OUT_FILE = OUT_DIR / "features_status_generated.md"
VALID_STATUSES = {"built", "partial", "planned"}


def main() -> int:
    document = yaml.safe_load(FEATURES_FILE.read_text())
    features = document.get("features", [])
    if not isinstance(features, list) or not features:
        raise SystemExit("features_status.yaml must contain a non-empty features list")
    for index, item in enumerate(features):
        for key in ("id", "section", "topic", "status", "why", "path", "locator", "test"):
            if key not in item:
                raise SystemExit(f"features[{index}] missing {key}")
        if item["status"] not in VALID_STATUSES:
            raise SystemExit(f"features[{index}] invalid status {item['status']!r}")

    counts = {status: sum(1 for f in features if f["status"] == status) for status in VALID_STATUSES}
    lines = [
        "# Generated Feature Status Map",
        "",
        "_Generated from `features_status.yaml` by `scripts/render_features.py`. Do not edit by hand._",
        "",
        f"Total features: {len(features)} | "
        f"Built: {counts['built']} | Partial: {counts['partial']} | Planned: {counts['planned']}",
        "",
        "## Status legend",
        "",
        "- **Built**: implemented and executed in a current research notebook or module, with inspectable outputs/tests.",
        "- **Partial**: a useful foundation exists, but a key piece (point-in-time data, costs, out-of-sample validation, or a fuller model) is still missing.",
        "- **Planned**: documented experiment; not yet implemented in the audited research stack.",
        "",
    ]
    current_section = None
    for item in features:
        section = item["section"]
        if section != current_section:
            current_section = section
            lines.append(f"## {section}")
            lines.append("")
        lines.append(f"### {item['topic']}")
        lines.append("")
        lines.append(f"- **ID:** {item['id']}")
        lines.append(f"- **Status:** **{item['status']}**")
        lines.append(f"- **Evidence:** `{item['path']}` — {item['locator']}")
        lines.append(f"- **Test:** {item['test']}")
        lines.append("")
        lines.append(item["why"])
        lines.append("")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text("\n".join(lines) + "\n")
    print(f"Wrote {OUT_FILE.relative_to(ROOT)} ({len(features)} features)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
