"""Validate the supplied Jeju City case and compute descriptive indicators."""

import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import pandas as pd
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from src.model import ROOT

from .common import AnalysisResult


CASE_ID = "jeju_recycling_center"
TITLE = "제주시 재활용도움센터 운영 및 수거 실적"
CATEGORY = "제주시 재활용도움센터"
SCOPE = "제주시 재활용도움센터"
REFERENCE_MONTH = "2026-11"
CODE = "src/analysis/jeju_recycling_center.py"
EXTRACTS = {
    "center_installations": (1, "year installed_count as_of source_page"),
    "center_locations": (1, "area total road parking_lot park other as_of source_page"),
    "cleanhouse_inventory": (2, "as_of total roofed rack road parking_lot park other source_note source_page"),
    "collection_by_material": (2, "year material mass_kg scope measurement_stage source_page"),
    "collection_totals": (2, "year reported_total_kg sum_material_kg difference_kg source_page"),
    "operation_parameters": (1, "parameter value unit as_of note source_page"),
    "operation_standards": (4, "parameter value unit as_of note source_page"),
    "policy_context": (1, "category statement evidence_type source_page"),
    "reward_rules": (2, "regime min_kg_inclusive max_kg_exclusive bags_10l point_krw note source_page"),
    "special_programs": (2, "program description source_page"),
}
MATERIALS = ("종이류/우유팩", "캔/고철", "플라스틱", "투명 페트병", "병류", "비닐류")
YEARS = (2022, 2023, 2024)
LOCATIONS = {"road": "도로", "parking_lot": "주차장", "park": "공원", "other": "기타"}
CLEANHOUSE_TYPES = {"roofed": "비가림", "rack": "거치대"}
SNAPSHOTS = ("2018-08-31", "2026-10-31")
OPERATIONS = {
    "operation_parameters": {
        "설치 시설": ("119", "개소"), "운영 시설": ("116", "개소"),
        "건축면적 하한": ("60", "m2"), "건축면적 상한": ("120", "m2"),
        "개소당 사업비": ("300000000", "KRW"), "근무 교대": ("3", "교대"),
        "운영 방식": ("시간제·요일제 관계없이 배출", ""), "운영관리": ("읍·면·동 담당자 및 도우미", ""),
    },
    "operation_standards": {
        "운영주체": ("읍·면·동 주민센터", ""), "운영 시작": ("06:00", "시각"),
        "운영 종료": ("22:00", "시각"), "채용 최소 연령": ("55", "세"),
        "개소당 인력 하한": ("4", "명"), "개소당 인력 상한": ("5", "명"),
        "교대시간 하한": ("5", "시간"), "교대시간 상한": ("6", "시간"),
        "생활임금": ("12110", "KRW/hour"), "채용 인력": ("465", "명"),
        "클린하우스 철거 원칙 반경": ("500", "m"),
    },
}

COLLECTION_LIMITS = [
    "센터 6품목의 수거량 C입니다. 제주시 전체 발생량 G, 물질재활용 처리량 M, 최종 재생원료 산출량 F는 이 자료에서 확인할 수 없습니다.",
    "원문 품목명을 유지했습니다. 병류의 재질을 단정하거나 플라스틱·투명 페트병·비닐류를 KOSIS 분류에 재매핑하지 않았습니다.",
    "3개 연도의 수거 실적은 기술통계입니다. 연도별 실제 운영 시설 수, 대조군, 배출경로별 이동량이 없어 시설당 실적이나 정책 인과효과를 산출할 수 없습니다.",
]
SITE_NOTE = "2026년 11월 설치 입지 집계입니다. 운영 중인 시설의 입지별 내역은 확인할 수 없습니다."
CLEANHOUSE_NOTE = (
    "2018년 표의 ‘설치 전’은 원문 표기입니다. 센터 설치는 2017년 시작됐습니다. "
    "두 시점의 순변화와 원문이 설명한 철거 건수는 구분합니다."
)
JOIN_NOTE = (
    "이 사례는 제주시 일부 배출 채널의 수거 단계 관측입니다. H/S와 시군구 전체 연간 생활폐기물 정책·성과 결합은 보류합니다. "
    "구로구의 선별 실적은 별도의 공정 단계 사례로 제시합니다."
)
CASE_PARAGRAPHS = (
    "제주시 자료는 요일별 배출에 따른 이용 불편과 기존 클린하우스의 소음·악취·이설 민원을 사업의 배경으로 설명합니다. "
    "지역 수요와 접근성을 고려한 거점 시설에 분리수거함, 처리 장비와 편의시설을 갖췄습니다.",
    "주민센터가 운영하고 도우미가 상주하며 분리배출을 안내합니다. 2026년 기준 3교대와 기본 06:00~22:00 운영으로 이용 시간대 안에서 요일 제약을 완화하고, "
    "회수통합보상제와 무상 배출 품목을 통해 주민 참여를 지원합니다. 시설·인력·이용 규칙·유인을 함께 바꾼 사회기술시스템 사례입니다.",
    "원문은 재활용률 증가와 시민의식 개선을 설명합니다. 제공 자료에서 그 변화나 인과효과를 독립 검증할 수 없습니다. "
    "2026년 운영·보상 기준은 확인된 시점의 제도이고, 2022~2024년 수거량의 원인으로 해석하지 않습니다.",
    "2026년 시간당 생활임금과 개소당 약 3억원은 운영 기준과 사업비 개요입니다. 결산·실제 노동시간·가구 시간·기타 외부효과 자료가 없어 사회적 비용을 확정할 수 없습니다.",
)


