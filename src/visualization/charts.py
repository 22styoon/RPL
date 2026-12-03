"""Matplotlib primitives for observed values and sensitivity scenarios."""

from dataclasses import dataclass
from textwrap import fill

import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter

from .palette import (MATERIAL_COLORS, MATERIAL_HATCHES, SERIES_COLORS, SERIES_HATCHES,
                      SERIES_LINESTYLES, SERIES_MARKERS)
from .style import figure_size


@dataclass(frozen=True)
class SeriesStyle:
    color: str
    hatch: str
    linestyle: str | tuple
    marker: str


def series_style(label, index):
    if label in MATERIAL_COLORS:
        slot = SERIES_COLORS.index(MATERIAL_COLORS[label])
        return SeriesStyle(MATERIAL_COLORS[label], MATERIAL_HATCHES[label],
                           SERIES_LINESTYLES[slot], SERIES_MARKERS[slot])
    slot = index % len(SERIES_COLORS)
    return SeriesStyle(SERIES_COLORS[slot], SERIES_HATCHES[slot], SERIES_LINESTYLES[slot], SERIES_MARKERS[slot])


def new_chart(*, width="double", height_mm=105):
    figure = Figure(figsize=figure_size(width=width, height_mm=height_mm), layout="constrained")
    FigureCanvasAgg(figure)
    return figure, figure.subplots()


def wrap_categories(values, width=16):
    return [fill(str(value), width=width, break_on_hyphens=False) for value in values]


def categorical_ticks(ax, labels, *, horizontal=False):
    ticks = np.arange(len(labels))
    if horizontal:
        ax.set_yticks(ticks, wrap_categories(labels, width=23))
        ax.invert_yaxis()
    else:
        rotation = 55 if len(labels) > 10 else 0
        ax.set_xticks(ticks, wrap_categories(labels, width=15 if rotation else 11),
                      rotation=rotation, ha="right" if rotation else "center")
    return ticks


def label_axes(ax, x, y, *, horizontal=False):
    ax.set(xlabel=x, ylabel=y, axisbelow=True)
    ax.grid(False)
    ax.grid(axis="x" if horizontal else "y", color="0.88", linewidth=0.45)


def quantity_ticks(ax, *, horizontal=False):
    axis = ax.xaxis if horizontal else ax.yaxis
    axis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:,.8f}".rstrip("0").rstrip(".")))


def bar(ax, labels, values, *, horizontal=False, materials=False):
    ticks = categorical_ticks(ax, labels, horizontal=horizontal)
    styles = [_default_bar_style(label, index) if materials else (SERIES_COLORS[0], "")
              for index, label in enumerate(labels)]
    colors, hatches = zip(*styles) if styles else ([], [])
    draw = ax.barh if horizontal else ax.bar
    artists = draw(ticks, values, color=colors, edgecolor="0.18", linewidth=0.5)
    for patch, hatch in zip(artists, hatches):
        patch.set_hatch(hatch)
    return artists


def stacked_bars(ax, frame, *, horizontal=False, styles=None):
    ticks = categorical_ticks(ax, frame.index, horizontal=horizontal)
    positive = np.zeros(len(frame))
    negative = np.zeros(len(frame))
    for index, label in enumerate(frame.columns):
        color, hatch = (styles or _default_bar_style)(label, index)
        values = frame[label].to_numpy(dtype=float)
        bottom = np.where(values < 0, negative, positive)
        appearance = dict(color=color, hatch=hatch, label=str(label), edgecolor="0.17", linewidth=0.45)
        if horizontal:
            ax.barh(ticks, values, left=bottom, **appearance)
        else:
            ax.bar(ticks, values, bottom=bottom, **appearance)
        positive += np.where(values > 0, values, 0)
        negative += np.where(values < 0, values, 0)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.02), ncols=min(3, len(frame.columns)))


def stacked_barh(ax, frame, *, styles=None):
    stacked_bars(ax, frame, horizontal=True, styles=styles)


def _default_bar_style(label, index):
    style = series_style(label, index)
    return style.color, style.hatch


def line_series(ax, x, y, *, label=None, index=0):
    style = series_style(label, index)
    return ax.plot(x, y, color=style.color, linestyle=style.linestyle, marker=style.marker,
                   markersize=4, linewidth=1.3, label=label)


def dumbbell(ax, labels, observed, standardized, *, names=("수거 단계 R", "표준화 S")):
    ticks = categorical_ticks(ax, labels, horizontal=True)
    ax.hlines(ticks, observed, standardized, color="0.53", linewidth=1.2, zorder=2)
    ax.scatter(observed, ticks, marker="o", s=47, facecolors="none", edgecolors="#234969",
               linewidth=1.2, label=names[0], zorder=4)
    ax.scatter(standardized, ticks, marker="D", s=14, c="#8D451E", edgecolors="0.15",
               linewidth=0.55, label=names[1], zorder=3)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.02), ncols=2)


def heatmap(ax, frame, *, vmin=0, vmax=100, colorbar_label, annotate=False):
    values = np.ma.masked_invalid(frame.to_numpy(dtype=float))
    image = ax.pcolormesh(values, cmap="cividis", vmin=vmin, vmax=vmax, shading="flat", rasterized=False)
    ax.set_xticks(np.arange(len(frame.columns)) + 0.5, wrap_categories(frame.columns, width=8))
    ax.set_yticks(np.arange(len(frame.index)) + 0.5, wrap_categories(frame.index))
    ax.invert_yaxis()
    ax.grid(False)
    colorbar = ax.figure.colorbar(image, ax=ax, shrink=0.9)
    colorbar.set_label(colorbar_label)
    colorbar.solids.set_rasterized(False)
    if annotate:
        for (row, column), value in np.ndenumerate(values.data):
            if np.isfinite(value):
                color = "white" if (value - vmin) / (vmax - vmin) < 0.58 else "black"
                ax.text(column + 0.5, row + 0.5, f"{value:.1f}", ha="center", va="center", color=color)
    return image


