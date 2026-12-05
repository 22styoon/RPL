"""Publication (Matplotlib) and interactive (Plotly) figures for the local Eunpyeong case.

A missing month stays NaN: Matplotlib breaks the line there and Plotly is told not to
connect gaps, so no figure draws a line across a month without a report.
"""

from html import escape
from textwrap import wrap

import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
from plotly.subplots import make_subplots

from src.visualization.charts import heatmap, interval, label_axes, line_series, new_chart, quantity_ticks, series_style
from src.visualization.export import FigureCaption, export_figure
from src.visualization.fonts import KOREAN_CSS_FONT_STACK
from src.visualization.palette import MISSING_COLOR, SERIES_COLORS
from src.visualization.style import figure_size, paper_style

from .eunpyeong_green_moamoa import MONTH, WEEKDAY_GROUPS

MISSING = "결측"
PLOTLY_COLORS = list(SERIES_COLORS)
MONTHLY_PANELS = (
    ("수거량(t)", "수거량(t)", "(가) 월 수거량", 1),
    ("보고 참여인원(명)", "보고 참여인원(천 명)", "(나) 보고 참여인원(중복 참여 가능)", 1000),
    ("참여 1건당 수거량(kg/보고 참여)", "kg/보고 참여", "(다) 참여 1건당 수거량", 1),
)
WEEKDAY_PANELS = (
    ("동 평균 수거량(kg)", "동 평균 수거량(kg)", "(가) 동 평균 수거량"),
    ("동 평균 보고 참여인원(명)", "동 평균 보고 참여인원(명)", "(나) 동 평균 보고 참여인원"),
)


def _missing_months(frame):
    return sorted(frame.loc[frame["자료 상태"].str.startswith(MISSING), MONTH].unique())


def _month_axis(ax, months):
    ax.set_xticks(months, [f"{month}월" for month in months])
    ax.set_xlim(min(months) - 0.5, max(months) + 0.5)


def _missing_spans(ax, months, *, label):
    for month in months:
        ax.axvspan(month - 0.42, month + 0.42, facecolor=MISSING_COLOR, edgecolor="0.6", hatch="///",
                   linewidth=0, zorder=0)
        if label:
            ax.text(month, 0.96, "결과보고\n미제공", transform=ax.get_xaxis_transform(), ha="center", va="top",
                    fontsize=7, color="0.3", linespacing=1.05)


def _monthly(result):
    frame = result.plot
    months = frame[MONTH].tolist()
    missing = _missing_months(frame)
    figure = Figure(figsize=figure_size(width="double", height_mm=158), layout="constrained")
    FigureCanvasAgg(figure)
    axes = figure.subplots(3, 1, sharex=True)
    for index, (ax, (column, ylabel, title, scale)) in enumerate(zip(axes, MONTHLY_PANELS, strict=True)):
        values = frame[column] / scale
        _missing_spans(ax, missing, label=index == 0)
        line_series(ax, frame[MONTH], values, index=index)
        if index == 0:
            for month, value, note in zip(frame[MONTH], values, frame["비고"], strict=True):
                if "부분월" in str(note) and np.isfinite(value):
                    ax.annotate("부분월", (month, value), xytext=(0, -11), textcoords="offset points", ha="center",
                                va="top", fontsize=7, color="0.3")
        ax.set_title(title, loc="left")
        ax.set_ylim(0, np.nanmax(values) * 1.22)
        label_axes(ax, MONTH, ylabel)
        quantity_ticks(ax)
        if index < len(MONTHLY_PANELS) - 1:
            ax.xaxis.set_visible(False)
    _month_axis(axes[-1], months)
    return figure


def _dong_variation(result):
    frame = result.plot
    labels = [f"{dong}({group})" for dong, group in zip(frame["행정동"], frame["요일 집단"], strict=True)]
    figure = Figure(figsize=figure_size(width="double", height_mm=122), layout="constrained")
    FigureCanvasAgg(figure)
    left, right = figure.subplots(1, 2)
    interval(left, labels, frame["최소 수거량(kg)"], frame["최대 수거량(kg)"], centers=frame["월평균 수거량(kg)"])
    interval(right, labels, frame["최소 보고 참여인원(명)"], frame["최대 보고 참여인원(명)"],
             centers=frame["월평균 보고 참여인원(명)"])
    left.set_title("(가) 월 수거량: 점 월평균, 선 최소–최대", loc="left")
    right.set_title("(나) 월 보고 참여인원: 점 월평균, 선 최소–최대", loc="left")
    label_axes(left, "월 수거량(kg)", "행정동(요일 집단)", horizontal=True)
    label_axes(right, "월 보고 참여인원(명)", "행정동(요일 집단)", horizontal=True)
    right.yaxis.set_visible(False)
    for ax in (left, right):
        ax.set_xlim(left=0)
        quantity_ticks(ax, horizontal=True)
    return figure


