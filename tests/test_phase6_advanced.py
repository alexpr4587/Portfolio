import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.estimators import (
    bayesian_covariance_estimators,
    covariance_daily_losses,
    covariance_oos_summary,
    empirical_bayes_means,
    factor_structured_covariance,
)
from src.factors import (
    build_factors,
    contemporaneous_factor_fit,
    load_french_factors,
    predictive_factor_evaluation,
)
from src.forecast_eval import (
    TorchForecaster,
    TorchTrainConfig,
    build_model,
    build_seed_averaged_model,
    build_supervised_frame,
    diebold_mariano,
    summarize_predictions,
    walk_forward_predictions,
)
from src.advanced import (
    TorchAutoencoder,
    anomaly_precision_recall,
    build_scorecard,
    choose_cluster_count,
    cluster_hierarchical,
    cluster_spectral,
    clustering_rolling_stability,
    dm_pvalue_from_losses,
    ewma_variance_path,
    fit_dcc_garch,
    garch_walkforward_variance,
    hmm_bic,
    hmm_filtered_probabilities,
    hmm_seed_stability,
    naive_variance_path,
    qlike_loss,
    regime_covariance_forecast,
    regime_covariances_from_filtered,
    rolling_mahalanobis,
    select_hmm_state_count,
    static_mahalanobis,
    stress_day_labels,
    subperiod_wins_from_series,
    variance_mse,
)
from sklearn.exceptions import ConvergenceWarning


def _bdays(n: int, start: str = "2018-01-02") -> pd.DatetimeIndex:
    return pd.bdate_range(start, periods=n)


# ---------------------------------------------------------------------------
# Estimators
# ---------------------------------------------------------------------------
def test_empirical_bayes_positive_part_tau2_and_sector_pooling_rule():
    dates = pd.date_range("2015-01-31", periods=24, freq="ME")
    rng = np.random.default_rng(1)
    vals = rng.normal(0.0, 0.01, size=(24, 4))
    monthly = pd.DataFrame(vals, index=dates, columns=["A", "B", "C", "D"])
    sectors = pd.Series(["Tech", "Tech", "Tech", "Energy"], index=monthly.columns)
    table = empirical_bayes_means(monthly, sectors, min_sector_size=3)
    assert table.loc["A", "pooling_group"] == "Tech"
    assert table.loc["D", "pooling_group"] == "Grand mean"
    assert table.loc["D", "group_n"] == 1
    assert table.attrs["tau2_monthly"] >= 0.0
    expected_grand = float(monthly.mean().mean() * 12)
    assert table.loc["D", "sector_prior_ann"] == pytest.approx(expected_grand)
    # Force tau2 to zero with identical sample means: positive-part MoM floor.
    flat_dates = pd.date_range("2015-01-31", periods=12, freq="ME")
    flat = pd.DataFrame(
        np.full((12, 4), 0.01), index=flat_dates, columns=["A", "B", "C", "D"]
    )
    flat_table = empirical_bayes_means(flat, sectors, min_sector_size=3)
    assert flat_table.attrs["tau2_monthly"] == 0.0
    assert np.allclose(flat_table["posterior_mean_ann"], 0.12)
    assert np.allclose(flat_table["shrink_weight_sample"], 0.0)


def test_covariance_estimators_are_psd_and_oos_summary_has_daily_losses():
    rng = np.random.default_rng(4)
    assets = ["A", "B", "C", "D", "E"]
    idx = _bdays(420)
    returns = pd.DataFrame(rng.normal(0.0003, 0.01, size=(420, 5)), index=idx, columns=assets)
    train, test = returns.iloc[:300], returns.iloc[300:]
    estimators = bayesian_covariance_estimators(train, n_factors=2)
    assert set(estimators) == {"Diagonal shrink", "Ledoit-Wolf", "Factor prior"}
    for cov in estimators.values():
        arr = cov.to_numpy()
        assert arr.shape == (5, 5)
        assert np.allclose(arr, arr.T)
        assert np.all(np.linalg.eigvalsh(arr) > 0)
    summary, losses = covariance_oos_summary(train, test, estimators)
    assert len(summary) == 3
    assert list(summary.index) == list(estimators)
    assert "frob_improvement_vs_baseline" in summary
    for series in losses.values():
        assert len(series) == len(test)
        assert np.isfinite(series).all()
    daily = covariance_daily_losses(estimators["Ledoit-Wolf"], test)
    assert daily.index.equals(test.index)
    stat, pval = dm_pvalue_from_losses(daily, daily)
    assert stat == pytest.approx(0.0)
    assert pval == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# Factor layer
