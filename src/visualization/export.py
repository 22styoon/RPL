"""Validate, export, and index publication figures without changing analysis data."""

from __future__ import annotations

import hashlib
import json
import shutil
import warnings
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import matplotlib as mpl
import pandas as pd
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.legend import Legend
from matplotlib.text import Text

from .fonts import KoreanFontError, korean_font, validate_korean_text
from .style import PRINT_DPI

_SCHEMA = "rpl-publication-figure-v1"
_IMAGE_SUFFIXES = (".png", ".svg", ".pdf")


class FigureValidationError(RuntimeError):
    """A figure failed render-time layout or labeling checks."""


@dataclass(frozen=True)
class FigureCaption:
    title: str
    source: str
    period: str
    limitations: str
    number: str | None = None

    def __post_init__(self):
        if not all(value.strip() for value in (self.title, self.source, self.period, self.limitations)):
            raise ValueError("그림 제목, 출처, 관측 범위, 해석 한계를 모두 입력해야 합니다.")


def _bounds_within_figure(artist, renderer, figure: Figure) -> bool:
    bounds = artist.get_window_extent(renderer)
    tolerance = 1.0
    return (
        bounds.x0 >= figure.bbox.x0 - tolerance
        and bounds.y0 >= figure.bbox.y0 - tolerance
        and bounds.x1 <= figure.bbox.x1 + tolerance
        and bounds.y1 <= figure.bbox.y1 + tolerance
    )


def _axis_labels(figure: Figure, allow_unlabeled_axes: bool) -> list[dict[str, str]]:
    labels = []
    for axis in figure.axes:
        if not axis.get_visible() or not axis.axison:
            continue
        xlabel, ylabel = axis.get_xlabel(), axis.get_ylabel()
        labels.append({"x": xlabel, "y": ylabel})
        if axis.get_label() == "<colorbar>":
            if not (xlabel or ylabel):
                raise FigureValidationError("색상 범례에 변수명과 단위를 지정해야 합니다.")
            continue
        if allow_unlabeled_axes:
            continue
        if (axis.xaxis.get_visible() and not xlabel) or (axis.yaxis.get_visible() and not ylabel):
            raise FigureValidationError("그림의 표시 축에 변수명과 단위를 지정해야 합니다.")
    return labels


def _validate_layout(figure: Figure, allow_unlabeled_axes: bool) -> list[dict[str, str]]:
    labels = _axis_labels(figure, allow_unlabeled_axes)
    previous_canvas = figure.canvas
    try:
        canvas = FigureCanvasAgg(figure)
        canvas.draw()
        renderer = canvas.get_renderer()
        legends = [legend for legend in figure.findobj(Legend) if legend.get_visible()]
        if not all(_bounds_within_figure(legend, renderer, figure) for legend in legends):
            raise FigureValidationError("그림 경계 밖으로 범례가 잘립니다.")
        for axis in figure.axes:
            if not axis.get_visible() or not axis.axison:
                continue
            for components in (axis.xaxis, axis.yaxis):
                if not components.get_visible():
                    continue
                lower, upper = sorted(components.get_view_interval())
                tolerance = (upper - lower) * 1e-10
                visible_ticks = [
                    tick
                    for tick in (*components.get_major_ticks(), *components.get_minor_ticks())
                    if lower - tolerance <= tick.get_loc() <= upper + tolerance
                ]
                labels_and_ticks = [
                    components.label, components.get_offset_text(),
                    *(label for tick in visible_ticks for label in (tick.label1, tick.label2)),
                ]
                for label in labels_and_ticks:
                    if not label.get_visible() or not label.get_text() or not label.get_in_layout():
                        continue
                    if not _bounds_within_figure(label, renderer, figure):
                        raise FigureValidationError(f"그림 경계 밖으로 축 글자가 잘립니다. {label.get_text()!r}")
    finally:
        figure.set_canvas(previous_canvas)
    return labels


def _paths(base: Path, *, final: bool) -> dict[str, Path]:
    suffixes = {
        "png": ".png",
        "svg": ".svg",
        "pdf": ".pdf",
        "csv": ".csv",
        "caption": ".md",
        "metadata": ".json" if final else ".metadata.json",
    }
    return {name: base.with_name(base.name + suffix) for name, suffix in suffixes.items()}


def _export_paths(base: Path, output_root: Path | None) -> tuple[dict[str, Path], dict[str, Path]]:
    legacy_paths = _paths(base, final=False)
    if output_root is None:
        return legacy_paths, {}
    final_root = output_root / "final" / "figures"
    if base.resolve().is_relative_to(final_root.resolve()):
        return _paths(base, final=True), {}
    relative = base.resolve().relative_to((output_root / "figures").resolve())
    return legacy_paths, _paths(final_root / relative, final=True)


