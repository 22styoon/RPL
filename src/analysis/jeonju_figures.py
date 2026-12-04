"""Publication (Matplotlib) and interactive (Plotly) figures for the local Jeonju case."""

from html import escape
from textwrap import wrap

import matplotlib.dates as mdates
import pandas as pd
import plotly.express as px
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from src.visualization.charts import bar, categorical_ticks, label_axes, new_chart, quantity_ticks, stacked_barh
from src.visualization.export import FigureCaption, export_figure
from src.visualization.fonts import KOREAN_CSS_FONT_STACK
from src.visualization.palette import SERIES_COLORS, SERIES_HATCHES, SERIES_MARKERS
from src.visualization.style import figure_size, paper_style

STATUS_ORDER = ("문서상 기록", "계획", "시행 기록", "운영 기록", "관측", "보고", "제안")
PLOTLY_COLORS = list(SERIES_COLORS)


def _annotate(ax, artists, labels, *, horizontal=False):
    for artist, label in zip(artists, labels, strict=True):
        if horizontal:
            point = (artist.get_x() + artist.get_width(), artist.get_y() + artist.get_height() / 2)
            ax.annotate(label, point, xytext=(3, 0), textcoords="offset points", ha="left", va="center", fontsize=7.5)
        else:
            point = (artist.get_x() + artist.get_width() / 2, artist.get_height())
            ax.annotate(label, point, xytext=(0, 2), textcoords="offset points", ha="center", va="bottom",
                        fontsize=7.5, linespacing=1.05)


def _scale(result):
    frame = result.plot
    figure, ax = new_chart(width="single", height_mm=84)
    artists = bar(ax, frame["응답"], frame["응답 비율(%)"])
    _annotate(ax, artists, [f"{p:.1f}%\n({c:,})" for p, c in zip(frame["응답 비율(%)"], frame["응답 수"], strict=True)])
    ax.set_ylim(0, frame["응답 비율(%)"].max() * 1.32)
    label_axes(ax, "응답(5점 척도)", f"응답 비율(%), n={int(frame['분모'].iloc[0]):,}")
    return figure


def _two_panel(result):
    frame = result.plot
    figure = Figure(figsize=figure_size(width="double", height_mm=80), layout="constrained")
    FigureCanvasAgg(figure)
    axes = figure.subplots(1, 2)
    for index, (ax, (question, part)) in enumerate(zip(axes, frame.groupby("문항", sort=False), strict=True)):
        ticks = categorical_ticks(ax, part["응답"].tolist())
        artists = ax.bar(ticks, part["응답 비율(%)"], width=0.62, color=SERIES_COLORS[index], hatch=SERIES_HATCHES[index],
                         edgecolor="0.18", linewidth=0.5)
        _annotate(ax, artists, [f"{p:.1f}%" + (f"\n({int(c):,})" if pd.notna(c) else "")
                                for p, c in zip(part["응답 비율(%)"], part["응답 수"], strict=True)])
        ax.set_ylim(0, 112)
        label_axes(ax, "응답", "응답 비율(%)")
        ax.set_title(f"({'가나'[index]}) {question}, n={int(part['분모'].iloc[0]):,}", loc="left")
    return figure


def _barh(result):
    frame = result.plot
    figure, ax = new_chart(width="double", height_mm=max(72, 8.6 * len(frame) + 30))
    artists = bar(ax, frame["응답"], frame["응답 비율(%)"], horizontal=True)
    if "라벨" in frame:
        for artist, status in zip(artists, frame["라벨"], strict=True):
            if status != "확인":
                artist.set_facecolor("white")
                artist.set_hatch("////")
    _annotate(ax, artists, [f"{p:g}% ({c:,})" for p, c in zip(frame["응답 비율(%)"], frame["응답 수"], strict=True)],
              horizontal=True)
    ax.set_xlim(0, frame["응답 비율(%)"].max() * 1.3)
    label_axes(ax, f"선택 비율(%), 분모 {int(frame['분모'].iloc[0]):,}명 복수응답", "응답 항목", horizontal=True)
    quantity_ticks(ax, horizontal=True)
    return figure


def _budget(result):
    frame = result.plot
    pivot = (frame.pivot_table(index="구분", columns="세부 항목", values="계획 예산(백만원)", aggfunc="sum", sort=False)
             .reindex(index=frame["구분"].drop_duplicates(), columns=frame["세부 항목"].drop_duplicates()).fillna(0))
    figure, ax = new_chart(width="double", height_mm=76)
    stacked_barh(ax, pivot)
    totals = pivot.sum(axis=1)
    for position, total in enumerate(totals):
        ax.annotate(f"{total:,.1f}", (total, position), xytext=(3, 0), textcoords="offset points", va="center", fontsize=8)
    ax.set_xlim(0, totals.max() * 1.18)
    label_axes(ax, "계획 예산(백만원)", "홍보 수단", horizontal=True)
    quantity_ticks(ax, horizontal=True)
    return figure


def _statuses(frame):
    present = set(frame["근거 성격"])
    return [s for s in STATUS_ORDER if s in present] + sorted(present - set(STATUS_ORDER))


