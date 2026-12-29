"""Shared, research-only helpers for the Phase 1-6 lab notebooks.

The notebooks intentionally use a small yfinance universe so every phase can be
run end-to-end without IBKR, DATABANK, or the dashboard backend.  Data downloads
are cached under ``research/data/`` (gitignored) to keep repeated notebook runs
fast and deterministic.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import warnings
from datetime import datetime, timezone
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml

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

ROOT = Path(__file__).resolve().parents[3]
RESEARCH_CONFIG_PATH = ROOT / "config" / "research_config.yaml"


def install_warning_redaction() -> None:
    """Keep absolute local home paths out of captured notebook warnings."""
    if getattr(warnings, "_portfolio_path_redaction", False):
        return
    original = warnings.showwarning
    home = str(Path.home())

    def showwarning(message, category, filename, lineno, file=None, line=None):
        text = str(filename)
        if text.startswith(home):
            text = "~" + text[len(home):]
        return original(message, category, text, lineno, file=file, line=line)

    warnings.showwarning = showwarning
    warnings._portfolio_path_redaction = True


def load_research_config(path: str | Path = RESEARCH_CONFIG_PATH) -> dict:
    """Load the central research configuration YAML if present."""
    path = Path(path)
    if not path.exists():
        return {}
    with path.open() as fh:
        return yaml.safe_load(fh) or {}


RESEARCH_CONFIG = load_research_config()


def project_root() -> Path:
    """Find the repository root whether the notebook runs from root or here."""
    candidates = [Path.cwd(), *Path.cwd().parents]
    for candidate in candidates:
        if (candidate / "research" / "notebooks" / "Phases").exists():
            return candidate
        if (candidate / "research").exists() and (candidate / "src").exists():
            return candidate
    raise FileNotFoundError("Could not locate the repository root containing research/")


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


def snapshots_dir() -> Path:
    path = cache_dir() / "snapshots"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _json_row_count(path: Path) -> int:
    payload = json.loads(path.read_text())
    if isinstance(payload, dict):
        return len(payload)
    if isinstance(payload, list):
        return len(payload)
    return 1


def _metadata_record(ticker: str, info: dict) -> dict:
    return {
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


def _download_snapshot_data(
    snapshot_path: Path,
    price_tickers: tuple[str, ...],
    metadata_tickers: tuple[str, ...],
    start: str,
) -> None:
    if snapshot_path.exists():
        shutil.rmtree(snapshot_path)
    snapshot_path.mkdir(parents=True, exist_ok=True)
    (snapshot_path / "info").mkdir()
    (snapshot_path / "statements").mkdir()

    print(f"Downloading yfinance prices for frozen snapshot {snapshot_path.name}...")
    data = yf.download(
        list(price_tickers),
        start=start,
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
        elif "Close" in data.columns.get_level_values(-1):
            prices = data.xs("Close", axis=1, level=-1).copy()
        else:
            raise RuntimeError("Could not locate Close prices in yfinance response")
    else:
        prices = data[["Close"]].copy()
        if len(price_tickers) == 1:
            prices.columns = list(price_tickers)
    prices = prices.sort_index()
    missing = [ticker for ticker in price_tickers if ticker not in prices.columns]
    if missing:
        warnings.warn(f"Price download did not return columns for: {missing}")
    prices = prices.reindex(columns=list(price_tickers))
    prices.to_parquet(snapshot_path / "prices.parquet")

    metadata: dict[str, dict] = {}
    info_payload: dict[str, dict] = {}
    market_caps: dict[str, float | None] = {}
    for ticker in metadata_tickers:
        try:
            info = yf.Ticker(ticker).info or {}
        except Exception as exc:  # network or rate-limit fallback
            warnings.warn(f"Metadata fetch failed for {ticker}: {exc}")
            info = {}
        info_payload[ticker] = info
        metadata[ticker] = _metadata_record(ticker, info)
        market_caps[ticker] = info.get("marketCap")
        (snapshot_path / "info" / f"{ticker}.json").write_text(json.dumps(info, indent=2, default=str))

    (snapshot_path / "metadata.json").write_text(json.dumps(metadata, indent=2, default=str))
    (snapshot_path / "market_caps.json").write_text(json.dumps(market_caps, indent=2, default=str))

    for ticker in metadata_tickers:
        print(f"Downloading statements for {ticker}...")
        try:
            tk = yf.Ticker(ticker)
            statements = {
                "financials": tk.financials,
                "balance_sheet": tk.balance_sheet,
                "cashflow": tk.cashflow,
            }
        except Exception as exc:
            warnings.warn(f"Statement fetch failed for {ticker}: {exc}")
            statements = {name: pd.DataFrame() for name in ("financials", "balance_sheet", "cashflow")}
        for name, frame in statements.items():
            frame = frame if frame is not None else pd.DataFrame()
            frame = frame.copy()
            if len(frame.columns):
                frame.columns = [pd.Timestamp(col).strftime("%Y-%m-%d") for col in frame.columns]
            frame.to_parquet(snapshot_path / "statements" / f"{ticker}_{name}.parquet")


def _write_snapshot_manifest(
    snapshot_path: Path,
    price_tickers: tuple[str, ...],
    metadata_tickers: tuple[str, ...],
) -> dict:
    files = sorted(
        path.relative_to(snapshot_path).as_posix()
        for path in snapshot_path.rglob("*")
        if path.is_file() and path.name != "manifest.json"
    )
    row_counts: dict[str, int] = {}
    sha256: dict[str, str] = {}
    for relpath in files:
        path = snapshot_path / relpath
        if path.suffix == ".parquet":
            row_counts[relpath] = int(len(pd.read_parquet(path)))
        elif path.suffix == ".json":
            row_counts[relpath] = int(_json_row_count(path))
        else:
            row_counts[relpath] = 1
        sha256[relpath] = _sha256_file(path)
    manifest = {
        "snapshot_date": snapshot_path.name,
        "downloaded_at_utc": datetime.now(timezone.utc).isoformat(),
        "yfinance_version": getattr(yf, "__version__", "unknown"),
        "tickers": {
            "prices": list(price_tickers),
            "metadata": list(metadata_tickers),
            "statements": list(metadata_tickers),
        },
        "row_counts": row_counts,
        "sha256": sha256,
        "files": files,
    }
    (snapshot_path / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


def load_snapshot(
    date: str | None = None,
    refresh: bool = False,
    tickers: tuple[str, ...] = UNIVERSE,
    metadata_tickers: tuple[str, ...] = SAMPLE_TICKERS,
    start: str = "2005-01-01",
) -> dict:
    """Load the latest frozen research snapshot; never hits the network by default.

    Pass ``refresh=True`` explicitly (with network access) to download a new
    snapshot.  ``date`` selects a specific ``YYYY-MM-DD`` snapshot directory;
    otherwise the newest directory is loaded.
    """
    root = snapshots_dir()
    if refresh:
        snapshot_date = date or datetime.now().date().isoformat()
        snapshot_path = root / snapshot_date
        _download_snapshot_data(snapshot_path, tickers, metadata_tickers, start=start)
        manifest = _write_snapshot_manifest(snapshot_path, tickers, metadata_tickers)
        print(f"Froze research snapshot at {snapshot_path}")
    else:
        if date is None:
            candidates = sorted(path for path in root.iterdir() if path.is_dir() and path.name != "__pycache__")
            if not candidates:
                raise FileNotFoundError(
                    "No frozen research snapshot found. Run load_snapshot(refresh=True) once with network access."
                )
            snapshot_path = candidates[-1]
        else:
            snapshot_path = root / date
            if not snapshot_path.exists():
                raise FileNotFoundError(f"Snapshot {date} not found under {root}")
        manifest = json.loads((snapshot_path / "manifest.json").read_text())

    prices = pd.read_parquet(snapshot_path / "prices.parquet")
    metadata_raw = json.loads((snapshot_path / "metadata.json").read_text())
    metadata = pd.DataFrame.from_dict(metadata_raw, orient="index").rename_axis("ticker")
    market_caps = pd.Series(json.loads((snapshot_path / "market_caps.json").read_text()), name="marketCap", dtype="float64")
    info = {
        ticker: json.loads((snapshot_path / "info" / f"{ticker}.json").read_text())
        for ticker in manifest["tickers"]["metadata"]
    }
    statements: dict[str, dict[str, pd.DataFrame]] = {}
    for ticker in manifest["tickers"]["statements"]:
        statements[ticker] = {}
        for name in ("financials", "balance_sheet", "cashflow"):
            path = snapshot_path / "statements" / f"{ticker}_{name}.parquet"
            frame = pd.read_parquet(path) if path.exists() else pd.DataFrame()
            if len(frame.columns):
                parsed = pd.to_datetime(frame.columns, errors="coerce")
                if not pd.isna(parsed).any():
                    frame.columns = pd.DatetimeIndex(parsed, name="period")
            statements[ticker][name] = frame
    return {
        "path": snapshot_path,
        "date": snapshot_path.name,
        "manifest": manifest,
        "prices": prices,
        "metadata": metadata,
        "market_caps": market_caps,
        "info": info,
        "statements": statements,
    }


def load_prices(
    start: str = "2005-01-01",
    end: str | None = None,
    tickers: tuple[str, ...] = UNIVERSE,
    use_cache: bool = True,
    refresh: bool = False,
) -> pd.DataFrame:
    """Load adjusted close prices from the frozen research snapshot.

    ``auto_adjust=True`` was applied when the snapshot was created, so prices
    are total-return proxies (dividends reinvested).  The network is touched
    only when ``refresh=True`` is passed explicitly.
    """
    del use_cache
    snapshot = load_snapshot(refresh=refresh)
    prices = snapshot["prices"]
    missing = [ticker for ticker in tickers if ticker not in prices.columns]
    if missing:
        raise KeyError(
            f"Snapshot {snapshot['date']} does not contain requested tickers {missing}. "
            "Refresh explicitly with load_snapshot(refresh=True, tickers=...)."
        )
    prices = prices.reindex(columns=list(tickers))
    if start is not None:
        prices = prices.loc[start:]
    if end is not None:
        prices = prices.loc[:end]
    print(
        f"Loaded frozen snapshot prices ({snapshot['date']}): "
        f"{prices.index.min().date()} -> {prices.index.max().date()} | {prices.shape[0]} rows x {prices.shape[1]} symbols"
    )
    return prices


def rf_annual_series(prices: pd.DataFrame) -> pd.Series:
    """Annualised risk-free yield (decimal) from ``^IRX``, with ``^TNX`` fallback.

    ``^TNX`` is used only on dates where ``^IRX`` is missing; when any fallback
    is used a warning is emitted.  Values are forwarded across remaining gaps so
    there are no NaNs after the first valid observation.
    """
    index = prices.index
    if "^IRX" in prices.columns:
        irx = pd.to_numeric(prices["^IRX"], errors="coerce").reindex(index)
    else:
        irx = pd.Series(np.nan, index=index, dtype=float)
    if "^TNX" in prices.columns:
        tnx = pd.to_numeric(prices["^TNX"], errors="coerce").reindex(index)
    else:
        tnx = pd.Series(np.nan, index=index, dtype=float)

    if irx.notna().any():
        combined = irx.copy()
        missing_irx = combined.isna()
        fallback = missing_irx & tnx.notna()
        if fallback.any():
            warnings.warn(
                f"rf_annual_series: ^IRX missing on {int(fallback.sum())} date(s); "
                "using ^TNX fallback only on those dates.",
                RuntimeWarning,
            )
            combined.loc[fallback] = tnx.loc[fallback]
        combined = combined.ffill()
    elif tnx.notna().any():
        warnings.warn(
            "rf_annual_series: ^IRX unavailable; using ^TNX fallback for the full series.",
            RuntimeWarning,
        )
        combined = tnx.ffill()
    else:
        raise KeyError(
            "No risk-free yield columns ('^IRX' or '^TNX') found in price frame. "
            "Load the research universe via load_prices() first."
        )
    return (combined / 100.0).rename("rf_annual")


def rf_daily_series(prices: pd.DataFrame, periods: int = 252) -> pd.Series:
    """Exact daily-compounded risk-free rate from :func:`rf_annual_series`."""
    annual = rf_annual_series(prices)
    return ((1.0 + annual) ** (1.0 / periods) - 1.0).rename("rf_daily")


def load_metadata(
    tickers: tuple[str, ...] = SAMPLE_TICKERS,
    use_cache: bool = True,
    refresh: bool = False,
) -> pd.DataFrame:
    """Load the compact metadata table from the frozen snapshot (no network)."""
    del use_cache
    snapshot = load_snapshot(refresh=refresh)
    metadata = snapshot["metadata"]
    missing = [ticker for ticker in tickers if ticker not in metadata.index]
    if missing:
        raise KeyError(
            f"Snapshot {snapshot['date']} does not contain metadata for {missing}. "
            "Refresh explicitly with load_snapshot(refresh=True, metadata_tickers=...)."
        )
    print(f"Loaded metadata from frozen snapshot {snapshot['date']}")
    return metadata.reindex(list(tickers)).copy()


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
