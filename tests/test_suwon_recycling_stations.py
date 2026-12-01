import csv
import hashlib
import shutil
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

import pandas as pd
import pytest

from src.analysis.suwon_recycling_stations import CASE_ID, CATEGORY, load_case
from src.model import ROOT


SOURCE_PATHS = (
    Path("data/raw/suwon_recycling_stations"),
    Path("data/raw/RPL_Suwon_CSV_Codex/suwon_recycling_stations"),
)


@pytest.fixture(scope="module")
def supplied():
    for path in SOURCE_PATHS:
        if (ROOT / path).exists():
            return ROOT / path
    pytest.skip("수원시 HWPX 및 CSV는 별도로 제공되는 로컬 자료입니다.")


@pytest.fixture
def input_copy(tmp_path, supplied):
    location = tmp_path / SOURCE_PATHS[0]
    shutil.copytree(supplied, location)
    return tmp_path, location


def _edit(directory, file, update):
    path = directory / file
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        columns, rows = reader.fieldnames, list(reader)
    update(rows)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


@pytest.fixture(scope="module")
def source_tables(supplied):
    with ZipFile(supplied / "source.hwpx") as raw:
        document = ElementTree.fromstring(raw.read("Contents/section0.xml"))
    tables = []
    for table in document.findall(".//{*}tbl"):
        cells = {}
        for cell in table.findall("{*}tr/{*}tc"):
            address = cell.find("{*}cellAddr")
            row = int(address.get("rowAddr"))
            column = int(address.get("colAddr"))
            cells[row, column] = "".join(text.text or "" for text in cell.findall(".//{*}t"))
        tables.append(cells)
    return tables


def test_missing_bundle_does_not_stop_base_analyses(tmp_path):
    from src.analysis.pipeline import build_analyses

    assert load_case(tmp_path) is None
    target = tmp_path / "data/processed"
    target.mkdir(parents=True)
    for name in ("kosis_public_waste.csv", "kosis_materials_2024.csv", "guro_recycling.csv"):
        shutil.copyfile(ROOT / "data/processed" / name, target / name)
    results, _, unavailable = build_analyses(tmp_path)
    result_ids = {result.analysis_id for result in results}
    assert CASE_ID not in result_ids
    assert {"guro_flows", "guro_budgets"}.issubset(result_ids)
    assert any(CATEGORY in item["topic"] for item in unavailable)


def test_original_bundle_yields_verified_measurement_scope(supplied):
    from src.analysis.pipeline import build_analyses

    case = load_case(ROOT)
    assert len(case.inputs) == 10
    assert case.source_hash == hashlib.sha256((supplied / "source.hwpx").read_bytes()).hexdigest()
    assert case.summary["reference_period"] == "2024-12"
    assert case.summary["facility_count"] == 24
    assert case.summary["facility_count_by_type"] == {"자원순환역": 10, "에코스테이션": 14}
    assert case.summary["new_facilities_count"] == 3
    assert case.summary["annual_volume_L"] == 1_813_311
    assert case.summary["quarterly_volume_L"] == {"Q1": 381_399, "Q2": 496_814, "Q3": 471_170, "Q4": 463_928}
    assert case.summary["household_join_eligible"] is False
    assert "수거" in case.summary["measurement_stage"]
    assert case.figures[0].analysis_id == CASE_ID
    results, sources, _ = build_analyses(ROOT)
    assert {"guro_flows", CASE_ID}.issubset(result.analysis_id for result in results)
    assert supplied / "source.hwpx" in sources


