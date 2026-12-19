#!/usr/bin/env python3
"""Regenerate numeric tables in the Phase 1 companion from executed notebook results.

The Phase 1 notebook writes ``research/results/phase1_overview_metrics.json``
after all assertions pass.  This script renders that JSON into the marked
auto-generated block in ``research/notebooks/Phases/01_portfolio_overview_lab.md``.
Use ``--check`` to print the unified diff without writing; empty output means
the companion matches the executed notebook results exactly.
"""

from __future__ import annotations

import argparse
import difflib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS_PATH = ROOT / "research" / "results" / "phase1_overview_metrics.json"
COMPANION_PATH = ROOT / "research" / "notebooks" / "Phases" / "01_portfolio_overview_lab.md"
START_MARKER = "<!-- AUTO_NUMBERS_START -->"
END_MARKER = "<!-- AUTO_NUMBERS_END -->"


def pct(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}%}"


def ratio(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}f}"


def number(value: float, digits: int = 2) -> str:
    return f"{value:,.{digits}f}"


def table(headers: list[str], rows: list[list[str]]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    lines.extend("| " + " | ".join(str(cell) for cell in row) + " |" for row in rows)
    return "\n".join(lines)


def render_block(data: dict) -> str:
    snapshot = data["snapshot"]
    risk_free = data["risk_free"]
    inputs = data["inputs"]
    main = data["main"]
    relative = data["relative_metrics"]
    brinson = data["brinson_fachler"]
    brinson_summary = brinson["summary"]
    drawdowns = data["drawdowns"]
    factor = data["factor_attribution"]

    sections: list[str] = []

    flow_text = ", ".join(
        f"{flow['date']}: {flow['amount']:+,.0f}" for flow in inputs["flows"]
    )
    sections.append(
        "### Table 1 — Inputs and snapshot\n\n"
        + table(
            ["Item", "Value"],
            [
                ["Frozen snapshot", str(snapshot["date"])],
                ["Price window", f"{snapshot['window_start']} -> {snapshot['window_end']}"],
                ["Trading days", f"{snapshot['trading_days']:,}"],
                [
                    "Latest risk-free rate (as-of)",
                    f"{pct(risk_free['latest_annual_rate'], 3)} on {risk_free['latest_observation_date']}",
                ],
                ["Initial capital", number(inputs["initial_capital"], 0)],
                ["External flows", flow_text],
                [
                    "Canonical deposit policy",
                    "invest deposits at next close"
                    if inputs["invest_deposits_canonical"]
                    else "retain deposits in cash",
                ],
            ],
        )
    )

    weight_rows = [
        [ticker, pct(weight)]
        for ticker, weight in inputs["sample_weights"].items()
    ]
    sections.append(
        "### Table 2 — Sample weights\n\n"
        + table(["Ticker", "Weight"], weight_rows)
    )

    sections.append(
        "### Table 3 — Main performance (canonical buy-and-hold book vs SPY)\n\n"
        + table(
            ["Metric", "Buy-and-hold book", "SPY"],
            [
                ["Final NAV", number(main["ending_nav"], 2), "—"],
                ["Net external flows", number(main["net_external_flows"], 2), "—"],
                ["TWR", pct(main["twr"]), "—"],
                ["MWR / XIRR", pct(main["mwr_xirr"]), "—"],
                ["Annualised return", pct(main["annualised_return"]), pct(main["spy_annualised_return"])],
                ["Annualised volatility", pct(main["annualised_vol"]), pct(main["spy_annualised_vol"])],
                ["Sharpe (dynamic rf)", ratio(main["sharpe"]), ratio(main["spy_sharpe"])],
                ["Maximum drawdown", pct(main["max_drawdown"]), pct(main["spy_max_drawdown"])],
            ],
        )
    )

    deposit_rows = []
    for row in data["deposit_policy"]:
        deposit_rows.append([
            row["policy"],
            number(row["ending_nav"], 0),
            pct(row["annualised_return"]),
            pct(row["annualised_vol"]),
            ratio(row["sharpe"]),
            pct(row["max_drawdown"]),
            pct(row["max_cash_weight"]),
        ])
    sections.append(
        "### Table 4 — Deposit-policy option\n\n"
        "`Invest deposits at next close` is the canonical `buy_and_hold` book; "
        "`Retain deposits in cash` is the same book with positive deposits kept in interest-bearing cash.\n\n"
        + table(
            ["Policy", "Ending NAV", "Annualised return", "Volatility", "Sharpe", "Max drawdown", "Max cash weight"],
            deposit_rows,
        )
    )

    allocation_rows = [
        [row["ticker"], number(row["shares"], 2), number(row["price"], 2), number(row["market_value"], 0), pct(row["weight"])]
        for row in data["latest_allocation"]
    ]
    sections.append(
        "### Table 5 — Latest allocation\n\n"
        + table(["Ticker", "Shares", "Price", "Market value", "Weight"], allocation_rows)
    )

    comparison_rows = []
    for row in data["book_comparison"]:
        comparison_rows.append([
            row["book"],
            pct(row["annualised_return"]),
            pct(row["annualised_vol"]),
            ratio(row["sharpe"]),
            pct(row["max_drawdown"]),
        ])
    sections.append(
        "### Table 6 — Canonical book comparison\n\n"
        + table(["Book / window", "Annualised return", "Annualised volatility", "Sharpe (dynamic rf)", "Maximum drawdown"], comparison_rows)
    )

    sections.append(
        "### Table 7 — Benchmark-relative metrics (monthly vs SPY)\n\n"
        + table(
            ["Metric", "Value"],
            [
                ["Tracking error (annualised)", pct(relative["tracking_error"])],
                ["Information ratio (annualised)", ratio(relative["information_ratio"])],
                ["Beta", ratio(relative["beta"])],
                ["Up capture", pct(relative["up_capture"])],
                ["Down capture", pct(relative["down_capture"])],
                ["Hit rate", pct(relative["hit_rate"])],
                ["Monthly observations", f"{int(relative['n_months'])}"],
            ],
        )
    )

    carino = data["carino_attribution"]
    carino_asset_rows = [[row["name"], pct(row["carino_contribution"])] for row in carino["asset"]]
    carino_sector_rows = [[row["name"], pct(row["carino_contribution"])] for row in carino["sector"]]
    sections.append(
        "### Table 8 — Carino additive attribution to cumulative TWR\n\n"
        f"Carino asset sum: **{pct(carino['sum'])}**; cumulative TWR: **{pct(carino['cumulative_twr'])}**; "
        f"maximum reconciliation error: **{carino['max_reconciliation_error']:.2e}**.\n\n"
        + table(["Asset", "Carino contribution"], carino_asset_rows)
        + "\n\n"
        + table(["Sector", "Carino contribution"], carino_sector_rows)
    )

    arithmetic = data["arithmetic_attribution"]
    arithmetic_asset_rows = [[row["name"], pct(row["sum_daily_returns"])] for row in arithmetic["asset"]]
    arithmetic_sector_rows = [[row["name"], pct(row["sum_daily_returns"])] for row in arithmetic["sector"]]
    sections.append(
        "### Table 9 — Arithmetic daily-sum attribution\n\n"
        f"**{arithmetic['note']}** — daily-sum total **{pct(arithmetic['sum'])}** vs cumulative TWR **{pct(arithmetic['cumulative_twr'])}**.\n\n"
        + table(["Asset", "Sum of daily returns (NOT cumulative)"], arithmetic_asset_rows)
        + "\n\n"
        + table(["Sector", "Sum of daily returns (NOT cumulative)"], arithmetic_sector_rows)
    )

    proxy_text = brinson["proxy"]
    proxy_weight_rows = [
        [sector, pct(weight)]
        for sector, weight in brinson["proxy_sector_weights"].items()
    ]
    sections.append(
        "### Table 10 — Brinson–Fachler benchmark proxy and summary\n\n"
        f"**Proxy documented in the notebook:** {proxy_text}.\n\n"
        + table(["Sector", "Benchmark weight proxy"], proxy_weight_rows)
        + "\n\n"
        + table(
            ["Summary item", "Value"],
            [
                ["Allocation total (sum of months)", pct(brinson_summary["allocation_total"])],
                ["Selection total (sum of months)", pct(brinson_summary["selection_total"])],
                ["Interaction total (sum of months)", pct(brinson_summary["interaction_total"])],
                ["Sum of monthly active returns", pct(brinson_summary["active_return_sum_of_months"])],
                ["Max monthly reconciliation error", f"{brinson_summary['reconciliation_error_max']:.2e}"],
                ["Portfolio cumulative return", pct(brinson_summary["portfolio_cumulative_return"])],
                ["Benchmark cumulative return", pct(brinson_summary["benchmark_cumulative_return"])],
            ],
        )
    )

    brinson_rows = []
    for row in brinson["monthly"]:
        brinson_rows.append([
            row["month"],
            pct(row["portfolio_return"]),
            pct(row["benchmark_return"]),
            pct(row["active_return"]),
            pct(row["allocation"]),
            pct(row["selection"]),
            pct(row["interaction"]),
            f"{row['reconciliation_error']:.2e}",
        ])
    sections.append(
        "### Table 11 — Monthly Brinson–Fachler attribution\n\n"
        + table(
            ["Month", "Portfolio", "Benchmark", "Active", "Allocation", "Selection", "Interaction", "Reconciliation error"],
            brinson_rows,
        )
    )

    drawdown_rows = []
    for row in drawdowns["top5"]:
        drawdown_rows.append([
            row["peak"],
            row["trough"],
            row["recovery"] if row["recovery"] is not None else "open",
            pct(row["depth"]),
            f"{row['duration_days']} days",
            row["status"],
        ])
    sections.append(
        "### Table 12 — Top five drawdown episodes\n\n"
        + table(["Peak", "Trough", "Recovery", "Depth", "Duration", "Status"], drawdown_rows)
    )

    worst_asset_rows = [
        [row["name"], pct(row["simple_contribution"]), pct(row["log_contribution"]), pct(row["share_of_log_loss"], 1)]
        for row in drawdowns["worst_asset"]
    ]
    worst_sector_rows = [
        [row["name"], pct(row["simple_contribution"]), pct(row["log_contribution"]), pct(row["share_of_log_loss"], 1)]
        for row in drawdowns["worst_sector"]
    ]
    worst = drawdowns["top5"][0]
    sections.append(
        "### Table 13 — Worst drawdown decomposition\n\n"
        f"Worst episode: **{worst['peak']} -> {worst['trough']}**, depth **{pct(worst['depth'])}**, "
        f"status **{worst['status']}**, total log decomposition **{pct(drawdowns['worst_total'])}**.\n\n"
        + table(["Position", "Simple contribution", "Log contribution", "Share of log loss"], worst_asset_rows)
        + "\n\n"
        + table(["Sector", "Simple contribution", "Log contribution", "Share of log loss"], worst_sector_rows)
    )

    start_rows = [
        [
            row["start_date"],
            row["end_date"],
            f"{row['trading_days']:,}",
            pct(row["cumulative_twr"]),
            pct(row["annualised_return"]),
            pct(row["annualised_vol"]),
            ratio(row["sharpe"]),
        ]
        for row in data["start_date_sensitivity"]
    ]
    sections.append(
        "### Table 14 — Start-date sensitivity\n\n"
        + table(["Start date", "End date", "Trading days", "Cumulative TWR", "Annualised return", "Annualised volatility", "Sharpe"], start_rows)
    )

    factor_rows = []
    for row in factor["factors"]:
        factor_rows.append([
            row["factor"],
            ratio(row["beta"], 3),
            ratio(row["t_stat"]),
            f"{row['p_value']:.2e}",
            pct(row["annualised_factor_mean"]),
            pct(row["annualised_contribution"]),
        ])
    sections.append(
        "### Table 15 — ETF-proxy factor-return attribution\n\n"
        f"**Proxy model:** {factor['model']}. {factor['proxy_note']}.\n\n"
        + table(["Factor", "Beta", "t-stat", "p-value", "Annualised factor mean", "Annualised contribution"], factor_rows)
        + "\n\n"
        + table(
            ["Summary item", "Value"],
            [
                ["Alpha (annualised)", pct(factor["alpha_annualised"])],
                ["Sum of factor contributions (annualised)", pct(factor["sum_factor_contributions_annualised"])],
                ["Residual (annualised)", pct(factor["residual_annualised"])],
                ["Portfolio excess return (annualised)", pct(factor["portfolio_excess_annualised"])],
                ["Regression R²", ratio(factor["r_squared"], 3)],
                ["Observations", f"{factor['n_observations']:,}"],
                ["Reconciliation error", f"{factor['reconciliation_error']:.2e}"],
            ],
        )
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
