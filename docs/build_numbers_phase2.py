#!/usr/bin/env python3
"""Regenerate numeric tables in the Phase 2 companion from executed notebook results.

The Phase 2 notebook writes ``research/results/phase2_analytics_metrics.json``
after all assertions pass. Use ``--check`` to print the unified diff without
writing; empty output means the companion matches the executed notebook results.
"""

from __future__ import annotations

import argparse
import difflib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS_PATH = ROOT / "research" / "results" / "phase2_analytics_metrics.json"
COMPANION_PATH = ROOT / "research" / "notebooks" / "Phases" / "02_analytics_lab.md"
START_MARKER = "<!-- AUTO_NUMBERS_START -->"
END_MARKER = "<!-- AUTO_NUMBERS_END -->"

FACTOR_LABELS = {
    "value_proxy": "Value",
    "quality_proxy": "Quality",
    "growth_proxy": "Growth",
    "momentum_proxy": "Momentum",
    "size_proxy": "Size",
}
FACTOR_ORDER = ["value_proxy", "quality_proxy", "growth_proxy", "momentum_proxy", "size_proxy"]


def pct(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}%}"


def signed(value: float, digits: int = 3) -> str:
    return f"{value:+.{digits}f}"


def ratio(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}f}"


def sci(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}e}"


