"""Validate the local Suwon HWPX extracts and describe four-material collection."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

import pandas as pd

from src.model import ROOT

from .common import AnalysisResult


CASE_ID = "suwon_recycling_stations"
TITLE = "수원시 자원순환역·에코스테이션 운영 및 수거 실적"
CATEGORY = "수원시 거점배출시설"
SCOPE = "수원시 자원순환역 및 에코스테이션 합산"
REFERENCE_PERIOD = "2024-12"
YEAR = 2024
MATERIALS = ("플라스틱", "투명페트병", "금속캔", "유리병")
QUARTERS = ("Q1", "Q2", "Q3", "Q4")
PERIOD_LABELS = {"annual": "총계", **{key: f"{i}분기" for i, key in enumerate(QUARTERS, 1)}}
DISTRICTS = ("장안구", "권선구", "팔달구", "영통구")
FACILITY_TYPES = ("자원순환역", "에코스테이션")
EXPECTED_TYPE_COUNTS = {"자원순환역": 10, "에코스테이션": 14}
SOURCE_SECTIONS = {
    1: "2024년 자원순환역 및 에코스테이션 운영방식 관련 자료",
    2: "정책 적용지역 및 대상 관련 자료",
    3: "사업계획 및 운영 결과 관련 문서",
}
EXTRACTS = {
    "accepted_materials": "year facility_type material source_section",
    "collection_annual_audit": "field annual_reported_L quarter_sum_L difference_L",
    "collection_by_material": "year period scope material volume unit source_section",
    "collection_totals": "year period scope reported_total_L material_sum_L difference_L source_section",
    "facility_changes": "facility_id year facility_type district dong address_original change exact_date source_section",
    "facility_counts": "year month facility_type district count source_section",
    "facility_locations": "facility_id year month city facility_type district dong address_original target note source_section",
    "operation_standards": "year facility_type parameter value unit source_section",
}
EXTRACT_SECTIONS = {
    "accepted_materials": 1, "operation_standards": 1, "facility_locations": 2, "facility_counts": 2,
    "facility_changes": 2, "collection_totals": 3, "collection_by_material": 3,
}
OPERATION_ROWS = {
    "운영기간": ("연중", ""),
    "시설 운영시간": ("24시간(상시)", ""),
    "오전 도우미 근무": ("08:00–12:30", ""),
    "오후 도우미 근무": ("16:30–21:00", ""),
    "오전 근무 인원": ("1", "명/개소"),
    "오후 근무 인원": ("1", "명/개소"),
    "교대근무": ("월수금, 화목토", ""),
    "도우미 역할": ("현장 배출 지도 및 홍보, 안내", ""),
    "배출 방식": ("거점배출시설 배출함 이용; 종량제봉투 사용", ""),
    "수거 방식": ("일반 주거지역과 동일; 수집·운반 차량 수거", ""),
}
COLLECTION_LIMITS = [
    "2024년 두 시설 유형에서 집계한 4품목의 수거량 C(부피)입니다. 배출 가능한 모든 품목의 합계는 확인되지 않았습니다.",
    "밀도 근거가 없어 L를 kg·t로 환산하거나 제주·구로·KOSIS 질량 실적과 직접 비교할 수 없습니다.",
    "두 유형의 합산량이며 시설별·유형별 수거량과 가동 기간은 미확인입니다. 연말 시설 수로 연간 시설당 성과를 계산하지 않습니다.",
    "물질재활용량 M, 최종 산출량 F, 시 전체 발생량 G를 확인할 수 없어 H/S와 시군구 전체 성과 결합을 보류합니다.",
]
FACILITY_NOTE = (
    "주소 명부의 2024년 12월 기준 설치 현황입니다. 신규 3개소의 정확한 설치일과 중단·운영 변경 내역, 좌표는 미확인입니다."
)
JOIN_NOTE = (
    "수원시 자원순환역과 에코스테이션 합산 4품목 수거량 C는 L 단위입니다. "
    "최종 회수율 H/S와 시군구 전체 생활폐기물 성과 결합은 보류합니다. "
    "제주 수거(kg)와 구로 수거·선별(t)은 정책 구조만 비교합니다."
)
CASE_PARAGRAPHS = (
    "수원시는 분리배출 거점이 필요한 일반주택 등 지역에 자원순환역과 에코스테이션을 운영합니다. "
    "지정 배출함을 사용하며 종량제는 봉투에 넣고, 일반 주거지역과 같은 수집·운반 차량을 사용합니다.",
    "시설은 연중 24시간 이용할 수 있습니다. 도우미는 월수금·화목토 교대에 따라 개소당 오전 08:00~12:30에 1명, "
    "오후 16:30~21:00에 1명이 배출을 안내하고 현장을 지도합니다. 도우미 상주 시간은 시설 이용 가능 시간과 다릅니다.",
    "두 유형은 종량제 및 재활용 7종을 배출할 수 있고 자원순환역은 음식물도 받습니다. "
    "수거 실적 표가 제시한 플라스틱·투명페트병·금속캔·유리병 4종은 배출 가능 범위의 일부입니다.",
    "수거량은 두 시설 유형을 합산한 부피 관측값입니다. 자료는 시설·인력·배출 방식의 구조를 설명하며 정책효과, "
    "비용 절감, 시민 부담 감소 또는 최종 회수율의 인과적 크기는 확인할 수 없습니다.",
)


@dataclass(frozen=True)
class SuwonCase:
    inputs: tuple[Path, ...]
    source_title: str
    source_hash: str
    extracts: dict[str, pd.DataFrame]
    tables: dict[str, pd.DataFrame]
    figures: tuple[AnalysisResult, ...]
    summary: dict


def input_directory(root=ROOT):
    """Resolve the canonical folder or the supplied nested bundle."""
    raw = Path(root) / "data/raw"
    for subdirectory in (CASE_ID, f"RPL_Suwon_CSV_Codex/{CASE_ID}"):
        directory = raw / subdirectory
        if directory.exists():
            return directory
    return None


def _require(condition, message):
    if not condition:
        raise ValueError(f"수원시 거점배출시설: {message}")


def _read_csv(path, schema):
    _require(path.is_file(), f"{path.name} 누락")
    try:
        frame = pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    except (pd.errors.ParserError, UnicodeError) as exc:
        raise ValueError(f"수원시 거점배출시설: {path.name} CSV 해석 오류") from exc
    _require(list(frame.columns) == schema.split() and not frame.empty, f"{path.name} 열 또는 행 확인")
    return frame


def _integers(frame, columns):
    for column in columns:
        _require(frame[column].str.fullmatch(r"[0-9]{1,12}").all(), f"{column}에 음수·미상 또는 잘못된 단위")
        frame[column] = frame[column].astype("int64")


def _keys(frame, columns, expected, label):
    keys = list(frame[list(columns)].itertuples(index=False, name=None))
    _require(len(keys) == len(set(keys)), f"{label} 중복 관측 키")
    _require(set(keys) == set(expected), f"{label} 관측 범위 또는 품목 불일치")


def _tag(element):
    return element.tag.rsplit("}", 1)[-1]


def _text(element):
    return "".join("".join(node.itertext()) for node in element.iter() if _tag(node) == "t").strip()


def _compact(text):
    return re.sub(r"\s+", "", text)


def _grid(table):
    """Expand HWPX cell spans while preserving the original address text."""
    height, width = int(table.attrib["rowCnt"]), int(table.attrib["colCnt"])
    _require(0 < height < 100 and 0 < width < 20, "원문 HWPX 표 범위 불일치")
    cells = [[None] * width for _ in range(height)]
    for cell in table.iter():
        if _tag(cell) != "tc":
            continue
        attrs = {_tag(child): child.attrib for child in cell}
        position, span = attrs["cellAddr"], attrs["cellSpan"]
        row, column = int(position["rowAddr"]), int(position["colAddr"])
        height_span, width_span = int(span["rowSpan"]), int(span["colSpan"])
        _require(0 <= row < row + height_span <= height and 0 <= column < column + width_span <= width,
                 "원문 HWPX 셀 범위 불일치")
        value = _text(cell)
        for y in range(row, row + height_span):
            for x in range(column, column + width_span):
                _require(cells[y][x] is None, "원문 HWPX 셀 위치 중복")
                cells[y][x] = value
    _require(all(value is not None for row in cells for value in row), "원문 HWPX 셀 누락")
    return cells


def _source_sections(path):
    tables = {key: [] for key in SOURCE_SECTIONS}
    texts = {key: [] for key in SOURCE_SECTIONS}
    chapter = None
    try:
        with ZipFile(path) as archive:
            sections = [item for item in archive.infolist()
                        if re.fullmatch(r"Contents/section[0-9]+\.xml", item.filename)]
            _require(bool(sections), "원문 HWPX 절 XML 누락")
            for member in sorted(sections, key=lambda item: int(re.search(r"([0-9]+)\.xml$", item.filename)[1])):
                _require(member.file_size <= 10_000_000, "원문 HWPX 절 XML 크기 초과")
                document = ET.fromstring(archive.read(member))
                for paragraph in document:
                    content = _text(paragraph)
                    matched = re.match(r"^([123])\.\s", content)
                    if matched:
                        chapter = int(matched[1])
                        _require(_compact(content[matched.end():]) == _compact(SOURCE_SECTIONS[chapter]),
                                 f"원문 HWPX {chapter}절 제목 불일치")
                    if chapter is not None:
                        texts[chapter].append(content)
                        tables[chapter].extend(
                            _grid(node) for node in paragraph.iter() if _tag(node) == "tbl"
                        )
    except (BadZipFile, ET.ParseError, KeyError, OverflowError) as exc:
        raise ValueError("수원시 거점배출시설: 원문 HWPX를 읽을 수 없습니다.") from exc
    _require([len(tables[key]) for key in SOURCE_SECTIONS] == [1, 3, 1],
             "원문 HWPX 1~3절 표 구성 불일치")
    return tables, texts


def _read_bundle(directory):
    manifest_path = directory / "source_manifest.csv"
    manifest = _read_csv(manifest_path,
                         "original_filename local_filename sha256 reference_period source_type redistribution_status")
    _require(len(manifest) == 1, "원문 매니페스트는 HWPX 한 건을 기록해야 합니다.")
    source = manifest.iloc[0]
    _require(source.local_filename == "source.hwpx" and source.reference_period == REFERENCE_PERIOD
             and source.source_type == "정보공개 자료" and source.redistribution_status == "미확인"
             and bool(source.original_filename.strip()), "원문 파일·기준월·배포 상태 불일치")
    path = directory / "source.hwpx"
    _require(path.is_file(), "source.hwpx 누락")
    digest = sha256(path.read_bytes()).hexdigest()
    _require(digest == source.sha256, "원문 HWPX SHA-256 불일치")
    extracts = {name: _read_csv(directory / f"{name}.csv", schema) for name, schema in EXTRACTS.items()}
    for name, chapter in EXTRACT_SECTIONS.items():
        _require(extracts[name].source_section.eq(str(chapter)).all(), f"{name} 원문 출처 절 불일치")
    return source.original_filename, digest, manifest, extracts, path


def _validate_facilities(data, grids):
    locations, reported, changes = (data[k] for k in ("facility_locations", "facility_counts", "facility_changes"))
    for frame in (locations, reported, changes):
        _require(frame.year.eq(str(YEAR)).all(), "시설 기준연도 불일치")
    for frame in (locations, reported):
        _require(frame.month.eq("12").all(), "시설 기준월 불일치")
    _require(locations.city.eq("수원시").all(), "시설 주소 도시 불일치")
    found = []
    for facility_type, grid in zip(reversed(FACILITY_TYPES), grids[:2], strict=True):
        _require(grid[0] == ["구", "행정동", "주소", "이용대상", "비고"], "원문 시설 주소 열 불일치")
        for district, dong, address, target, _ in grid[2:]:
            district = re.sub(r"\s*\(\d+\)$", "", district)
            dong = re.sub(r"\s*\(\d+\)$", "", dong)
            _require(district in DISTRICTS and bool(dong and address)
                     and _compact(target) == "분리배출거점필요지역일반주택등", "원문 시설 주소·대상 불일치")
            found.append((facility_type, district, dong, address))
    location_keys = ("facility_type", "district", "dong", "address_original")
    _require(locations.facility_id.is_unique and locations.facility_id.str.fullmatch(r"SW[0-9]{2}").all(),
             "시설 ID 중복 또는 형식 불일치")
    _keys(locations, location_keys, found, "원문 시설 주소")
    _require(locations.target.eq("분리배출 거점필요 지역").all() and locations.note.eq("일반주택 등").all(),
             "시설 주소 목록의 이용대상 불일치")
    observed = locations.groupby(["facility_type", "district"]).size()
    _require(locations.groupby("facility_type").size().to_dict() == EXPECTED_TYPE_COUNTS,
             "시설 유형별 10·14개소 합계 불일치")
    _integers(reported, ("count",))
    _keys(reported, ("facility_type", "district"), observed.index, "구별 시설")
    _require(reported.set_index(["facility_type", "district"])["count"].sort_index().equals(observed.sort_index()),
             "주소 목록과 구별 시설 합계 불일치")
    _require(changes.exact_date.eq("").all(), "정확한 신규 설치일은 원문에 없습니다.")
    change_grid = grids[2]
    _require(change_grid[0] == ["구", "행정동", "주소", "비고"] and len(changes) == 3
             and changes.facility_id.is_unique, "신규 설치 주소·합계 불일치")
    expected = [(re.sub(r"\s*\(\d+\)$", "", district), dong, address, change)
                for district, dong, address, change in change_grid[2:]]
    _keys(changes, ("district", "dong", "address_original", "change"), expected, "신규 설치 주소")
    _require(changes.change.eq("추가설치").all(), "중단·운영 변경은 원문에서 확인되지 않습니다.")
    by_id = locations.set_index("facility_id")
    for row in changes.itertuples(index=False):
        _require(row.facility_id in by_id.index
                 and tuple(by_id.loc[row.facility_id, list(location_keys)]) ==
                     tuple(getattr(row, col) for col in location_keys), "신규 시설 ID와 주소 목록 불일치")
    return observed


def _validate_operation(data, grid):
    operations, accepted = data["operation_standards"], data["accepted_materials"]
    _require(operations.year.eq(str(YEAR)).all() and accepted.year.eq(str(YEAR)).all(), "운영 기준연도 불일치")
    _require(tuple(map(_compact, grid[0][1:])) == FACILITY_TYPES, "원문 운영 시설 유형 불일치")
    raw = {_compact(label): [left, right] for label, left, right in grid[1:]}
    _require(set(raw) == {"운영기간", "배출품목", "운영방식", "배출·수거방식", "운영시간"}, "원문 1절 운영 항목 불일치")
    _keys(operations, ("facility_type", "parameter"),
          [(name, key) for name in FACILITY_TYPES for key in OPERATION_ROWS], "운영 기준")
    lookup = operations.set_index(["facility_type", "parameter"])
    expected_materials = []
    for column, facility_type in enumerate(FACILITY_TYPES):
        desc = _compact(raw["배출품목"][column])
        match = re.search(r"종량제,재활용7종\(([^)]+)\)(,음식물)?$", desc)
        _require(match is not None, "원문 배출 가능 품목 불일치")
        names = match[1].split(",")
        _require(len(names) == 7, "원문 재활용 7품목 불일치")
        expected_materials.extend((facility_type, material)
                                  for material in ["종량제", *names, *(["음식물"] if match[2] else [])])
        staff = _compact(raw["운영방식"][column])
        transport = _compact(raw["배출·수거방식"][column])
        _require(raw["운영시간"][column] == "24시간(상시)" and raw["운영기간"][column] == "연중"
                 and all(text in staff for text in ("08:00–12:30", "16:30–21:00", "오전1명,오후1명", "월수금,화목토",
                                                      "배출지도및홍보,안내"))
                 and all(text in transport for text in ("배출함", "종량제봉투", "수집·운반차량")),
                 "원문 운영시간·인력·배출 방식 불일치")
        for key, expected in OPERATION_ROWS.items():
            _require(tuple(lookup.loc[(facility_type, key), ["value", "unit"]]) == expected,
                     f"운영 기준 값·단위 불일치: {key}")
    _keys(accepted, ("facility_type", "material"), expected_materials, "배출 가능 품목")


def _source_volume(grid, texts):
    _require(any(_compact(line) == "(단위:L)" for line in texts), "원문 3절 수거량 단위는 L여야 합니다.")
    _require(tuple(grid[0][2:6]) == MATERIALS, "원문 3절 수거 품목 불일치")
    volumes = {}
    for row in grid[1:]:
        name = _compact(row[0])
        _require(name in PERIOD_LABELS.values(), "원문 3절 수거 기간 불일치")
        period = next(k for k, v in PERIOD_LABELS.items() if v == name)
        _require(period not in volumes and all(re.fullmatch(r"[0-9,]+", n) for n in row[1:6]),
                 "원문 3절 수거량 합계 형식 불일치")
        volumes[period] = tuple(int(value.replace(",", "")) for value in row[1:6])
    _require(set(volumes) == set(PERIOD_LABELS), "원문 3절 분기·연간 누락")
    return volumes


def _validate_collection(data, grid, texts):
    totals, material, audit = (data[k] for k in ("collection_totals", "collection_by_material",
                                                "collection_annual_audit"))
    for frame in (totals, material):
        _require(frame.year.eq(str(YEAR)).all() and frame.scope.eq(SCOPE).all(), "수거량 기준연도·범위 불일치")
    _require(material.unit.eq("L").all(), "수거량 단위는 L여야 합니다.")
    _keys(totals, ("period",), [(p,) for p in PERIOD_LABELS], "분기·연간 합계")
    _keys(material, ("period", "material"), [(p, m) for p in PERIOD_LABELS for m in MATERIALS], "분기·연간 품목")
    _keys(audit, ("field",), [(f,) for f in ("total", *MATERIALS)], "연간 검증 합계")
    _integers(totals, ("reported_total_L", "material_sum_L", "difference_L"))
    _integers(material, ("volume",))
    _integers(audit, ("annual_reported_L", "quarter_sum_L", "difference_L"))
    totals_indexed = totals.set_index("period")
    values = material.pivot(index="period", columns="material", values="volume").reindex(columns=MATERIALS)
    _require(totals_indexed.reported_total_L.gt(0).all()
             and totals_indexed.reported_total_L.eq(values.sum(axis=1)).all()
             and totals_indexed.reported_total_L.eq(totals_indexed.material_sum_L).all()
             and totals_indexed.difference_L.eq(0).all(), "품목별 수거량과 기간별 합계 불일치")
    _require(values.loc[list(QUARTERS)].sum().equals(values.loc["annual"])
             and totals_indexed.loc[list(QUARTERS), "reported_total_L"].sum() == totals_indexed.loc["annual", "reported_total_L"],
             "분기 합계와 연간 합계 불일치")
    annual = [totals_indexed.loc["annual", "reported_total_L"], *values.loc["annual"]]
    audit_indexed = audit.set_index("field").reindex(["total", *MATERIALS])
    _require(audit_indexed.annual_reported_L.tolist() == annual and audit_indexed.quarter_sum_L.tolist() == annual
             and audit_indexed.difference_L.eq(0).all(), "연간 검증표 합계 불일치")
    for period, numbers in _source_volume(grid, texts).items():
        observed = (totals_indexed.loc[period, "reported_total_L"], *values.loc[period])
        _require(observed == numbers, f"원문 3절 {period} 품목 및 합계 수치 불일치")
    _require(annual[0] == 1_813_311, "2024년 4품목 연간 합계는 1,813,311 L입니다.")


def _policy_comparison(source_title):
    columns = ["case", "reference_period", "discharge", "operating_hours", "staffing", "materials",
               "measurement_stage", "unit", "source"]
    return pd.DataFrame([
        ("구로구", "2022~2024년 행정자료", "혼합 재활용품 수거·선별", "기존 원표에서 미확인",
         "기존 원표에서 미확인", "품목별 구성 미확인", "시설 수거·선별 처리 흐름", "t",
         "data/processed/guro_recycling.csv · 구로구의회 연구보고서 표 5·6"),
        ("제주시", "수거 2022~2024년 / 운영 2026년 11월", "재활용도움센터 거점 분리배출", "06:00~22:00 기본 기준",
         "도우미 상주·3교대 기준", "원문 6품목 집계", "센터 수거 C(질량)", "kg",
         "재활용도움센터운영관련 참조자료(2026).pdf 1·2·4쪽"),
        ("수원시", "2024년 / 시설 12월 기준", "배출함 이용·종량제봉투, 일반 주거지역과 같은 차량 수거", "연중 24시간 이용",
         "오전·오후 각 1명 기준, 월수금·화목토 교대", "두 유형 합산 4품목 집계", "거점 수거 C(부피)", "L",
         source_title + " 1~3절"),
    ], columns=columns)


def _tables(data, observed_counts, source_title):
    result = {name: frame.copy() for name, frame in data.items()}
    result["facility_counts"] = (observed_counts.reindex(
        pd.MultiIndex.from_product([FACILITY_TYPES, DISTRICTS], names=["facility_type", "district"]), fill_value=0)
        .rename("count").reset_index().assign(year=YEAR, month=12, source_section=2)
        [["year", "month", "facility_type", "district", "count", "source_section"]])
    ops = result["operation_standards"].pivot(index=["year", "parameter", "unit", "source_section"],
                                             columns="facility_type", values="value").reset_index()
    accepted = result["accepted_materials"].groupby("facility_type", sort=False).material.agg(", ".join)
    kinds = {name: accepted[name] for name in FACILITY_TYPES}
    ops = pd.concat([ops, pd.DataFrame([{"year": str(YEAR), "parameter": "배출 가능 품목",
                                        "unit": "", "source_section": "1", **kinds}])], ignore_index=True)
    result["operations_comparison"] = ops[["year", "parameter", *FACILITY_TYPES, "unit", "source_section"]]
    period_order = {p: i for i, p in enumerate(PERIOD_LABELS)}
    material_order = {m: i for i, m in enumerate(MATERIALS)}
    result["collection_totals"] = result["collection_totals"].sort_values(
        "period", key=lambda values: values.map(period_order)).reset_index(drop=True)
    material = result["collection_by_material"].sort_values(
        ["period", "material"], key=lambda values: values.map(period_order if values.name == "period" else material_order))
    result["collection_by_material"] = material.reset_index(drop=True)
    composition = material.assign(share_pct=100 * material.volume / material.period.map(
        result["collection_totals"].set_index("period").reported_total_L))
    result["annual_composition"] = composition.loc[composition.period.eq("annual")].reset_index(drop=True)
    result["quarterly_composition"] = composition.loc[composition.period.isin(QUARTERS)].reset_index(drop=True)
    result["collection_annual_audit"]["source_section"] = 3
    result["policy_comparison"] = _policy_comparison(source_title)
    yearly = result["collection_totals"].set_index("period").reported_total_L
    counts_by_type = result["facility_counts"].groupby("facility_type")["count"].sum()
    rows = [("설치 시설", REFERENCE_PERIOD, len(result["facility_locations"]), "개소", 2, "주소 명부"),
            *((f"{name} 설치", REFERENCE_PERIOD, counts_by_type[name], "개소", 2, "주소 명부")
              for name in FACILITY_TYPES),
            ("신규 설치", "2024년", len(result["facility_changes"]), "개소", 2, "정확한 설치일 미확인"),
            ("4품목 수거량", "2024년", yearly["annual"], "L", 3, "두 유형 합산 부피")]
    rows.extend(("4품목 수거량", f"2024년 {PERIOD_LABELS[key]}", yearly[key], "L", 3, "두 유형 합산 부피")
                for key in QUARTERS)
    result["key_metrics"] = pd.DataFrame(rows, columns=["항목", "기준", "값", "단위", "원문 절", "해석 범위"])
    return result


def _figures(tables, source_title, summary):
    def result(analysis_id, title, question, table, plot, kind, x, y, series, unit, section, interpretation, limits):
        period = REFERENCE_PERIOD if section == 2 else "2024년"
        return AnalysisResult(
            analysis_id=analysis_id, category=CATEGORY, title=title, question=question,
            table=table, plot=plot, kind=kind, x=x, y=y, series=series, unit=unit,
            year_label=f"수원시 거점배출시설 · {period}", sources=[f"{source_title} {section}절"],
            interpretation=interpretation, limitations=limits, code_source="src/analysis/suwon_recycling_stations.py",
            measurement_type="수원시 제공 행정집계",
            extra={"source_section": section, "source_local": True, "plot_note": limits[0]},
        )

    totals = tables["collection_totals"]
    quarter_totals = totals.loc[totals.period.isin(QUARTERS)]
    totals_plot = quarter_totals.assign(분기=quarter_totals.period.map(PERIOD_LABELS))[["분기", "reported_total_L"]]
    totals_plot = totals_plot.rename(columns={"reported_total_L": "수거량(L)"})
    counts = tables["facility_counts"]
    facilities_plot = (counts[["facility_type", "district", "count"]]
                       .rename(columns={"facility_type": "시설 유형", "district": "구", "count": "설치 수(개소)"}))
    quarter = tables["quarterly_composition"]
    quarter_plot = quarter.assign(분기=quarter.period.map(PERIOD_LABELS)).rename(
        columns={"volume": "수거량(L)", "material": "품목", "share_pct": "구성비(%)"})
    annual = tables["annual_composition"]
    annual_plot = annual[["material", "share_pct"]].rename(columns={"material": "품목", "share_pct": "구성비(%)"})
    return (
        result(CASE_ID, TITLE, "2024년 네 품목의 합산 수거량은 분기별로 어떻게 나타나는가?",
               totals, totals_plot, "bar", "분기", "수거량(L)", None, "L", 3,
               f"2024년 4품목 합계는 {summary['annual_volume_L']:,} L이고 분기 합계와 일치합니다.",
               COLLECTION_LIMITS),
        result("suwon_facility_counts", "구별·유형별 거점배출시설", "주소 명부의 설치 시설은 구별로 어떻게 분포하는가?",
               counts, facilities_plot, "stacked", "구", "설치 수(개소)", "시설 유형", "개소", 2,
               "2024년 12월 자원순환역 10개소와 에코스테이션 14개소를 확인했습니다.", [FACILITY_NOTE]),
        result("suwon_quarterly_materials", "분기별 4품목 수거량 구성", "분기 합계는 어떤 품목의 수거량으로 구성되는가?",
               quarter, quarter_plot[["분기", "품목", "수거량(L)"]], "stacked", "분기", "수거량(L)", "품목", "L", 3,
               "두 시설 유형을 합산한 4품목 수거량을 각 분기별로 보여줍니다.", COLLECTION_LIMITS),
        result("suwon_annual_composition", "연간 4품목 수거 구성비", "연간 4품목 수거량에서 각 품목이 차지하는 비중은 얼마인가?",
               annual, annual_plot, "bar", "품목", "구성비(%)", None, "%", 3,
               "연간 4품목 수거량 합계(L)를 분모로 계산했습니다.",
               ["구성비의 분모는 수원시 전체 발생량이 아니라 보고된 네 품목의 연간 수거량입니다.", *COLLECTION_LIMITS[1:]]),
        result("suwon_quarterly_composition", "분기별 4품목 수거 구성비", "4품목 수거 부피의 구성은 분기마다 어떻게 달라지는가?",
               quarter, quarter_plot[["분기", "품목", "구성비(%)"]], "stacked", "분기", "구성비(%)", "품목", "%", 3,
               "각 분기 4품목 합계가 동일 분기의 구성비 분모입니다.",
               ["보고된 4품목의 동일 분기 수거 부피만 분모에 포함합니다.", *COLLECTION_LIMITS[1:]]),
    )


def load_case(root=ROOT):
    """Return the local Suwon case; missing folders are optional, invalid inputs raise."""
    directory = input_directory(root)
    if directory is None:
        return None
    title, digest, manifest, extracts, path = _read_bundle(directory)
    grids, texts = _source_sections(path)
    checked = {name: frame.copy() for name, frame in extracts.items()}
    counts = _validate_facilities(checked, grids[2])
    _validate_operation(checked, grids[1][0])
    _validate_collection(checked, grids[3][0], texts[3])
    tables = _tables(checked, counts, title)
    volume = tables["collection_totals"].set_index("period").reported_total_L
    summary = {
        "facility_count": int(len(tables["facility_locations"])),
        "facility_count_by_type": {name: int(tables["facility_counts"].loc[
            tables["facility_counts"].facility_type.eq(name), "count"].sum()) for name in FACILITY_TYPES},
        "new_facilities_count": int(len(tables["facility_changes"])),
        "new_facilities_exact_dates": None,
        "suspension_or_operation_change": "미확인",
        "coordinates_available": False,
        "reference_period": REFERENCE_PERIOD,
        "annual_volume_L": int(volume["annual"]),
        "quarterly_volume_L": {p: int(volume[p]) for p in QUARTERS},
        "collection_scope": SCOPE + " 4품목",
        "measurement_stage": "수거 C (부피)",
        "household_join_eligible": False,
        "source_sections": {str(section): title for section, title in SOURCE_SECTIONS.items()},
        "source_authority": "수원시 정보공개 자료",
    }
    paths = (path, directory / "source_manifest.csv", *(directory / f"{name}.csv" for name in EXTRACTS))
    return SuwonCase(paths, title, digest, {"source_manifest": manifest, **extracts}, tables,
                     _figures(tables, title, summary), summary)
