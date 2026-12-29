"""Factor-model helpers: local Ken French loader, ETF proxies, predictive tests."""

from __future__ import annotations

from io import StringIO
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import statsmodels.api as sm

from src.forecast_eval import diebold_mariano, rmse  # reused metrics


PROXY_COLUMNS = ["MKT", "SMB", "HML", "QUAL_SPY", "USMV_SPY"]
OFFICIAL_COLUMNS = ["MKT", "SMB", "HML", "RMW", "CMA", "MOM"]


def _clean_factor_frame(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    out.index = pd.to_datetime(out.index)
    out = out.sort_index()
    out = out.apply(pd.to_numeric, errors="coerce")
    # French files are normally in percent; caller handles conversion.
    return out


def _read_french_csv(path: Path, required_any: tuple[str, ...]) -> pd.DataFrame:
    """Read a Ken French CSV while skipping preamble/footer rows."""
    lines = path.read_text(errors="ignore").splitlines()
    header_idx = None
    for i, line in enumerate(lines[:40]):
        low = line.lower()
        if "," in line and any(token.lower() in low for token in required_any):
            header_idx = i
            break
    if header_idx is None:
        raise ValueError(f"Could not locate a factor header row in {path}")
    raw = pd.read_csv(StringIO("\n".join(lines[header_idx:])), skipinitialspace=True)
    raw.columns = [str(c).strip() for c in raw.columns]
    date_col = raw.columns[0]
    dates = pd.to_datetime(
        raw[date_col].astype(str).str.strip(), errors="coerce", format="mixed"
    )
    if dates.isna().sum() > raw.shape[0] * 0.5:
        dates = pd.to_datetime(
            raw[date_col].astype(str).str.strip(), errors="coerce", format="%Y%m%d"
        )
    raw = raw.loc[dates.notna()].copy()
    raw.index = pd.DatetimeIndex(dates.loc[dates.notna()])
    raw = raw.drop(columns=[date_col])
    raw = raw.apply(pd.to_numeric, errors="coerce")
    return raw


def _display_factor_dir(folder: Path) -> str:
    """Return a repo-relative display path without local home directories."""
    folder = Path(folder)
    if folder.is_absolute():
        try:
            rel = folder.resolve().relative_to(Path.cwd().resolve())
        except ValueError:
            parts = folder.parts
            if "research" in parts:
                rel = Path(*parts[parts.index("research"):])
            else:
                rel = Path(folder.name)
    else:
        rel = folder
    text = rel.as_posix()
    return text if text.startswith("./") else f"./{text}"


def load_french_factors(
    factor_dir: str | Path,
    start: str | None = None,
    end: str | None = None,
) -> tuple[pd.DataFrame | None, str]:
    """Load official Ken French FF5 + momentum daily factors from local CSV.

    Expected file (inside ``factor_dir``):
      ``french_factors_daily.csv`` with columns
      Date,Mkt-RF,SMB,HML,RMW,CMA,Mom,RF (values in percent).

    Also accepts separate ``F-F_Research_Data_5_Factors_2x3_daily.csv`` and
    ``F-F_Momentum_Factor_daily.csv`` files.  Nothing is downloaded.
    """
    folder = Path(factor_dir)
    combined = folder / "french_factors_daily.csv"
    if combined.exists():
        raw = _read_french_csv(combined, ("Mkt-RF", "SMB", "HML"))
        raw = raw.rename(columns={"Mkt-RF": "MKT", "Mom": "MOM"})
        needed = ["MKT", "SMB", "HML", "RMW", "CMA", "MOM", "RF"]
        missing = [c for c in needed if c not in raw.columns]
        if missing:
            return None, f"Official factor CSV missing columns: {missing}; using ETF proxies."
        factors = raw[needed] / 100.0
        factors = factors.sort_index().dropna(how="all")
        if start is not None:
            factors = factors.loc[factors.index >= pd.Timestamp(start)]
        if end is not None:
            factors = factors.loc[factors.index <= pd.Timestamp(end)]
        return factors, "Loaded official Ken French FF5 + momentum daily factors from local CSV."

    five = folder / "F-F_Research_Data_5_Factors_2x3_daily.csv"
    mom = folder / "F-F_Momentum_Factor_daily.csv"
    if five.exists() and mom.exists():
        f5 = _read_french_csv(five, ("Mkt-RF", "SMB", "HML")).rename(columns={"Mkt-RF": "MKT"})
        mm = _read_french_csv(mom, ("Mom",))
        mom_col = [c for c in mm.columns if c.strip().lower().startswith("mom")][0]
        mm = mm.rename(columns={mom_col: "MOM"})
        raw = f5.join(mm[["MOM"]], how="inner")
        needed = ["MKT", "SMB", "HML", "RMW", "CMA", "MOM", "RF"]
        if any(c not in raw.columns for c in needed):
            return None, "Official French CSVs are missing required columns; using ETF proxies."
        factors = raw[needed] / 100.0
        factors = factors.sort_index().dropna(how="all")
        if start is not None:
            factors = factors.loc[factors.index >= pd.Timestamp(start)]
        if end is not None:
            factors = factors.loc[factors.index <= pd.Timestamp(end)]
        return factors, "Loaded official Ken French FF5 + momentum daily factors from split CSVs."

    message = (
        f"Official Ken French daily factors not found in {_display_factor_dir(folder)}. Expected "
        "french_factors_daily.csv (Date,Mkt-RF,SMB,HML,RMW,CMA,Mom,RF in percent); "
        "see research/data/factors/README.md. Using renamed ETF proxies instead."
    )
    return None, message


def build_factors(
    prices: pd.DataFrame,
    rf_daily: pd.Series,
    factor_dir: str | Path,
    start: str | None = "2015-01-01",
) -> tuple[pd.DataFrame, str, str]:
    """Return factors, source label, and warning/status message.

    When official factors are absent, investable proxies are built and named
    honestly: ``QUAL_SPY`` (quality proxy) and ``USMV_SPY`` (low-vol proxy),
    never RMW/CMA.
    """
    official, message = load_french_factors(factor_dir, start=start)
    if official is not None:
        official = official.copy()
        official["RF"] = official["RF"].reindex(official.index).ffill()
        return official, "official_french", message

    needed = ["SPY", "IWM", "IWD", "IWF", "QUAL", "USMV"]
    missing = [c for c in needed if c not in prices.columns]
    if missing:
        raise ValueError(f"ETF factor proxies missing columns: {missing}")
    proxy_prices = prices[needed].dropna()
    rets = proxy_prices.pct_change().dropna()
    rf = rf_daily.reindex(rets.index).ffill().fillna(0.0)
    factors = pd.DataFrame(index=rets.index)
    factors["MKT"] = rets["SPY"] - rf
    factors["SMB"] = rets["IWM"] - rets["SPY"]
    factors["HML"] = rets["IWD"] - rets["IWF"]
    factors["QUAL_SPY"] = rets["QUAL"] - rets["SPY"]
    factors["USMV_SPY"] = rets["USMV"] - rets["SPY"]
    factors["RF"] = rf
    return factors, "etf_proxies", message


def factor_model_specs(source: str) -> dict[str, list[str]]:
    """Model column sets for official factors or renamed proxies."""
    if source == "official_french":
        return {
            "CAPM": ["MKT"],
            "FF3": ["MKT", "SMB", "HML"],
            "FF5+MOM": ["MKT", "SMB", "HML", "RMW", "CMA", "MOM"],
        }
    return {
        "CAPM": ["MKT"],
        "FF3 proxy": ["MKT", "SMB", "HML"],
        "FF5 quality/low-vol proxy": ["MKT", "SMB", "HML", "QUAL_SPY", "USMV_SPY"],
    }


def _ols_predictions(
    x_train: pd.DataFrame,
    y_train: pd.Series,
    x_test: pd.DataFrame,
) -> tuple[np.ndarray, Any]:
    x_tr = sm.add_constant(x_train, has_constant="add")
    x_te = sm.add_constant(x_test, has_constant="add")
    fit = sm.OLS(y_train, x_tr).fit()
    return np.asarray(x_te @ fit.params, dtype=float), fit


def contemporaneous_factor_fit(
    stock_excess: pd.DataFrame,
    factors: pd.DataFrame,
    factor_cols: list[str],
    train_end: str = "2021-12-31",
) -> pd.DataFrame:
    """In-sample and test-period *contemporaneous* factor fits.

    The test-period metric is explicitly named ``contemporaneous_test_R2`` and
    is not a forecast evaluation: factor returns and stock returns share the
    same timestamp.
    """
    common = stock_excess.index.intersection(factors.index)
    y = stock_excess.loc[common]
    f = factors.loc[common]
    train_mask = common <= pd.Timestamp(train_end)
    test_mask = common > pd.Timestamp(train_end)
    rows = []
    for ticker in y.columns:
        _, fit = _ols_predictions(
            f.loc[train_mask, factor_cols],
            y.loc[train_mask, ticker],
            f.loc[train_mask, factor_cols],
        )
        pred_test, _ = _ols_predictions(
            f.loc[train_mask, factor_cols],
            y.loc[train_mask, ticker],
            f.loc[test_mask, factor_cols],
        )
        sse = float(np.sum((y.loc[test_mask, ticker].to_numpy() - pred_test) ** 2))
        sst = float(np.sum((y.loc[test_mask, ticker] - y.loc[test_mask, ticker].mean()) ** 2))
        rows.append(
            {
                "ticker": ticker,
                "contemporaneous_train_R2": float(fit.rsquared),
                "contemporaneous_test_R2": float(1.0 - sse / sst) if sst > 0 else np.nan,
                "alpha_ann": float(fit.params.get("const", 0.0) * 252.0),
            }
        )
    return pd.DataFrame(rows).set_index("ticker")


def predictive_factor_evaluation(
    returns: pd.DataFrame,
    factors: pd.DataFrame,
    factor_cols: list[str],
    rf_daily: pd.Series,
    train_end: str = "2021-12-31",
    rolling_window: int = 252,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """True lagged-factor predictive test with rolling betas through t-1.

    At prediction date t, betas are estimated by OLS on the prior
    ``rolling_window`` trading days using data through t-1, and the predictor is
    the factor return at t-1.  The target is stock excess return at t; the
    baseline is the expanding historical mean excess return through t-1.  The
    reported OOS R² is Campbell-Thompson ``1 - SSE_model / SSE_historical``.
    """
    common = returns.index.intersection(factors.index)
    y_all = returns.loc[common].sub(
        rf_daily.reindex(common).ffill().fillna(0.0), axis=0
    )
    f_all = factors.loc[common, factor_cols].copy()
    test_dates = common[common > pd.Timestamp(train_end)]
    rows = []
    pred_frames = []
    for ticker in y_all.columns:
        preds = []
        naive = []
        actual = []
        dates = []
        for pos in range(len(common)):
            date = common[pos]
            if date < pd.Timestamp(train_end) + pd.Timedelta(days=1):
                continue
            if pos < rolling_window + 1:
                continue
            # Beta estimation data through t-1.
            tr_slice = slice(pos - rolling_window, pos)
            x_tr = sm.add_constant(
                f_all.iloc[tr_slice].to_numpy(dtype=float), has_constant="add"
            )
            y_tr = y_all.iloc[tr_slice][ticker].to_numpy(dtype=float)
            beta, *_ = np.linalg.lstsq(x_tr, y_tr, rcond=None)
            # Predict t using factors observed at t-1.
            x_pred = np.r_[1.0, f_all.iloc[pos - 1].to_numpy(dtype=float)]
            pred = float(x_pred @ beta)
            hist_mean = float(y_all.iloc[:pos][ticker].mean())
            preds.append(pred)
            naive.append(hist_mean)
            actual.append(float(y_all.iloc[pos][ticker]))
            dates.append(date)
        actual_s = pd.Series(actual, index=pd.DatetimeIndex(dates), name="actual")
        pred_s = pd.Series(preds, index=actual_s.index, name=ticker)
        naive_s = pd.Series(naive, index=actual_s.index, name="naive_mean")
        pred_frames.append(pd.DataFrame({"pred": pred_s, "naive": naive_s, "actual": actual_s}))
        sse_model = float(np.sum((actual_s - pred_s) ** 2))
        sse_naive = float(np.sum((actual_s - naive_s) ** 2))
        oos_r2 = 1.0 - sse_model / sse_naive if sse_naive > 0 else np.nan
        dm_stat, dm_p = diebold_mariano(actual_s, pred_s, naive_s)
        wins = _subperiod_wins(actual_s, pred_s, naive_s, higher_is_better_error=False)
        rows.append(
            {
                "ticker": ticker,
                "predictive_OOS_R2": oos_r2,
                "RMSE": rmse(actual_s, pred_s),
                "naive_RMSE": rmse(actual_s, naive_s),
                "DM_stat": dm_stat,
                "DM_pvalue": dm_p,
                "subperiod_wins": wins,
                "n_predictions": len(actual_s),
            }
        )
    return pd.DataFrame(rows).set_index("ticker"), pred_frames


def _subperiod_wins(
    actual: pd.Series,
    pred: pd.Series,
    naive: pd.Series,
    higher_is_better_error: bool = False,
) -> int:
    """Count of 3 equal time chunks where the model beats the naive forecast."""
    n = len(actual)
    if n == 0:
        return 0
    chunks = np.array_split(np.arange(n), 3)
    wins = 0
    for idx in chunks:
        if len(idx) == 0:
            continue
        model_err = float(np.mean((actual.iloc[idx] - pred.iloc[idx]) ** 2))
        naive_err = float(np.mean((actual.iloc[idx] - naive.iloc[idx]) ** 2))
        if (model_err < naive_err) if not higher_is_better_error else (model_err > naive_err):
            wins += 1
    return wins
