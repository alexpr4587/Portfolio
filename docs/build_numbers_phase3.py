#!/usr/bin/env python3
"""Regenerate numeric tables in the Phase 3 companion from executed notebook results.

The Phase 3 notebook writes ``research/results/phase3_risk_metrics.json`` after
all assertions pass. Use ``--check`` to print the unified diff without writing;
empty output means the companion matches the executed notebook results.
"""

from __future__ import annotations

import argparse
import difflib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS_PATH = ROOT / "research" / "results" / "phase3_risk_metrics.json"
COMPANION_PATH = ROOT / "research" / "notebooks" / "Phases" / "03_risk_lab.md"
START_MARKER = "<!-- AUTO_NUMBERS_START -->"
END_MARKER = "<!-- AUTO_NUMBERS_END -->"


def pct(value: float | None, digits: int = 2) -> str:
    return "—" if value is None else f"{value:.{digits}%}"


def signed(value: float | None, digits: int = 3) -> str:
    return "—" if value is None else f"{value:+.{digits}f}"


def ratio(value: float | None, digits: int = 3) -> str:
    return "—" if value is None else f"{value:.{digits}f}"


def pval(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:.2e}" if value < 1e-4 else f"{value:.4f}"


def num(value: float | None, digits: int = 0) -> str:
    return "—" if value is None else f"{value:,.{digits}f}"


