"""Shared, research-only helpers for the Phase 1-6 lab notebooks.

The notebooks intentionally use a small yfinance universe so every phase can be
run end-to-end without IBKR, DATABANK, or the dashboard backend.  Data downloads
are cached under ``research/data/`` (gitignored) to keep repeated notebook runs
fast and deterministic.
"""

from __future__ import annotations

import json
import warnings
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

try:
    import yfinance as yf
except ImportError as exc:  # pragma: no cover
    raise ImportError("Install yfinance to run the phase research notebooks.") from exc


SAMPLE_TICKERS = ("AAPL", "MSFT", "NVDA", "JPM", "XOM", "JNJ", "PG", "HD")
BENCHMARK = "SPY"
FACTOR_ETFS = ("SPY", "IWM", "IWD", "IWF", "QUAL", "USMV")
EXTRA_TICKERS = ("QQQ", "^TNX", "^IRX")
RISK_FREE_TICKERS = ("^IRX", "^TNX")
UNIVERSE = tuple(dict.fromkeys(SAMPLE_TICKERS + (BENCHMARK,) + FACTOR_ETFS + EXTRA_TICKERS))

SAMPLE_WEIGHTS = {
    "AAPL": 0.18,
    "MSFT": 0.18,
    "NVDA": 0.12,
    "JPM": 0.12,
    "XOM": 0.10,
    "JNJ": 0.10,
    "PG": 0.10,
    "HD": 0.10,
}

SECTOR_MAP = {
    "AAPL": "Technology",
    "MSFT": "Technology",
    "NVDA": "Technology",
    "JPM": "Financial Services",
    "XOM": "Energy",
    "JNJ": "Healthcare",
    "PG": "Consumer Defensive",
    "HD": "Consumer Cyclical",
    "QQQ": "ETF",
    "SPY": "ETF",
}

PALETTE = {
    "ink": "#2b2d42",
    "muted": "#6b705c",
    "sage": "#3d7068",
    "terracotta": "#d97757",
    "ochre": "#d9a441",
    "slate": "#6c8ebf",
    "plum": "#8e6c88",
    "ivory": "#fbf7ef",
    "grid": "#d8d3c7",
}

SERIES_PALETTE = [
    PALETTE["sage"],
    PALETTE["terracotta"],
    PALETTE["slate"],
    PALETTE["ochre"],
    PALETTE["plum"],
    PALETTE["muted"],
    PALETTE["ink"],
]


def project_root() -> Path:
    """Find the repository root whether the notebook runs from root or here."""
    candidates = [Path.cwd(), *Path.cwd().parents]
    for candidate in candidates:
        if (candidate / "research" / "notebooks" / "Phases").exists():
            return candidate
        if (candidate / "research").exists() and (candidate / "PLAN.md").exists():
            return candidate
    raise FileNotFoundError("Could not locate the repository root containing research/ and PLAN.md")


def cache_dir() -> Path:
    path = project_root() / "research" / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def apply_theme() -> dict[str, str]:
    """Apply the warm, calm plotting theme used across the phase notebooks."""
    plt.rcParams.update(
        {
            "figure.facecolor": PALETTE["ivory"],
            "axes.facecolor": PALETTE["ivory"],
            "savefig.facecolor": PALETTE["ivory"],
            "axes.edgecolor": PALETTE["grid"],
            "axes.labelcolor": PALETTE["ink"],
            "axes.titlecolor": PALETTE["ink"],
            "xtick.color": PALETTE["muted"],
            "ytick.color": PALETTE["muted"],
            "text.color": PALETTE["ink"],
            "axes.grid": True,
            "grid.color": PALETTE["grid"],
            "grid.alpha": 0.35,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "font.size": 10,
            "axes.titlesize": 12,
            "axes.labelsize": 10,
            "legend.frameon": False,
        }
    )
    return PALETTE


def load_prices(
    start: str = "2005-01-01",
    end: str | None = None,
    tickers: tuple[str, ...] = UNIVERSE,
    use_cache: bool = True,
) -> pd.DataFrame:
    """Download adjusted close prices for the research universe via yfinance.

    ``auto_adjust=True`` makes the Close column a total-return proxy (dividends
    reinvested) which is the convention used by the research notebooks.
    """
    cache_path = cache_dir() / "phase_universe_prices.parquet"
    existing = None
    if use_cache and cache_path.exists():
        existing = pd.read_parquet(cache_path)
        missing = [t for t in tickers if t not in existing.columns]
        if not missing:
            prices = existing.reindex(columns=list(tickers))
            print(f"Loaded cached prices: {prices.index.min().date()} -> {prices.index.max().date()}")
            if end is not None:
                prices = prices.loc[:end]
            return prices
        # Incrementally fetch only the newly requested symbols and merge with cache.
        fresh = yf.download(
            missing,
            start=start,
            end=end,
            auto_adjust=True,
            progress=False,
            threads=True,
            group_by="column",
        )
        if fresh is not None and not fresh.empty:
            if isinstance(fresh.columns, pd.MultiIndex):
                fresh_close = fresh["Close"].copy()
            else:
                fresh_close = fresh[["Close"]].copy()
                fresh_close.columns = missing
            merged = existing.join(fresh_close.reindex(existing.index), how="outer")
            merged = merged.sort_index().reindex(columns=list(dict.fromkeys(list(existing.columns) + missing)))
            merged.to_parquet(cache_path)
            prices = merged.reindex(columns=list(tickers))
            print(f"Loaded cached prices + fetched {len(missing)} new symbol(s): {prices.index.min().date()} -> {prices.index.max().date()}")
            if end is not None:
                prices = prices.loc[:end]
            return prices
        use_cache = False

    if not use_cache or not cache_path.exists():
        print("Downloading yfinance prices for the research universe...")
        data = yf.download(
            list(tickers),
            start=start,
            end=end,
            auto_adjust=True,
            progress=False,
            threads=True,
            group_by="column",
        )
        if data is None or data.empty:
            raise RuntimeError("yfinance returned no price data")
        if isinstance(data.columns, pd.MultiIndex):
            if "Close" in data.columns.get_level_values(0):
                prices = data["Close"].copy()
            else:
                prices = data.xs("Close", axis=1, level=-1).copy()
        else:
            prices = data[["Close"]].copy()
            if len(tickers) == 1:
                prices.columns = list(tickers)
        prices = prices.sort_index().reindex(columns=list(tickers))
        # Keep the cache aligned with the longest requested history.  Individual
        # notebooks slice the start date they need.
        prices.to_parquet(cache_path)
        print(f"Downloaded and cached {prices.shape[1]} symbols, {len(prices)} rows")

    if end is not None:
        prices = prices.loc[:end]
    return prices