def test_addresses_and_listed_district_counts_match_hwpx(supplied, source_tables):
    case = load_case(ROOT)
    locations = case.tables["facility_locations"]
    assert locations.facility_id.nunique() == len(locations) == 24
    assert not {"lat", "lon", "latitude", "longitude"} & set(locations.columns)
    assert locations.source_section.astype(str).eq("2").all()
    for facility_type, table in zip(("에코스테이션", "자원순환역"), source_tables[2:4]):
        expected_addresses = {text for (row, column), text in table.items() if row >= 2 and column == 2}
        observed_addresses = set(locations.loc[locations.facility_type.eq(facility_type), "address_original"])
        assert observed_addresses == expected_addresses

    counters = case.tables["facility_counts"]
    counts = locations.groupby(["district", "facility_type"]).size().to_dict()
    assert counters.groupby(["district", "facility_type"]).size().eq(1).all()
    assert counters.groupby("district")["count"].sum().to_dict() == {
        "장안구": 9, "권선구": 2, "팔달구": 10, "영통구": 3,
    }
    for row in counters.itertuples():
        assert row.count == counts.get((row.district, row.facility_type), 0)

    changes = case.tables["facility_changes"]
    addresses = {text for (row, column), text in source_tables[4].items() if row >= 2 and column == 2}
    assert set(changes.address_original) == addresses
    assert changes.exact_date.fillna("").eq("").all()
    assert changes.source_section.astype(str).eq("2").all()


def test_four_observed_materials_and_volume_totals_match_hwpx(supplied, source_tables):
    case = load_case(ROOT)
    materials = case.tables["collection_by_material"]
    totals = case.tables["collection_totals"].set_index("period")
    volume_table = source_tables[-1]
    material_labels = [volume_table[0, col] for col in range(2, 6)]
    assert len(materials) == 20 and set(materials.material) == set(material_labels)
    assert materials.unit.eq("L").all() and materials.source_section.astype(str).eq("3").all()

    volumes_by_period = materials.pivot(index="period", columns="material", values="volume")
    for row, period in enumerate(("annual", "Q1", "Q2", "Q3", "Q4"), start=1):
        expected = [int(volume_table[row, col].replace(",", "")) for col in range(1, 6)]
        assert volumes_by_period.loc[period, material_labels].tolist() == expected[1:]
        assert totals.loc[period, "reported_total_L"] == sum(expected[1:]) == expected[0]
    quarters = volumes_by_period.loc[["Q1", "Q2", "Q3", "Q4"]]
    pd.testing.assert_series_equal(quarters.sum(), volumes_by_period.loc["annual"], check_names=False)
    assert case.tables["collection_annual_audit"].difference_L.eq(0).all()

    annual = case.tables["annual_composition"]
    quarterly = case.tables["quarterly_composition"]
    assert annual.share_pct.sum() == pytest.approx(100)
    assert set(quarterly.period) == {"Q1", "Q2", "Q3", "Q4"}
    assert quarterly.groupby("period").share_pct.sum().to_numpy() == pytest.approx([100] * 4)
    for row in pd.concat([annual, quarterly], ignore_index=True).itertuples():
        assert row.share_pct == pytest.approx(100 * row.volume / totals.at[row.period, "reported_total_L"])


def test_access_and_staffed_hours_have_distinct_source_fields(supplied):
    tables = load_case(ROOT).tables
    standards = tables["operation_standards"].pivot(index="parameter", columns="facility_type", values="value")
    assert standards.loc["시설 운영시간"].eq("24시간(상시)").all()
    assert standards.loc["오전 도우미 근무"].eq("08:00–12:30").all()
    assert standards.loc["오후 도우미 근무"].eq("16:30–21:00").all()
    assert standards.loc["교대근무"].eq("월수금, 화목토").all()
    materials = tables["accepted_materials"].groupby("facility_type").material.agg(set)
    assert materials["자원순환역"] - materials["에코스테이션"] == {"음식물"}
    assert materials["에코스테이션"] <= materials["자원순환역"]
    assert len(tables["policy_comparison"]) == 3


def test_nested_delivery_bundle_is_supported(tmp_path, supplied):
    shutil.copytree(supplied, tmp_path / SOURCE_PATHS[1])
    assert load_case(tmp_path).summary["annual_volume_L"] == 1_813_311