# ---------------------------------------------------------------------------
def test_french_loader_local_csv_and_proxy_fallback(tmp_path):
    dates = _bdays(8)
    csv = pd.DataFrame(
        {
            "Date": dates.strftime("%Y-%m-%d"),
            "Mkt-RF": 0.1,
            "SMB": 0.05,
            "HML": 0.02,
            "RMW": 0.03,
            "CMA": -0.01,
            "Mom": 0.04,
            "RF": 0.01,
        }
    )
    # Include a preamble line like the raw Ken French download.
    (tmp_path / "french_factors_daily.csv").write_text(
        "This is a synthetic local file\n" + csv.to_csv(index=False)
    )
    factors, message = load_french_factors(tmp_path)
    assert factors is not None
    assert list(factors.columns) == ["MKT", "SMB", "HML", "RMW", "CMA", "MOM", "RF"]
    assert factors.loc[dates[0], "MKT"] == pytest.approx(0.001)
    assert "official" in message.lower()

    prices = pd.DataFrame(
        {"SPY": np.linspace(100, 110, 10), "IWM": np.linspace(80, 88, 10),
         "IWD": np.linspace(90, 99, 10), "IWF": np.linspace(95, 104, 10),
         "QUAL": np.linspace(85, 94, 10), "USMV": np.linspace(70, 78, 10)},
        index=_bdays(10),
    )
    rf = pd.Series(0.0001, index=prices.index)
    proxies, source, msg = build_factors(prices, rf, tmp_path / "missing")
    assert source == "etf_proxies"
    assert "not found" in msg.lower()
    assert str(tmp_path) not in msg
    assert "./missing" in msg
    assert {"MKT", "SMB", "HML", "QUAL_SPY", "USMV_SPY"}.issubset(proxies.columns)
    assert "RMW" not in proxies.columns and "CMA" not in proxies.columns


def test_factor_tests_separate_contemporaneous_and_lagged_predictive():
    rng = np.random.default_rng(12)
    n = 80
    idx = _bdays(n, "2018-01-02")
    factor_ret = rng.normal(0.0002, 0.01, n)
    factors = pd.DataFrame({"MKT": factor_ret}, index=idx)
    betas = np.array([0.5, 1.2])
    rets = np.column_stack([betas[0] * factor_ret, betas[1] * factor_ret]) + rng.normal(
        0, 0.002, (n, 2)
    )
    returns = pd.DataFrame(rets, index=idx, columns=["A", "B"])
    rf = pd.Series(0.0, index=idx)
    split = idx[39]
    train_end = str(split.date())
    contemp = contemporaneous_factor_fit(returns, factors, ["MKT"], train_end=train_end)
    assert "contemporaneous_train_R2" in contemp.columns
    assert "contemporaneous_test_R2" in contemp.columns
    preds, frames = predictive_factor_evaluation(
        returns, factors, ["MKT"], rf, train_end=train_end, rolling_window=10
    )
    assert "predictive_OOS_R2" in preds.columns
    assert len(frames) == 2
    # Perturbing factor at date t must not change the forecast for t, but
    # should change the forecast for t+1 (lagged-factor discipline).
    target_pos = 60
    target_date = idx[target_pos]
    perturbed = factors.copy()
    perturbed.iloc[target_pos, 0] += 0.05
    preds2, frames2 = predictive_factor_evaluation(
        returns, perturbed, ["MKT"], rf, train_end=train_end, rolling_window=10
    )
    for old, new in zip(frames, frames2):
        assert new.loc[target_date, "pred"] == pytest.approx(old.loc[target_date, "pred"])
        assert new.loc[idx[target_pos + 1], "pred"] != pytest.approx(
            old.loc[idx[target_pos + 1], "pred"]
        )


