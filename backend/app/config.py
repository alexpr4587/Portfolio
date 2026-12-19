"""Runtime configuration for Portfolio OS.

Everything is environment driven. We deliberately never store IBKR credentials:
the ib-gateway container owns the login session; this app only speaks the API
socket. See ``.env.example``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _as_int(value: str | None, default: int) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _as_float(value: str | None, default: float) -> float:
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


def _as_path(value: str | None, default: Path) -> Path:
    if not value:
        return default.resolve()
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = (REPO_ROOT / path).resolve()
    return path


@dataclass(frozen=True)
class Settings:
    # IBKR
    ib_host: str
    ib_port: int
    ib_client_id: int
    ib_timeout: float
    require_paper: bool
    account_allowlist: tuple[str, ...]

    # App
    app_host: str
    app_port: int
    log_level: str
    default_benchmark: str

    # Storage
    data_dir: Path
    db_path: Path
    databank_dir: Path
    frontend_dir: Path

    @property
    def account_filter(self) -> set[str]:
        return {a.strip() for a in self.account_allowlist if a.strip()}


def load_settings() -> Settings:
    data_dir = _as_path(os.getenv("PORTFOLIO_DATA_DIR"), REPO_ROOT / "data")
    data_dir.mkdir(parents=True, exist_ok=True)

    databank_dir = _as_path(
        os.getenv("DATABANK_DIR"), REPO_ROOT.parent / "DATABANK"
    )

    allowlist = tuple(
        a.strip()
        for a in (os.getenv("ACCOUNT_ALLOWLIST") or "").split(",")
        if a.strip()
    )

    return Settings(
        ib_host=(os.getenv("IB_HOST") or "172.19.0.2").strip(),
        ib_port=_as_int(os.getenv("IB_PORT"), 4004),
        ib_client_id=_as_int(os.getenv("IB_CLIENT_ID"), 41),
        ib_timeout=_as_float(os.getenv("IB_TIMEOUT"), 10.0),
        require_paper=_as_bool(os.getenv("REQUIRE_PAPER"), True),
        account_allowlist=allowlist,
        app_host=(os.getenv("APP_HOST") or "127.0.0.1").strip(),
        app_port=_as_int(os.getenv("APP_PORT"), 8420),
        log_level=(os.getenv("LOG_LEVEL") or "info").strip().lower(),
        default_benchmark=(os.getenv("DEFAULT_BENCHMARK") or "SPY").strip().upper(),
        data_dir=data_dir,
        db_path=data_dir / "portfolio.db",
        databank_dir=databank_dir,
        frontend_dir=REPO_ROOT / "frontend",
    )


SETTINGS = load_settings()
