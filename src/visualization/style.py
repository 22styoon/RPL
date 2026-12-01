"""Scoped journal figure defaults shared by charts and maps."""

from contextlib import contextmanager

import matplotlib as mpl
from cycler import cycler

from .fonts import korean_font
from .palette import EDGE_COLOR, SERIES_COLORS

PRINT_DPI = 600
_COLUMN_WIDTHS = {"single": 88, "double": 176}


def figure_size(width: str | float = "double", height_mm: float = 105) -> tuple[float, float]:
    """Return a single- or double-column figure size in inches."""
    width_mm = _COLUMN_WIDTHS[width] if isinstance(width, str) else width
    if not (85 <= width_mm <= 90 or 170 <= width_mm <= 180) or height_mm <= 0:
        raise ValueError("그림 너비는 85–90 mm 또는 170–180 mm여야 하고 높이는 양수여야 합니다.")
    return width_mm / 25.4, height_mm / 25.4


@contextmanager
def paper_style():
    """Apply paper defaults only while building and exporting a figure."""
    font = korean_font()
    family = font.family
    with mpl.rc_context({
        "font.family": [family, "STIXGeneral"],
        "font.sans-serif": [family],
        "font.serif": ["STIXGeneral", "Times New Roman"],
        "font.size": 9.5,
        "mathtext.fontset": "stix",
        "axes.labelsize": 10,
        "axes.titlesize": 10,
        "axes.titleweight": "normal",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.edgecolor": EDGE_COLOR,
        "axes.linewidth": 0.65,
        "axes.axisbelow": True,
        "axes.prop_cycle": cycler(color=SERIES_COLORS),
        "axes.unicode_minus": True,
        "grid.color": "#D6D6D6",
        "grid.linewidth": 0.45,
        "xtick.labelsize": 9,
        "ytick.labelsize": 9,
        "xtick.major.size": 3,
        "ytick.major.size": 3,
        "xtick.major.width": 0.65,
        "ytick.major.width": 0.65,
        "lines.linewidth": 1.35,
        "lines.markersize": 5,
        "patch.linewidth": 0.6,
        "hatch.linewidth": 0.65,
        "legend.fontsize": 9,
        "legend.title_fontsize": 9,
        "legend.frameon": False,
        "figure.figsize": figure_size(),
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "figure.constrained_layout.use": True,
        "savefig.facecolor": "white",
        "savefig.transparent": False,
        "savefig.dpi": PRINT_DPI,
        "svg.fonttype": "path",
        "svg.hashsalt": "RPL-publication-figures",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
    }):
        yield