# ---------------------------------------------------------------------------
# Forecast framework
# ---------------------------------------------------------------------------
def test_walk_forward_embargo_and_refit_cadence_are_causal():
    idx = _bdays(130)
    df = pd.DataFrame(
        {
            "target": np.sin(np.arange(130) / 7.0) * 0.01,
            "ret_lag_1": np.cos(np.arange(130) / 7.0) * 0.01,
        },
        index=idx,
    )

    class Recorder:
        def __init__(self):
            self.fits = []
            self.last_index = None
            self.value = 0.0

        def fit(self, X, y):
            self.fits.append(X.index.max())
            if hasattr(self, "global_fits"):
                self.global_fits.append(X.index.max())
            self.last_index = X.index.max()
            self.value = float(y.mean())
            return self

        def predict(self, X):
            return np.full(len(X), self.value)

    holder = {}
    all_fits = []

    def factory():
        model = Recorder()
        model.global_fits = all_fits
        holder["model"] = model
        return model

    pred = walk_forward_predictions(
        df,
        factory,
        test_start=str(idx[90].date()),
        refit_every=21,
        embargo=5,
        min_train=40,
    )
    assert not pred.empty
    assert pred.attrs["embargo"] == 5
    assert pred.attrs["refit_every"] == 21
    assert pred.attrs["refits"] == int(np.ceil(len(pred) / 21))
    # For every prediction date, the training labels ended at least 5 trading
    # days before that date.
    assert len(all_fits) == pred.attrs["refits"]
    refit_pred_dates = [pred.index[0]] + list(pred.index[1:][(np.arange(1, len(pred)) % 21) == 0])
    for pred_date, fit_end in zip(refit_pred_dates, all_fits):
        gap = int(np.where(idx == pred_date)[0][0] - np.where(idx == fit_end)[0][0])
        assert gap >= 6  # target t is 5-day embargo ahead of the last train date


def test_forecast_model_wrappers_and_dm_metric_shapes():
    rng = np.random.default_rng(3)
    idx = _bdays(140)
    exog = pd.DataFrame({"SPY": rng.normal(0, 0.01, len(idx))}, index=idx)
    frame = build_supervised_frame(
        pd.Series(rng.normal(0, 0.01, len(idx)), index=idx, name="A"),
        target_col="A",
        exog=exog,
        lags=tuple(range(1, 8)),
        exog_lags=2,
    ).dropna()
    X, y = frame.drop(columns="target"), frame["target"]
    for name, params in [
        ("ARIMA", {}),
        ("VAR", {"p": 3}),
        ("RF", {"n_estimators": 10, "max_depth": 2}),
        ("XGB", {"n_estimators": 10, "max_depth": 2}),
        ("LGBM", {"n_estimators": 10, "num_leaves": 7}),
    ]:
        model = build_model(name, params).fit(X, y)
        p = np.asarray(model.predict(X.tail(3)), dtype=float)
        assert p.shape == (3,)
        assert np.all(np.isfinite(p))
    stat, pval = diebold_mariano(y.to_numpy(), y.to_numpy() - 0.01, y.to_numpy())
    assert stat > 0 and 0 <= pval <= 1
    pred = pd.DataFrame(
        {"actual": y.iloc[-20:].to_numpy(), "prediction": y.iloc[-20:].to_numpy(),
         "naive_mean": y.iloc[-20:].shift(1).fillna(0).to_numpy()},
        index=y.index[-20:],
    )
    summary = summarize_predictions(pred)
    assert summary["n"] == 20
    assert np.isfinite(summary["rmse"])


