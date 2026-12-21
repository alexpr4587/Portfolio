"""Single walk-forward forecasting framework for Phase 6.

Design invariants
-----------------
* Every row of the supervised frame at date ``t`` contains only features built
  from data at or before ``t-1`` (all features are shifted).
* At a refit for target date ``t``, training labels end at least ``embargo``
  trading days before ``t``.  The default is expanding history (optional
  trailing ``train_window`` for expensive neural refits), one-step-ahead
  forecasts, a 5-day embargo, and refits every 21 trading days.
* The benchmark is an expanding historical mean known through ``t-1``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import TimeSeriesSplit
from sklearn.neural_network import MLPRegressor
from sklearn.preprocessing import StandardScaler
from statsmodels.tsa.arima.model import ARIMA
from xgboost import XGBRegressor
from lightgbm import LGBMRegressor


TRADING_DAYS = 252


# ---------------------------------------------------------------------------
# Metrics and tests
# ---------------------------------------------------------------------------
def rmse(y_true: pd.Series | np.ndarray, y_pred: pd.Series | np.ndarray) -> float:
    a, b = _aligned_arrays(y_true, y_pred)
    return float(np.sqrt(np.mean((a - b) ** 2)))


def mae(y_true: pd.Series | np.ndarray, y_pred: pd.Series | np.ndarray) -> float:
    a, b = _aligned_arrays(y_true, y_pred)
    return float(np.mean(np.abs(a - b)))


def oos_r2(
    y_true: pd.Series | np.ndarray,
    y_pred: pd.Series | np.ndarray,
    y_naive: pd.Series | np.ndarray,
) -> float:
    """Campbell-Thompson OOS R²: 1 - SSE(model) / SSE(historical mean)."""
    y = np.asarray(y_true, dtype=float)
    p = np.asarray(y_pred, dtype=float)
    n = np.asarray(y_naive, dtype=float)
    if len(y) == 0:
        return float("nan")
    sse_m = float(np.sum((y - p) ** 2))
    sse_n = float(np.sum((y - n) ** 2))
    return 1.0 - sse_m / sse_n if sse_n > 0 else float("nan")


def directional_accuracy(
    y_true: pd.Series | np.ndarray,
    y_pred: pd.Series | np.ndarray,
) -> float:
    a, b = _aligned_arrays(y_true, y_pred)
    mask = (a != 0) & (b != 0)
    if not mask.any():
        return float("nan")
    return float(np.mean(np.sign(a[mask]) == np.sign(b[mask])))


def information_coefficient(
    y_true: pd.Series | np.ndarray,
    y_pred: pd.Series | np.ndarray,
) -> float:
    a, b = _aligned_arrays(y_true, y_pred)
    if len(a) < 3 or np.std(a) == 0 or np.std(b) == 0:
        return float("nan")
    return float(stats.spearmanr(a, b).correlation)


def long_short_signal_sharpe(
    returns: pd.Series,
    signal: pd.Series,
    cost_bps: float = 10.0,
) -> float:
    """Daily long/short sign strategy Sharpe, net of linear turnover costs."""
    r, s = returns.align(signal, join="inner")
    pos = np.sign(s.fillna(0.0).to_numpy(dtype=float))
    prev = np.r_[0.0, pos[:-1]]
    turnover = np.abs(pos - prev)
    net = pos * r.to_numpy(dtype=float) - turnover * float(cost_bps) / 10_000.0
    sd = float(np.std(net, ddof=1))
    if sd <= 0 or len(net) < 2:
        return float("nan")
    return float(np.mean(net) / sd * np.sqrt(TRADING_DAYS))


def diebold_mariano(
    y_true: pd.Series | np.ndarray,
    pred_model: pd.Series | np.ndarray,
    pred_benchmark: pd.Series | np.ndarray,
    h: int = 1,
    loss: str = "squared",
) -> tuple[float, float]:
    """Diebold-Mariano test for equal predictive accuracy.

    Positive statistic means the model has larger loss than the benchmark.
    Uses a Newey-West style long-run variance with lag ``h - 1``.
    """
    if isinstance(y_true, pd.Series) and isinstance(pred_model, pd.Series) and isinstance(pred_benchmark, pd.Series):
        idx = y_true.index.intersection(pred_model.index).intersection(pred_benchmark.index)
        y = y_true.loc[idx].to_numpy(dtype=float)
        p1 = pred_model.loc[idx].to_numpy(dtype=float)
        p2 = pred_benchmark.loc[idx].to_numpy(dtype=float)
    else:
        y = np.asarray(y_true, dtype=float)
        p1 = np.asarray(pred_model, dtype=float)
        p2 = np.asarray(pred_benchmark, dtype=float)
    mask = np.isfinite(y) & np.isfinite(p1) & np.isfinite(p2)
    y, p1, p2 = y[mask], p1[mask], p2[mask]
    if len(y) < 5:
        return float("nan"), float("nan")
    if loss == "squared":
        d = (y - p1) ** 2 - (y - p2) ** 2
    elif loss == "absolute":
        d = np.abs(y - p1) - np.abs(y - p2)
    else:
        raise ValueError(f"Unknown loss: {loss}")
    n = len(d)
    mean_d = float(np.mean(d))
    centered = d - mean_d
    lrv = float(np.mean(centered**2))
    for lag in range(1, max(int(h), 1)):
        gamma = float(np.mean(centered[lag:] * centered[:-lag]))
        lrv += 2.0 * (1.0 - lag / float(h)) * gamma
    if lrv <= 0:
        stat = 0.0 if abs(mean_d) < 1e-15 else np.sign(mean_d) * np.inf
        return float(stat), (1.0 if abs(mean_d) < 1e-15 else 0.0)
    stat = mean_d / np.sqrt(lrv / n)
    pval = float(2.0 * stats.norm.sf(abs(stat)))
    return float(stat), pval


def _aligned_arrays(a: Any, b: Any) -> tuple[np.ndarray, np.ndarray]:
    if isinstance(a, pd.Series) and isinstance(b, pd.Series):
        idx = a.index.intersection(b.index)
        x = a.loc[idx].to_numpy(dtype=float)
        y = b.loc[idx].to_numpy(dtype=float)
    else:
        x = np.asarray(a, dtype=float)
        y = np.asarray(b, dtype=float)
    mask = np.isfinite(x) & np.isfinite(y)
    return x[mask], y[mask]


def subperiod_wins(
    y_true: pd.Series,
    pred_model: pd.Series,
    pred_baseline: pd.Series,
    n_subperiods: int = 3,
) -> int:
    """Count equal chronological chunks where model squared error is lower."""
    idx = y_true.index.intersection(pred_model.index).intersection(pred_baseline.index)
    y = y_true.loc[idx].to_numpy(dtype=float)
    p = pred_model.loc[idx].to_numpy(dtype=float)
    b = pred_baseline.loc[idx].to_numpy(dtype=float)
    n = len(y)
    if n == 0:
        return 0
    wins = 0
    for chunk in np.array_split(np.arange(n), n_subperiods):
        if len(chunk) == 0:
            continue
        model_err = float(np.mean((y[chunk] - p[chunk]) ** 2))
        base_err = float(np.mean((y[chunk] - b[chunk]) ** 2))
        if model_err < base_err:
            wins += 1
    return wins


# ---------------------------------------------------------------------------
# Causal feature engineering
# ---------------------------------------------------------------------------
def build_supervised_frame(
    returns: pd.Series | pd.DataFrame,
    target_col: str | None = None,
    exog: pd.DataFrame | None = None,
    lags: tuple[int, ...] = tuple(range(1, 22)),
    exog_lags: int = 5,
    vol_windows: tuple[int, ...] = (21, 63),
) -> pd.DataFrame:
    """Build one target column and strictly lagged feature columns."""
    if isinstance(returns, pd.Series):
        target_col = target_col or returns.name or "target"
        df = returns.to_frame(name=target_col)
    else:
        df = returns.copy()
        target_col = target_col or df.columns[0]
    if target_col not in df.columns:
        raise ValueError(f"{target_col} not in returns")
    out = pd.DataFrame(index=df.index)
    out["target"] = df[target_col].astype(float)
    for lag in lags:
        out[f"ret_lag_{int(lag)}"] = df[target_col].shift(int(lag))
    for window in vol_windows:
        out[f"vol_{int(window)}"] = df[target_col].rolling(int(window)).std().shift(1)
    if exog is not None:
        for col in exog.columns:
            for lag in range(1, int(exog_lags) + 1):
                out[f"{col}_lag_{lag}"] = exog[col].shift(lag)
    return out


def feature_columns(frame: pd.DataFrame, target_col: str = "target") -> list[str]:
    return [c for c in frame.columns if c != target_col]


# ---------------------------------------------------------------------------
# Generic walk-forward runner
# ---------------------------------------------------------------------------
def _prepare_walk_forward_blocks(
    df: pd.DataFrame,
    test_start: str,
    refit_every: int,
    embargo: int,
    min_train: int,
    target_col: str,
    train_window: int | None = None,
) -> tuple[pd.Series, list[dict[str, Any]]]:
    feat_cols = feature_columns(df, target_col)
    test_positions = [
        i for i, date in enumerate(df.index) if date >= pd.Timestamp(test_start)
    ]
    naive = df[target_col].shift(1).expanding().mean()
    blocks: list[dict[str, Any]] = []
    last_refit_test_idx: int | None = None
    for j, pos in enumerate(test_positions):
        if last_refit_test_idx is None or (j - last_refit_test_idx) >= int(refit_every):
            cutoff = pos - 1 - int(embargo)
            if cutoff < int(min_train) - 1:
                continue
            fit_start = 0 if train_window is None else max(0, cutoff + 1 - int(train_window))
            candidate = df.iloc[fit_start : cutoff + 1]
            if len(candidate.dropna(subset=[target_col] + feat_cols)) < int(min_train):
                continue
            blocks.append(
                {
                    "fit_start": int(fit_start),
                    "fit_end": int(cutoff),
                    "pred_positions": [],
                }
            )
            last_refit_test_idx = j
        if not blocks:
            continue
        blocks[-1]["pred_positions"].append(int(pos))
    return naive, blocks


def _assemble_walk_forward(
    rows: list[dict[str, Any]], refit_count: int, embargo: int, refit_every: int
) -> pd.DataFrame:
    result = pd.DataFrame(rows)
    if not result.empty:
        result = result.sort_values("date").drop_duplicates("date").set_index("date")
    result.attrs["refits"] = int(refit_count)
    result.attrs["embargo"] = int(embargo)
    result.attrs["refit_every"] = int(refit_every)
    return result


def walk_forward_predictions(
    data: pd.DataFrame,
    model_factory: Callable[[], Any],
    test_start: str = "2022-01-01",
    refit_every: int = 21,
    embargo: int = 5,
    min_train: int = 252,
    target_col: str = "target",
    train_window: int | None = None,
) -> pd.DataFrame:
    """One-step-ahead walk-forward with refits and an embargo.

    Training uses data ending ``embargo`` trading days before the refit date.
    With ``train_window=None`` the history is expanding; otherwise it is a
    trailing rolling window.  Returns a DataFrame indexed by prediction date
    with columns ``actual``, ``prediction`` and ``naive_mean``.
    """
    df = data.sort_index().copy()
    feat_cols = feature_columns(df, target_col)
    naive, blocks = _prepare_walk_forward_blocks(
        df, test_start, refit_every, embargo, min_train, target_col, train_window
    )
    rows: list[dict[str, Any]] = []
    refit_count = 0
    for block in blocks:
        train_df = df.iloc[block["fit_start"] : block["fit_end"] + 1]
        train_df = train_df.dropna(subset=[target_col] + feat_cols)
        if len(train_df) < int(min_train):
            continue
        model = model_factory()
        model.fit(train_df[feat_cols], train_df[target_col])
        refit_count += 1
        for pos in block["pred_positions"]:
            row = df.iloc[[pos]]
            if row[feat_cols].isna().any(axis=1).iloc[0]:
                continue
            try:
                pred = float(np.asarray(model.predict(row[feat_cols]), dtype=float).ravel()[0])
            except Exception:
                continue
            rows.append(
                {
                    "date": df.index[pos],
                    "actual": float(row[target_col].iloc[0]),
                    "prediction": pred,
                    "naive_mean": float(naive.iloc[pos]),
                }
            )
    return _assemble_walk_forward(rows, refit_count, embargo, refit_every)


def _walk_forward_block_worker(task: dict[str, Any]) -> list[dict[str, Any]]:
    """Top-level worker for fitting one refit block and predicting it."""
    df = task["df"]
    feat_cols = task["feat_cols"]
    target_col = task["target_col"]
    train_df = df.iloc[task["fit_start"] : task["fit_end"] + 1]
    train_df = train_df.dropna(subset=[target_col] + feat_cols)
    if len(train_df) < int(task["min_train"]):
        return []
    name = task["model_name"]
    params = task["params"]
    if task["seeds"]:
        model = build_seed_averaged_model(name, params, seeds=tuple(task["seeds"]))
    else:
        model = build_model(name, params, seed=int(params.get("seed", 42)))
    try:
        model.fit(train_df[feat_cols], train_df[target_col])
    except Exception:
        return []
    out: list[dict[str, Any]] = []
    naive_all = task["naive"]
    for pos in task["pred_positions"]:
        row = df.iloc[[pos]]
        if row[feat_cols].isna().any(axis=1).iloc[0]:
            continue
        try:
            pred = float(np.asarray(model.predict(row[feat_cols]), dtype=float).ravel()[0])
        except Exception:
            continue
        out.append(
            {
                "date": df.index[pos],
                "actual": float(row[target_col].iloc[0]),
                "prediction": pred,
                "naive_mean": float(naive_all.iloc[pos]),
            }
        )
    return out


def walk_forward_model_predictions(
    data: pd.DataFrame,
    model_name: str,
    params: dict[str, Any] | None = None,
    test_start: str = "2022-01-01",
    refit_every: int = 21,
    embargo: int = 5,
    min_train: int = 252,
    target_col: str = "target",
    train_window: int | None = None,
    seeds: tuple[int, ...] | None = None,
    n_jobs: int = 1,
) -> pd.DataFrame:
    """Walk-forward run for a named model, optionally across refit blocks.

    ``seeds`` fits a seed-averaged ensemble inside every refit block.  Refit
    blocks are independent and may be parallelised with ``n_jobs`` while
    retaining the same 5-day embargo and 21-day refit cadence.
    """
    df = data.sort_index().copy()
    feat_cols = feature_columns(df, target_col)
    naive, blocks = _prepare_walk_forward_blocks(
        df, test_start, refit_every, embargo, min_train, target_col, train_window
    )
    base_params = dict(params or {})
    tasks = [
        {
            "df": df,
            "feat_cols": feat_cols,
            "target_col": target_col,
            "model_name": model_name,
            "params": base_params,
            "seeds": tuple(int(x) for x in seeds) if seeds is not None else None,
            "naive": naive,
            "min_train": int(min_train),
            **block,
        }
        for block in blocks
    ]
    rows: list[dict[str, Any]] = []
    if int(n_jobs) > 1 and len(tasks) > 1:
        from concurrent.futures import ProcessPoolExecutor, as_completed

        with ProcessPoolExecutor(max_workers=int(n_jobs)) as pool:
            futures = [pool.submit(_walk_forward_block_worker, task) for task in tasks]
            for future in as_completed(futures):
                rows.extend(future.result())
    else:
        for task in tasks:
            rows.extend(_walk_forward_block_worker(task))
    return _assemble_walk_forward(rows, len(tasks), embargo, refit_every)


def summarize_predictions(
    predictions: pd.DataFrame,
    cost_bps: float = 10.0,
) -> dict[str, float]:
    """Compute all required forecast metrics and DM test vs naive mean."""
    if predictions.empty:
        return {}
    y = predictions["actual"]
    p = predictions["prediction"]
    n = predictions["naive_mean"]
    stat, pval = diebold_mariano(y, p, n)
    return {
        "n": int(len(y)),
        "rmse": rmse(y, p),
        "mae": mae(y, p),
        "naive_rmse": rmse(y, n),
        "oos_r2_vs_hist_mean": oos_r2(y, p, n),
        "directional_accuracy": directional_accuracy(y, p),
        "information_coefficient": information_coefficient(y, p),
        "long_short_sharpe_net": long_short_signal_sharpe(y, p, cost_bps=cost_bps),
        "dm_stat_vs_naive": stat,
        "dm_pvalue_vs_naive": pval,
        "subperiod_wins_vs_naive": subperiod_wins(y, p, n),
    }


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------
class ARIMAOneStep:
    """ARIMA(p,0,0) parameters refit periodically, applied one-step-ahead."""

    def __init__(self, order: tuple[int, int, int] = (1, 0, 0), lag_col: str = "ret_lag_1"):
        self.order = order
        self.lag_col = lag_col
        self.params_: np.ndarray | None = None

    def fit(self, X: pd.DataFrame, y: pd.Series) -> "ARIMAOneStep":
        series = pd.Series(np.asarray(y, dtype=float))
        fit = ARIMA(series, order=self.order, trend="c").fit()
        # For ARIMA(1,0,0) with trend c: const + ar.L1 * y_{t-1}.
        const = float(fit.params.get("const", 0.0))
        ar = float(fit.params.get("ar.L1", 0.0))
        self.params_ = np.array([const, ar], dtype=float)
        self.last_fit_ = fit
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        if self.params_ is None:
            raise RuntimeError("Model not fitted")
        const, ar = self.params_
        lag1 = X[self.lag_col].to_numpy(dtype=float)
        return const + ar * lag1


class VAROneStep:
    """VAR(p) target equation using own lags and lagged exogenous variable.

    Estimating the target equation by OLS on lagged target/exogenous columns is
    algebraically identical to the target row of a reduced-form VAR(p).
    """

    def __init__(self, p: int = 5, exog_col: str = "SPY"):
        self.p = int(p)
        self.exog_col = exog_col
        self.coef_: np.ndarray | None = None
        self.columns_: list[str] | None = None

    def fit(self, X: pd.DataFrame, y: pd.Series) -> "VAROneStep":
        cols = [f"ret_lag_{i}" for i in range(1, self.p + 1)] + [
            f"{self.exog_col}_lag_{i}" for i in range(1, self.p + 1)
        ]
        cols = [c for c in cols if c in X.columns]
        design = np.column_stack([np.ones(len(X)), X[cols].to_numpy(dtype=float)])
        coef, *_ = np.linalg.lstsq(design, np.asarray(y, dtype=float), rcond=None)
        self.coef_ = coef
        self.columns_ = cols
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        if self.coef_ is None or self.columns_ is None:
            raise RuntimeError("Model not fitted")
        design = np.column_stack(
            [np.ones(len(X)), X[self.columns_].to_numpy(dtype=float)]
        )
        return design @ self.coef_


class SklearnForecaster:
    """Wrapper that optionally standardises features before sklearn fitting."""

    def __init__(self, model: Any, scale: bool = False):
        self.model = model
        self.scale = scale
        self.scaler_: StandardScaler | None = None

    def fit(self, X: pd.DataFrame, y: pd.Series) -> "SklearnForecaster":
        arr = np.asarray(X, dtype=float)
        if self.scale:
            self.scaler_ = StandardScaler().fit(arr)
            arr = self.scaler_.transform(arr)
        self.model.fit(arr, np.asarray(y, dtype=float))
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        arr = np.asarray(X, dtype=float)
        if self.scale and self.scaler_ is not None:
            arr = self.scaler_.transform(arr)
        return np.asarray(self.model.predict(arr), dtype=float).ravel()


@dataclass
class TorchTrainConfig:
    kind: str = "GRU"  # MLP, GRU, LSTM
    seq_len: int = 20
    hidden: int = 16
    epochs: int = 50
    min_epochs: int = 0
    batch_size: int = 64
    lr: float = 1e-3
    weight_decay: float = 1e-4
    patience: int = 6
    validation_fraction: float = 0.15
    seed: int = 42
    zero_init_output: bool = True
    check_training_mse: bool = True


class TorchForecaster:
    """Small PyTorch MLP / GRU / LSTM with scaling, mini-batches, early stop.

    For sequence models the features must contain ``ret_lag_1 .. ret_lag_L``.
    The chronological input sequence is ``[lag_L, ..., lag_1]``.  The last
    ``validation_fraction`` of the chronological training rows is the early
    stopping validation block.
    """

    def __init__(self, config: TorchTrainConfig):
        import torch
        import torch.nn as nn

        self.config = config
        self.torch = torch
        self.nn = nn
        self.scaler_: StandardScaler | None = None
        self.target_scaler_: StandardScaler | None = None
        self.seq_cols_: list[str] = []
        self.model_ = None
        self.history_: list[dict[str, float]] = []
        self.best_epoch_: int | None = None
        self.training_mse_: float | None = None
        self.zero_mse_: float | None = None
        self.torch.manual_seed(int(config.seed))
        np.random.seed(int(config.seed))

    def _build_model(self, n_features: int):
        nn = self.nn
        cfg = self.config
        if cfg.kind == "MLP":
            net = nn.Sequential(
                nn.Linear(n_features, max(cfg.hidden * 2, 8)),
                nn.ReLU(),
                nn.Linear(max(cfg.hidden * 2, 8), cfg.hidden),
                nn.ReLU(),
                nn.Linear(cfg.hidden, 1),
            )
            if cfg.zero_init_output:
                nn.init.zeros_(net[-1].weight)
                nn.init.zeros_(net[-1].bias)
            return net
        if cfg.kind in {"GRU", "LSTM"}:
            rnn = nn.GRU if cfg.kind == "GRU" else nn.LSTM
            class SeqNet(nn.Module):
                def __init__(self, hidden: int):
                    super().__init__()
                    self.rnn = rnn(1, hidden, batch_first=True)
                    self.head = nn.Linear(hidden, 1)

                def forward(self, x):
                    out, _ = self.rnn(x)
                    return self.head(out[:, -1, :])

            net = SeqNet(cfg.hidden)
            if cfg.zero_init_output:
                nn.init.zeros_(net.head.weight)
                nn.init.zeros_(net.head.bias)
            return net
        raise ValueError(f"Unknown torch model kind: {cfg.kind}")

    def _scale_array(self, X: pd.DataFrame, fit: bool = False) -> np.ndarray:
        arr = np.asarray(X, dtype=float)
        if fit:
            self.scaler_ = StandardScaler().fit(arr)
        if self.scaler_ is not None:
            arr = self.scaler_.transform(arr)
        return arr

    def _inverse_target(self, pred: np.ndarray) -> np.ndarray:
        arr = np.asarray(pred, dtype=float).reshape(-1, 1)
        if self.target_scaler_ is not None:
            arr = self.target_scaler_.inverse_transform(arr)
        return arr.ravel()

    def _to_input(self, arr: np.ndarray):
        torch = self.torch
        cfg = self.config
        if cfg.kind == "MLP":
            return torch.tensor(arr, dtype=torch.float32)
        lags = [f"ret_lag_{i}" for i in range(1, cfg.seq_len + 1)]
        return torch.tensor(arr, dtype=torch.float32)  # sequence built separately

    def _sequence_tensor(self, arr_scaled: np.ndarray) -> np.ndarray:
        # feature order was original cols; select chronological lags column-wise
        needed = [f"ret_lag_{i}" for i in range(1, int(self.config.seq_len) + 1)]
        missing = [c for c in needed if c not in self.scaler_cols_]
        if missing:
            raise ValueError(f"Sequence model requires lag features: missing {missing}")
        idx = [self.scaler_cols_.index(f"ret_lag_{i}") for i in range(self.config.seq_len, 0, -1)]
        return arr_scaled[:, idx][:, :, None]

    def fit(self, X: pd.DataFrame, y: pd.Series) -> "TorchForecaster":
        torch = self.torch
        nn = self.nn
        cfg = self.config
        torch.manual_seed(int(cfg.seed))
        arr = self._scale_array(X, fit=True)
        self.scaler_cols_ = list(X.columns)
        y_arr = np.asarray(y, dtype=float).reshape(-1, 1)
        self.target_scaler_ = StandardScaler().fit(y_arr)
        y_scaled = self.target_scaler_.transform(y_arr)
        target_var = float(self.target_scaler_.scale_[0] ** 2)
        if cfg.kind == "MLP":
            x_t = torch.tensor(arr, dtype=torch.float32)
            n_in = arr.shape[1]
        else:
            seq = self._sequence_tensor(arr)
            x_t = torch.tensor(seq, dtype=torch.float32)
            n_in = 1
        y_t = torch.tensor(y_scaled, dtype=torch.float32)
        n = len(x_t)
        n_val = max(10, int(round(n * cfg.validation_fraction)))
        n_fit = max(10, n - n_val)
        # Chronological validation block (no shuffling across the split).
        x_fit, y_fit = x_t[:n_fit], y_t[:n_fit]
        x_val, y_val = x_t[n_fit:], y_t[n_fit:]
        model = self._build_model(n_in)
        opt = torch.optim.Adam(
            model.parameters(), lr=cfg.lr, weight_decay=cfg.weight_decay
        )
        loss_fn = nn.MSELoss()
        best_val = float("inf")
        best_state = None
        best_epoch = 0
        history: list[dict[str, float]] = []
        rng = np.random.default_rng(int(cfg.seed))
        patience_count = 0
        for epoch in range(1, int(cfg.epochs) + 1):
            model.train()
            perm = rng.permutation(n_fit)
            train_losses = []
            for start in range(0, n_fit, int(cfg.batch_size)):
                idx = torch.tensor(perm[start : start + int(cfg.batch_size)], dtype=torch.long)
                opt.zero_grad()
                out = model(x_fit[idx])
                loss = loss_fn(out, y_fit[idx])
                loss.backward()
                opt.step()
                train_losses.append(float(loss.detach()))
            model.eval()
            with torch.no_grad():
                val_pred = model(x_val)
                val_loss = float(loss_fn(val_pred, y_val).detach())
                train_loss = float(loss_fn(model(x_fit), y_fit).detach()) if n_fit <= 2000 else float(np.mean(train_losses))
            history.append(
                {
                    "epoch": epoch,
                    "train_loss": train_loss * target_var,
                    "val_loss": val_loss * target_var,
                }
            )
            if val_loss < best_val - 1e-12:
                best_val = val_loss
                best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
                best_epoch = epoch
                patience_count = 0
            else:
                patience_count += 1
                if epoch >= int(cfg.min_epochs) and patience_count >= int(cfg.patience):
                    break
        if best_state is not None:
            model.load_state_dict(best_state)
        model.eval()
        with torch.no_grad():
            train_pred_std = model(x_t).cpu().numpy().ravel()
        train_pred = self._inverse_target(train_pred_std)
        train_mse = float(np.mean((train_pred - y_arr.ravel()) ** 2))
        zero_mse = float(np.mean(y_arr.ravel() ** 2))
        if cfg.check_training_mse:
            assert train_mse <= 1.05 * zero_mse, (
                f"{cfg.kind} training MSE {train_mse:.6g} exceeds 1.05x "
                f"zero-prediction MSE {zero_mse:.6g}"
            )
        self.training_mse_ = train_mse
        self.zero_mse_ = zero_mse
        self.model_ = model
        self.history_ = history
        self.best_epoch_ = int(best_epoch)
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        torch = self.torch
        cfg = self.config
        arr = self._scale_array(X, fit=False)
        if cfg.kind == "MLP":
            x_t = torch.tensor(arr, dtype=torch.float32)
        else:
            seq = self._sequence_tensor(arr)
            x_t = torch.tensor(seq, dtype=torch.float32)
        self.model_.eval()
        with torch.no_grad():
            pred = self.model_(x_t).cpu().numpy().ravel()
        return self._inverse_target(pred)

    def training_history(self) -> pd.DataFrame:
        return pd.DataFrame(self.history_)


class SeedAveragedForecaster:
    """Fit the same model under multiple seeds and average its predictions."""

    def __init__(self, factory: Callable[[int], Any], seeds: tuple[int, ...]):
        self.factory = factory
        self.seeds = tuple(int(s) for s in seeds)
        self.models_: list[Any] = []

    def fit(self, X: pd.DataFrame, y: pd.Series) -> "SeedAveragedForecaster":
        self.models_ = []
        for seed in self.seeds:
            model = self.factory(seed)
            model.fit(X, y)
            self.models_.append(model)
        return self

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        if not self.models_:
            raise RuntimeError("Model not fitted")
        preds = [np.asarray(m.predict(X), dtype=float).ravel() for m in self.models_]
        return np.mean(preds, axis=0)

    def histories(self) -> list[pd.DataFrame]:
        return [
            m.training_history()
            for m in self.models_
            if hasattr(m, "training_history")
        ]


def build_seed_averaged_model(
    name: str,
    params: dict[str, Any] | None = None,
    seeds: tuple[int, ...] = (11, 23, 37, 53, 71),
    exog_col: str = "SPY",
) -> SeedAveragedForecaster:
    base = dict(params or {})

    def factory(seed: int) -> Any:
        config = dict(base)
        config["seed"] = int(seed)
        return build_model(name, config, seed=int(seed), exog_col=exog_col)

    return SeedAveragedForecaster(factory, seeds)


def build_model(
    name: str,
    params: dict[str, Any] | None = None,
    seed: int = 42,
    feature_cols: list[str] | None = None,
    exog_col: str = "SPY",
) -> Any:
    """Construct a model instance by name (all deterministic for a fixed seed)."""
    params = dict(params or {})
    name = name.upper()
    if name in {"ARIMA", "ARIMA(1,0,0)"}:
        return ARIMAOneStep(order=(1, 0, 0))
    if name == "VAR":
        return VAROneStep(p=int(params.get("p", 5)), exog_col=exog_col)
    if name in {"RF", "RANDOMFOREST", "RANDOM FOREST"}:
        return SklearnForecaster(
            RandomForestRegressor(
                n_estimators=int(params.get("n_estimators", 150)),
                max_depth=params.get("max_depth", 4),
                min_samples_leaf=int(params.get("min_samples_leaf", 10)),
                max_features=params.get("max_features", "sqrt"),
                random_state=seed,
                n_jobs=1,
            )
        )
    if name == "XGB":
        return SklearnForecaster(
            XGBRegressor(
                n_estimators=int(params.get("n_estimators", 150)),
                max_depth=int(params.get("max_depth", 3)),
                learning_rate=float(params.get("learning_rate", 0.05)),
                subsample=float(params.get("subsample", 1.0)),
                colsample_bytree=float(params.get("colsample_bytree", 1.0)),
                random_state=seed,
                n_jobs=1,
                verbosity=0,
            )
        )
    if name == "LGBM":
        return SklearnForecaster(
            LGBMRegressor(
                n_estimators=int(params.get("n_estimators", 150)),
                num_leaves=int(params.get("num_leaves", 15)),
                max_depth=int(params.get("max_depth", -1)),
                learning_rate=float(params.get("learning_rate", 0.05)),
                min_child_samples=int(params.get("min_child_samples", 20)),
                subsample=float(params.get("subsample", 1.0)),
                colsample_bytree=float(params.get("colsample_bytree", 1.0)),
                random_state=seed,
                n_jobs=1,
                verbosity=-1,
            )
        )
    if name == "MLP":
        cfg = TorchTrainConfig(
            kind="MLP",
            hidden=int(params.get("hidden", 16)),
            epochs=int(params.get("epochs", params.get("max_iter", 80))),
            min_epochs=int(params.get("min_epochs", 0)),
            batch_size=int(params.get("batch_size", 64)),
            lr=float(params.get("lr", params.get("learning_rate_init", 1e-3))),
            weight_decay=float(params.get("weight_decay", 1e-4)),
            patience=int(params.get("patience", 6)),
            validation_fraction=float(params.get("validation_fraction", 0.15)),
            seed=int(params.get("seed", seed)),
            zero_init_output=bool(params.get("zero_init_output", True)),
            check_training_mse=bool(params.get("check_training_mse", True)),
        )
        return TorchForecaster(cfg)
    if name in {"GRU", "LSTM"}:
        cfg = TorchTrainConfig(
            kind=name,
            seq_len=int(params.get("seq_len", 20)),
            hidden=int(params.get("hidden", 16)),
            epochs=int(params.get("epochs", 50)),
            min_epochs=int(params.get("min_epochs", 0)),
            batch_size=int(params.get("batch_size", 64)),
            lr=float(params.get("lr", 1e-3)),
            weight_decay=float(params.get("weight_decay", 1e-4)),
            patience=int(params.get("patience", 6)),
            seed=int(params.get("seed", seed)),
            zero_init_output=bool(params.get("zero_init_output", True)),
            check_training_mse=bool(params.get("check_training_mse", True)),
        )
        return TorchForecaster(cfg)
    raise ValueError(f"Unknown model: {name}")


def random_search_params(
    name: str,
    X: pd.DataFrame,
    y: pd.Series,
    n_iter: int = 4,
    n_splits: int = 2,
    seed: int = 42,
) -> tuple[dict[str, Any], pd.DataFrame]:
    """Small randomised hyperparameter search with inner time-series CV."""
    rng = np.random.default_rng(seed)
    if name == "RF":
        space = {
            "n_estimators": [30, 45, 60],
            "max_depth": [2, 3, 4],
            "min_samples_leaf": [5, 10, 20],
        }
    elif name == "XGB":
        space = {
            "n_estimators": [30, 45, 60],
            "max_depth": [2, 3, 4],
            "learning_rate": [0.03, 0.05, 0.1],
            "subsample": [0.8, 1.0],
            "colsample_bytree": [0.8, 1.0],
        }
    elif name == "LGBM":
        space = {
            "n_estimators": [30, 45, 60],
            "num_leaves": [7, 15, 31],
            "learning_rate": [0.03, 0.05, 0.1],
            "min_child_samples": [10, 20, 30],
            "subsample": [0.8, 1.0],
        }
    else:
        raise ValueError(f"No search space for {name}")
    candidates = []
    for i in range(int(n_iter)):
        cand = {k: v[int(rng.integers(0, len(v)))] for k, v in space.items()}
        if cand not in candidates:
            candidates.append(cand)
    tscv = TimeSeriesSplit(n_splits=int(n_splits), gap=5)
    rows = []
    best_score = float("inf")
    best_params = candidates[0]
    for cand in candidates:
        fold_scores = []
        for tr_idx, va_idx in tscv.split(X):
            model = build_model(name, params=cand, seed=seed)
            model.fit(X.iloc[tr_idx], y.iloc[tr_idx])
            pred = np.asarray(model.predict(X.iloc[va_idx]), dtype=float)
            fold_scores.append(float(np.mean((y.iloc[va_idx].to_numpy(dtype=float) - pred) ** 2)))
        score = float(np.mean(fold_scores))
        rows.append({**cand, "cv_mse": score})
        if score < best_score:
            best_score = score
            best_params = cand
    return best_params, pd.DataFrame(rows)


def model_suite_summary(
    predictions_by_model: dict[str, pd.DataFrame],
    cost_bps: float = 10.0,
) -> pd.DataFrame:
    """Summarise a dict of model prediction frames."""
    rows = []
    for name, pred in predictions_by_model.items():
        metrics = summarize_predictions(pred, cost_bps=cost_bps)
        rows.append({"model": name, **metrics})
    return pd.DataFrame(rows).set_index("model")