def slope(ax, positions, series, *, labels):
    for index, (name, ranks) in enumerate(series.items()):
        line, = line_series(ax, positions, ranks, label=name, index=index)
        line.set_marker(SERIES_MARKERS[(index + index // len(SERIES_MARKERS)) % len(SERIES_MARKERS)])
    ax.set_xticks(positions, wrap_categories(labels, width=11))
    ax.invert_yaxis()


def interval(ax, labels, lower, upper, *, centers=None, center_label=None):
    ticks = categorical_ticks(ax, labels, horizontal=True)
    ax.hlines(ticks, lower, upper, color="#325A73", linewidth=1.4, zorder=2)
    ax.scatter(lower, ticks, marker="|", c="0.20", s=48, linewidth=1.2, zorder=3)
    ax.scatter(upper, ticks, marker="|", c="0.20", s=48, linewidth=1.2, zorder=3)
    if centers is not None:
        ax.scatter(centers, ticks, marker="D", edgecolor="0.15", c="#A6602B", linewidth=0.55, s=22,
                   label=center_label, zorder=4)
        if center_label:
            ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.02))


def sankey(ax, flows, *, source, target, value, nodes, unit="t"):
    """Draw a layered Sankey using one linear mass scale for every ribbon."""
    from collections import defaultdict
    from math import isclose, isfinite

    from matplotlib.path import Path
    from matplotlib.patches import PathPatch, Rectangle

    incoming = defaultdict(list)
    outgoing = defaultdict(list)
    layers = defaultdict(list)
    for name, (layer, lane) in nodes.items():
        layers[layer].append((lane, name))
    if len(layers) < 2:
        raise ValueError("Sankey requires at least two node stages")
    for start, end, mass in flows[[source, target, value]].itertuples(index=False, name=None):
        if start not in nodes or end not in nodes or nodes[start][0] >= nodes[end][0]:
            raise ValueError(f"Sankey edge must advance between known stages: {start} → {end}")
        if not isfinite(mass) or mass <= 0:
            raise ValueError(f"Sankey mass must be positive and finite: {mass}")
        edge = (start, end, mass)
        outgoing[start].append(edge)
        incoming[end].append(edge)

    masses = {}
    for name in nodes:
        in_mass = sum(edge[2] for edge in incoming[name])
        out_mass = sum(edge[2] for edge in outgoing[name])
        if in_mass and out_mass and not isclose(in_mass, out_mass, abs_tol=1e-9):
            raise ValueError(f"Sankey mass does not balance at {name}")
        if not in_mass and not out_mass:
            raise ValueError(f"Sankey node has no flows: {name}")
        masses[name] = max(in_mass, out_mass)

    gap, width = 0.19, 0.024
    scale = min(
        (0.69 - gap * (len(layer_nodes) - 1)) / sum(masses[name] for _, name in layer_nodes)
        for layer_nodes in layers.values()
    )
    if scale <= 0:
        raise ValueError("Sankey has too many nodes in one stage")
    positions = {}
    for index, layer in enumerate(sorted(layers)):
        layer_nodes = sorted(layers[layer])
        height = gap * (len(layer_nodes) - 1) + scale * sum(masses[name] for _, name in layer_nodes)
        bottom = (0.92 - height) / 2
        x = 0.092 + index * 0.816 / (len(layers) - 1)
        for _, name in layer_nodes:
            positions[name] = (x, bottom)
            bottom += scale * masses[name] + gap

    offsets_in = {}
    for name, (_, bottom) in positions.items():
        for edge in sorted(incoming[name], key=lambda edge: nodes[edge[0]]):
            offsets_in[edge] = bottom
            bottom += edge[2] * scale
    for name, (x, bottom) in positions.items():
        for edge in sorted(outgoing[name], key=lambda edge: nodes[edge[1]]):
            _, end, mass = edge
            thickness = mass * scale
            left = x + width / 2
            right = positions[end][0] - width / 2
            end_bottom = offsets_in[edge]
            inward, outward = left + (right - left) * 0.40, right - (right - left) * 0.40
            vertices = [(left, bottom), (inward, bottom), (outward, end_bottom), (right, end_bottom),
                        (right, end_bottom + thickness), (outward, end_bottom + thickness),
                        (inward, bottom + thickness), (left, bottom + thickness), (left, bottom)]
            codes = [Path.MOVETO, Path.CURVE4, Path.CURVE4, Path.CURVE4, Path.LINETO,
                     Path.CURVE4, Path.CURVE4, Path.CURVE4, Path.CLOSEPOLY]
            is_branch = nodes[end][1] != nodes[name][1]
            ax.add_patch(PathPatch(Path(vertices, codes), facecolor="#eeeeee" if is_branch else "#c2d7e1",
                                   edgecolor="#545454", linewidth=0.65, hatch="///" if is_branch else None))
            bottom += thickness

    for name, (x, bottom) in positions.items():
        height = masses[name] * scale
        ax.add_patch(Rectangle((x - width / 2, bottom), width, height,
                               facecolor="#404040", edgecolor="#202020", linewidth=0.65, zorder=3))
        ax.text(x, bottom + height + 0.018, f"{name}\n{masses[name]:g} {unit}",
                ha="center", va="bottom", linespacing=1.05, zorder=4,
                bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.9})
    ax.set(xlim=(0, 1), ylim=(0, 1))
    ax.set_axis_off()