def _heatmap(result):
    frame = result.plot
    dongs = list(dict.fromkeys(frame["행정동"]))
    months = sorted(frame[MONTH].unique())
    pivot = frame.pivot(index="행정동", columns=MONTH, values="수거량(kg)").reindex(index=dongs, columns=months)
    pivot.columns = [f"{month}월" for month in months]
    vmax = float(np.nanmax(pivot.to_numpy(dtype=float)))
    figure, ax = new_chart(width="double", height_mm=132)
    heatmap(ax, pivot, vmin=0, vmax=vmax, colorbar_label="수거량(kg)")
    values = pivot.to_numpy(dtype=float)
    for (row, column), value in np.ndenumerate(values):
        if np.isfinite(value):
            ax.text(column + 0.5, row + 0.5, f"{value:,.0f}", ha="center", va="center", fontsize=6.2,
                    color="white" if value / vmax < 0.58 else "black")
        else:
            ax.add_patch(Rectangle((column, row), 1, 1, facecolor=MISSING_COLOR, edgecolor="0.6", hatch="///",
                                   linewidth=0))
    for column in np.flatnonzero(np.isnan(values).all(axis=0)):
        ax.text(column + 0.5, len(dongs) / 2, "결과보고 미제공", rotation=90, ha="center", va="center", fontsize=7.5,
                color="0.25", bbox={"facecolor": "white", "edgecolor": "none", "pad": 1.2})
    ax.set(xlabel=MONTH, ylabel="행정동")
    return figure


def _scatter(result):
    frame = result.plot
    stats = result.extra["association"]
    figure, ax = new_chart(width="double", height_mm=104)
    for index, group in enumerate(WEEKDAY_GROUPS):
        part = frame.loc[frame["요일 집단"].eq(group)]
        style = series_style(None, index)
        ax.scatter(part["보고 참여인원(명)"], part["수거량(kg)"], marker=style.marker, s=20,
                   facecolors=style.color if index == 0 else "white", edgecolors=style.color, linewidths=0.8,
                   label=f"{group}요일 집단({part['행정동'].nunique()}개 동)", zorder=3)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.02), ncols=2)
    ax.text(0.02, 0.97, f"Pearson r = {stats['pearson_r']:.2f}, Spearman ρ = {stats['spearman_rho']:.2f} "
                        f"(동-월 n = {stats['n']})\n동 내 월별 변동 r = {stats['pearson_r_within']:.2f} · "
                        f"행정동 평균 r = {stats['pearson_r_dong_mean']:.2f}",
            transform=ax.transAxes, ha="left", va="top", fontsize=8, linespacing=1.3)
    ax.set_xlim(left=0)
    ax.set_ylim(bottom=0, top=frame["수거량(kg)"].max() * 1.18)
    label_axes(ax, "월 보고 참여인원(명)", "월 수거량(kg)")
    quantity_ticks(ax)
    quantity_ticks(ax, horizontal=True)
    return figure


def _weekday(result):
    frame = result.plot
    months = sorted(frame[MONTH].unique())
    missing = _missing_months(frame)
    counts = frame.dropna(subset=["동 수"]).groupby("요일 집단")["동 수"].max()
    figure = Figure(figsize=figure_size(width="double", height_mm=128), layout="constrained")
    FigureCanvasAgg(figure)
    axes = figure.subplots(2, 1, sharex=True)
    for panel, (ax, (column, ylabel, title)) in enumerate(zip(axes, WEEKDAY_PANELS, strict=True)):
        _missing_spans(ax, missing, label=panel == 0)
        for index, group in enumerate(WEEKDAY_GROUPS):
            part = frame.loc[frame["요일 집단"].eq(group)].sort_values(MONTH)
            line_series(ax, part[MONTH], part[column], label=f"{group}요일 집단({int(counts.get(group, 0))}개 동)",
                        index=index)
        ax.set_title(title, loc="left")
        ax.set_ylim(0, np.nanmax(frame[column]) * 1.22)
        label_axes(ax, MONTH, ylabel)
        quantity_ticks(ax)
    axes[0].xaxis.set_visible(False)
    _month_axis(axes[-1], months)
    figure.legend(*axes[0].get_legend_handles_labels(), loc="outside upper center", ncols=2)
    return figure


