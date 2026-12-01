"""Guard the publication export contract and rendering checks."""

import hashlib
import json
from xml.etree import ElementTree

import matplotlib as mpl
import pandas as pd
import pytest
from matplotlib import font_manager
from matplotlib.figure import Figure
from PIL import Image
from pypdf import PdfReader

from src.visualization.export import (
    FigureCaption,
    FigureValidationError,
    export_figure,
    write_figure_catalog,
)
from src.visualization.fonts import KoreanFontError, korean_font
from src.visualization.palette import MATERIAL_COLORS, MATERIAL_HATCHES
from src.visualization.style import figure_size, paper_style

CAPTION = FigureCaption("재활용 수거량", "검증용 관측값", "2023–2024년", "시계열 예시", number="1")
DATA = pd.DataFrame({"연도": [2023, 2024], "수거량 (t)": [1.25, 2.5]})


def _line_figure():
    figure = Figure(figsize=figure_size("single", 62))
    axis = figure.subplots()
    axis.plot(DATA["연도"], DATA["수거량 (t)"], label=r"수거량 $R_t$")
    axis.set(xlabel="연도 (년)", ylabel="수거량 (t)", xticks=DATA["연도"])
    axis.legend()
    return figure, axis


def test_paper_bundle_keeps_legacy_plotly_data_and_exports_true_vectors(tmp_path):
    output_root = tmp_path / "outputs"
    legacy = output_root / "figures" / "test" / "collection"
    legacy.parent.mkdir(parents=True)
    legacy.with_suffix(".json").write_text('{"data": []}', encoding="utf-8")
    old_rc = mpl.rcParams["font.family"]
    with paper_style():
        figure, _ = _line_figure()
        paths = export_figure(figure, legacy, data=DATA, caption=CAPTION, output_root=output_root)
        assert mpl.rcParams["font.family"] == [korean_font().family, "STIXGeneral"]
    assert mpl.rcParams["font.family"] == old_rc
    assert json.loads(legacy.with_suffix(".json").read_text(encoding="utf-8")) == {"data": []}
    pd.testing.assert_frame_equal(pd.read_csv(paths["csv"]), DATA)
    assert "해석 한계" in paths["caption"].read_text(encoding="utf-8")
    with Image.open(paths["png"]) as image:
        assert image.info["dpi"] == pytest.approx((600, 600), abs=0.01)
        assert image.width == pytest.approx(88 / 25.4 * 600, abs=1)
    svg = ElementTree.parse(paths["svg"])
    assert not svg.findall(".//{http://www.w3.org/2000/svg}text")
    assert svg.findall(".//{http://www.w3.org/2000/svg}path")
    page = PdfReader(paths["pdf"]).pages[0]
    assert float(page.mediabox.width) == pytest.approx(88 / 25.4 * 72, abs=0.01)
    assert "수거량" in page.extract_text()
    fonts = page["/Resources"]["/Font"]
    embedded_font_names = []
    for reference in fonts.values():
        pdf_font = reference.get_object()
        assert pdf_font["/Subtype"] == "/Type0"
        descendant = pdf_font["/DescendantFonts"][0].get_object()
        assert descendant["/Subtype"] == "/CIDFontType2"
        assert descendant["/FontDescriptor"]["/FontFile2"].get_data()
        embedded_font_names.append(pdf_font["/BaseFont"])
    assert any("STIX" in name for name in embedded_font_names)
    catalog, markdown = write_figure_catalog(output_root)
    result = json.loads(catalog.read_text(encoding="utf-8"))
    assert result["figure_count"] == 1
    metadata = result["figures"][0]
    assert metadata["plot_data"]["sha256"] == hashlib.sha256(paths["csv"].read_bytes()).hexdigest()
    assert metadata["renderer"]["figure_size_mm"] == [88.0, 62.0]
    assert metadata["axes"] == [{"x": "연도 (년)", "y": "수거량 (t)"}]
    assert "test/collection.pdf" in markdown.read_text(encoding="utf-8")
    for name, file in metadata["artifacts"].items():
        destination = output_root / file
        assert destination.is_file()
        if name != "metadata":
            assert destination.read_bytes() == paths[name].read_bytes()


def test_invalid_korean_font_is_reported_without_fallback(monkeypatch):
    western_font = font_manager.findfont("DejaVu Sans")
    monkeypatch.setenv("RPL_KOREAN_FONT", western_font)
    with pytest.raises(KoreanFontError, match="TrueType"):
        korean_font()


def test_missing_glyph_stops_export(tmp_path):
    with paper_style():
        figure, axis = _line_figure()
        axis.set_ylabel("수거량 \U0010FFFF (t)")
        with pytest.raises(KoreanFontError, match="글리프"):
            export_figure(figure, tmp_path / "missing", data=DATA, caption=CAPTION)
    assert not list(tmp_path.iterdir())


def test_axis_and_clipped_legend_validation(tmp_path):
    with paper_style():
        figure, axis = _line_figure()
        axis.set_xlabel("")
        with pytest.raises(FigureValidationError, match="표시 축"):
            export_figure(figure, tmp_path / "missing_axis", data=DATA, caption=CAPTION)
        axis.set_xlabel("연도 (년)")
        legend = axis.legend(bbox_to_anchor=(3, 3))
        legend.set_in_layout(False)
        with pytest.raises(FigureValidationError, match="범례"):
            export_figure(figure, tmp_path / "legend", data=DATA, caption=CAPTION)


def test_material_hatches_remain_distinct_without_color():
    materials = ["폐지류", "플라스틱", "폐유리류", "폐금속류", "비닐류", "투명페트병"]
    assert len({MATERIAL_COLORS[name] for name in materials}) == len(materials)
    assert len({MATERIAL_HATCHES[name] for name in materials}) == len(materials)
