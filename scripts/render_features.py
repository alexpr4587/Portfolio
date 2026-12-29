#!/usr/bin/env python3
"""Render features_status.yaml into committed generated status documents.

Outputs:
  * research/docs/features_status_generated.md — detailed generated feature map
  * docs/PROJECT_STATUS.md — current project status derived from the same YAML

Use ``--check`` to fail if either generated file is out of date.
"""

from __future__ import annotations

import argparse
import difflib
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
FEATURES_FILE = ROOT / "features_status.yaml"
OUT_FILE = ROOT / "research" / "docs" / "features_status_generated.md"
STATUS_FILE = ROOT / "docs" / "PROJECT_STATUS.md"
VALID_STATUSES = {"built", "partial", "planned"}
STATUS_ORDER = ("built", "partial", "planned")


def load_features() -> list[dict]:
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
    return features


def counts_for(features: list[dict]) -> dict[str, int]:
    return {status: sum(1 for item in features if item["status"] == status) for status in STATUS_ORDER}


def render_feature_map(features: list[dict]) -> str:
    counts = counts_for(features)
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
    return "\n".join(lines)


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").strip()


def render_project_status(features: list[dict]) -> str:
    counts = counts_for(features)
    sections: list[str] = []
    for item in features:
        if not sections or sections[-1] != item["section"]:
            sections.append(item["section"])

    lines = [
        "# Project Status",
        "",
        "_Generated from `features_status.yaml` by `scripts/render_features.py`. Do not edit by hand._",
        "",
        "This is the current status map for the research stack and the Portfolio OS dashboard.",
        "It supersedes historical planning text such as `docs/history/PLAN.md`, which predates",
        "the integration of Phases 2–6 and still describes those phases as empty placeholders.",
        "",
        "## Summary",
        "",
        f"- **Total features:** {len(features)}",
        f"- **Built:** {counts['built']}",
        f"- **Partial:** {counts['partial']}",
        f"- **Planned:** {counts['planned']}",
        "",
        "A feature marked **built** is implemented and executed in a research notebook or",
        "backend module with inspectable outputs/tests; it is not automatically production-grade",
        "or profitable. **Partial** means a useful foundation exists but an important piece is",
        "missing. **Planned** means documented but not implemented.",
        "",
        "## Status by section",
        "",
        "| Section | Built | Partial | Planned | Total |",
        "|---|---:|---:|---:|---:|",
    ]
    for section in sections:
        items = [item for item in features if item["section"] == section]
        section_counts = counts_for(items)
        lines.append(
            f"| {_cell(section)} | {section_counts['built']} | {section_counts['partial']} | "
            f"{section_counts['planned']} | {len(items)} |"
        )

    lines.extend(
        [
            "",
            "## Built features",
            "",
            "| Section | Feature | Evidence | Test |",
            "|---|---|---|---|",
        ]
    )
    for item in features:
        if item["status"] != "built":
            continue
        evidence = f"`{item['path']}` — {item['locator']}"
        lines.append(
            f"| {_cell(item['section'])} | {_cell(item['topic'])} | {_cell(evidence)} | {_cell(item['test'])} |"
        )

    lines.extend(["", "## Partial features", "", "| Section | Feature | What is missing / next step | Evidence |", "|---|---|---|---|"])
    for item in features:
        if item["status"] != "partial":
            continue
        evidence = f"`{item['path']}` — {item['locator']}"
        lines.append(
            f"| {_cell(item['section'])} | {_cell(item['topic'])} | {_cell(item['why'])} | {_cell(evidence)} |"
        )

    lines.extend(["", "## Planned features", "", "| Section | Feature | Planned step |", "|---|---|---|"])
    for item in features:
        if item["status"] != "planned":
            continue
        lines.append(
            f"| {_cell(item['section'])} | {_cell(item['topic'])} | {_cell(item['why'])} |"
        )

    lines.extend(
        [
            "",
            "## Where the status lives",
            "",
            "- Source of truth: `features_status.yaml`.",
            "- Detailed map: `research/docs/features_status_generated.md`.",
            "- Architecture and system boundaries: `ARCHITECTURE.md`.",
            "- Method details and tests: `docs/METHODS.md`.",
            "- Study path and interview preparation: `docs/GUIA_DE_ESTUDIO.md`.",
            "",
        ]
    )
    return "\n".join(lines)


def diff_and_report(path: Path, rendered: str) -> bool:
    current = path.read_text() if path.exists() else ""
    if current == rendered:
        return False
    sys.stdout.writelines(
        difflib.unified_diff(
            current.splitlines(keepends=True),
            rendered.splitlines(keepends=True),
            fromfile=str(path.relative_to(ROOT)),
            tofile=f"generated {path.name}",
        )
    )
    print(f"{path.relative_to(ROOT)} is out of date; run scripts/render_features.py", file=sys.stderr)
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if generated files differ from current files.")
    args = parser.parse_args(argv)
    features = load_features()
    outputs = {
        OUT_FILE: render_feature_map(features),
        STATUS_FILE: render_project_status(features),
    }
    if args.check:
        stale = False
        for path, rendered in outputs.items():
            stale = diff_and_report(path, rendered) or stale
        if stale:
            return 1
        print("generated feature status documents match features_status.yaml")
        return 0
    for path, rendered in outputs.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(rendered)
        print(f"Wrote {path.relative_to(ROOT)}")
    print(f"Rendered {len(features)} features")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