@dataclass(frozen=True)
class JejuCase:
    inputs: tuple[Path, ...]
    source_title: str
    source_hash: str
    extracts: dict[str, pd.DataFrame]
    tables: dict[str, pd.DataFrame]
    figures: tuple[AnalysisResult, ...]
    summary: dict


def input_directory(root=ROOT):
    location = Path(root) / "data/raw"
    for name in (CASE_ID, "RPL_Jeju_CSV_Codex"):
        candidate = location / name
        if candidate.exists():
            return candidate
    return None


def _require(condition, message):
    if not condition:
        raise ValueError(f"제주시 재활용도움센터: {message}")


def _read_csv(path, schema):
    _require(path.is_file(), f"{path.name} 누락")
    frame = pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    _require(list(frame.columns) == schema.split() and not frame.empty, f"{path.name} 열 또는 행 확인")
    return frame


def _integers(frame, columns):
    for column in columns:
        _require(frame[column].str.fullmatch(r"[0-9]{1,12}").all(), f"{column} 단위의 비음수 정수 필요")
        frame[column] = frame[column].astype("int64")


def _keys(frame, columns, expected):
    values = list(frame[list(columns)].itertuples(index=False, name=None))
    _require(len(values) == len(set(values)), "중복 관측 키: " + ", ".join(columns))
    _require(set(values) == set(expected), "관측 범위 불일치: " + ", ".join(columns))


def _read_source(directory):
    path = directory / "source_manifest.csv"
    manifest = _read_csv(path, "source_file sha256 scope publication_date reference_date source_page")
    _require(len(manifest) == 1, "원문 매니페스트는 PDF 한 건을 기록해야 합니다.")
    row = manifest.iloc[0]
    _require(row["scope"] == SCOPE and row["reference_date"] == REFERENCE_MONTH,
             "원문 범위·기준월 불일치")
    pdf = directory / "source.pdf"
    _require(pdf.is_file(), "source.pdf 누락")
    digest = sha256(pdf.read_bytes()).hexdigest()
    _require(re.fullmatch(r"[0-9a-f]{64}", row["sha256"]) and row["sha256"] == digest,
             "원문 PDF SHA-256 불일치")
    try:
        reader = PdfReader(pdf)
        page_count = len(reader.pages)
    except PdfReadError as exc:
        raise ValueError("제주시 재활용도움센터: 원문 PDF를 읽을 수 없습니다.") from exc
    _require(row["source_page"] == "1-4" and page_count == 4, "원문 PDF 출처 페이지 불일치")
    _require(bool(row["source_file"].strip()), "원문 파일명 누락")
    return row["source_file"], digest, manifest, reader