def test_torch_mlp_and_seed_average_fit_with_epoch_curves():
    rng = np.random.default_rng(0)
    idx = _bdays(110)
    frame = build_supervised_frame(
        pd.Series(rng.normal(0, 0.01, len(idx)), index=idx, name="A"),
        target_col="A",
        lags=(1, 2, 3),
    ).dropna()
    X, y = frame.drop(columns="target"), frame["target"]
    model = build_model(
        "MLP",
        {"epochs": 50, "hidden": 4, "batch_size": 32, "patience": 50, "seed": 7},
    )
    model.fit(X, y)
    assert len(model.training_history()) == 50
    assert np.isfinite(model.predict(X.tail(2))).all()
    assert model.training_mse_ <= 1.05 * model.zero_mse_
    assert model.target_scaler_.mean_[0] == pytest.approx(float(y.mean()))
    assert model.target_scaler_.scale_[0] == pytest.approx(float(y.std(ddof=0)))

    avg = build_seed_averaged_model(
        "MLP",
        {"epochs": 10, "hidden": 4, "batch_size": 32, "patience": 50},
        seeds=(1, 2),
    ).fit(X, y)
    assert len(avg.models_) == 2
    assert len(avg.histories()) == 2
    assert avg.predict(X.tail(2)).shape == (2,)
    assert all(m.training_mse_ <= 1.05 * m.zero_mse_ for m in avg.models_)

    seq_model = build_model(
        "GRU",
        {"epochs": 5, "hidden": 4, "batch_size": 32, "seq_len": 3, "patience": 50},
    ).fit(X, y)
    assert np.isfinite(seq_model.predict(X.tail(2))).all()
    assert seq_model.training_mse_ <= 1.05 * seq_model.zero_mse_

    lstm_model = build_model(
        "LSTM",
        {"epochs": 5, "hidden": 4, "batch_size": 32, "seq_len": 3, "patience": 50},
    ).fit(X, y)
    assert np.isfinite(lstm_model.predict(X.tail(2))).all()
    assert lstm_model.training_mse_ <= 1.05 * lstm_model.zero_mse_

    constant = pd.Series(0.02, index=y.index)
    constant_model = build_model(
        "MLP",
        {"epochs": 3, "hidden": 4, "batch_size": 32, "patience": 50, "seed": 7},
    ).fit(X, constant)
    assert constant_model.target_scaler_.mean_[0] == pytest.approx(0.02)
    assert np.allclose(constant_model.predict(X.tail(3)), 0.02, atol=1e-10)


def test_torch_zero_init_output_is_configurable_for_all_kinds():
    for kind in ("MLP", "GRU", "LSTM"):
        n_features = 3 if kind == "MLP" else 1
        default_forecaster = TorchForecaster(
            TorchTrainConfig(kind=kind, hidden=4, seq_len=3)
        )
        default_net = default_forecaster._build_model(n_features)
        default_head = default_net[-1] if kind == "MLP" else default_net.head
        assert np.allclose(default_head.weight.detach().numpy(), 0.0)
        assert np.allclose(default_head.bias.detach().numpy(), 0.0)
        assert default_forecaster.config.check_training_mse is True

        plain_forecaster = TorchForecaster(
            TorchTrainConfig(
                kind=kind, hidden=4, seq_len=3,
                zero_init_output=False, check_training_mse=False,
            )
        )
        plain_net = plain_forecaster._build_model(n_features)
        plain_head = plain_net[-1] if kind == "MLP" else plain_net.head
        assert not np.allclose(plain_head.weight.detach().numpy(), 0.0)
        assert plain_forecaster.config.check_training_mse is False

    plain_via_build = build_model(
        "MLP",
        {"hidden": 4, "epochs": 1, "patience": 1, "zero_init_output": False, "check_training_mse": False},
        seed=1,
    )
    assert plain_via_build.config.zero_init_output is False
    assert plain_via_build.config.check_training_mse is False