def risk_free_annual_series(
    prices: pd.DataFrame,
    tickers: tuple[str, ...] = RISK_FREE_TICKERS,
) -> pd.Series:
    """Daily annualised risk-free rate (decimal) from the live yield curve.

    Prefers the 13-week T-bill (``^IRX``) when present and falls back to the
    10-year Treasury yield (``^TNX``).  Values are percent quotes in yfinance,
    so they are divided by 100 and forward-filled across gaps.
    """
    for col in tickers:
        if col in prices.columns:
            series = pd.to_numeric(prices[col], errors="coerce").ffill()
            if series.notna().any():
                return (series / 100.0).rename("rf_annual")
    raise KeyError(
        f"No risk-free yield columns {tickers} found in price frame. "
        "Load the research universe via load_prices() first."
    )


def risk_free_daily_series(
    prices: pd.DataFrame,
    periods: int = 252,
    tickers: tuple[str, ...] = RISK_FREE_TICKERS,
) -> pd.Series:
    """Exact daily-compounded risk-free rate from the annualised yield series."""
    annual = risk_free_annual_series(prices, tickers)
    return ((1.0 + annual) ** (1.0 / periods) - 1.0).rename("rf_daily")


def latest_risk_free_rate(
    prices: pd.DataFrame,
    tickers: tuple[str, ...] = RISK_FREE_TICKERS,
) -> float:
    """Latest observed annualised risk-free yield as a decimal."""
    series = risk_free_annual_series(prices, tickers).dropna()
    if series.empty:
        raise ValueError("Risk-free yield series is empty")
    return float(series.iloc[-1])


def load_metadata(
    tickers: tuple[str, ...] = SAMPLE_TICKERS,
    use_cache: bool = True,
) -> pd.DataFrame:
    """Fetch a compact current yfinance metadata table for exposure analysis."""
    cache_path = cache_dir() / "phase_metadata.json"
    cached: dict[str, dict] = {}
    if use_cache and cache_path.exists():
        cached = json.loads(cache_path.read_text())

    rows = []
    for ticker in tickers:
        if ticker not in cached:
            try:
                info = yf.Ticker(ticker).info
            except Exception as exc:  # network or rate-limit fallback
                warnings.warn(f"Metadata fetch failed for {ticker}: {exc}")
                info = {}
            cached[ticker] = {
                "ticker": ticker,
                "name": info.get("longName") or info.get("shortName") or ticker,
                "sector": info.get("sector") or SECTOR_MAP.get(ticker, "Unknown"),
                "industry": info.get("industry") or "Unknown",
                "country": info.get("country") or "Unknown",
                "marketCap": info.get("marketCap"),
                "trailingPE": info.get("trailingPE"),
                "priceToBook": info.get("priceToBook"),
                "returnOnEquity": info.get("returnOnEquity"),
                "operatingMargins": info.get("operatingMargins"),
                "revenueGrowth": info.get("revenueGrowth"),
                "earningsGrowth": info.get("earningsGrowth"),
                "beta": info.get("beta"),
            }
        rows.append(cached[ticker])

    cache_path.write_text(json.dumps(cached, indent=2))
    return pd.DataFrame(rows).set_index("ticker")


def annualized_return(returns: pd.Series, periods: int = 252) -> float:
    returns = returns.dropna()
    if returns.empty:
        return float("nan")
    return float((1.0 + returns).prod() ** (periods / len(returns)) - 1.0)


def annualized_volatility(returns: pd.Series, periods: int = 252) -> float:
    return float(returns.std(ddof=1) * np.sqrt(periods))


def max_drawdown(series: pd.Series) -> float:
    wealth = (1.0 + series.fillna(0.0)).cumprod()
    peak = wealth.cummax()
    return float((wealth / peak - 1.0).min())


def drawdown_series(series: pd.Series) -> pd.Series:
    wealth = (1.0 + series.fillna(0.0)).cumprod()
    return wealth / wealth.cummax() - 1.0