def _validate_extractions(data):
    installations = data["center_installations"]
    _integers(installations, ("year", "installed_count"))
    _keys(installations, ("year",), [(year,) for year in range(2017, 2027)])
    periods = installations.year.astype(str).where(installations.year.ne(2026), REFERENCE_MONTH)
    _require(installations.as_of.eq(periods).all() and installations.installed_count.sum() == 119,
             "누적 설치 119개소 또는 연도 기준 확인")

    sites = data["center_locations"]
    _integers(sites, ("total", *LOCATIONS))
    _keys(sites, ("area",), [(label,) for label in ("전체", "읍·면지역", "동지역")])
    city, parts = sites.loc[sites.area.eq("전체")].iloc[0], sites.loc[sites.area.ne("전체")]
    _require(sites.as_of.eq(REFERENCE_MONTH).all() and city.total == 119
             and sites[list(LOCATIONS)].sum(axis=1).eq(sites.total).all()
             and all(parts[field].sum() == city[field] for field in ("total", *LOCATIONS)),
             "센터 입지 행·열 합계 또는 기준월 불일치")

    cleanhouse = data["cleanhouse_inventory"]
    _integers(cleanhouse, ("total", *CLEANHOUSE_TYPES, *LOCATIONS))
    _keys(cleanhouse, ("as_of",), [(date,) for date in SNAPSHOTS])
    _require(cleanhouse.set_index("as_of").total.reindex(SNAPSHOTS).tolist() == [1838, 1301]
             and cleanhouse[list(CLEANHOUSE_TYPES)].sum(axis=1).eq(cleanhouse.total).all()
             and cleanhouse[list(LOCATIONS)].sum(axis=1).eq(cleanhouse.total).all(),
             "클린하우스 유형·입지 합계 불일치")

    material, totals = data["collection_by_material"], data["collection_totals"]
    _integers(material, ("year", "mass_kg"))
    _integers(totals, ("year", "reported_total_kg", "sum_material_kg", "difference_kg"))
    _keys(material, ("year", "material"), [(year, label) for year in YEARS for label in MATERIALS])
    _keys(totals, ("year",), [(year,) for year in YEARS])
    _require(material.scope.eq(SCOPE).all() and material.measurement_stage.eq("수거").all(),
             "kg 수거량의 지역 또는 측정단계 불일치")
    annual = totals.set_index("year").reindex(YEARS)
    _require(annual.reported_total_kg.tolist() == [4515263, 4377338, 4605429]
             and material.groupby("year").mass_kg.sum().eq(annual.reported_total_kg).all()
             and annual.reported_total_kg.eq(annual.sum_material_kg).all()
             and annual.difference_kg.eq(0).all(), "연도별 kg 수거 합계 불일치")

    for table, fields in OPERATIONS.items():
        frame = data[table]
        _keys(frame, ("parameter",), [(name,) for name in fields])
        observed = frame.set_index("parameter")
        for name, (value, unit) in fields.items():
            row = observed.loc[name]
            _require(row.value == value and row.unit == unit
                     and row.as_of == ("2026" if name == "생활임금" else REFERENCE_MONTH),
                     f"운영 기준 값·단위·시점 불일치: {name}")

    rules = data["reward_rules"]
    _integers(rules, ("min_kg_inclusive", "bags_10l", "point_krw"))
    _require(rules.max_kg_exclusive.str.fullmatch(r"[0-9]*").all(), "보상 구간 상한 kg 확인")
    rules["max_kg_exclusive"] = pd.to_numeric(
        rules.max_kg_exclusive.replace("", pd.NA), errors="raise").astype("Int64")
    boundaries = {"상시": [1, 2, 3, 4, 5], "재활용데이": [1, 2, 3]}
    _keys(rules, ("regime", "min_kg_inclusive"),
          [(regime, lower) for regime, lowers in boundaries.items() for lower in lowers])
    for regime, lowers in boundaries.items():
        group = rules.loc[rules.regime.eq(regime)].sort_values("min_kg_inclusive")
        inner_bounds = group.max_kg_exclusive.iloc[:-1]
        _require(inner_bounds.notna().all() and inner_bounds.tolist() == lowers[1:]
                 and pd.isna(group.max_kg_exclusive.iloc[-1]),
                 "보상 kg 구간 중복·공백 또는 최상위 무상한 오류")
        bags = [lower * (2 if regime == "재활용데이" else 1) for lower in lowers]
        _require(group.bags_10l.tolist() == bags and group.point_krw.tolist() == [240 * n for n in bags],
                 "보상 10L 봉투·KRW 포인트 원문 값 불일치")

    for table, keys in (("policy_context", ["category", "statement", "evidence_type"]),
                        ("special_programs", ["program", "description"])):
        frame = data[table]
        _require(not frame[keys].eq("").any().any() and not frame.duplicated(keys[:-1]).any(),
                 f"{table} 설명 누락 또는 중복")


