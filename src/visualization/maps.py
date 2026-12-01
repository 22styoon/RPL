"""Verified boundary joins and a shared-scale GeoPandas choropleth."""

import numpy as np
from matplotlib import colormaps
from matplotlib.cm import ScalarMappable
from matplotlib.colors import Normalize

DISPLAY_TOLERANCE_M = 100


def join_boundary_values(values, polygons, *, code_column, crs):
    """Attach the complete set of audited polygons to one row per code."""
    import geopandas as gpd

    codes = values[code_column]
    if codes.hasnans or not codes.is_unique:
        raise ValueError("gis_statistical_values_require_unique_codes")
    if set(codes) != set(polygons):
        raise ValueError("gis_statistical_values_boundary_coverage_mismatch")
    return gpd.GeoDataFrame(values.copy(), geometry=codes.map(polygons), crs=crs)


def choropleth_panels(figure, frame, panels, *, scale_label, vmin=0, vmax=100, scale_km=100):
    """Draw projected panels with a common extent, colorbar and metric scale."""
    display = frame.set_geometry(frame.geometry.simplify(DISPLAY_TOLERANCE_M, preserve_topology=True))
    cmap = colormaps["cividis"]
    norm = Normalize(vmin, vmax)
    axes = figure.subplots(ncols=len(panels), squeeze=False)[0]
    west, south, east, north = frame.total_bounds
    width, height = east - west, north - south
    for ax, (column, label) in zip(axes, panels.items(), strict=True):
        display.plot(column=column, ax=ax, cmap=cmap, norm=norm, edgecolor="#444444", linewidth=0.24)
        ax.set(xlim=(west - 0.03 * width, east + 0.03 * width),
               ylim=(south - 0.03 * height, north + 0.03 * height), aspect="equal")
        ax.set_title(label)
        ax.set_axis_off()
    scale_x = west
    scale_y = south
    length_m = 1000 * scale_km
    axes[0].plot([scale_x, scale_x + length_m], [scale_y, scale_y], color="#222222", linewidth=1.2,
                 marker="|", markersize=5)
    axes[0].text(scale_x + length_m / 2, scale_y + height * 0.018, f"{scale_km} km",
                 ha="center", va="bottom")
    colorbar = figure.colorbar(ScalarMappable(norm=norm, cmap=cmap), ax=list(axes), location="bottom",
                               shrink=0.82, pad=0.035, aspect=40, ticks=np.linspace(vmin, vmax, 5))
    colorbar.solids.set_rasterized(False)
    colorbar.set_label(scale_label)
    return axes