# ---------------------------------------------------------------------------
# HMM / regime covariance / volatility / DCC
# ---------------------------------------------------------------------------
def test_hmm_filter_is_causal_prefix_invariant_and_seed_stable():
    rng = np.random.default_rng(8)
    states = np.repeat([0, 1], 80)
    X_train = np.column_stack(
        [rng.normal(0.1, 0.3, 160) + states * 0.8, rng.normal(0, 0.2, 160)]
    )
    X_test = np.column_stack(
        [rng.normal(0.1, 0.3, 40) + np.repeat([0, 1], 20) * 0.8, rng.normal(0, 0.2, 40)]
    )
    table, best_k = select_hmm_state_count(
        X_train[:120], X_train[120:], X_test, state_grid=(2,), seed=42
    )
    assert best_k == 2
    assert "bic" in table and "val_loglik" in table
    from src.advanced import fit_hmm

    model = fit_hmm(X_train, n_states=2, seed=42)
    full = hmm_filtered_probabilities(model, X_test)
    assert full.shape == (40, 2)
    assert np.allclose(full.sum(axis=1), 1.0)
    shorter = hmm_filtered_probabilities(model, X_test[:20])
    assert np.allclose(shorter, full[:20], atol=1e-10)
    assert np.isfinite(hmm_bic(model, X_train))
    summary, models, probs = hmm_seed_stability(X_train, X_test, 2, seeds=(0, 1, 2))
    assert len(models) == 3 and probs.shape == (40, 2)
    assert 0.0 <= summary.attrs["mean_pairwise_test_ARI"] <= 1.0


def test_regime_covariance_forecast_and_volatility_loss_helpers():
    rng = np.random.default_rng(5)
    idx = _bdays(100)
    returns = pd.DataFrame(rng.normal(0, 0.01, (100, 3)), index=idx, columns=["A", "B", "C"])
    probs = rng.dirichlet([1, 1], size=100)
    covs = regime_covariances_from_filtered(returns, probs)
    assert len(covs) == 2
    fc = regime_covariance_forecast(probs, covs, list(returns.columns))
    assert fc.shape == (100, 3, 3)
    assert np.allclose(fc, np.transpose(fc, (0, 2, 1)))
    r = returns["A"]
    ewma = ewma_variance_path(r, lam=0.94)
    assert ewma.iloc[0] == pytest.approx(float((r.iloc[0] * 100) ** 2))
    naive = naive_variance_path(r)
    assert pd.isna(naive.iloc[20])
    realized = (r * 100) ** 2
    assert np.isfinite(qlike_loss(realized, ewma))
    assert np.isfinite(variance_mse(realized, eta if False else ewma))


def test_garch_walkforward_and_dcc_shapes_and_causality():
    rng = np.random.default_rng(6)
    idx = _bdays(360)
    assets = ["A", "B", "C"]
    common = rng.normal(0, 0.01, (360, 1))
    returns = pd.DataFrame(
        common * np.array([1.0, 0.8, 0.5]) + rng.normal(0, 0.005, (360, 3)),
        index=idx,
        columns=assets,
    )
    r = returns["A"]
    gv = garch_walkforward_variance(r, kind="GARCH", test_start=str(idx[300].date()), refit_every=30)
    assert gv.notna().sum() >= 50
    assert (gv.dropna() > 0).all()
    gv_eg = garch_walkforward_variance(r, kind="EGARCH", test_start=str(idx[300].date()), refit_every=30)
    assert gv_eg.notna().sum() >= 50
    assert (gv_eg.dropna() > 0).all()

    r_perturbed = r.copy()
    first_test_pos = 300
    r_perturbed.iloc[first_test_pos] += 0.05
    gv2 = garch_walkforward_variance(
        r_perturbed, kind="GARCH", test_start=str(idx[first_test_pos].date()), refit_every=30
    )
    assert gv2.iloc[0] == pytest.approx(gv.loc[idx[first_test_pos]])

    dcc = fit_dcc_garch(returns, split_date=str(idx[299].date()), test_start=str(idx[300].date()), maxiter=10)
    covs = dcc["test_covs"]
    assert covs.shape == (60, 3, 3)
    assert np.isfinite(covs).all()
    assert np.nanstd(dcc["train_z"], axis=0).max() < 5.0
    assert np.allclose(covs, np.transpose(covs, (0, 2, 1)), atol=1e-10)
    perturbed = returns.copy()
    perturbed.iloc[300, 0] += 0.04
    dcc2 = fit_dcc_garch(perturbed, split_date=str(idx[299].date()), test_start=str(idx[300].date()), maxiter=10)
    assert dcc2["test_covs"][0] == pytest.approx(covs[0])


