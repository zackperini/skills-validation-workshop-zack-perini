"""Static PNG charts for the Markdown reports (GitHub renders them inline).

Two series at most (v1, v2): categorical slots 1 and 2 of a colorblind-checked
palette, thin bars with a 2px surface gap, direct value labels, a legend, a
recessive grid, one axis. Every chart has a matching table in the report.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

SURFACE = "#ffffff"
INK = "#191919"
INK_2 = "#666666"
GRID = "#e7e7e7"
SERIES = {"v1": "#257de0", "v2": "#f47230"}
LABELS = {"v1": "v1 baseline", "v2": "v2 revised"}


def _style(ax, title: str, subtitle: str | None = None):
    ax.set_facecolor(SURFACE)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=INK_2, labelsize=9, length=0)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.set_title(title, loc="left", color=INK, fontsize=12, fontweight="bold", pad=22 if subtitle else 10)
    if subtitle:
        ax.text(0, 1.02, subtitle, transform=ax.transAxes, color=INK_2, fontsize=9, va="bottom")


def _round_bar(ax, y, width, height, color):
    """Horizontal bar with rounded data end, anchored at zero."""
    if width <= 0:
        return
    r = min(0.04 * ax.get_xlim()[1], width / 2)
    ax.add_patch(
        FancyBboxPatch(
            (0, y - height / 2), width, height,
            boxstyle=f"round,pad=0,rounding_size={r}",
            linewidth=1.5, edgecolor=SURFACE, facecolor=color, mutation_aspect=1 / 20,
        )
    )


def grouped_hbar(
    path: Path,
    title: str,
    categories: list[str],
    values: dict[str, list[float | None]],
    *,
    subtitle: str | None = None,
    xmax: float = 1.0,
    fmt=lambda v: f"{v:.0%}",
) -> Path:
    """One row per category, one bar per version. None = not measured."""
    versions = [v for v in ("v1", "v2") if v in values]
    n = len(categories)
    fig_h = max(2.2, 0.62 * n + 1.3)
    fig, ax = plt.subplots(figsize=(7.5, fig_h), dpi=150)
    fig.patch.set_facecolor(SURFACE)
    ax.set_xlim(0, xmax * 1.12)
    ax.set_ylim(-0.6, n - 0.4)
    bar_h = 0.34
    for i, cat in enumerate(categories):
        y_center = n - 1 - i
        for j, ver in enumerate(versions):
            y = y_center + (bar_h / 2 + 0.01) * (1 if j == 0 else -1) if len(versions) == 2 else y_center
            val = values[ver][i]
            if val is None:
                ax.text(0.005 * xmax, y, "not measured", va="center", fontsize=8, color=INK_2)
                continue
            _round_bar(ax, y, val, bar_h, SERIES[ver])
            ax.text(val + 0.012 * xmax, y, fmt(val), va="center", fontsize=8.5, color=INK)
    ax.set_yticks([n - 1 - i for i in range(n)])
    ax.set_yticklabels(categories, color=INK, fontsize=9.5)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: fmt(v)))
    _style(ax, title, subtitle)
    handles = [plt.Rectangle((0, 0), 1, 1, color=SERIES[v]) for v in versions]
    ax.legend(
        handles, [LABELS[v] for v in versions], loc="lower right", bbox_to_anchor=(1.0, 1.0),
        ncol=len(versions), frameon=False, fontsize=9, labelcolor=INK_2, handlelength=1, handleheight=1,
    )
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)
    return path