@pytest.mark.parametrize(("file", "updates", "message"), [
    ("collection_by_material.csv", [(4, {"unit": "kg"})], "단위"),
    ("collection_by_material.csv", [(4, {"material": "종이"})], "품목"),
    ("collection_by_material.csv", [(5, {"material": "플라스틱"})], "품목|중복"),
    ("collection_by_material.csv", [(4, {"source_section": "2"})], "절"),
    ("collection_totals.csv", [(1, {"reported_total_L": "381400"})], "합계"),
    ("collection_totals.csv", [(0, {"reported_total_L": "1813312"})], "합계"),
    ("collection_annual_audit.csv", [(1, {"quarter_sum_L": "855840"})], "합계|검산|검증"),
    ("facility_locations.csv", [(1, {"facility_id": "SW01"})], "중복|ID|시설"),
    ("facility_changes.csv", [(0, {"exact_date": "2024-06-01"})], "설치일"),
])
def test_tampered_extraction_is_rejected(input_copy, file, updates, message):
    root, directory = input_copy

    def update(rows):
        for index, fields in updates:
            rows[index].update(fields)

    _edit(directory, file, update)
    with pytest.raises(ValueError, match=message):
        load_case(root)


def test_sums_alone_cannot_validate_changed_source_cells(input_copy):
    root, directory = input_copy

    def update(rows):
        for index, delta in ((4, 1), (5, -1), (8, -1), (9, 1)):
            rows[index]["volume"] = str(int(rows[index]["volume"]) + delta)

    _edit(directory, "collection_by_material.csv", update)
    with pytest.raises(ValueError, match="원문|HWPX"):
        load_case(root)


def test_unrecorded_address_normalization_is_rejected(input_copy):
    root, directory = input_copy

    def update(rows):
        address = rows[0]["address_original"]
        assert " " in address
        rows[0]["address_original"] = address.replace(" ", "")

    _edit(directory, "facility_locations.csv", update)
    with pytest.raises(ValueError, match="주소"):
        load_case(root)


def test_hwpx_bytes_are_bound_to_claimed_sha256(input_copy):
    root, directory = input_copy
    source = directory / "source.hwpx"
    source.write_bytes(source.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="SHA-256"):
        load_case(root)


@pytest.fixture(scope="module")
def generated(tmp_path_factory, supplied):
    from src.analysis.suwon_report import write_case

    output = tmp_path_factory.mktemp("suwon_outputs")
    return output, write_case(ROOT, output, load_case(ROOT))


def test_local_report_and_plot_artifacts_keep_literals(generated, supplied):
    output, manifest = generated
    html = (output / "reports" / CASE_ID / "index.html").read_text(encoding="utf-8")
    assert "1,813,311" in html and "에코스테이션" in html
    assert len(manifest["figures"]) >= 5
    assert html.count('class="plotly-graph-div"') == len(manifest["figures"])
    for fig in manifest["figures"]:
        for key in ("png", "svg", "plot_csv", "figure_json"):
            path = output / fig[key]
            assert hashlib.sha256(path.read_bytes()).hexdigest() == manifest["artifacts"][fig[key]]
        points = pd.read_csv(output / fig["plot_csv"])
        assert points.unit.eq(fig["unit"]).all()
        assert points.source_section.astype(str).isin(["2", "3"]).all()
    assert len(manifest["original_csv"]) == 9
    for name, relative in manifest["original_csv"].items():
        assert (output / relative).read_bytes() == (supplied / name).read_bytes()


def test_regional_report_keeps_suwon_out_of_strict_join(generated):
    from src.regional_data.followup_reporting import followup_report

    output, _ = generated
    tables = output / "tables/regional_indicator"
    tables.mkdir(parents=True)
    summary = {"source_files": {}, "verified_join_rows": 0}
    markdown, html = followup_report(ROOT, tables, summary, {})
    assert "수원시" in html
    assert f"../{CASE_ID}/index.html" in "".join(markdown)
    assert summary["verified_join_rows"] == 0
    assert any(Path(path).name == "source.hwpx" for path in summary["source_files"])
    assert (tables / f"{CASE_ID}_key_metrics.csv").is_file()


def test_streamlit_can_open_local_suwon_case(generated, monkeypatch):
    from streamlit.testing.v1 import AppTest

    from src import statistics_ui

    output, _ = generated
    monkeypatch.setattr(statistics_ui, "OUTPUT", output)
    app = AppTest.from_file(ROOT / "app.py").run(timeout=40)
    app.sidebar.radio[0].set_value(CATEGORY).run(timeout=40)
    assert len(app.exception) == len(app.error) == 0
    assert "1,813,311L" in {str(metric.value).replace(" ", "") for metric in app.metric}
    assert any("CSV" in item.proto.label for item in app.get("download_button"))