DRAWERS = {"monthly_trend": _monthly, "dong_variation": _dong_variation, "dong_month_heatmap": _heatmap,
           "participation_scatter": _scatter, "weekday_groups": _weekday}


def draw_static(result):
    """Build the Matplotlib figure for one case result (caller supplies the paper style)."""
    return DRAWERS[result.extra["figure_key"]](result)


def export_static(result, base, *, output_root, number):
    """Write the 600 DPI PNG, path-text SVG, Type 42 PDF, plot CSV and caption for one figure."""
    with paper_style():
        figure = draw_static(result)
        caption = FigureCaption(title=result.title, source=" · ".join(result.sources), period=result.year_label,
                                limitations=" ".join(result.limitations), number=number)
        return export_figure(figure, base, data=result.plot, caption=caption, output_root=output_root)


# ---------------------------------------------------------------------------
# Plotly


def _vrects(figure, months, *, rows=None):
    for month in months:
        options = {"row": "all", "col": "all"} if rows else {}
        figure.add_vrect(x0=month - 0.42, x1=month + 0.42, fillcolor="#EEEEEE", line_width=0, layer="below", **options)


def _plotly_monthly(result):
    frame = result.plot
    figure = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.08,
                           subplot_titles=[title for _, _, title, _ in MONTHLY_PANELS])
    for row, (column, ylabel, _, scale) in enumerate(MONTHLY_PANELS, 1):
        figure.add_trace(go.Scatter(
            x=frame[MONTH], y=frame[column] / scale, mode="lines+markers", connectgaps=False, name=ylabel,
            line={"color": PLOTLY_COLORS[row - 1]}, customdata=frame[["자료 상태", "비고"]],
            hovertemplate="%{x}월 · %{y:,.3f}<br>%{customdata[0]}<br>%{customdata[1]}<extra></extra>"), row=row, col=1)
        figure.update_yaxes(title_text=ylabel, rangemode="tozero", row=row, col=1)
    _vrects(figure, _missing_months(frame), rows=True)
    for month in _missing_months(frame):
        figure.add_annotation(x=month, y=1, xref="x", yref="paper", text="결과보고 미제공", showarrow=False,
                              yanchor="bottom", font={"size": 11})
    months = frame[MONTH].tolist()
    figure.update_xaxes(tickmode="array", tickvals=months, ticktext=[f"{m}월" for m in months])
    figure.update_xaxes(title_text=MONTH, row=3, col=1)
    figure.update_layout(height=760, showlegend=False)
    return figure


def _plotly_variation(result):
    frame = result.plot
    labels = [f"{dong}({group})" for dong, group in zip(frame["행정동"], frame["요일 집단"], strict=True)]
    figure = make_subplots(rows=1, cols=2, shared_yaxes=True, subplot_titles=("(가) 월 수거량(kg)", "(나) 월 보고 참여인원(명)"))
    for col, (mean, low, high) in enumerate((("월평균 수거량(kg)", "최소 수거량(kg)", "최대 수거량(kg)"),
                                             ("월평균 보고 참여인원(명)", "최소 보고 참여인원(명)",
                                              "최대 보고 참여인원(명)")), 1):
        figure.add_trace(go.Scatter(
            x=frame[mean], y=labels, mode="markers", marker={"symbol": "diamond", "color": PLOTLY_COLORS[col - 1]},
            error_x={"type": "data", "symmetric": False, "array": frame[high] - frame[mean],
                     "arrayminus": frame[mean] - frame[low]},
            name=mean, hovertemplate="%{y}<br>월평균 %{x:,.0f}<extra></extra>"), row=1, col=col)
        figure.update_xaxes(title_text=mean.replace("월평균 ", "월 "), rangemode="tozero", row=1, col=col)
    figure.update_yaxes(autorange="reversed")
    figure.update_layout(height=620, showlegend=False)
    return figure


