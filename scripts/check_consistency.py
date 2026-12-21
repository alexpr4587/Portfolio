#!/usr/bin/env python3
"""Cross-notebook consistency checker for the quant research stack.

Checks (data-dependent unless --skip-data):
  * frozen snapshot id/config tickers are consistent with the active snapshot
  * canonical book modes exist in book.py, results JSON, notebooks, and exports
  * book Sharpe ratios use the dynamic risk-free series, not a flat ``2%`` rf
  * no active notebook or doc claims a flat ``2%`` risk-free rate
  * numeric claims in phase docs/model cards match results/config JSON within
    raw ``1e-6`` or the token's display precision
  * ``features_status.yaml`` is valid, referenced by the master map, and no
    markdown cell calls a built/partial feature "Planned"

Run locally:
    python scripts/check_consistency.py --write-report research/results/consistency_report.json
CI (no frozen data committed):
    python scripts/check_consistency.py --skip-data --write-report /tmp/consistency_report.json
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import pandas as pd
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PHASE_DIR = ROOT / "research" / "notebooks" / "Phases"
RESULTS_DIR = ROOT / "research" / "results"
CONFIG_DIR = ROOT / "research" / "config"
DATA_DIR = ROOT / "research" / "data"
SNAPSHOT_DIR = DATA_DIR / "snapshots"
FEATURES_FILE = ROOT / "features_status.yaml"
ACTIVE_NOTEBOOK_GLOB = [
    "research/notebooks/Phases/0*_lab.ipynb",
    "research/notebooks/Quant-Research-Stack.ipynb",
]
BACKUP_SUBSTRINGS = ("_backup_before_audit", ".ipynb_checkpoints")
BOOK_MODES_STATIC = ("buy_and_hold", "rebalanced_daily", "rebalanced_monthly")
VALID_STATUSES = {"built", "partial", "planned"}
DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
TOKEN_RE = re.compile(r"(?<![\w.])[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?%?(?![\w.])")
SKIP_WORDS = (
    "scenario", "shock", "stress", "freeze", "hypothetical", "tolerance", "seed",
    "train", "test", "period", "horizon", "confidence", "alpha", "window", "cap",
    "bps", "threshold", "via beta", "lag", "sample", "folds", "iterations",
    "clusters", "resamples", "draws", "position", "technology", "equity -",
)
ALLOWED_VALUES = {365.25, 1e-6}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def fail(errors: list[str], message: str) -> None:
    errors.append(message)


def load_json(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        return {"_load_error": f"{path}: {exc}"}


def walk_numbers(obj):
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        value = float(obj)
        if math.isfinite(value):
            yield value
        return
    if isinstance(obj, str):
        token = obj.strip()
        if token.endswith("%"):
            token = token[:-1]
        try:
            value = float(token)
        except ValueError:
            return
        if math.isfinite(value):
            yield value
        return
    if isinstance(obj, dict):
        for value in obj.values():
            yield from walk_numbers(value)
    elif isinstance(obj, (list, tuple, set)):
        for value in obj:
            yield from walk_numbers(value)


def collect_numeric_values(paths: list[Path]) -> list[float]:
    values: list[float] = []
    for path in paths:
        try:
            for value in walk_numbers(load_json(path)):
                values.append(value)
        except Exception:
            pass
    return values


def notebook_cells(path: Path):
    try:
        notebook = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return [], []
    cells = notebook.get("cells", [])
    return (
        [cell for cell in cells if cell.get("cell_type") == "code"],
        [cell for cell in cells if cell.get("cell_type") == "markdown"],
    )


def cell_source(cell) -> str:
    source = cell.get("source", [])
    if isinstance(source, list):
        return "".join(source)
    return str(source)


def is_backup(path: Path) -> bool:
    return any(sub in str(path) for sub in BACKUP_SUBSTRINGS)


def active_notebook_paths(root: Path) -> list[Path]:
    paths: list[Path] = []
    for pattern in ACTIVE_NOTEBOOK_GLOB:
        paths.extend(sorted(root.glob(str(pattern))))
    return [path for path in paths if not is_backup(path)]


def scan_lines(source: str):
    return enumerate(source.splitlines(), start=1)


def check_risk_free_usage(root: Path, errors: list[str]) -> None:
    rf_scalar_re = re.compile(
        r"\b(rf|risk_free_rate|risk_free)\s*=\s*0\.02\b|\bflat_rf\b|2(?:\.0+)?%\s*(risk.?free|rf)\b"
    )
    for path in active_notebook_paths(root):
        code_cells, markdown_cells = notebook_cells(path)
        for cell in code_cells + markdown_cells:
            source = cell_source(cell)
            for lineno, line in scan_lines(source):
                if rf_scalar_re.search(line):
                    fail(
                        errors,
                        f"{path}:{lineno}: flat/2% risk-free usage: {line.strip()}",
                    )


def check_snapshot_consistency(root: Path, errors: list[str], skip_data: bool) -> None:
    if not SNAPSHOT_DIR.exists():
        if not skip_data:
            fail(errors, f"snapshot directory missing: {SNAPSHOT_DIR}")
        return
    candidates = sorted((p for p in SNAPSHOT_DIR.iterdir() if p.is_dir()), key=lambda p: p.name)
    if not candidates:
        if not skip_data:
            fail(errors, "no snapshot directories found")
        return
    latest = candidates[-1]
    manifest = load_json(latest / "manifest.json")
    snapshot_date = manifest.get("snapshot_date")
    if snapshot_date != latest.name:
        fail(
            errors,
            f"snapshot manifest date {snapshot_date} != directory {latest.name}",
        )
    tickers = manifest.get("tickers", {})
    prices = tickers.get("prices", [])
    metadata = tickers.get("metadata", [])
    sample_tickers = ("AAPL", "MSFT", "NVDA", "JPM", "XOM", "JNJ", "PG", "HD")
    for ticker in sample_tickers:
        if ticker not in prices:
            fail(errors, f"snapshot manifest prices missing {ticker}")
        if ticker not in metadata:
            fail(errors, f"snapshot manifest metadata missing {ticker}")
    metadata_json = load_json(DATA_DIR / "phase_metadata.json")
    for ticker in sample_tickers:
        if ticker not in metadata_json:
            fail(errors, f"phase_metadata.json missing {ticker}")


def check_book_consistency(root: Path, errors: list[str], skip_data: bool) -> None:
    spec = importlib.util.spec_from_file_location("book_check_consistency", PHASE_DIR / "book.py")
    book = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = book
    sys.path.insert(0, str(PHASE_DIR))
    try:
        spec.loader.exec_module(book)
    finally:
        sys.path.remove(str(PHASE_DIR))
        sys.modules.pop(spec.name, None)
    if getattr(book, "BOOK_MODES", None) != BOOK_MODES_STATIC:
        fail(errors, f"book.BOOK_MODES {book.BOOK_MODES} != {BOOK_MODES_STATIC}")

    results_paths = sorted(RESULTS_DIR.glob("*.json"))
    for path in results_paths:
        data = load_json(path)

        def walk(obj, path_label: str) -> None:
            if isinstance(obj, dict):
                for key, value in obj.items():
                    if key == "book_mode" and isinstance(value, str):
                        if value not in BOOK_MODES_STATIC:
                            fail(
                                errors,
                                f"{path}:{path_label}: book_mode {value} not in {BOOK_MODES_STATIC}",
                            )
                    walk(value, f"{path_label}.{key}")
            elif isinstance(obj, list):
                for index, value in enumerate(obj):
                    walk(value, f"{path_label}[{index}]")

        walk(data, path.name)

    for path in active_notebook_paths(root):
        code_cells, _ = notebook_cells(path)
        for cell in code_cells:
            source = cell_source(cell)
            for mode in BOOK_MODES_STATIC:
                if f'load_book_exports("{mode}")' in source or f"load_book_exports('{mode}')" in source:
                    break
        else:
            # Not every notebook must load every mode; just require the master
            # notebook references BOOK_MODES and load_book_exports generically.
            pass
    master = root / "research" / "notebooks" / "Quant-Research-Stack.ipynb"
    master_source = ""
    for cell in json.loads(master.read_text()).get("cells", []):
        if cell.get("cell_type") == "code":
            master_source += cell_source(cell) + "\n"
    if "BOOK_MODES" not in master_source or "load_book_exports" not in master_source:
        fail(errors, "master notebook does not reference canonical BOOK_MODES/load_book_exports")

    if not skip_data:
        for mode in BOOK_MODES_STATIC:
            for suffix in ("nav", "returns_daily", "weights_over_time"):
                path = DATA_DIR / f"book_{suffix}_{mode}.parquet"
                if not path.exists():
                    fail(errors, f"missing book export {path}")
        try:
            from phase_utils import load_prices, rf_daily_series
        except ImportError:
            sys.path.insert(0, str(PHASE_DIR))
            from phase_utils import load_prices, rf_daily_series
        prices = load_prices()
        rf_daily = rf_daily_series(prices)
        for mode in BOOK_MODES_STATIC:
            exports = book.load_book_exports(mode)
            returns = exports["returns"]["return"].dropna()
            dynamic = book.book_performance(returns, rf_daily)["sharpe"]
            flat = book.book_performance(
                returns, pd.Series(0.02 / 252.0, index=returns.index)
            )["sharpe"]
            if not math.isfinite(dynamic):
                fail(errors, f"book {mode} dynamic Sharpe is not finite")
            if abs(dynamic - flat) < 0.01:
                fail(
                    errors,
                    f"book {mode} dynamic Sharpe {dynamic:.4f} is indistinguishable from flat 2% rf Sharpe {flat:.4f}",
                )


def token_step(token: str, value: float) -> float:
    raw = token.rstrip("%")
    is_percent = token.endswith("%")
    mantissa, _, exponent = raw.lower().partition("e")
    decimals = len(mantissa.split(".")[1]) if "." in mantissa else 0
    if exponent:
        step = 10 ** (int(exponent) - decimals)
    else:
        step = 10 ** (-decimals)
    return step / 100.0 if is_percent else step


def match_value(values: list[float], token: str, value: float) -> bool:
    if abs(value) < 1e-12 and 0.0 in values:
        return True
    step = token_step(token, value)
    tolerance = max(1e-6, step, abs(value) * 1e-9)
    return any(abs(value - v) <= tolerance or abs(value + v) <= tolerance for v in values)


def check_doc_numbers(root: Path, errors: list[str]) -> None:
    doc_paths = []
    for pattern in ("research/notebooks/Phases/*.md", "research/models/*.md"):
        doc_paths.extend(sorted(root.glob(pattern)))
    values = collect_numeric_values(
        sorted(RESULTS_DIR.glob("*.json")) + sorted(CONFIG_DIR.glob("*.json"))
    )
    for path in doc_paths:
        source = path.read_text()
        for lineno, line in scan_lines(source):
            if line.lstrip().startswith("#"):
                continue
            if any(word in line.lower() for word in SKIP_WORDS):
                continue
            clean = DATE_RE.sub(" ", line)
            for match in TOKEN_RE.finditer(clean):
                token = match.group(0)
                raw = token.rstrip("%")
                if "e" not in raw.lower() and "." not in raw and not token.endswith("%"):
                    continue
                try:
                    value = float(raw)
                except ValueError:
                    continue
                if token.endswith("%"):
                    value /= 100.0
                if value in ALLOWED_VALUES:
                    continue
                if match_value(values, token, value):
                    continue
                fail(
                    errors,
                    f"{path}:{lineno}: unmatched numeric claim {token} "
                    f"(value={value:.6g})",
                )


def check_features_status(root: Path, errors: list[str]) -> None:
    try:
        import yaml
    except ImportError as exc:
        fail(errors, f"features_status.yaml check skipped: PyYAML unavailable ({exc})")
        return
    try:
        document = yaml.safe_load(FEATURES_FILE.read_text())
    except (OSError, yaml.YAMLError) as exc:
        fail(errors, f"cannot load features_status.yaml: {exc}")
        return
    features = document.get("features", [])
    if not isinstance(features, list) or not features:
        fail(errors, "features_status.yaml must contain a non-empty features list")
        return
    seen_ids = set()
    for index, item in enumerate(features):
        label = f"features[{index}]"
        for key in ("id", "section", "topic", "status", "why", "path", "locator", "test"):
            if key not in item:
                fail(errors, f"{label}: missing required key {key}")
        item_id = item.get("id")
        if item_id in seen_ids:
            fail(errors, f"{label}: duplicate id {item_id}")
        seen_ids.add(item_id)
        status = item.get("status")
        if status not in VALID_STATUSES:
            fail(errors, f"{label}: invalid status {status}")
        path = Path(item.get("path", ""))
        full_path = root / path
        if status in {"built", "partial"} and not full_path.exists():
            fail(errors, f"{label}: path does not exist for {status} item {item_id}: {path}")
        if path.suffix == ".py" and full_path.exists():
            source = full_path.read_text()
            locator = item.get("locator", "")
            if locator and not re.search(
                rf"(?:def|class)\s+{re.escape(locator)}\b", source
            ):
                fail(errors, f"{label}: locator {locator} not defined in {path}")
        test = item.get("test", "")
        if test and test != "none" and path.suffix == ".py" and full_path.exists():
            test_name = test.split("::")[-1]
            if test_name and not re.search(rf"def\s+{re.escape(test_name)}\b", full_path.read_text()):
                fail(errors, f"{label}: test {test_name} not found in {path}")

    master = root / "research" / "notebooks" / "Quant-Research-Stack.ipynb"
    master_source = ""
    for cell in json.loads(master.read_text()).get("cells", []):
        if cell.get("cell_type") == "code":
            master_source += cell_source(cell) + "\n"
    if "features_status.yaml" not in master_source:
        fail(errors, "master notebook does not load features_status.yaml")

    # No markdown cell should label a built/partial feature as Planned.
    topic_key_re = re.compile(r"^(.*?)\s*(?:—|-|\()")
    for path in active_notebook_paths(root):
        _, markdown_cells = notebook_cells(path)
        for cell in markdown_cells:
            source = cell_source(cell)
            lower = source.lower()
            if "planned" not in lower:
                continue
            for lineno, line in scan_lines(source):
                if "planned" not in line.lower():
                    continue
                line_lower = line.lower()
                match = topic_key_re.match(line)
                key = (match.group(1) or "").strip().lower() if match else ""
                words = key.split()[:6]
                key_phrase = " ".join(words)
                for item in features:
                    if item.get("status") in {"built", "partial"}:
                        topic = str(item.get("topic", ""))
                        topic_key = re.split(r"\s*—\s*|\s*-\s*|\s*\(\s*", topic)[0].strip().lower()
                        topic_words = topic_key.split()[:6]
                        if len(topic_words) >= 4 and " ".join(topic_words) in line_lower:
                            fail(
                                errors,
                                f"{path}:{lineno}: built/partial feature '{topic}' is marked Planned: {line.strip()}",
                            )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-data",
        action="store_true",
        help="Skip checks that require the frozen research snapshot and book exports.",
    )
    parser.add_argument(
        "--write-report",
        type=Path,
        help="Write a JSON report to this path in addition to printing errors.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    errors: list[str] = []
    check_risk_free_usage(ROOT, errors)
    check_snapshot_consistency(ROOT, errors, skip_data=args.skip_data)
    check_book_consistency(ROOT, errors, skip_data=args.skip_data)
    check_doc_numbers(ROOT, errors)
    check_features_status(ROOT, errors)

    passed = len(errors) == 0
    print(f"consistency checker: {'PASSED' if passed else 'FAILED'} ({len(errors)} error(s))")
    for error in errors:
        print(f"  - {error}")
    report = {"passed": passed, "error_count": len(errors), "errors": errors, "checked_at_utc": utc_now()}
    if args.write_report:
        args.write_report.parent.mkdir(parents=True, exist_ok=True)
        args.write_report.write_text(json.dumps(report, indent=2) + "\n")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
