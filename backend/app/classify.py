"""Lightweight instrument classification.

We do not call a paid data vendor here. ETFs are recognised from a curated
symbol set; everything else falls back to the IBKR security type. You can
override any symbol permanently by inserting into ``instrument_meta``.
"""

from __future__ import annotations

# A practical, non-exhaustive set of liquid ETFs. Extend freely.
KNOWN_ETFS: frozenset[str] = frozenset(
    {
        "SPY", "VOO", "IVV", "QQQ", "QQQM", "VTI", "VT", "VEA", "VWO", "IEFA",
        "IEMG", "ACWI", "URTH", "IWDA", "EUNL", "VWCE", "VWRL", "SCHB", "SCHX",
        "SCHF", "SCHG", "SCHD", "VUG", "VTV", "VOOG", "VOOV", "IWF", "IWD",
        "IWM", "IJH", "IJR", "MDY", "DIA", "SMH", "SOXX", "XLK", "XLF", "XLE",
        "XLV", "XLY", "XLP", "XLI", "XLU", "XLB", "XLRE", "XLC", "ARKK",
        "ARKG", "ARKW", "BOTZ", "ROBO", "ICLN", "TAN", "LIT", "REMX", "GDX",
        "GDXJ", "SLV", "GLD", "IAU", "USO", "TLT", "IEF", "SHY", "BND", "AGG",
        "LQD", "HYG", "JNK", "EMB", "TIP", "VNQ", "SCHH", "VXUS", "VBR",
        "VBK", "VSS", "AVUV", "AVDV", "DFAC", "DFAI", "DFAE", "DFEM", "SPMO",
    }
)


def classify_asset_class(
    symbol: str | None,
    sec_type: str | None,
    override: str | None = None,
) -> str:
    """Return one of: stock, etf, future, option, cash, other."""
    if override:
        return override.strip().lower()
    st = (sec_type or "").strip().upper()
    sym = (symbol or "").strip().upper()
    if st in {"FUT", "FOP"}:
        return "future"
    if st in {"OPT"}:
        return "option"
    if st in {"CASH", "FX"}:
        return "cash"
    if st == "STK":
        return "etf" if sym in KNOWN_ETFS else "stock"
    if st in {"FUND"}:
        return "etf"
    return "other"
