import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.advanced import (  # noqa: E402
    beta_on,
    pca_summary,
    single_linkage_clusters,
    two_regime_gmm,
)


def test_pca_variance_explained_sums_to_one():
    rng = np.random.default_rng(11)
    common = rng.normal(0, 0.01, size=300)
    matrix = np.column_stack(
        [common + rng.normal(0, 0.002, 300) for _ in range(4)]
    )
    result = pca_summary(matrix)
    explained = sum(c["variance_explained"] for c in result["components"])
    assert 0 < explained <= 1.0 + 1e-12
    assert result["components"][0]["variance_explained"] > 0.5  # one dominant factor
    assert result["n_components_80pct"] >= 1
    assert result["effective_rank"] < 4


def test_two_regime_gmm_separates_volatility_states():
    rng = np.random.default_rng(5)
    calm = rng.normal(0.0005, 0.004, size=200)
    wild = rng.normal(-0.002, 0.03, size=100)
    series = np.concatenate([calm, wild, [0.035]])
    result = two_regime_gmm(series)
    assert result["available"] is True
    low, high = result["states"]
    assert low["regime"] == "low_vol" and high["regime"] == "high_vol"
    assert low["vol_annual"] < high["vol_annual"]
    assert result["current_regime"] == "high_vol"  # last observation is a wild day
    assert result["current_probability"] > 0.5


def test_two_regime_gmm_declines_short_history():
    result = two_regime_gmm([0.01, -0.01, 0.02])
    assert result["available"] is False
    assert "needs" in result["reason"]


def test_single_linkage_clusters_groups_correlated_blocks():
    corr = np.array(
        [
            [1.0, 0.9, 0.1, 0.0],
            [0.9, 1.0, 0.2, 0.1],
            [0.1, 0.2, 1.0, 0.8],
            [0.0, 0.1, 0.8, 1.0],
        ]
    )
    clusters = single_linkage_clusters(corr, 2)
    grouped = sorted(sorted(cluster) for cluster in clusters)
    assert grouped == [[0, 1], [2, 3]]


def test_beta_on_handles_exact_and_insufficient_cases():
    bench = {f"d{i:03d}": (0.01 if i % 2 else -0.01) for i in range(80)}
    dates = sorted(bench)
    series = np.array([2.0 * bench[day] for day in dates])
    result = beta_on(series, dates, bench)
    assert result["available"] is True
    assert result["beta"] == pytest.approx(2.0)
    assert result["r2"] == pytest.approx(1.0)

    short = beta_on(series[:5], dates[:5], bench)
    assert short["available"] is False


def test_pca_declines_constant_column():
    rng = np.random.default_rng(2)
    matrix = np.column_stack([rng.normal(0, 0.01, 100), np.full(100, 0.01)])
    result = pca_summary(matrix)
    assert result["components"] == []
    assert "reason" in result
