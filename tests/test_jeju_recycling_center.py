import csv
import hashlib
import shutil
from pathlib import Path

import pandas as pd
import pytest

from src.analysis.jeju_recycling_center import CASE_ID, CATEGORY, input_directory, load_case
from src.analysis.jeju_report import write_case
from src.analysis.pipeline import build_analyses
from src.model import ROOT
from src.regional_data.followup_reporting import followup_report


@pytest.fixture(scope="module")
def supplied():
    directory = input_directory(ROOT)
    if directory is None:
        pytest.skip("제주시 원본 PDF·CSV는 로컬 제공 자료입니다.")
    return directory


@pytest.fixture
def staged_case(tmp_path, supplied):
    directory = tmp_path / "data/raw" / CASE_ID
    shutil.copytree(supplied, directory)
    return tmp_path, directory


def _edit(directory, file, edit):
    path = directory / file
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        rows = list(reader)
        columns = reader.fieldnames
    edit(rows)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def test_missing_optional_case_preserves_other_analyses(tmp_path):
    assert load_case(tmp_path) is None
    results, _, _ = build_analyses()
    assert {"guro_flows", "guro_budgets"}.issubset(result.analysis_id for result in results)


def test_supplied_observations_and_missing_values(supplied):
    case = load_case(ROOT)
    assert len(case.inputs) == 12
    assert case.summary["collection_kg_by_year"] == {"2022": 4515263, "2023": 4377338, "2024": 4605429}
    assert case.summary["collection_2024_yoy_pct"] == pytest.approx(5.210724, abs=1e-6)
    assert case.summary["cleanhouse_net_change"] == -537
    assert case.summary["cleanhouse_change_pct"] == pytest.approx(-29.216540, abs=1e-6)
    assert case.summary["household_join_eligible"] is False
    installations = case.tables["installations"]
    assert installations.cumulative_installed_count.iloc[-1] == 119
    assert installations.operating_count.iloc[:-1].isna().all()
    assert installations.operating_count.iloc[-1] == 116
    assert installations.partial_year.tolist() == [False] * 9 + [True]
    material = case.tables["collection_material"]
    assert len(material) == 18
    assert material.groupby("year").share_pct.sum().to_numpy() == pytest.approx([100, 100, 100])
    assert material.loc[material.year.eq(2022), "yoy_change_pct"].isna().all()
    assert case.tables["reward_rules"].groupby("regime").max_kg_exclusive.apply(
        lambda values: int(values.isna().sum())).to_dict() == {"상시": 1, "재활용데이": 1}
    assert case.extracts["source_manifest"].publication_date.iloc[0] == ""
    assert len(case.figures) == 8
    assert case.tables["operations"].loc[case.tables["operations"].parameter.eq("생활임금"), "unit"].item() == "KRW/hour"


@pytest.mark.parametrize(("file", "changes", "message"), [
    ("collection_by_material.csv", [(0, {"mass_kg": "1839t"})], "mass_kg"),
    ("collection_by_material.csv", [(0, {"measurement_stage": "물질재활용"})], "측정단계"),
    ("collection_by_material.csv", [(0, {"material": "캔/고철"})], "중복"),
    ("collection_by_material.csv", [(0, {"mass_kg": "1839500"})], "수거 합계"),
    ("collection_by_material.csv", [(0, {"mass_kg": "1839499"}), (1, {"mass_kg": "264339"})], "원문 2쪽"),
    ("collection_by_material.csv", [(0, {"source_page": "3"})], "출처 페이지"),
    ("center_installations.csv", [(0, {"installed_count": "9"})], "119개소"),
    ("center_installations.csv", [(0, {"installed_count": "9"}), (1, {"installed_count": "20"})], "원문 1쪽"),
    ("center_locations.csv", [(1, {"road": "38"})], "입지 행·열"),
    ("center_locations.csv", [(1, {"road": "38", "parking_lot": "6"})], "입지 행·열"),
    ("cleanhouse_inventory.csv", [(0, {"rack": "709"})], "유형·입지"),
    ("cleanhouse_inventory.csv", [(0, {"other": "152"})], "유형·입지"),
    ("reward_rules.csv", [(0, {"max_kg_exclusive": "3"})], "구간 중복"),
    ("reward_rules.csv", [(0, {"max_kg_exclusive": ""})], "구간 중복"),
    ("reward_rules.csv", [(4, {"max_kg_exclusive": "6"})], "최상위 무상한"),
    ("operation_standards.csv", [(8, {"unit": "KRW"})], "운영 기준 값·단위"),
    ("source_manifest.csv", [(0, {"source_page": "1-5"})], "출처 페이지"),
])
def test_inconsistent_input_is_rejected(staged_case, file, changes, message):
    root, directory = staged_case

    def edit(rows):
        for row, fields in changes:
            rows[row].update(fields)

    _edit(directory, file, edit)
    with pytest.raises(ValueError, match=message):
        load_case(root)