# ---------------------------------------------------------------------------
# Autoencoder, anomalies, clustering, scorecard
# ---------------------------------------------------------------------------
def test_autoencoder_pca_comparison_and_anomaly_and_clustering(tmp_path):
    rng = np.random.default_rng(9)
    idx = _bdays(300)
    assets = [f"S{i}" for i in range(8)]
    latent = rng.normal(0, 1, (300, 2))
    returns = pd.DataFrame(
        latent @ rng.normal(0, 0.01, (2, 8)) + rng.normal(0, 0.002, (300, 8)),
        index=idx,
        columns=assets,
    )
    ae = TorchAutoencoder(8, bottleneck=3, hidden=4, epochs=4, patience=10, batch_size=64).fit(
        returns.iloc[:200].to_numpy()
    )
    comp = ae.compare_pca(returns.iloc[:200].to_numpy(), returns.iloc[200:].to_numpy())
    assert np.isfinite(comp["autoencoder_mse"]) and np.isfinite(comp["pca_mse"])
    assert len(ae.history_frame()) == 4

    labels = stress_day_labels(returns.mean(axis=1), span=20, threshold=1.5)
    assert set(labels.unique()).issubset({0, 1})
    maha_roll = rolling_mahalanobis(returns, test_start=str(idx[260].date()), window=50)
    assert maha_roll.notna().sum() > 0
    maha_static, asset_vol = static_mahalanobis(returns, train_end=str(idx[199].date()))
    assert len(asset_vol) == 8 and np.isfinite(maha_static).all()
    pr = anomaly_precision_recall(labels, maha_roll.fillna(0), thresholds=(0.1, 1.0, 2.0))
    assert len(pr) == 3 and {"precision", "recall", "f1"}.issubset(pr.columns)

    table, k = choose_cluster_count(returns, method="hierarchical", k_range=(2, 3), n_refs=2, seed=1)
    assert len(table) == 2 and k in (2, 3)
    assert set(cluster_hierarchical(returns, 3).unique()).issubset({1, 2, 3})
    assert set(cluster_spectral(returns, 3, seed=42).unique()).issubset({0, 1, 2})
    labels_df, ari_df = clustering_rolling_stability(
        returns, method="hierarchical", n_clusters=3, window=60, step=40, start=str(idx[60].date())
    )
    assert not labels_df.empty
    assert len(ari_df) == max(len(labels_df) - 1, 0)

    row = {
        "experiment": "toy",
        "train_window": "2015-2021",
        "test_window": "2022+",
        "baseline": "naive",
        "metric": "MSE",
        "value": 0.8,
        "baseline_value": 1.0,
        "higher_is_better": False,
        "p_value": 0.04,
        "subperiod_wins": 2,
    }
    card = build_scorecard([row], alpha=0.10, min_subperiod_wins=2)
    assert card.iloc[0]["verdict"] == "survives"
    assert card.iloc[0]["improvement"] == pytest.approx(0.2)
    failed = build_scorecard([{**row, "p_value": 0.2}], alpha=0.10, min_subperiod_wins=2)
    assert failed.iloc[0]["verdict"] == "failed"
    assert subperiod_wins_from_series(
        pd.Series([0.1, 0.1, 0.1, 0.2, 0.2, 0.2]),
        pd.Series([0.2, 0.2, 0.2, 0.1, 0.1, 0.1]),
    ) == 1
