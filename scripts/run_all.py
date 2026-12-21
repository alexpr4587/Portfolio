#!/usr/bin/env python3
"""Execute the research notebooks in order and write a reproducible run manifest.

The manifest is written before each notebook starts so the master notebook can
read the status of the phase notebooks that have already run.  It is updated
again after every notebook, and a final overall status is written at the end.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PHASE_DIR = ROOT / "research" / "notebooks" / "Phases"
DEFAULT_MANIFEST = ROOT / "research" / "results" / "run_manifest.json"
DEFAULT_NOTEBOOKS = [
    PHASE_DIR / "01_portfolio_overview_lab.ipynb",
    PHASE_DIR / "02_analytics_lab.ipynb",
    PHASE_DIR / "04_fundamentals_lab.ipynb",
    PHASE_DIR / "06_advanced_lab.ipynb",
    PHASE_DIR / "03_risk_lab.ipynb",
    PHASE_DIR / "05_construction_lab.ipynb",
    ROOT / "research" / "notebooks" / "Quant-Research-Stack.ipynb",
]
SMOKE_NOTEBOOK = ROOT / "tests" / "fixtures" / "smoke_notebook.ipynb"
PACKAGES = [
    "numpy",
    "pandas",
    "scipy",
    "matplotlib",
    "cvxpy",
    "scikit-learn",
    "statsmodels",
    "torch",
    "xgboost",
    "lightgbm",
    "yfinance",
    "pyarrow",
    "nbconvert",
    "nbclient",
    "jupyter",
    "PyYAML",
    "pytest",
]
SEEDS = {"global": 42, "numpy": 42, "python_hash": 42, "torch": 42}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _run_git(*args: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(ROOT), *args],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip()


def git_info() -> dict:
    commit = _run_git("rev-parse", "HEAD")
    status = _run_git("status", "--porcelain")
    branch = _run_git("rev-parse", "--abbrev-ref", "HEAD")
    return {
        "commit": commit,
        "branch": branch,
        "dirty": bool(status),
        "status_short": status.splitlines()[:40] if status else [],
    }


def latest_snapshot() -> dict:
    snapshot_root = ROOT / "research" / "data" / "snapshots"
    if not snapshot_root.exists():
        return {"id": None, "path": None}
    candidates = sorted((p for p in snapshot_root.iterdir() if p.is_dir()), key=lambda p: p.name)
    if not candidates:
        return {"id": None, "path": None}
    latest = candidates[-1]
    return {"id": latest.name, "path": str(latest.relative_to(ROOT))}


def package_versions() -> dict:
    versions = {}
    for name in PACKAGES:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    return versions


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n")
    tmp.replace(path)


def notebook_audit(path: Path) -> dict:
    try:
        notebook = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "code_cells": 0,
            "executed_code_cells": 0,
            "markdown_cells": 0,
            "outputs": 0,
            "errors": 1,
            "error_details": [{"cell": None, "ename": type(exc).__name__, "evalue": str(exc)}],
        }
    code_cells = [cell for cell in notebook.get("cells", []) if cell.get("cell_type") == "code"]
    markdown_cells = [cell for cell in notebook.get("cells", []) if cell.get("cell_type") == "markdown"]
    nonempty = [cell for cell in code_cells if "".join(cell.get("source", [])).strip()]
    errors = []
    outputs = 0
    for index, cell in enumerate(code_cells):
        for output in cell.get("outputs", []):
            outputs += 1
            if output.get("output_type") == "error":
                errors.append(
                    {
                        "cell": index,
                        "ename": output.get("ename", "error"),
                        "evalue": output.get("evalue", ""),
                    }
                )
    return {
        "code_cells": len(code_cells),
        "executed_code_cells": sum(
            1 for cell in nonempty if cell.get("execution_count") is not None
        ),
        "nonempty_code_cells": len(nonempty),
        "markdown_cells": len(markdown_cells),
        "outputs": outputs,
        "errors": len(errors),
        "error_details": errors,
    }


def _relative(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def build_manifest(notebooks: list[Path], args: argparse.Namespace, manifest_path: Path) -> dict:
    now = utc_now()
    return {
        "schema_version": 1,
        "generated_at_utc": now,
        "run_id": f"{now}-{git_info().get('commit') or 'unknown'}",
        "overall_status": "running",
        "git": git_info(),
        "snapshot": latest_snapshot(),
        "environment": {
            "python_version": sys.version.split()[0],
            "python_executable": sys.executable,
            "platform": platform.platform(),
            "packages": package_versions(),
            "seeds": SEEDS,
        },
        "options": {
            "timeout_seconds": args.timeout,
            "offline": args.offline,
            "notebooks": [_relative(path) for path in notebooks],
            "manifest_path": _relative(manifest_path),
        },
        "notebooks": [
            {
                "path": _relative(path),
                "status": "pending",
                "started_at_utc": None,
                "finished_at_utc": None,
                "runtime_seconds": None,
                "returncode": None,
                "errors": None,
                "error_details": [],
                "code_cells": None,
                "executed_code_cells": None,
                "markdown_cells": None,
                "outputs": None,
                "stdout_tail": "",
                "stderr_tail": "",
            }
            for path in notebooks
        ],
    }


def execute_notebook(path: Path, timeout: int, offline: bool) -> dict:
    command = [
        sys.executable,
        "-m",
        "jupyter",
        "nbconvert",
        "--to",
        "notebook",
        "--execute",
        "--inplace",
        f"--ExecutePreprocessor.timeout={timeout}",
        str(path),
    ]
    env = os.environ.copy()
    env.setdefault("MPLBACKEND", "Agg")
    env.setdefault("PYTHONHASHSEED", str(SEEDS["python_hash"]))
    env.setdefault("JUPYTER_PLATFORM_DIRS", "1")
    if offline:
        offline_site = Path("/tmp/opencode/no_net")
        if offline_site.exists():
            existing = env.get("PYTHONPATH", "")
            env["PYTHONPATH"] = str(offline_site) + (os.pathsep + existing if existing else "")
    started = utc_now()
    start = time.monotonic()
    try:
        result = subprocess.run(
            command,
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        returncode = result.returncode
        stdout_tail = result.stdout[-6000:]
        stderr_tail = result.stderr[-6000:]
        timed_out = False
    except subprocess.TimeoutExpired as exc:
        returncode = 124
        stdout_tail = (exc.stdout or "")[-6000:] if isinstance(exc.stdout, str) else ""
        stderr_tail = (exc.stderr or "")[-6000:] if isinstance(exc.stderr, str) else ""
        timed_out = True
    runtime = round(time.monotonic() - start, 2)
    audit = notebook_audit(path)
    if timed_out:
        audit["error_details"].append(
            {"cell": None, "ename": "TimeoutExpired", "evalue": f"exceeded {timeout}s"}
        )
        audit["errors"] += 1
    status = "passed" if returncode == 0 and audit["errors"] == 0 else "failed"
    return {
        "status": status,
        "started_at_utc": started,
        "finished_at_utc": utc_now(),
        "runtime_seconds": runtime,
        "returncode": returncode,
        "stdout_tail": stdout_tail,
        "stderr_tail": stderr_tail,
        **audit,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--notebooks",
        nargs="+",
        type=Path,
        help="Notebook paths to execute. Defaults to the six phase notebooks plus the master notebook.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=2400,
        help="Per-notebook execution timeout in seconds (default: 2400).",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST,
        help=f"Manifest output path (default: {DEFAULT_MANIFEST.relative_to(ROOT)}).",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Prepend /tmp/opencode/no_net to PYTHONPATH when it exists.",
    )
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="Run the tiny tests/fixtures/smoke_notebook.ipynb instead of the research notebooks.",
    )
    parser.add_argument(
        "--fail-fast",
        action="store_true",
        help="Stop after the first failed notebook.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.smoke:
        notebooks = [SMOKE_NOTEBOOK]
    elif args.notebooks:
        notebooks = [path if path.is_absolute() else (ROOT / path) for path in args.notebooks]
    else:
        notebooks = DEFAULT_NOTEBOOKS
    manifest_path = args.manifest if args.manifest.is_absolute() else (ROOT / args.manifest)

    missing = [path for path in notebooks if not path.exists()]
    if missing:
        for path in missing:
            print(f"Missing notebook: {path}", file=sys.stderr)
        return 2

    manifest = build_manifest(notebooks, args, manifest_path)
    write_json(manifest_path, manifest)
    print(f"Wrote provisional manifest: {manifest_path}")

    for index, path in enumerate(notebooks):
        entry = manifest["notebooks"][index]
        entry["status"] = "running"
        entry["started_at_utc"] = utc_now()
        write_json(manifest_path, manifest)
        print(f"[{index + 1}/{len(notebooks)}] Executing {_relative(path)} ...", flush=True)
        result = execute_notebook(path, timeout=args.timeout, offline=args.offline)
        entry.update(result)
        manifest["overall_status"] = "running"
        write_json(manifest_path, manifest)
        print(
            f"  -> {entry['status']} in {entry['runtime_seconds']}s "
            f"({entry['errors']} error outputs)",
            flush=True,
        )
        if entry["status"] != "passed" and args.fail_fast:
            break

    failures = [entry for entry in manifest["notebooks"] if entry["status"] != "passed"]
    manifest["overall_status"] = "passed" if not failures else "failed"
    manifest["completed_at_utc"] = utc_now()
    manifest["failures"] = [entry["path"] for entry in failures]
    write_json(manifest_path, manifest)
    print(f"Overall status: {manifest['overall_status']}")
    if failures:
        for entry in failures:
            print(f"  FAILED {entry['path']}: {entry['error_details'][:3]}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