def _display_path(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def _write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _publish_file(staged: Path, destination: Path) -> None:
    # Files renamed out of a private temporary directory can keep its ACL on Windows.
    sibling = destination.with_name(f".{destination.name}.{uuid4().hex}.tmp")
    try:
        shutil.copyfile(staged, sibling)
        sibling.replace(destination)
    finally:
        sibling.unlink(missing_ok=True)


def _write_caption(path: Path, caption: FigureCaption, number: str) -> None:
    path.write_text(
        f"# 그림 {number}. {caption.title}\n\n"
        f"- 출처 — {caption.source}\n"
        f"- 관측 범위 — {caption.period}\n"
        f"- 해석 한계 — {caption.limitations}\n",
        encoding="utf-8",
    )


def export_figure(
    figure: Figure,
    base: Path,
    *,
    data: pd.DataFrame,
    caption: FigureCaption,
    output_root: Path | None = None,
    allow_unlabeled_axes: bool = False,
) -> dict[str, Path]:
    """Write one static bundle and optionally mirror it under final/figures."""
    base = Path(base)
    if base.suffix.lower() in _IMAGE_SUFFIXES:
        base = base.with_suffix("")
    output_root = Path(output_root) if output_root is not None else None
    destinations, final = _export_paths(base, output_root)
    base.parent.mkdir(parents=True, exist_ok=True)
    font = korean_font()
    source = output_root or base.parent
    number = caption.number or f"RPL-{_display_path(base, source).replace('/', '-')}"
    validate_korean_text([label.get_text() for label in figure.findobj(Text)], font)

    # Keep every format editable, including the mesh used by a continuous color bar.
    for axis in figure.axes:
        axis.set_rasterization_zorder(None)
    for artist in figure.findobj(lambda candidate: candidate.get_rasterized()):
        artist.set_rasterized(False)

    with TemporaryDirectory(dir=base.parent) as temporary:
        staging = _paths(Path(temporary) / base.name, final=False)
        try:
            with warnings.catch_warnings(), mpl.rc_context({
                "pdf.fonttype": 42,
                "svg.fonttype": "path",
                "svg.hashsalt": "RPL-publication-figures",
                "savefig.bbox": None,
            }):
                warnings.filterwarnings("error", message=r"Glyph .*missing from font.*", category=UserWarning)
                axes = _validate_layout(figure, allow_unlabeled_axes)
                figure.savefig(staging["png"], dpi=PRINT_DPI, facecolor="white", transparent=False)
                figure.savefig(staging["svg"], facecolor="white", transparent=False, metadata={"Date": None})
                figure.savefig(staging["pdf"], facecolor="white", transparent=False, metadata={
                    "Title": caption.title, "CreationDate": None, "ModDate": None,
                })
        except UserWarning as error:
            raise KoreanFontError(f"{base.name} 그림 렌더링 중 글리프 검증에 실패했습니다. {error}") from error

        data.to_csv(staging["csv"], index=False, encoding="utf-8-sig", lineterminator="\n")
        _write_caption(staging["caption"], caption, number)
        metadata = {
            "schema": _SCHEMA,
            **asdict(caption),
            "number": number,
            "plot_data": {
                "rows": int(len(data)),
                "columns": [str(column) for column in data.columns],
                "sha256": hashlib.sha256(staging["csv"].read_bytes()).hexdigest(),
            },
            "renderer": {
                "library": "Matplotlib",
                "version": mpl.__version__,
                "font_family": font.family,
                "font_file": font.source_path.name,
                "math_font": "STIX",
                "png_dpi": PRINT_DPI,
                "svg_text_as_paths": True,
                "pdf_font_type": 42,
                "figure_size_mm": [round(float(value) * 25.4, 3) for value in figure.get_size_inches()],
            },
            "axes": axes,
        }
        _write_json(staging["metadata"], metadata | {
            "artifacts": {name: _display_path(path, source) for name, path in destinations.items()},
        })
        for name, path in destinations.items():
            _publish_file(staging[name], path)
        if final:
            final["metadata"].parent.mkdir(parents=True, exist_ok=True)
            _write_json(staging["metadata"], metadata | {
                "artifacts": {name: _display_path(path, source) for name, path in final.items()},
            })
            for name, path in final.items():
                _publish_file(staging[name], path)
    return destinations


def write_figure_catalog(output_root: Path) -> tuple[Path, Path]:
    """Index final bundles without touching the report's Plotly JSON."""
    output_root = Path(output_root)
    directory = output_root / "final" / "figures"
    directory.mkdir(parents=True, exist_ok=True)
    figures = []
    for path in sorted(directory.rglob("*.json")):
        if path == directory / "index.json":
            continue
        metadata = json.loads(path.read_text(encoding="utf-8"))
        if metadata.get("schema") == _SCHEMA:
            figures.append(metadata)
    index_json, index_md = directory / "index.json", directory / "README.md"
    _write_json(index_json, {"figure_count": len(figures), "figures": figures})
    lines = ["# 논문·발표용 RPL 그림", "", f"그림 {len(figures)}개", ""]
    for figure in figures:
        links = {
            name: (output_root / location).relative_to(directory).as_posix()
            for name, location in figure["artifacts"].items()
        }
        files = " · ".join(f"[{label}]({links[name]})" for name, label in (
            ("png", "PNG"), ("svg", "SVG"), ("pdf", "PDF"), ("csv", "CSV"),
            ("caption", "캡션"), ("metadata", "JSON"),
        ))
        lines.append(f"- 그림 {figure['number']}. {figure['title']} — {files}")
    index_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return index_json, index_md