def _check_pdf_values(reader, data):
    """Check the numeric rows on the supplied PDF, including within-total changes."""
    def compact_page(index):
        return "".join(reader.pages[index].extract_text(extraction_mode="layout").split())

    install_page, output_page = compact_page(0), compact_page(1)
    numbers = data["center_installations"].sort_values("year", ascending=False).installed_count
    _require("2017119" + "".join(map(str, numbers)) in install_page, "설치 연도별 값이 원문 1쪽과 다릅니다.")
    totals = data["collection_totals"].set_index("year").reported_total_kg
    for year, part in data["collection_by_material"].groupby("year"):
        items = part.set_index("material").mass_kg.reindex(MATERIALS)
        row = f"{year}년" + "".join(f"{value:,}" for value in [totals[year], *items])
        _require(row in output_page, f"{year}년 품목별 kg 수거량이 원문 2쪽과 다릅니다.")
    for row in data["cleanhouse_inventory"].itertuples(index=False):
        year, month, day = (int(value) for value in row.as_of.split("-"))
        counts = [row.total, row.roofed, row.rack, row.total, *(getattr(row, field) for field in LOCATIONS)]
        text = f"{year}.{month}.{day}." + "".join(f"{value:,}" for value in counts)
        _require(text in output_page, f"{row.as_of} 클린하우스 값이 원문 2쪽과 다릅니다.")


def _tables(data):
    counts = data["center_installations"].sort_values("year").copy()
    counts["cumulative_installed_count"] = counts.installed_count.cumsum()
    counts["operating_count"] = pd.array([None] * (len(counts) - 1) + [116], dtype="Int64")
    counts["partial_year"] = counts.year.eq(2026)

    totals = data["collection_totals"].sort_values("year").copy()
    totals["yoy_change_pct"] = totals.reported_total_kg.pct_change(fill_method=None) * 100
    # Dividing by the six-item total describes the composition of this channel.
    material = data["collection_by_material"].copy()
    material["material"] = pd.Categorical(material.material, categories=MATERIALS, ordered=True)
    material = material.sort_values(["year", "material"])
    material["share_pct"] = material.mass_kg / material.year.map(totals.set_index("year").reported_total_kg) * 100
    material["share_change_pp"] = material.groupby("material", observed=True).share_pct.diff()
    material["yoy_change_pct"] = material.groupby("material", observed=True).mass_kg.pct_change(fill_method=None) * 100

    clean = data["cleanhouse_inventory"].sort_values("as_of")
    groups = {"전체": {"total": "전체"}, "시설 유형": CLEANHOUSE_TYPES, "설치 장소": LOCATIONS}
    clean_rows = []
    for classification, items in groups.items():
        for col, label in items.items():
            first, last = clean[col].tolist()
            clean_rows.append((classification, label, first, last, last - first,
                               float((last / first - 1) * 100) if first else None, 2))
    change = pd.DataFrame(clean_rows, columns=["classification", "item", *SNAPSHOTS, "net_change", "change_pct", "source_page"])
    clean_composition = clean.melt(id_vars=["as_of", "total", "source_page"],
                                   value_vars=[*CLEANHOUSE_TYPES, *LOCATIONS],
                                   var_name="item", value_name="count")
    clean_composition["classification"] = clean_composition.item.map(
        {**dict.fromkeys(CLEANHOUSE_TYPES, "시설 유형"), **dict.fromkeys(LOCATIONS, "설치 장소")})
    clean_composition["item"] = clean_composition.item.map(CLEANHOUSE_TYPES | LOCATIONS)
    clean_composition["share_pct"] = clean_composition["count"] / clean_composition.total * 100
    return {
        "installations": counts,
        "collection_totals": totals,
        "collection_material": material,
        "center_locations": data["center_locations"].copy(),
        "cleanhouse_snapshots": clean,
        "cleanhouse_change": change,
        "cleanhouse_composition": clean_composition,
        "operations": pd.concat([data["operation_parameters"], data["operation_standards"]], ignore_index=True),
        "reward_rules": data["reward_rules"].copy(),
        "special_programs": data["special_programs"].copy(),
        "policy_context": data["policy_context"].copy(),
    }


def _analysis(analysis_id, title, question, table, plot, kind, x, y, series, unit,
              period, title_source, page, interpretation, limits):
    source = f"{title_source} {page}쪽"
    return AnalysisResult(
        analysis_id, CATEGORY, title, question, table, plot, kind, x, y, series, unit,
        period, [source], interpretation, limits, CODE, measurement_type="제주시 제공 행정집계",
        extra={"source_page": page, "source_local": True, "plot_note": limits[0]},
    )