def _timeline(result):
    frame = result.plot.reset_index(drop=True)
    figure, ax = new_chart(width="double", height_mm=max(98, 7.4 * len(frame) + 44))
    ticks = categorical_ticks(ax, frame["사건"].tolist(), horizontal=True)
    starts, ends = pd.to_datetime(frame["시작"]), pd.to_datetime(frame["종료"])
    low = starts.min() - pd.Timedelta(days=20)
    high = max(starts.max(), ends.max()) + pd.Timedelta(days=80)
    undated_x = high - pd.Timedelta(days=14)
    for index, status in enumerate(_statuses(frame)):
        color, marker = (SERIES_COLORS[index], SERIES_MARKERS[index]) if index < len(SERIES_COLORS) else ("#222222", "X")
        for order, row in enumerate(frame.index[frame["근거 성격"].eq(status)]):
            label = status if order == 0 else None
            y = ticks[row]
            if pd.isna(starts[row]):
                ax.scatter([undated_x], [y], marker=marker, facecolors="white", edgecolors=color, linewidths=1.1,
                           s=32, zorder=3, label=label)
                ax.annotate("시점 미기재", (undated_x, y), xytext=(-7, 0), textcoords="offset points",
                            ha="right", va="center", fontsize=7.5, color="0.3")
                continue
            if pd.isna(ends[row]):
                ax.annotate("", xy=(high - pd.Timedelta(days=34), y), xytext=(starts[row], y),
                            arrowprops={"arrowstyle": "->", "color": color, "lw": 1.3})
            elif ends[row] > starts[row] and frame.at[row, "시점 유형"] != "월":
                ax.hlines(y, starts[row], ends[row], color=color, linewidth=3.0, zorder=2)
            ax.scatter([starts[row]], [y], marker=marker, color=color, edgecolors="0.15", linewidths=0.5,
                       s=32, zorder=3, label=label)
    ax.set_xlim(low, high)
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    for label in ax.get_xticklabels():
        label.set(rotation=45, ha="right")
    label_axes(ax, "시점(연-월)", "정책 사건", horizontal=True)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.02), ncols=4)
    return figure


DRAWERS = {"bar": _scale, "two_panel": _two_panel, "barh": _barh, "stacked_budget": _budget, "timeline": _timeline}


def export_static(result, base, *, output_root, number):
    """Write the 600 DPI PNG, path-text SVG, Type 42 PDF, plot CSV and caption for one figure."""
    with paper_style():
        figure = DRAWERS[result.kind](result)
        caption = FigureCaption(title=result.title, source=" · ".join(result.sources), period=result.year_label,
                                limitations=" ".join(result.limitations), number=number)
        return export_figure(figure, base, data=result.plot, caption=caption, output_root=output_root)


def _caption(figure, result):
    note = " · ".join(result.sources) + " · " + result.extra["plot_note"]
    lines = [escape(line) for line in wrap(note, width=70)]
    figure.update_layout(margin={"b": 70 + 18 * len(lines), "t": 80})
    figure.add_annotation(text="<br>".join(lines), xref="paper", yref="paper", x=0, y=-0.16, xanchor="left",
                          yanchor="top", align="left", showarrow=False, font={"size": 11, "color": "#58656c"})


def plotly_case_figure(result):
    from .pipeline import plotly_figure

    frame = result.plot
    if result.kind in ("bar", "barh"):
        return plotly_figure(result)
    if result.kind == "two_panel":
        figure = px.bar(frame, x="응답", y="응답 비율(%)", facet_col="문항", color="문항", text="응답 비율(%)",
                        hover_data=["응답 수", "분모", "집계"], color_discrete_sequence=PLOTLY_COLORS)
        figure.update_xaxes(matches=None, showticklabels=True)
        figure.update_yaxes(range=[0, 110])
    elif result.kind == "stacked_budget":
        figure = px.bar(frame, x="계획 예산(백만원)", y="구분", color="세부 항목", orientation="h",
                        hover_data=["계획 예산(원)", "수준"], color_discrete_sequence=PLOTLY_COLORS)
        figure.update_yaxes(autorange="reversed")
    else:
        data = frame.assign(시작=pd.to_datetime(frame["시작"]), 종료=pd.to_datetime(frame["종료"]))
        dated = data.dropna(subset=["시작"]).copy()
        open_end = dated["시작"].max() + pd.Timedelta(days=60)
        dated["종료"] = dated["종료"].fillna(open_end)
        dated.loc[dated["종료"] <= dated["시작"], "종료"] = dated["시작"] + pd.Timedelta(days=4)
        figure = px.timeline(dated, x_start="시작", x_end="종료", y="사건", color="근거 성격",
                             hover_data=["시점 표기", "시점 유형", "출처"], color_discrete_sequence=PLOTLY_COLORS,
                             category_orders={"근거 성격": _statuses(frame), "사건": data["사건"].tolist()})
        undated = data.loc[data["시작"].isna(), "사건"]
        if not undated.empty:
            figure.add_annotation(text="시점 미기재: " + escape(", ".join(undated)), xref="paper", yref="paper",
                                  x=1, y=1.06, xanchor="right", showarrow=False, font={"size": 11})
    figure.update_layout(title=result.title, template="plotly_white", font={"family": KOREAN_CSS_FONT_STACK, "size": 13},
                         height=460 if result.kind != "timeline" else 560, paper_bgcolor="white",
                         meta={"analysis_id": result.analysis_id, "measurement_type": result.measurement_type})
    _caption(figure, result)
    return figure