def table(headers: list[str], rows: list[list[str]]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    lines.extend("| " + " | ".join(str(cell) for cell in row) + " |" for row in rows)
    return "\n".join(lines)


def render_block(data: dict) -> str:
    sections: list[str] = []

    weight_rows = [[ticker, pct(weight)] for ticker, weight in data["weights"].items()]

    def weights_text(weights: dict[str, float]) -> str:
        return ", ".join(f"{name} {pct(weight)}" for name, weight in weights.items())

    allocation_rows = [
        ["Asset class", weights_text(data["asset_weights"])],
        ["Sector", weights_text(data["sector_weights"])],
        ["Country / domicile", weights_text(data["country_weights"])],
        ["Market-cap bucket", weights_text(data["cap_weights"])],
        [
            "Industry",
            weights_text(data["industry_weights"]) if data["industry_available"] else "NOT AVAILABLE",
        ],
        ["Revenue geography", "AVAILABLE" if data["revenue_geography_available"] else "NOT AVAILABLE IN SNAPSHOT"],
    ]
    sections.append(
        "### Table 1 — Snapshot, book weights, and exposures\n\n"
        f"Frozen snapshot: **{data['snapshot_date']}**; universe: {', '.join(data['universe'])}. "
        "Weights are the latest drifted canonical `buy_and_hold` export, renormalised over the eight tickers.\n\n"
        + table(["Ticker", "Weight"], weight_rows)
        + "\n\n"
        + table(["Dimension", "Latest book"], allocation_rows)
    )

    benchmark = data["benchmark_config"]
    factor_rows = []
    interpretations = {
        "value_proxy": "Higher = cheaper (higher earnings yield / book-to-price)",
        "quality_proxy": "Higher = more profitable (ROE / operating margin)",
        "growth_proxy": "Higher = faster revenue / earnings growth",
        "momentum_proxy": "Higher = stronger 12-1 momentum",
        "size_proxy": "Negative = larger-cap tilt relative to reference",
    }
    for key in FACTOR_ORDER:
        exposure = data["portfolio_factor_exposure"][key]
        factor_rows.append(
            [
                FACTOR_LABELS[key],
                signed(exposure["within_universe_zscore"]),
                signed(exposure["vs_broad_market_zscore"]),
                interpretations[key],
            ]
        )
    sections.append(
        "### Table 2 — Weighted factor exposure proxies\n\n"
        f"Broad benchmark cross-section: **{benchmark['n_names']} names** from `{benchmark['path']}`, "
        f"as-of {', '.join(benchmark['as_of'])}; source: {benchmark['source']}. "
        "Every input is cross-sectionally winsorised at the 5th/95th percentiles before z-scoring; "
        "missing inputs are filled with the reference cross-sectional median.\n\n"
        + table(["Factor proxy", "Within-universe z", "Vs broad-market z", "Interpretation"], factor_rows)
    )

    audit_rows = []
    for metric, audit in data["winsorization_audit"].items():
        audit_rows.append(
            [
                metric,
                signed(audit["clip_low"], 4),
                signed(audit["clip_high"], 4),
                f"{audit['n_missing_reference']}",
                f"{audit['n_clipped_reference']}",
                f"{audit['n_clipped_target']}",
            ]
        )
    sections.append(
        "### Table 3 — Winsorisation audit\n\n"
        f"Lower clip = {pct(0.05, 0)} percentile and upper clip = {pct(0.95, 0)} percentile of the "
        f"{benchmark['n_names']}-name broad benchmark cross-section. `n_clipped_target` counts the eight "
        "book names clipped by those bounds before scoring.\n\n"
        + table(
            ["Input", "Clip low", "Clip high", "Missing in reference", "Clipped in reference", "Clipped in target"],
            audit_rows,
        )
    )

    covariance_rows = []
    for row in data["covariance_condition_table"]:
        covariance_rows.append(
            [
                row["estimator"],
                ratio(row["condition_number"], 1),
                ratio(row["avg_abs_corr"], 3),
                ratio(row["shrinkage_intensity"], 4) if row["shrinkage_intensity"] is not None else "—",
            ]
        )
    sections.append(
        "### Table 4 — Covariance conditioning\n\n"
        f"Ledoit-Wolf shrinkage intensity: **{data['lw_shrinkage']:.4f}**; max absolute sample-vs-shrunk "
        f"correlation difference: **{data['corr_max_abs_diff']:.4f}**.\n\n"
        + table(["Estimator", "Condition number", "Average abs correlation", "Shrinkage"], covariance_rows)
    )

    vol_rows = []
    for ticker, row in data["vol_compare"].items():
        vol_rows.append(
            [
                ticker,
                pct(row["sample_vol"]),
                pct(row["oas_vol"]),
                pct(row["factor_implied_vol"]),
                ratio(row["factor_R2"], 3),
            ]
        )
    sections.append(
        "### Table 5 — Per-name volatility and factor-model fit\n\n"
        + table(
            ["Ticker", "Sample vol", "OAS vol", "Factor-implied vol", "Factor R²"],
            vol_rows,
        )
    )

    years: list[int] = []
    counts: dict[int, tuple[int, int]] = {}
    for row in data["oos_covariance"]:
        year = row["year"]
        if year not in years:
            years.append(year)
            counts[year] = (row["n_train"], row["n_test"])
    vol_pivot = data["oos_volatility_pivot"]
    frob_pivot = data["oos_frobenius_pivot"]
    estimator_order = ["Sample", "Ledoit-Wolf", "OAS", "Factor-implied"]
    vol_rows = []
    frob_rows = []
    for year in years:
        train_n, test_n = counts[year]
        label = f"{year}" + (" (partial)" if year == max(years) else "")
        vol_rows.append([label, f"{train_n} / {test_n}"] + [pct(vol_pivot[str(year)][est]) for est in estimator_order])
        frob_rows.append([label, f"{train_n} / {test_n}"] + [sci(frob_pivot[str(year)][est]) for est in estimator_order])
    headers = ["Year", "Train / test obs", *estimator_order]
    sections.append(
        "### Table 6 — Walk-forward out-of-sample covariance test\n\n"
        "Estimates use only observations strictly before each test year; long-only minimum-variance weights "
        "are fit on the training window and realised in the test year. Volatility is annualised.\n\n"
        "**Realised annualised volatility in test year**\n\n"
        + table(headers, vol_rows)
        + "\n\n**Frobenius error vs realised test-year covariance**\n\n"
        + table(headers, frob_rows)
    )

    beta_rows = []
    for factor, row in data["rolling_book_betas_summary"].items():
        beta_rows.append(
            [
                factor,
                ratio(row["latest"], 3),
                ratio(row["rolling_mean"], 3),
                ratio(row["rolling_min"], 3),
                ratio(row["rolling_max"], 3),
            ]
        )
    sections.append(
        "### Table 7 — Rolling 252-day factor betas for the book\n\n"
        + table(["Factor", "Latest", "Rolling mean", "Rolling min", "Rolling max"], beta_rows)
    )

    etf = data["etf_overlap"]
    etf_rows = [
        ["Holdings as-of", str(etf["holdings_as_of"])],
        ["Fallback files used", ", ".join(etf["fallback_used"]) if etf["fallback_used"] else "none"],
        ["QQQ top-10 share of ETF NAV", pct(etf["qqq_top10_share"])],
        ["SPY top-10 share of ETF NAV", pct(etf["spy_top10_share"])],
        ["Common top-10 names", ", ".join(etf["overlap_names"])],
        ["Minimum shared QQQ/SPY top-10 weight", pct(etf["min_shared_overlap"])],
        ["Raw sample weight in QQQ top-10 names", pct(etf["raw_sample_qqq_overlap"])],
        ["Technology sector weight", pct(etf["technology_weight"])],
        ["Part explained by Technology sector", pct(etf["technology_explained"])],
        ["Incremental overlap EXCLUDING Technology", pct(etf["incremental_overlap_ex_technology"])],
    ]
    sections.append(
        "### Table 8 — ETF holdings overlap\n\n" + table(["Metric", "Value"], etf_rows)
    )

    conc_rows = []
    for dimension in ["company", "sector", "industry"]:
        row = data["concentration"][dimension]
        conc_rows.append(
            [
                dimension.title(),
                ratio(row["HHI"], 3),
                ratio(row["Effective N"], 2),
                pct(row["Top 1"]),
                pct(row["Top 3"]),
                pct(row["Top 5"]),
                pct(row["Top 10"]),
            ]
        )
    sections.append(
        "### Table 9 — Concentration\n\n"
        + table(["Dimension", "HHI", "Effective N", "Top 1", "Top 3", "Top 5", "Top 10"], conc_rows)
    )

    return "\n\n".join(sections) + "\n"


def replace_block(document: str, block: str) -> str:
    if START_MARKER not in document or END_MARKER not in document:
        raise ValueError("Companion is missing AUTO_NUMBERS markers")
    start = document.index(START_MARKER)
    end = document.index(END_MARKER, start)
    return (
        document[: start + len(START_MARKER)]
        + "\n\n"
        + block
        + "\n"
        + document[end:]
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="print diff only and fail if companion is stale")
    args = parser.parse_args()

    data = json.loads(RESULTS_PATH.read_text())
    existing = COMPANION_PATH.read_text()
    updated = replace_block(existing, render_block(data))
    diff = "".join(
        difflib.unified_diff(
            existing.splitlines(keepends=True),
            updated.splitlines(keepends=True),
            fromfile=str(COMPANION_PATH),
            tofile=str(COMPANION_PATH),
        )
    )
    if args.check:
        sys.stdout.write(diff)
        return 1 if diff else 0
    COMPANION_PATH.write_text(updated)
    sys.stdout.write(diff)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