def test_pdf_hash_is_bound_to_supplied_bytes(staged_case):
    root, directory = staged_case
    path = directory / "source.pdf"
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="PDF SHA-256"):
        load_case(root)


def test_pdf_page_count_cannot_be_overridden_by_manifest(staged_case):
    from pypdf import PdfReader, PdfWriter

    root, directory = staged_case
    path = directory / "source.pdf"
    writer = PdfWriter()
    writer.add_page(PdfReader(path).pages[0])
    writer.write(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    _edit(directory, "source_manifest.csv", lambda rows: rows[0].update(sha256=digest))
    with pytest.raises(ValueError, match="출처 페이지"):
        load_case(root)


@pytest.fixture(scope="module")
def generated(tmp_path_factory, supplied):
    output = tmp_path_factory.mktemp("jeju_outputs")
    case = load_case(ROOT)
    return output, write_case(ROOT, output, case)


def test_report_links_and_export_lineage(generated, supplied):
    output, manifest = generated
    page = (output / "reports" / CASE_ID / "index.html").read_text(encoding="utf-8")
    assert "사회기술시스템 사례" in page and "미상" in page and "상한 없음" in page
    assert page.count('class="plotly-graph-div"') == 8
    assert len(manifest["tables"]) == 12 and len(manifest["original_csv"]) == 11
    for name, path in manifest["original_csv"].items():
        assert (output / path).read_bytes() == (supplied / name).read_bytes()
    for figure in manifest["figures"]:
        for key in ("png", "svg", "plot_csv", "figure_json"):
            asset = output / figure[key]
            assert hashlib.sha256(asset.read_bytes()).hexdigest() == manifest["artifacts"][figure[key]]
        rows = pd.read_csv(output / figure["plot_csv"])
        assert rows.unit.eq(figure["unit"]).all() and rows.source_page.notna().all()
    rewards = pd.read_csv(output / manifest["tables"]["reward_rules"]["path"])
    assert rewards.max_kg_exclusive.isna().sum() == 2


def test_regional_case_does_not_join_to_household_outcomes(generated, supplied):
    output, _ = generated
    tables = output / "tables/regional_indicator"
    tables.mkdir(parents=True)
    summary = {"source_files": {}, "verified_join_rows": 0}
    results = {}
    md, page = followup_report(ROOT, tables, summary, results)
    assert "시군구 전체 연간 생활폐기물 정책·성과 결합은 보류" in page
    assert "제주시 사례 전체 보고서" in "".join(md)
    assert summary["verified_join_rows"] == 0
    assert summary["jeju_case"]["measurement_stage"] == "수거 C"
    assert any(Path(path).name == "source.pdf" for path in summary["source_files"])
    assert (tables / f"{CASE_ID}_key_metrics.csv").is_file()


def test_streamlit_case_has_downloads_and_distinct_counts(generated, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from src import statistics_ui

    output, _ = generated
    monkeypatch.setattr(statistics_ui, "OUTPUT", output)
    app = AppTest.from_file(ROOT / "app.py").run(timeout=40)
    app.sidebar.radio[0].set_value(CATEGORY).run(timeout=40)
    assert len(app.exception) == len(app.error) == 0
    metrics = {item.label: item.value for item in app.metric}
    assert metrics["2026년 11월 누적 설치"] == "119개소"
    assert metrics["2026년 11월 실제 운영"] == "116개소"
    assert metrics["2024년 6품목 수거"] == "4,605,429kg"
    assert any(item.proto.label == "그래프 수치 CSV" for item in app.get("download_button"))
