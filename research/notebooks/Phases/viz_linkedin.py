"""Visual styling and LinkedIn export helpers for the phase research notebooks.

Only visual presentation is touched here: colours, spines, grids, table styling
and PNG export.  No data, calculation, parameter, seed, assert, export or
config is modified.  Every visualisation cell that imports this module must
read variables that were already computed upstream.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm

# ---------------------------------------------------------------------------
# Palette (LinkedIn-ready, mobile friendly)
# ---------------------------------------------------------------------------
CREAM = "#FAF7F0"      # fondo general
PEARL = "#F3EFE6"      # paneles / ejes
TEXT = "#1F3A34"       # texto, títulos, ejes
GRID = "#D8D3C7"       # grilla suave

GREEN = "#2F7D62"      # serie principal
AQUA = "#7FD8C8"       # dulce aqua
SAGE = "#A8C3A0"       # salvia
DARK_GREEN = "#1F4D3F" # verde oscuro
CORAL = "#E08A6D"      # solo pérdidas / fallas

# ---------------------------------------------------------------------------
# Colormaps
# ---------------------------------------------------------------------------
SEQUENTIAL_CMAP = LinearSegmentedColormap.from_list(
    "linkedin_seq", [CREAM, AQUA, GREEN]
)
DIVERGING_CMAP = LinearSegmentedColormap.from_list(
    "linkedin_div", [CORAL, CREAM, GREEN]
)

# ---------------------------------------------------------------------------
# Styling
# ---------------------------------------------------------------------------


def apply_style():
    """Apply the cream/pearl LinkedIn style to matplotlib rcParams."""
    plt.rcParams.update(
        {
            "figure.facecolor": CREAM,
            "axes.facecolor": PEARL,
            "savefig.facecolor": CREAM,
            "axes.edgecolor": TEXT,
            "axes.labelcolor": TEXT,
            "axes.titlecolor": TEXT,
            "xtick.color": TEXT,
            "ytick.color": TEXT,
            "text.color": TEXT,
            "axes.grid": True,
            "grid.color": GRID,
            "grid.alpha": 0.45,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.spines.left": False,
            "axes.spines.bottom": False,
            "font.size": 13,
            "axes.titlesize": 16,
            "axes.labelsize": 13,
            "legend.frameon": False,
            "legend.fontsize": 12,
            "figure.dpi": 100,
        }
    )


def _strip_local(value):
    """Return a display-safe string with no local paths or personal data."""
    if value is None:
        return ""
    text = str(value)
    for sep in ["/", "\\"]:
        if sep in text:
            text = text.split(sep)[-1]
    return text


def pretty_table(df, caption=None, max_rows=None, highlight_min_max=True):
    """Return a pandas Styler with the LinkedIn palette for notebook display.

    Parameters
    ----------
    df : pandas.DataFrame
        Frame to style.  Long frames should be trimmed upstream (top 10) or
        passed as a heatmap instead.
    caption : str, optional
        Conclusion-style caption shown above the table.
    max_rows : int, optional
        Defensive cap on displayed rows (caller is responsible for trimming).
    highlight_min_max : bool
        Highlight the minimum and maximum numeric cell in green/coral.
    """
    if max_rows is not None and len(df) > max_rows:
        df = df.head(max_rows)

    styler = df.style

    if caption:
        styler = styler.set_caption(caption)

    styler = (
        styler.set_table_styles(
            [
                {
                    "selector": "table",
                    "props": [
                        ("background-color", PEARL),
                        ("border", "none"),
                        ("border-radius", "8px"),
                        ("overflow", "hidden"),
                        ("font-family", "system-ui, -apple-system, sans-serif"),
                    ],
                },
                {
                    "selector": "thead th",
                    "props": [
                        ("background-color", DARK_GREEN),
                        ("color", CREAM),
                        ("font-weight", "600"),
                        ("padding", "8px 10px"),
                        ("border", "none"),
                    ],
                },
                {
                    "selector": "tbody td",
                    "props": [
                        ("background-color", CREAM),
                        ("color", TEXT),
                        ("padding", "6px 10px"),
                        ("border-bottom", f"1px solid {GRID}"),
                    ],
                },
                {
                    "selector": "tbody tr:nth-child(even) td",
                    "props": [("background-color", PEARL)],
                },
                {
                    "selector": "caption",
                    "props": [
                        ("caption-side", "top"),
                        ("color", TEXT),
                        ("font-weight", "600"),
                        ("font-size", "15px"),
                        ("padding", "8px 0 4px 0"),
                        ("text-align", "left"),
                    ],
                },
            ]
        )
        .set_properties(**{"text-align": "right"})
        .format(na_rep="—")
    )

    if highlight_min_max:
        numeric = df.select_dtypes(include=[np.number])
        if not numeric.empty:
            col_min = numeric.min()
            col_max = numeric.max()

            def highlight(col):
                styles = [""] * len(col)
                if col.name in col_min.index:
                    vmin = col_min[col.name]
                    vmax = col_max[col.name]
                    for i, val in col.items():
                        if pd.notna(val):
                            if val == vmin:
                                styles[i] = f"background-color: {CORAL}; color: {TEXT}"
                            elif val == vmax:
                                styles[i] = f"background-color: {GREEN}; color: {CREAM}"
                return styles

            styler = styler.apply(highlight, axis=0)

    return styler


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------


def _repo_root() -> Path:
    """Repository root: this module lives at research/notebooks/Phases/viz_linkedin.py."""
    return Path(__file__).resolve().parents[3]


def save_linkedin(fig, post, nombre, dpi=100):
    """Save ``fig`` as a 1080x1350 PNG under ``docs/assets/linkedin/<post>/<nombre>.png``.

    The figure is resized to 10.8 x 13.5 inches so that, at ``dpi=100``, the
    output is exactly 1080 x 1350 pixels (portrait, legible on a phone).
    """
    apply_style()
    fig.set_size_inches(10.8, 13.5)
    out_dir = _repo_root() / "docs" / "assets" / "linkedin" / post
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{nombre}.png"
    fig.text(
        0.5, 0.006,
        "Proyecto educativo · datos yfinance congelados · no es recomendación",
        fontsize=8, color="#8A7A6A", ha="center", alpha=0.8,
    )
    fig.savefig(path, dpi=dpi, facecolor=CREAM)
    print(f"Saved ./{path.relative_to(_repo_root()).as_posix()}")
    return path


def close_fig(fig):
    """Close a figure to free memory between visuals."""
    plt.close(fig)


def heatmap_matrix(matrix, ax, cmap="seq", center_zero=False, annotate=True,
                   fmt="{:.2f}", vmin=None, vmax=None):
    """Draw a styled heatmap on ``ax`` using the LinkedIn colormaps."""
    data = np.asarray(matrix, dtype=float)
    if cmap == "div" or center_zero:
        cmap_obj = DIVERGING_CMAP
        abs_max = np.nanmax(np.abs(data)) if data.size else 0.0
        if abs_max == 0:
            abs_max = 1.0
        norm = TwoSlopeNorm(vmin=-abs_max, vcenter=0.0, vmax=abs_max)
    else:
        cmap_obj = SEQUENTIAL_CMAP
        norm = None
        vmin = np.nanmin(data) if vmin is None else vmin
        vmax = np.nanmax(data) if vmax is None else vmax

    im = ax.imshow(data, cmap=cmap_obj, norm=norm, vmin=vmin, vmax=vmax)

    if annotate:
        for i in range(data.shape[0]):
            for j in range(data.shape[1]):
                value = data[i, j]
                if np.isnan(value):
                    continue
                colour = TEXT if cmap == "seq" or not center_zero else TEXT
                ax.text(
                    j,
                    i,
                    fmt.format(value),
                    ha="center",
                    va="center",
                    color=colour,
                    fontsize=10,
                    fontweight="500",
                )

    ax.set_xticks([])
    ax.set_yticks([])
    for spine in ax.spines.values():
        spine.set_visible(False)
    return im