def _plotly_heatmap(result):
    frame = result.plot
    dongs = list(dict.fromkeys(frame["행정동"]))
    months = sorted(frame[MONTH].unique())
    pivot = frame.pivot(index="행정동", columns=MONTH, values="수거량(kg)").reindex(index=dongs, columns=months)
    z = pivot.astype(object).where(pivot.notna(), None).to_numpy().tolist()
    figure = go.Figure(go.Heatmap(z=z, x=[f"{m}월" for m in months], y=dongs, colorscale="Cividis", hoverongaps=False,
                                  colorbar={"title": "수거량(kg)"}, texttemplate="%{z:,.0f}", textfont={"size": 10},
                                  hovertemplate="%{y} %{x}<br>%{z:,.0f} kg<extra></extra>"))
    for month in _missing_months(frame):
        figure.add_annotation(x=f"{month}월", y=dongs[len(dongs) // 2], text="결과보고 미제공", textangle=-90,
                              showarrow=False, font={"size": 12, "color": "#444"})
    figure.update_yaxes(autorange="reversed", title_text="행정동")
    figure.update_xaxes(title_text=MONTH)
    figure.update_layout(height=640)
    return figure


def _plotly_scatter(result):
    figure = px.scatter(result.plot, x="보고 참여인원(명)", y="수거량(kg)", color="요일 집단", symbol="요일 집단",
                        hover_data=["행정동", MONTH, "참여 1건당 수거량(kg/보고 참여)"],
                        category_orders={"요일 집단": list(WEEKDAY_GROUPS)}, color_discrete_sequence=PLOTLY_COLORS)
    stats = result.extra["association"]
    figure.add_annotation(x=0.01, y=0.99, xref="paper", yref="paper", xanchor="left", yanchor="top", showarrow=False,
                          align="left", text=f"Pearson r = {stats['pearson_r']:.2f}, Spearman ρ = "
                                             f"{stats['spearman_rho']:.2f} (동-월 n = {stats['n']})<br>"
                                             f"동 내 월별 변동 r = {stats['pearson_r_within']:.2f} · 행정동 평균 r = "
                                             f"{stats['pearson_r_dong_mean']:.2f}")
    figure.update_layout(height=520)
    return figure


def _plotly_weekday(result):
    frame = result.plot
    figure = make_subplots(rows=1, cols=2, subplot_titles=[title for _, _, title in WEEKDAY_PANELS])
    for col, (column, ylabel, _) in enumerate(WEEKDAY_PANELS, 1):
        for index, group in enumerate(WEEKDAY_GROUPS):
            part = frame.loc[frame["요일 집단"].eq(group)].sort_values(MONTH)
            figure.add_trace(go.Scatter(x=part[MONTH], y=part[column], mode="lines+markers", connectgaps=False,
                                        name=f"{group}요일 집단", legendgroup=group, showlegend=col == 1,
                                        line={"color": PLOTLY_COLORS[index]}), row=1, col=col)
        figure.update_yaxes(title_text=ylabel, rangemode="tozero", row=1, col=col)
        figure.update_xaxes(title_text=MONTH, row=1, col=col)
    _vrects(figure, _missing_months(frame), rows=True)
    months = sorted(frame[MONTH].unique())
    figure.update_xaxes(tickmode="array", tickvals=months, ticktext=[f"{m}월" for m in months])
    figure.update_layout(height=480)
    return figure


PLOTLY_BUILDERS = {"monthly_trend": _plotly_monthly, "dong_variation": _plotly_variation,
                   "dong_month_heatmap": _plotly_heatmap, "participation_scatter": _plotly_scatter,
                   "weekday_groups": _plotly_weekday}


def _caption(figure, result):
    note = " · ".join(result.sources) + " · " + result.extra["plot_note"]
    lines = [escape(line) for line in wrap(note, width=70)]
    figure.update_layout(margin={"b": 70 + 18 * len(lines), "t": 90})
    figure.add_annotation(text="<br>".join(lines), xref="paper", yref="paper", x=0, y=-0.12, xanchor="left",
                          yanchor="top", align="left", showarrow=False, font={"size": 11, "color": "#58656c"})


def plotly_case_figure(result):
    figure = PLOTLY_BUILDERS[result.extra["figure_key"]](result)
    figure.update_layout(title=result.title, template="plotly_white", paper_bgcolor="white",
                         font={"family": KOREAN_CSS_FONT_STACK, "size": 13},
                         meta={"analysis_id": result.analysis_id, "measurement_type": result.measurement_type})
    _caption(figure, result)
    return figure