def table(headers: list[str], rows: list[list[str]]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    lines.extend("| " + " | ".join(str(cell).replace("|", "\\|") for cell in row) + " |" for row in rows)
    return "\n".join(lines)


def method_value(row: dict, key: str) -> str:
    if row.get("Status") != "valid":
        return "CF invalid"
    return pct(row.get(key))


def render_block(data: dict) -> str:
    sections: list[str] = []
    summary = data["summary"]
    vol = data["vol_table"]
    drawdowns = data["drawdowns"]
    beta = data["beta"]

    summary_rows = [
        ["Annualised return", pct(summary["Research book"]["annualised_return"]), pct(summary["SPY"]["annualised_return"])],
        ["Annualised volatility", pct(summary["Research book"]["annualised_vol"]), pct(summary["SPY"]["annualised_vol"])],
        ["Skew", signed(summary["Research book"]["skew"]), signed(summary["SPY"]["skew"])],
        ["Excess kurtosis", ratio(summary["Research book"]["excess_kurtosis"], 2), ratio(summary["SPY"]["excess_kurtosis"], 2)],
        ["Sample volatility", pct(vol["Research book"]["Sample vol"]), pct(vol["SPY"]["Sample vol"])],
        ["EWMA volatility (lambda 0.94)", pct(vol["Research book"]["EWMA vol (lambda=0.94)"]), pct(vol["SPY"]["EWMA vol (lambda=0.94)"])],
        ["Latest 21-day realised volatility", pct(vol["Research book"]["Latest 21d realised vol"]), pct(vol["SPY"]["Latest 21d realised vol"])],
        ["Maximum drawdown", pct(drawdowns["book"]["max_drawdown"]), pct(drawdowns["spy"]["max_drawdown"])],
        ["Drawdown peak", drawdowns["book"]["peak_date"], drawdowns["spy"]["peak_date"]],
        ["Drawdown trough", drawdowns["book"]["trough_date"], drawdowns["spy"]["trough_date"]],
        ["Drawdown recovery", drawdowns["book"]["recovery_date"], drawdowns["spy"]["recovery_date"]],
        ["Peak → trough days", str(drawdowns["book"]["peak_to_trough_days"]), str(drawdowns["spy"]["peak_to_trough_days"])],
        ["Trough → recovery days", str(drawdowns["book"]["trough_to_recovery_days"]), str(drawdowns["spy"]["trough_to_recovery_days"])],
    ]
    sections.append(
        "### Table 1 — Return, volatility, drawdown, and beta\n\n"
        f"Downside deviation (MAR=0): **{pct(beta['downside_dev'])}**; excess-return beta vs SPY: "
        f"**{ratio(beta['beta'])}**; R²: **{ratio(beta['r2'])}**; annualised alpha: "
        f"**{pct(beta['alpha_annual'])}**.\n\n"
        + table(["Metric", "Research book", "SPY"], summary_rows)
    )

    cf1 = data["cf_1d_99"]
    cf21 = data["cf_21d_99"]
    cf_rows = [
        ["1D 99%", "CF invalid" if not cf1["valid"] else pct(cf1["var"]), signed(cf1["z_cf"], 3), signed(cf1["skew"], 3), ratio(cf1["ex_kurt"], 2), "yes" if cf1["monotone"] else "no", cf1["reason"]],
        ["21D 99% i.i.d.-scaled", pct(cf21["iid"]["var"]), signed(cf21["iid"]["z_cf"], 3), signed(cf21["iid"]["skew"], 3), ratio(cf21["iid"]["ex_kurt"], 2), "yes" if cf21["iid"]["monotone"] else "no", cf21["iid"]["reason"]],
        ["21D 99% direct overlapping", pct(cf21["direct"]["var"]), signed(cf21["direct"]["z_cf"], 3), signed(cf21["direct"]["skew"], 3), ratio(cf21["direct"]["ex_kurt"], 2), "yes" if cf21["direct"]["monotone"] else "no", cf21["direct"]["reason"]],
    ]
    sections.append(
        "### Table 2 — Cornish-Fisher validity and horizon handling\n\n"
        f"The 1D 99% CF estimate is rejected because **|z_CF| = {abs(cf1['z_cf']):.3f} > 4.0** "
        f"with excess kurtosis **{cf1['ex_kurt']:.2f}**. The 21D i.i.d.-scaled estimate applies "
        "`skew / sqrt(21)` and `excess kurtosis / 21`; the direct estimate measures overlapping "
        "21-day returns instead. The direct and scaled answers are not interchangeable.\n\n"
        + table(["Horizon / estimator", "VaR 99%", "z_CF", "Skew", "Excess kurtosis", "Monotone", "Reason"], cf_rows)
    )

    rows_1d = [
        [row["Method"], pct(row["Confidence"], 0), method_value(row, "VaR"), method_value(row, "ES"), row["Status"]]
        for row in data["all_methods_1d"]
    ]
    sections.append(
        "### Table 3 — One-day VaR/ES across methods\n\n"
        f"Student-t MLE: **nu = {data['student_t_params']['nu']:.2f}**, location "
        f"**{data['student_t_params']['loc']:.5f}**, scale **{data['student_t_params']['scale']:.5f}**. "
        f"GARCH(1,1)-t: mu **{data['garch_params']['mu']:.4f}**, omega **{data['garch_params']['omega']:.5f}**, "
        f"alpha **{data['garch_params']['alpha[1]']:.4f}**, beta **{data['garch_params']['beta[1]']:.4f}**, "
        f"nu **{data['garch_params']['nu']:.2f}**. POT 90% threshold: xi **{data['pot_full']['xi']:.3f}**, "
        f"beta **{data['pot_full']['beta']:.5f}**, **{data['pot_full']['exceedances']}** exceedances.\n\n"
        + table(["Method", "Confidence", "VaR", "ES", "Status"], rows_1d)
    )

    rows_21d = [
        [row["Method"], pct(row["Confidence"], 0), method_value(row, "VaR"), method_value(row, "ES"), row["Status"]]
        for row in data["all_methods_21d"]
    ]
    sections.append(
        "### Table 4 — 21-day VaR/ES across methods\n\n"
        "Historical, Student-t, and POT are fitted directly to overlapping 21-day returns; the normal "
        "model uses 21-day mean and volatility; CF is shown in both i.i.d.-scaled and direct forms.\n\n"
        + table(["Method", "Confidence", "VaR", "ES", "Status"], rows_21d)
    )

    backtest_rows = []
    for row in data["backtest"]:
        backtest_rows.append([
            row["Method"], pct(row["Confidence"], 0), str(row["Observations"]), str(row["Exceptions"]),
            pct(row["Exception rate"]), pct(row["Expected rate"]), pval(row["Kupiec p"]),
            pval(row["Christoffersen p"]), pval(row["Conditional coverage p"]),
        ])
    fit_failures_text = ", ".join(
        f"{method}: {count}" for method, count in data["backtest_fit_failures"].items()
    )
    sections.append(
        "### Table 5 — Rolling 250-day VaR backtests\n\n"
        f"Backtest observations: **{data['backtest'][0]['Observations']:,}**; fit fallbacks: "
        f"**{fit_failures_text}**. P-values below 0.05 reject the null of correct "
        "exception frequency (Kupiec), exception independence (Christoffersen), or both (conditional coverage).\n\n"
        + table(["Method", "Confidence", "Obs", "Exceptions", "Exception rate", "Expected rate", "Kupiec p", "Christoffersen p", "Conditional coverage p"], backtest_rows)
    )

    threshold_rows = [
        [
            pct(row["threshold_q"], 0), pct(row["threshold_loss"]), str(row["exceedances"]),
            ratio(row["xi"]), ratio(row["beta"], 5), pct(row["VaR99"]), pct(row["ES99"]),
        ]
        for row in data["pot_threshold_sensitivity"]
    ]
    sections.append(
        "### Table 6 — POT threshold sensitivity\n\n"
        "The 85%–97% loss-quantile sweep checks whether the GPD shape, scale, and 99% tail "
        "estimates are stable enough to report. The 90% row is the headline POT model.\n\n"
        + table(["Threshold q", "Threshold loss", "Exceedances", "xi", "beta", "VaR 99%", "ES 99%"], threshold_rows)
    )

    cond_rows = []
    for confidence, row in data["conditional_evt"].items():
        cond_rows.append([
            pct(float(confidence), 0), ratio(row["standardised_VaR"]), ratio(row["standardised_ES"]),
            pct(row["conditional_VaR"]), pct(row["conditional_ES"]), pct(row["sigma_next"]),
        ])
    sections.append(
        "### Table 7 — Conditional EVT on GARCH-standardised residuals\n\n"
        "The POT tail is fitted to standardised residual losses, then mapped back through the "
        "next-day conditional mean and volatility.\n\n"
        + table(["Confidence", "Standardised VaR", "Standardised ES", "Conditional VaR", "Conditional ES", "Next-day sigma"], cond_rows)
    )

    regime_rows = []
    for ticker, row in data["regime_rate_betas"].items():
        regime_rows.append([ticker, signed(row["2005-2015"]), signed(row["2016-2021"]), signed(row["2022+"])])
    regime_rows.append([
        "Portfolio +200bp shock", pct(data["regime_portfolio_shock"]["2005-2015"]),
        pct(data["regime_portfolio_shock"]["2016-2021"]), pct(data["regime_portfolio_shock"]["2022+"]),
    ])
    sections.append(
        "### Table 8 — Regime-split rate betas and +200bp portfolio shocks\n\n"
        "Betas are per 1 percentage-point change in the 10-year yield; the portfolio rows are "
        "weighted linear shocks. The sign flip after 2021 is the central warning against a single "
        "full-sample rate beta.\n\n"
        + table(["Ticker", "2005–2015", "2016–2021", "2022+"], regime_rows)
    )

    curve_rows = []
    for ticker, row in data["three_factor_betas"].items():
        curve_rows.append([
            ticker, signed(row["level_change"]), signed(row["slope_change"]),
            signed(row["curvature_proxy_change"], 4),
        ])
    curve_shock = data["curve_shock"]
    sections.append(
        "### Table 9 — Three-factor curve-proxy betas\n\n"
        f"Portfolio curve shocks: level +200bp **{pct(curve_shock['level_+200bp'])}**, "
        f"slope +100bp **{pct(curve_shock['slope_+100bp'])}**, curvature proxy +1 "
        f"**{pct(curve_shock['curvature_proxy_+1'])}**. With only `^IRX` and `^TNX`, the curvature "
        "proxy is `diff((TNX - IRX)^2)` and is diagnostic, not a true butterfly factor; its +1 unit "
        "is a change in squared yield spread, not 1bp.\n\n"
        + table(["Ticker", "Level", "Slope", "Curvature proxy"], curve_rows)
    )

    joint_rows = []
    for ticker, row in data["joint_scenario"]["details"].items():
        joint_rows.append([
            ticker, pct(row["weight"]), ratio(row["joint_beta_spy"]), ratio(row["joint_beta_rate_per_1pp"]),
            pct(row["equity_-20"]), pct(row["rates_+200bp"]), pct(row["combined_joint_scenario"]),
            pct(row["weighted_combined"]),
        ])
    joint_rows.append(["Portfolio", "100%", "—", "—", "—", "—", "—", pct(data["joint_scenario"]["return"])])
    sections.append(
        "### Table 10 — Joint equity-rate regression scenario\n\n"
        f"Combined scenario return: **{pct(data['joint_scenario']['return'])}** for equity −20% and "
        "rates +200bp in the same per-stock regression. This replaces the old additive combination "
        "of two separately estimated responses.\n\n"
        + table(["Ticker", "Weight", "SPY beta", "Rate beta", "Equity −20%", "Rates +200bp", "Combined", "Weighted"], joint_rows)
    )

    liq = data["liquidity"]
    liq_rows = []
    for row in liq["positions"]:
        liq_rows.append([
            row["ticker"], pct(row["weight"]), num(row["price"], 2), num(row["adv_shares"]),
            row["adv_source"], ratio(row["spread_bps"], 1), row["quote_source"],
            num(row["position_value"]), ratio(row["days_to_liquidate"], 4),
            num(row["spread_cost"], 0), num(row["impact_cost"], 0), pct(row["total_cost_pct_portfolio"], 3),
        ])
    sections.append(
        "### Table 11 — Position-level liquidity cost\n\n"
        f"Assumed portfolio value **${liq['portfolio_value']:,.0f}**; participation **{pct(liq['participation_rate'], 0)}** "
        f"of ADV. Total exit cost **${liq['total_exit_cost']:,.0f}** (**{pct(liq['total_exit_cost_pct'], 3)}** of "
        f"portfolio); liquidity-adjusted 99% VaR/ES **{pct(liq['liquidity_adjusted_VaR_99'])} / "
        f"{pct(liq['liquidity_adjusted_ES_99'])}**. Crossed or >100bp quotes fall back to config spreads.\n\n"
        + table(["Ticker", "Weight", "Price", "ADV shares", "ADV source", "Spread bp", "Quote source", "Position value", "Days to liquidate", "Spread cost", "Impact cost", "Cost % portfolio"], liq_rows)
    )

    tail_rows = []
    for row in sorted(data["tail_dependence"], key=lambda item: item["lambda_5pct"], reverse=True)[:15]:
        tail_rows.append([
            row["pair"], ratio(row["corr"], 2), pct(row["lambda_1pct"], 1), pct(row["lambda_2_5pct"], 1),
            pct(row["lambda_5pct"], 1), pct(row["lambda_10pct"], 1), ratio(row["t_copula_rho"], 2),
            ratio(row["t_copula_nu"], 1), pct(row["gaussian_joint_5pct"]), pct(row["t_copula_joint_5pct"]),
            pct(row["empirical_joint_5pct"]),
        ])
    sections.append(
        "### Table 12 — Tail dependence and t-copula comparison (top 15 by 5% coefficient)\n\n"
        f"All **{len(data['tail_dependence'])}** asset/benchmark pairs exclude portfolio-vs-component "
        "pairs. `lambda_L(q) = P(U <= q, V <= q) / q`; joint 5% probabilities compare the Gaussian "
        "and fitted Student-t copulas with the empirical co-exceedance rate. The full 36-pair table is in the JSON.\n\n"
        + table(["Pair", "Corr", "lambda 1%", "lambda 2.5%", "lambda 5%", "lambda 10%", "t rho", "t nu", "Gaussian joint 5%", "t joint 5%", "Empirical joint 5%"], tail_rows)
    )

    component_rows = []
    for row in data["component_var"]:
        if row["confidence"] != 0.99:
            continue
        component_rows.append([
            row["ticker"], pct(row["weight"]), ratio(row["marginal_VaR_parametric"], 4),
            pct(row["component_VaR_parametric"]), ratio(row["marginal_VaR_historical"], 4),
            pct(row["component_VaR_historical"]), f"{row['historical_closure_error']:.2e}",
        ])
    param_sum = sum(row["component_VaR_parametric"] for row in data["component_var"] if row["confidence"] == 0.99)
    hist_sum = sum(row["component_VaR_historical"] for row in data["component_var"] if row["confidence"] == 0.99)
    sections.append(
        "### Table 13 — Component and marginal VaR at 99%\n\n"
        f"Parametric component VaRs sum to **{pct(param_sum)}**, the zero-mean parametric VaR. "
        f"Historical component VaRs sum to **{pct(hist_sum)}**; the finite-difference closure error "
        "is reported per row. Parametric marginal VaR is positive because the loss quantile uses "
        "`z = Phi^{-1}(alpha) > 0`.\n\n"
        + table(["Ticker", "Weight", "Marginal VaR parametric", "Component VaR parametric", "Marginal VaR historical", "Component VaR historical", "Closure error"], component_rows)
    )

    factor = data["factor_attribution"]
    factor_rows = []
    for row in factor["factor_table"]:
        factor_rows.append([
            row["factor"], ratio(row["portfolio_exposure"]), f"{row['variance_contribution']:.2e}",
            pct(row["share_of_factor_variance"], 1), pct(row["share_of_total_variance"], 1),
        ])
    sections.append(
        "### Table 14 — Factor attribution with honest ETF proxies\n\n"
        f"Annualised alpha on excess returns: **{pct(factor['alpha_annual_excess'])}**; factor volatility "
        f"**{pct(factor['factor_vol_annual'])}**, specific volatility **{pct(factor['specific_vol_annual'])}**, "
        f"total model volatility **{pct(factor['total_model_vol_annual'])}**. `QUALITY_PROXY = QUAL - SPY` "
        "and `LOW_VOL_PROXY = USMV - SPY`; these are not official Fama-French profitability or investment factors.\n\n"
        + table(["Factor", "Portfolio exposure", "Variance contribution", "Share of factor variance", "Share of total variance"], factor_rows)
    )

    ewma = data["ewma_corr"]
    scenario_rows = []
    for name, row in data["scenario_table"].items():
        scenario_rows.append([name, pct(row["annualised_vol"]), pct(row["normal_VaR_99_1D"])])
    sections.append(
        "### Table 15 — EWMA correlation and volatility/correlation scenarios\n\n"
        f"Latest average pairwise correlation: EWMA **{ratio(ewma['latest'])}**, 60-day "
        f"**{ratio(ewma['rolling_60_latest'])}**, 120-day **{ratio(ewma['rolling_120_latest'])}**. "
        "The correlation-spike scenario uses the Phase 6 high-vol covariance if present; otherwise "
        "it uses the documented constant 0.75 correlation matrix.\n\n"
        + table(["Scenario", "Annualised volatility", "Normal VaR 99% (1D)"], scenario_rows)
    )

    stress_rows = []
    for name, row in data["stress_table"].items():
        stress_rows.append([
            name, str(row["days"]), pct(row["research_book_return"]),
            pct(row["research_book_max_dd"]), pct(row["spy_return"]),
        ])
    sections.append(
        "### Table 16 — Historical replay stress tests\n\n"
        + table(["Scenario", "Days", "Research book return", "Research book max drawdown", "SPY return"], stress_rows)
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