def _figures(tables, source):
    counts = tables["installations"]
    renamed = counts.rename(columns={"year": "연도", "installed_count": "신규 설치",
                                    "cumulative_installed_count": "누적 설치", "operating_count": "실제 운영"})
    installation_plot = renamed.melt(id_vars="연도", value_vars=["신규 설치", "누적 설치", "실제 운영"],
                                     var_name="집계", value_name="개소").dropna(subset="개소")
    # Show a 2026 operating marker only. Keeping earlier counts missing avoids a false trend.
    installation_plot["개소"] = installation_plot["개소"].astype("int64")
    installation_note = "2026년은 11월까지의 부분연도입니다. 실제 운영 수는 2026년 11월 116개소만 확인했습니다."
    totals = tables["collection_totals"]
    material = tables["collection_material"]
    totals_plot = totals.rename(columns={"year": "연도", "reported_total_kg": "6품목 수거량(kg)"})
    mats = material.rename(columns={"year": "연도", "material": "원문 품목", "mass_kg": "수거량(kg)",
                                    "share_pct": "구성비(%)", "yoy_change_pct": "전년 대비 증감률(%)"})
    yoyo = mats.dropna(subset="전년 대비 증감률(%)")
    sites = tables["center_locations"]
    site_plot = sites.loc[sites.area.ne("전체")].melt(
        id_vars="area", value_vars=list(LOCATIONS), var_name="입지", value_name="설치 수(개소)")
    site_plot = site_plot.rename(columns={"area": "지역 유형"})
    site_plot["입지"] = site_plot["입지"].map(LOCATIONS)

    # Values and labels retain the originating source page and observation period.
    def chart(slug, title, question, table, plot, kind, x, y, series, unit, period, page, interpretation, limits):
        return _analysis(f"jeju_{slug}", title, question, table, plot, kind, x, y, series, unit,
                         period, source, page, interpretation, limits)

    charts = [
        _analysis(CASE_ID, TITLE, "센터에서 수거한 6품목 합계가 세 해 동안 어떻게 달라졌는가?",
                  totals, totals_plot[["연도", "6품목 수거량(kg)"]], "line", "연도", "6품목 수거량(kg)", None,
                  "kg/년", "제주시 센터 6품목 · 2022~2024년", source, 2,
                  "6품목 합계는 2022년 4,515,263kg, 2023년 4,377,338kg, 2024년 4,605,429kg입니다. "
                  f"2024년 수거량은 전년보다 {totals.yoy_change_pct.iloc[-1]:.2f}% 늘었습니다.",
                  COLLECTION_LIMITS),
        chart("installations", "신규 설치·누적 설치·실제 운영", "설치 기록과 운영 시설 수는 어떻게 다른가?",
              counts, installation_plot, "line", "연도", "개소", "집계", "개소", "제주시 · 2017~2026년 11월", 1,
              "2026년 11월 기준 누적 설치 119개소 중 116개소를 운영했습니다.", [installation_note]),
        chart("material_kg", "센터 수거량의 품목별 구성", "6품목의 수거량 합계를 무엇이 구성하는가?",
              material, mats[["연도", "원문 품목", "수거량(kg)"]], "stacked", "연도", "수거량(kg)", "원문 품목",
              "kg/년", "제주시 센터 · 2022~2024년", 2,
              "원문 6품목의 측정 수거량을 합한 값입니다.", COLLECTION_LIMITS),
        chart("material_share", "센터 수거량의 품목별 비중", "6품목 내부 구성은 어떻게 바뀌었는가?",
              material, mats[["연도", "원문 품목", "구성비(%)"]], "stacked", "연도", "구성비(%)", "원문 품목",
              "%", "제주시 센터 6품목 · 2022~2024년", 2,
              "각 연도 센터 6품목 합계가 분모입니다.", ["품목 비중은 제주시 전체 재활용률과 측정 범위가 다릅니다.", *COLLECTION_LIMITS[1:]]),
        chart("material_yoy", "센터 품목별 전년 대비 수거량 변화", "품목별 수거량은 전년보다 얼마나 달라졌는가?",
              material, yoyo[["연도", "원문 품목", "전년 대비 증감률(%)"]], "line", "연도", "전년 대비 증감률(%)", "원문 품목",
              "%", "제주시 센터 · 2023~2024년 전년 대비", 2,
              "첫 관측 연도인 2022년의 증감률은 비워 둡니다.", COLLECTION_LIMITS),
        chart("locations", "읍·면 및 동지역별 센터 설치 입지", "설치 입지는 지역 유형마다 어떻게 구성되는가?",
              sites, site_plot, "stacked", "지역 유형", "설치 수(개소)", "입지", "개소", "제주시 · 2026년 11월", 1,
              "읍·면지역 62개소와 동지역 57개소가 설치 119개소를 구성합니다.", [SITE_NOTE]),
    ]
    composition = tables["cleanhouse_composition"].rename(
        columns={"as_of": "기준일", "item": "구분", "count": "클린하우스(개소)"})
    for slug, group in (("cleanhouse_types", "시설 유형"), ("cleanhouse_locations", "설치 장소")):
        selected = composition.loc[composition.classification.eq(group)]
        charts.append(chart(slug, f"클린하우스 {group}별 두 시점 비교", f"{group}별 클린하우스 개소 수는 어떻게 변했는가?",
                            selected, selected[["기준일", "구분", "클린하우스(개소)"]], "stacked",
                            "기준일", "클린하우스(개소)", "구분", "개소", "제주시 · 2018-08-31 및 2026-10-31", 2,
                            "전체 재고는 1,838개소에서 1,301개소로 537개소 감소했습니다.", [CLEANHOUSE_NOTE]))
    return tuple(charts)


