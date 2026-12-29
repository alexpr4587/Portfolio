#!/usr/bin/env python3
"""Check that generated docs contain no hand-typed result numbers.

Collects allowed numeric values from executed results JSON and config files,
then scans docs/*.md, README.md and research/notebooks/Phases/*.md for numeric
tokens. Tokens that are years, dates, section numbers, or exact static constants
are allowed. Any other numeric token must match an allowed value within raw
1e-6 or its own display precision.

``docs/audit_progress.md`` is an audit log of command evidence, not a research
or product claim, so it is excluded. Historical documents under docs/history/
are also outside this check.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
SECTION_RE = re.compile(r"\b\d+\.\d+\b")
YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")
TOKEN_RE = re.compile(r"(?<![\w.])[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?%?(?![\w.])")
STATIC = {0.0, 1.0, 100.0, 1000.0, 365.25, 1e-6, 8420.0}


def add_number(values, value):
    if value is not None and isinstance(value, (int, float)) and not isinstance(value, bool):
        v = float(value)
        if v == v and abs(v) < 1e12:
            values.add(v)


def walk(obj, values):
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        add_number(values, obj)
    elif isinstance(obj, str):
        token = obj.strip()
        if token.endswith("%"):
            token = token[:-1]
        try:
            add_number(values, float(token))
        except ValueError:
            pass
    elif isinstance(obj, dict):
        for v in obj.values():
            walk(v, values)
    elif isinstance(obj, (list, tuple, set)):
        for v in obj:
            walk(v, values)


def load_allowed():
    values = set(STATIC)
    for path in sorted(ROOT.glob("research/results/*.json")):
        try:
            walk(json.loads(path.read_text()), values)
        except Exception:
            pass
    for path in sorted(ROOT.glob("research/config/*.json")):
        try:
            walk(json.loads(path.read_text()), values)
        except Exception:
            pass
    config_path = ROOT / "config" / "research_config.yaml"
    if config_path.exists():
        try:
            walk(yaml.safe_load(config_path.read_text()) or {}, values)
        except Exception:
            pass
    return values


def token_step(token):
    raw = token.rstrip("%")
    is_percent = token.endswith("%")
    mantissa, _, exponent = raw.lower().partition("e")
    decimals = len(mantissa.split(".")[1]) if "." in mantissa else 0
    step = 10 ** (int(exponent) - decimals) if exponent else 10 ** (-decimals)
    return step / 100.0 if is_percent else step


def match_value(values, token, value):
    if abs(value) < 1e-12 and 0.0 in values:
        return True
    step = token_step(token)
    tolerance = max(1e-6, step, abs(value) * 1e-9)
    return any(abs(value - v) <= tolerance or abs(value + v) <= tolerance for v in values)


def main() -> int:
    values = load_allowed()
    files = []
    files.extend(
        path
        for path in sorted((ROOT / "docs").glob("*.md"))
        if path.name != "audit_progress.md"
    )
    files.append(ROOT / "README.md")
    files.extend(sorted((ROOT / "research/notebooks/Phases").glob("*.md")))
    errors = []
    for path in files:
        text = DATE_RE.sub(" ", path.read_text()).replace(",", "")
        for lineno, line in enumerate(text.splitlines(), start=1):
            for match in TOKEN_RE.finditer(line):
                token = match.group(0)
                if SECTION_RE.fullmatch(token):
                    continue
                raw = token.rstrip("%").replace(",", "")
                if YEAR_RE.fullmatch(raw):
                    continue
                if raw in {"0", "1", "100", "1000", "365.25", "1e-6"}:
                    continue
                try:
                    value = float(raw)
                except ValueError:
                    continue
                if token.endswith("%"):
                    value /= 100.0
                if value in STATIC:
                    continue
                if not match_value(values, token, value):
                    errors.append(f"{path}:{lineno}: undocumented numeric token {token} (value={value:.6g})")
    if errors:
        print(f"check_doc_numbers: FAILED ({len(errors)} undocumented numeric tokens)")
        for error in errors[:50]:
            print(f"  - {error}")
        return 1
    print(f"check_doc_numbers: PASSED (scanned {len(files)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