def _summarize(tables):
    totals = tables["collection_totals"].set_index("year")
    change = tables["cleanhouse_change"].iloc[0]
    return {
        "installed_count": 119, "operating_count": 116, "staff_count": 465,
        "center_reference_month": REFERENCE_MONTH,
        "collection_kg_by_year": {str(year): int(totals.at[year, "reported_total_kg"]) for year in YEARS},
        "collection_2024_yoy_pct": float(totals.at[2024, "yoy_change_pct"]),
        "collection_scope": "제주시 재활용도움센터 6품목",
        "measurement_stage": "수거 C",
        "cleanhouse_2018_count": int(change[SNAPSHOTS[0]]),
        "cleanhouse_2026_count": int(change[SNAPSHOTS[1]]),
        "cleanhouse_net_change": int(change.net_change),
        "cleanhouse_change_pct": float(change.change_pct),
        "household_join_eligible": False,
    }


def _key_metrics(summary):
    rows = [
        ("누적 설치", "2026-11", summary["installed_count"], "개소", 1, "연도별 신규 설치 누적"),
        ("실제 운영", "2026-11", summary["operating_count"], "개소", 1, "해당 기준월만 확인"),
        ("채용 인력", "2026-11", summary["staff_count"], "명", 4, "운영 116개소 기준"),
        ("생활임금", "2026", 12110, "KRW/hour", 4, "시간당 운영 기준"),
        ("개소당 약 사업비", "2026-11", 300000000, "KRW", 1, "사업비 개요, 결산 미확보"),
    ]
    rows.extend(("센터 6품목 수거량", year, kg, "kg/년", 2, "수거 단계 C")
                for year, kg in summary["collection_kg_by_year"].items())
    rows.extend([
        ("클린하우스", SNAPSHOTS[0], summary["cleanhouse_2018_count"], "개소", 2, "원문 ‘설치 전’"),
        ("클린하우스", SNAPSHOTS[1], summary["cleanhouse_2026_count"], "개소", 2, "해당 기준일 재고"),
        ("클린하우스 순변화", "2018-08-31 ~ 2026-10-31", summary["cleanhouse_net_change"], "개소", 2, "두 재고의 차이"),
    ])
    return pd.DataFrame(rows, columns=["항목", "기준", "값", "단위", "원문 쪽", "해석 범위"])


def load_case(root=ROOT):
    """Load the local bundle. Missing input is optional; invalid input raises."""
    directory = input_directory(root)
    if directory is None:
        return None
    title, digest, manifest, reader = _read_source(directory)
    extracts = {}
    for name, (page, schema) in EXTRACTS.items():
        frame = _read_csv(directory / f"{name}.csv", schema)
        _require(frame.source_page.eq(str(page)).all(), f"{name} 원문 출처 페이지 불일치")
        extracts[name] = frame
    # Keep the input text and blanks, including open reward bounds, available for export.
    validated = {name: frame.copy() for name, frame in extracts.items()}
    _validate_extractions(validated)
    _check_pdf_values(reader, validated)
    tables = _tables(validated)
    summary = _summarize(tables)
    tables["key_metrics"] = _key_metrics(summary)
    inputs = tuple(directory / name for name in ("source.pdf", "source_manifest.csv",
                   *(f"{name}.csv" for name in EXTRACTS)))
    return JejuCase(inputs, title, digest, {"source_manifest": manifest, **extracts},
                    tables, _figures(tables, title), summary)
