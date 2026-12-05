"""Validate the local Eunpyeong Green Moamoa bundle and derive descriptive case tables.

The operating plan carries a non-disclosure mark and the site list carries none, so the
bundle under ``data/raw/eunpyeong_green_moamoa`` and everything derived from it stay
local. This module holds only the file contract, the public list of Eunpyeong-gu's 16
administrative dongs and generic checks: every document value is read at run time.
Source page text is held in memory for value matching and is never written out.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from pathlib import Path, PurePosixPath
import math
import re

import numpy as np
import pandas as pd

from src.model import ROOT

from .common import AnalysisResult


CASE_ID = "eunpyeong_green_moamoa"
TITLE = "은평구 은평그린모아모아 거점 분리배출 사례"
CATEGORY = "은평그린모아모아"
CODE_SOURCE = "src/analysis/eunpyeong_green_moamoa.py"
MEASUREMENT_TYPE = "은평구 월별 결과보고·운영계획·거점 명부(로컬 전용)"
DIRECTORY = Path("data/raw") / CASE_ID
PREFIX = "eunpyeong_"

# Structural contract of the supplied bundle (not measured values).
YEAR = 2024
PLAN_MONTHS = tuple(range(2, 12))
MISSING_MONTHS = (8,)
OBSERVED_MONTHS = tuple(month for month in PLAN_MONTHS if month not in MISSING_MONTHS)
# 서울특별시 은평구 16개 행정동의 공개 행정구역 명칭.
DONGS = ("녹번동", "불광1동", "불광2동", "갈현1동", "갈현2동", "구산동", "대조동", "응암1동",
         "응암2동", "응암3동", "역촌동", "신사1동", "신사2동", "증산동", "수색동", "진관동")
WEEKDAY_GROUPS = ("목", "금")
WEEKDAYS = "월화수목금토일"
LEVELS = ("직접 관측", "계획", "기술통계", "가설")
SHORT_TOKEN = 100  # Smaller numbers can coincide with other numbers on the same page.
MONTH = f"월({YEAR}년)"

MANIFEST_SCHEMA = "source_id filename access_mark approval_date document_number sha256 pages"
FILES = {
    "monthly_results": "year month period_start period_end approval_date document_number_suffix dong_count "
                       "reported_sites reported_staff reported_collection_kg reported_participation_count status "
                       "source_id page",
    "dong_month_panel": "year month dong reported_weekday_group collection_kg participation_count source_id page",
    "weekday_aggregates": "year month weekday_group collection_kg participation_count dong_count status source_id page",
    "sum_audit": "month reported_kg reported_participation dong_sum_kg dong_sum_participation difference_kg "
                 "difference_participation status source_id",
    "annual_history": "year sites staff_reported operation_count collection_kg visit_count source_id page note",
    "operating_plan": "field value unit status source_id page",
    "operating_schedule": "site_type planned_site_count days_per_week days start_time end_time note source_id page",
    "staff": "status role count source_id page",
    "budget": "category amount_krw fund aggregation_group status source_id page note",
    "closure_events": "start_date end_date event scope status source_id page",
    "legal_basis": "law article description source_id page status",
    "site_inventory": "site_id source_label address_raw label_type source_id page note",
    "site_counts": "source_label listed_rows source_id note",
}
KEYS = {
    "monthly_results": ("year", "month"),
    "dong_month_panel": ("year", "month", "dong"),
    "weekday_aggregates": ("year", "month", "weekday_group"),
    "sum_audit": ("month",),
    "annual_history": ("year",),
    "operating_plan": ("field",),
    "operating_schedule": ("site_type",),
    "staff": ("status", "role"),
    "budget": ("category",),
    "closure_events": ("start_date", "event"),
    "legal_basis": ("law", "article"),
    "site_inventory": ("site_id",),
    "site_counts": ("source_label",),
}
PLAN_REQUIRED = ("start", "end", "sites", "staff")
PLAN_STATUSES = {"plan": "계획", "reported_as_of": "기준일 보고값(계획 문서)"}
BUDGET_GROUPS = ("main", "main_total", "separate", "detail")
LABEL_TYPES = ("dong_label", "religious_site_label")
NUMERIC_MONTHLY = ("dong_count", "reported_sites", "reported_staff", "reported_collection_kg",
                   "reported_participation_count")
ANNUAL_FIELDS = ("sites", "staff_reported", "operation_count", "collection_kg", "visit_count")

JOIN_NOTE = (
    "은평그린모아모아 자료는 사업 거점에서 보고된 월별 수거량(kg)과 보고 참여인원입니다. 같은 코호트의 발생량 G, "
    "선별 투입 I, 최종 산출 F가 없어 H/S 최종 회수율을 산출하지 않으며, 시군구 연간 생활폐기물 정책-성과 엄격 결합 "
    "건수를 늘리지 않습니다. 다른 지역 사례와 단위·모집단이 달라 순위를 만들지 않습니다."
)
PARTICIPATION_NOTE = "참여인원은 보고된 참여 건수 성격의 합계(중복 참여 가능)이며 고유 주민 수가 아니고 참여율 분모가 없습니다."
RATIO_NOTE = "참여 1건당 수거량(kg/보고 참여)은 회수율·참여율·비용효율이 아닙니다."
CORRELATION_NOTE = "상관계수는 기술적 연관이며 인과 효과가 아닙니다."
WEEKDAY_NOTE = "목·금 요일 집단은 서로 다른 동으로 구성되고 운영회차도 달라 요일 효과로 해석하지 않습니다."
BUDGET_NOTE = "예산은 운영계획의 계획액이며 실제 지출이나 사회적 비용이 아닙니다."
CASE_COMPARISON = (
    ("구로구", "2022~2024년 행정자료", "시설 수거·선별 처리 흐름", "t", "구 공공 선별시설 반입분"),
    ("제주시", "2022~2024년 수거", "센터 수거 C(질량)", "kg", "재활용도움센터 반입분"),
    ("수원시", "2024년", "거점 수거 C(부피)", "L", "자원순환역·에코스테이션 배출함"),
    ("전주시", "정책 문서", "정책 계획·설문 응답·운영 진단(수거·선별 실적 없음)", "원·명·%", "설문 응답자·계획 문서"),
    ("은평구", f"{YEAR}년 월별(8월 미제공)", "사업 거점 수거 C(일부 채널)·보고 참여인원", "kg·명(보고 참여)",
     "은평그린모아모아 보고 거점(유형 구성 미기재)"),
)
EVIDENCE_LEVELS = (
    ("월별 행정동 수거량·보고 참여인원", "직접 관측", "월별 결과보고 1쪽 표(원문 텍스트 대조)",
     "8월 미제공. 표 제목의 거점 유형 표기가 월마다 다르며 사업 채널 범위는 원문 이상으로 확정하지 않습니다."),
    ("월별 공식 총계·보고 거점·보고 인력", "직접 관측", "월별 결과보고 1쪽", "보고 거점의 유형별 구성은 기재되지 않았습니다."),
    ("2022~2023년 연간 실적", "직접 관측(계획 문서 인용 실적)", "운영계획의 전년 대비 표",
     "방문인원 기준이며 기간·거점 범위가 2024년 제공월과 같다고 검증되지 않았습니다."),
    ("운영기간·거점·인력·운영시간·예산·AI 보상 기준", "계획", "운영계획", "집행·운영 실적이 아닙니다. " + BUDGET_NOTE),
    ("거점 명부", "직접 관측(명부 스냅샷)", "운영장소 명부",
     "기준일·완전성 미상. 월별 거점 수로 소급하지 않으며 지오코딩하지 않습니다."),
    ("월 합계·참여 1건당 수거량·동별 평균·표준편차·변동계수·동×월 표", "기술통계", "동-월 관측의 산술", RATIO_NOTE),
    ("참여인원–수거량 상관계수", "기술통계", "Pearson·Spearman(동-월, 행정동 평균, 동 내 변동, 월별 단면)",
     CORRELATION_NOTE + " 같은 동의 반복측정이라 유의확률을 산출하지 않습니다."),
    ("목·금 요일 집단 비교", "기술통계", "요일 집단별 합계·동 평균", WEEKDAY_NOTE),
    ("동-월·행정동 평균·동 내 변동 상관의 차이를 만드는 요인(동 규모, 동별 참여 1건당 수거량 수준, 월별 운영일수)",
     "가설", "세 상관계수의 비교", "동별 인구·운영 거점 수·운영회차 자료가 없어 검증하지 않았습니다."),
    ("요일 집단 차이가 동 구성·운영회차 차이를 반영할 가능성", "가설", "요일 집단별 동 구성", "운영회차 자료가 없습니다."),
    ("8월 결측이 기존거점 계획 휴무와 관련될 가능성", "가설", "운영계획의 하절기 휴무 기간",
     "다른 거점 유형의 8월 운영 여부와 보고 누락 사유는 확인되지 않았습니다. 0으로 보간하지 않습니다."),
    ("월 총계에 동주민센터·종교시설·AI 거점 실적이 포함되는지", "가설(미확인)", "표 제목·보고 거점 수·계획 운영 요일",
     "범위가 확인되기 전에는 거점당 실적을 산출하지 않습니다."),
)


@dataclass(frozen=True)
class EunpyeongCase:
    inputs: tuple[Path, ...]
    source_title: str
    source_hash: str
    extracts: dict[str, pd.DataFrame]
    tables: dict[str, pd.DataFrame]
    figures: tuple[AnalysisResult, ...]
    summary: dict


def input_directory(root=ROOT):
    directory = Path(root) / DIRECTORY
    return directory if directory.exists() else None


def _require(condition, message):
    if not condition:
        raise ValueError(f"은평그린모아모아 사례: {message}")


def _read_csv(path, schema, label):
    _require(path.is_file(), f"{label} 누락")
    try:
        frame = pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeError) as exc:
        raise ValueError(f"은평그린모아모아 사례: {label} CSV 해석 오류") from exc
    _require(list(frame.columns) == schema.split(), f"{label} 열 구성이 계약과 다릅니다.")
    _require(not frame.empty, f"{label}에 관측 행이 없습니다.")
    return frame.apply(lambda column: column.str.strip()).astype(object)


def _unique(frame, keys, label):
    _require(not frame.duplicated(list(keys), keep=False).any(), f"{label} 고유 키 중복: {', '.join(keys)}")


def _integer(value, label, *, blank=False):
    text = str(value).strip()
    if blank and text == "":
        return None
    _require(re.fullmatch(r"[0-9]{1,13}", text) is not None, f"{label}: 비음수 정수가 아닙니다({text!r}).")
    return int(text)


def _iso(value, label, *, blank=False):
    if blank and value == "":
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"은평그린모아모아 사례: {label}: 날짜 형식 오류({value!r})") from exc


def _compact(text):
    return re.sub(r"\s+", "", str(text))


def _spaced(text):
    return re.sub(r"\s+", " ", str(text))


def _number(value):
    """Regex for an integer printed with or without thousands separators."""
    value = int(value)
    return "(?:" + re.escape(f"{value:,}") + "|" + str(value) + ")"


def _isolated(value):
    return rf"(?<![\d,.]){_number(value)}(?![\d,])"


def _months(months):
    return "·".join(f"{month}월" for month in months) if len(months) else "없음"


def _ratio(numerator, denominator):
    return float(numerator) / float(denominator) if denominator else math.nan


def _plain(value):
    """Convert to JSON-safe Python values; NaN becomes None."""
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return None if math.isnan(value) else float(value)
    if value is pd.NA or value is None:
        return None
    return value


# ---------------------------------------------------------------------------
# Source documents


def _read_manifest(directory, checks):
    manifest = _read_csv(directory / "source_manifest.csv", MANIFEST_SCHEMA, "source_manifest.csv")
    _unique(manifest, ("source_id",), "source_manifest.csv")
    paths, page_counts = {}, {}
    for row in manifest.itertuples(index=False):
        name = PurePosixPath(row.filename)
        _require(len(name.parts) == 1 and name.name not in ("", ".", "..") and "\\" not in row.filename,
                 f"{row.source_id} 원문 파일명은 sources/ 안의 파일 이름이어야 합니다.")
        path = directory / "sources" / name.name
        _require(path.is_file(), f"{row.source_id} 원문 파일 누락")
        _require(path.suffix.lower() == ".pdf", f"{row.source_id} 원문은 PDF여야 합니다.")
        _require(re.fullmatch(r"[0-9a-f]{64}", row.sha256) is not None, f"{row.source_id} SHA-256 형식 오류")
        _require(sha256(path.read_bytes()).hexdigest() == row.sha256, f"{row.source_id} 원문 SHA-256 불일치")
        _require(bool(row.access_mark), f"{row.source_id} 공개 여부 표시 누락")
        _iso(row.approval_date, f"{row.source_id} 결재일자", blank=True)
        page_counts[row.source_id] = _integer(row.pages, f"{row.source_id} 쪽수")
        _require(page_counts[row.source_id] > 0, f"{row.source_id} 쪽수는 양수여야 합니다.")
        paths[row.source_id] = path
        checks.append(("원문 SHA-256", row.source_id, "일치", row.sha256))
    return manifest, paths, page_counts


def _pdf_pages(path, source_id):
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        return {number: page.extract_text() or "" for number, page in enumerate(PdfReader(path).pages, 1)}
    except (PdfReadError, OSError, ValueError, KeyError) as exc:
        raise ValueError(f"은평그린모아모아 사례: {source_id} PDF를 읽을 수 없습니다.") from exc


def source_texts(paths):
    """Return page-keyed text per source, kept in memory for value matching only."""
    return {source_id: _pdf_pages(path, source_id) for source_id, path in paths.items()}


class _Crosscheck:
    """Record how each transcribed value was found in the source page text."""

    def __init__(self, texts):
        self.texts = texts
        self.rows = []

    def text(self, source_id, page, *, compact=True):
        _require(source_id in self.texts, f"원문 목록에 없는 source_id: {source_id}")
        pages = self.texts[source_id]
        number = int(page)
        _require(number in pages, f"{source_id} {page}쪽: 원문 쪽 범위를 벗어났습니다.")
        return (_compact if compact else _spaced)(pages[number])

    def check(self, table, key, field, value, source_id, page, patterns, *, compact=True, short=False):
        text = self.text(source_id, page, compact=compact)
        _require(any(re.search(pattern, text) for pattern in patterns),
                 f"{table} {key} {field}={value}: 원문 {source_id} {page}쪽에서 값을 확인하지 못했습니다.")
        status = "원문 텍스트 일치" + (" · 짧은 수치(같은 쪽 위치 구분 한계)" if short else "")
        self.rows.append({"table": table, "key": str(key), "field": field, "value": str(value),
                          "source_id": source_id, "page": int(page), "status": status})


def _marks(manifest, check):
    for row in manifest.itertuples(index=False):
        if "미표기" not in row.access_mark:
            check.check("source_manifest", row.source_id, "access_mark", row.access_mark, row.source_id, 1,
                        [re.escape(_compact(row.access_mark))])


def _read_extracts(directory, page_counts):
    extracts = {}
    for name, schema in FILES.items():
        label = f"{PREFIX}{name}.csv"
        frame = _read_csv(directory / label, schema, label)
        _unique(frame, KEYS[name], label)
        unknown = sorted(set(frame.source_id) - set(page_counts))
        _require(not unknown, f"{label}에 원문 목록에 없는 source_id: {', '.join(unknown)}")
        if "page" in frame:
            for row in frame.itertuples(index=False):
                if row.page != "":
                    page = _integer(row.page, f"{label} page")
                    _require(1 <= page <= page_counts[row.source_id],
                             f"{label} {row.source_id} {page}쪽: 원문 쪽 범위를 벗어났습니다.")
        extracts[name] = frame
    return extracts


# ---------------------------------------------------------------------------
# Observed monthly results


def _monthly(frame, manifest, staff, check):
    _require(set(frame.year) == {str(YEAR)}, f"월별 결과는 {YEAR}년 자료여야 합니다.")
    months = [_integer(v, "월별 결과 month") for v in frame.month]
    _require(sorted(months) == list(PLAN_MONTHS),
             f"월별 결과의 월 구성은 운영기간 {PLAN_MONTHS[0]}~{PLAN_MONTHS[-1]}월이어야 합니다.")
    sources = manifest.set_index("source_id")
    roles = staff.loc[staff.status.eq("reported_common")]
    rows, headers, breakdowns = [], {}, {}
    for row, month in zip(frame.to_dict("records"), months, strict=True):
        label = f"{month}월 결과"
        observed = row["status"] == "reported"
        _require(observed or row["status"].startswith("missing_report"),
                 f"{label}: status는 reported 또는 missing_report여야 합니다.")
        if not observed:
            _require(month in MISSING_MONTHS, f"{label}: 결과보고 미제공은 8월만 허용됩니다.")
            filled = [c for c in (*NUMERIC_MONTHLY, "period_start", "period_end", "approval_date",
                                  "document_number_suffix") if row[c] != ""]
            _require(not filled, f"{label}: 결과보고 미제공 월에 {', '.join(filled)} 값이 있습니다. "
                                 "결측을 0 등으로 보간하지 않습니다.")
            rows.append({**row, "year": YEAR, "month": month, **{c: None for c in NUMERIC_MONTHLY},
                         "period_start": None, "period_end": None, "data_status": "결측(결과보고 미제공)",
                         "table_scope_label": "결과보고 미제공"})
            continue
        _require(month not in MISSING_MONTHS, f"{label}: 결과보고 미제공 월로 계약된 달에 실적이 있습니다.")
        values = {c: _integer(row[c], f"{label} {c}") for c in NUMERIC_MONTHLY}
        start, end = _iso(row["period_start"], f"{label} 시작일"), _iso(row["period_end"], f"{label} 종료일")
        _require(start.year == end.year == YEAR and start.month == end.month == month and start <= end,
                 f"{label}: 운영 기간이 해당 월 안에 있지 않습니다.")
        approval = _iso(row["approval_date"], f"{label} 결재일자")
        _require(approval >= end, f"{label}: 결재일자가 운영 종료일보다 앞섭니다.")
        _require(values["dong_count"] == len(DONGS), f"{label}: 보고 행정동 수가 은평구 {len(DONGS)}개 행정동과 다릅니다.")
        _require(row["source_id"] in sources.index, f"{label}: 원문 목록에 없는 source_id")
        source = sources.loc[row["source_id"]]
        _require(source.approval_date == row["approval_date"], f"{label}: 결재일자가 원문 목록과 다릅니다.")
        _require(source.document_number.rsplit("-", 1)[-1] == row["document_number_suffix"],
                 f"{label}: 문서번호가 원문 목록과 다릅니다.")
        sid, page = row["source_id"], row["page"]
        add = lambda field, value, patterns: check.check("monthly_results", month, field, value, sid, page, patterns)
        add("period", f"{start}~{end}", [rf"운영일시:{start.year}\.{start.month}\.{start.day}\.\([{WEEKDAYS}]\)~"
                                         rf"(?:{end.year}\.)?{end.month}\.{end.day}\."])
        add("dong_count·reported_sites", f"{values['dong_count']}·{values['reported_sites']}",
            [rf"운영장소:{_number(values['dong_count'])}개동{_number(values['reported_sites'])}거점"])
        add("reported_staff", values["reported_staff"], [rf"운영인력:총{_number(values['reported_staff'])}명"])
        for role in roles.itertuples(index=False):
            add(f"staff·{role.role}", role.count, [rf"{re.escape(role.role)}{_number(role.count)}명"])
        add("reported_total", f"{values['reported_collection_kg']}/{values['reported_participation_count']}",
            [rf"합계{_number(values['reported_collection_kg'])}(?:kg)?"
             rf"{_number(values['reported_participation_count'])}(?:명)?(?!\d)"])
        add("document_number", source.document_number, [rf"문서번호:{re.escape(source.document_number)}"])
        add("approval_date", row["approval_date"], [rf"결재일자:{approval.year}\.{approval.month}\.{approval.day}\."])
        text = check.text(sid, page)
        headers[month] = ("기존거점 운영" if "기존거점운영" in text
                          else "거점운영(유형 미기재)" if "거점운영" in text else "표 제목 미확인")
        breakdowns[month] = re.search(r"운영장소:[\d,]+개동[\d,]+거점\(", text) is not None
        rows.append({**row, "year": YEAR, "month": month, **values, "period_start": start, "period_end": end,
                     "data_status": "관측(결과보고)", "table_scope_label": headers[month]})
    table = pd.DataFrame(rows).sort_values("month").reset_index(drop=True)
    for column in NUMERIC_MONTHLY:
        table[column] = pd.array(table[column].tolist(), dtype="Int64")
    return table, headers, breakdowns


def _panel(frame, monthly, check, checks):
    table = frame.copy()
    _require(set(table.year) == {str(YEAR)}, f"동-월 패널은 {YEAR}년 자료여야 합니다.")
    table["year"] = YEAR
    table["month"] = [_integer(v, "동-월 month") for v in table.month]
    _require(not table.month.isin(MISSING_MONTHS).any(),
             "결과보고 미제공 월(8월)에 동별 관측 행이 있습니다. 결측을 보간하지 않습니다.")
    _require(tuple(sorted(table.month.unique())) == OBSERVED_MONTHS,
             f"동-월 패널의 관측월은 {_months(OBSERVED_MONTHS)}이어야 합니다.")
    unknown = sorted(set(table.dong) - set(DONGS))
    _require(not unknown, f"은평구 행정동이 아닌 이름: {', '.join(unknown)}")
    for month, part in table.groupby("month"):
        _require(set(part.dong) == set(DONGS), f"{month}월 행정동이 {len(set(part.dong))}개입니다. "
                                               f"{len(DONGS)}개 행정동이 모두 있어야 합니다.")
    _require(len(table) == len(OBSERVED_MONTHS) * len(DONGS), "동-월 관측 수가 관측월 × 행정동 수와 다릅니다.")
    table["collection_kg"] = [_integer(v, "동-월 수거량") for v in table.collection_kg]
    table["participation_count"] = [_integer(v, "동-월 참여인원") for v in table.participation_count]
    _require(table.reported_weekday_group.isin(WEEKDAY_GROUPS).all(), "보고 요일 집단은 목 또는 금이어야 합니다.")
    switching = table.groupby("dong").reported_weekday_group.nunique()
    _require(switching.eq(1).all(), f"보고 요일 집단이 월마다 바뀐 행정동: {', '.join(switching.index[switching.gt(1)])}")
    expected = monthly.loc[monthly.data_status.str.startswith("관측")].set_index("month")
    for row in table.to_dict("records"):
        source = expected.loc[row["month"]]
        _require(row["source_id"] == source.source_id and row["page"] == source.page,
                 f"{row['month']}월 {row['dong']}: 출처가 해당 월 결과보고와 다릅니다.")
        short = row["dong"].removesuffix("동")
        check.check("dong_month_panel", f"{row['month']}월 {row['dong']}", "collection_kg·participation_count",
                    f"{row['collection_kg']}/{row['participation_count']}", row["source_id"], row["page"],
                    [rf"{re.escape(short)}(?:동)?{_number(row['collection_kg'])}(?:kg)?"
                     rf"{_number(row['participation_count'])}(?:명)?(?!\d)"])
    groups = table.drop_duplicates("dong").reported_weekday_group.value_counts()
    checks.extend([
        ("동-월 키 유일성", "dong_month_panel", "일치",
         f"{len(table)}개 = {len(OBSERVED_MONTHS)}개 관측월 × {len(DONGS)}개 행정동"),
        ("관측월·결측월", "monthly_results", "일치", f"관측 {_months(OBSERVED_MONTHS)} · 결측 {_months(MISSING_MONTHS)}"),
        ("비음수 정수", "dong_month_panel", "일치", "수거량·참여인원 전 행"),
        ("행정동별 요일 집단 고정", "dong_month_panel", "일치",
         " · ".join(f"{group} {int(groups.get(group, 0))}개 동" for group in WEEKDAY_GROUPS)),
    ])
    return table.sort_values(["month", "dong"], key=lambda s: s.map(DONGS.index) if s.name == "dong" else s) \
        .reset_index(drop=True)


def _sum_audit(frame, monthly, panel, checks):
    table = frame.copy()
    columns = ("reported_kg", "reported_participation", "dong_sum_kg", "dong_sum_participation")
    table["month"] = [_integer(v, "합계 감사 month") for v in table.month]
    for column in columns:
        table[column] = [_integer(v, f"합계 감사 {column}") for v in table[column]]
    for column in ("difference_kg", "difference_participation"):
        table[column] = [int(v) if re.fullmatch(r"-?[0-9]{1,13}", v) else _integer(v, f"합계 감사 {column}")
                         for v in table[column]]
    _require(tuple(sorted(table.month)) == OBSERVED_MONTHS, "합계 감사표의 월 구성이 관측월과 다릅니다.")
    sums = panel.groupby("month")[["collection_kg", "participation_count"]].sum()
    reported = monthly.set_index("month")
    mismatches = []
    for row in table.itertuples(index=False):
        official = reported.loc[row.month]
        _require(row.reported_kg == official.reported_collection_kg
                 and row.reported_participation == official.reported_participation_count,
                 f"{row.month}월 합계 감사표의 공식 총계가 월별 결과와 다릅니다.")
        _require(row.dong_sum_kg == sums.loc[row.month, "collection_kg"]
                 and row.dong_sum_participation == sums.loc[row.month, "participation_count"],
                 f"{row.month}월 합계 감사표의 동별 합계가 재계산 값과 다릅니다.")
        _require(row.difference_kg == row.reported_kg - row.dong_sum_kg
                 and row.difference_participation == row.reported_participation - row.dong_sum_participation,
                 f"{row.month}월 합계 감사표의 차이 값이 계산과 다릅니다.")
        matched = row.difference_kg == 0 and row.difference_participation == 0
        _require(row.status == ("match" if matched else "mismatch"),
                 f"{row.month}월 합계 감사표 status가 차이와 맞지 않습니다.")
        if not matched:
            mismatches.append(row.month)
    checks.append(("월별 행정동 합계 = 공식 총계", "dong_month_panel·monthly_results",
                   "일치" if not mismatches else f"원문 합계 불일치 {_months(mismatches)}(보존)",
                   f"{len(OBSERVED_MONTHS)}개월 수거량·참여인원"))
    table["audit_status"] = ["일치" if month not in mismatches else "원문 합계 불일치(보존)" for month in table.month]
    return table, mismatches


def _weekday_aggregates(frame, panel, check, checks):
    table = frame.copy()
    table["year"] = [_integer(v, "요일 집계 year") for v in table.year]
    table["month"] = [_integer(v, "요일 집계 month") for v in table.month]
    for column in ("collection_kg", "participation_count", "dong_count"):
        table[column] = [_integer(v, f"요일 집계 {column}") for v in table[column]]
    recomputed = panel.groupby(["month", "reported_weekday_group"]).agg(
        collection_kg=("collection_kg", "sum"), participation_count=("participation_count", "sum"),
        dong_count=("dong", "size"))
    _require(set(zip(table.month, table.weekday_group)) == set(recomputed.index),
             "요일 집계의 월·요일 구성이 동별 행과 다릅니다.")
    for row in table.to_dict("records"):
        expected = recomputed.loc[(row["month"], row["weekday_group"])]
        _require(all(row[c] == expected[c] for c in ("collection_kg", "participation_count", "dong_count")),
                 f"{row['month']}월 {row['weekday_group']}요일 집계가 동별 행 재계산과 다릅니다.")
        check.check("weekday_aggregates", f"{row['month']}월 {row['weekday_group']}", "소계",
                    f"{row['collection_kg']}/{row['participation_count']}", row["source_id"], row["page"],
                    [rf"소계(?:kg)?{_number(row['collection_kg'])}(?:kg)?{_number(row['participation_count'])}"
                     rf"(?:명)?(?!\d)"])
    checks.append(("요일 집계 = 동별 행 재계산", "weekday_aggregates", "일치", f"{len(table)}개 월·요일 집단"))
    return table


# ---------------------------------------------------------------------------
# Plan, history, inventory


def _plan(frame, check):
    table = frame.copy()
    missing = sorted(set(PLAN_REQUIRED) - set(table.field))
    _require(not missing, f"운영계획 필수 항목 누락: {', '.join(missing)}")
    _require(table.status.isin(PLAN_STATUSES).all(), "운영계획 status는 plan 또는 reported_as_of여야 합니다.")
    _require(table.source_id.nunique() == 1, "운영계획 항목은 한 원문에서 와야 합니다.")
    numbers = []
    for row in table.to_dict("records"):
        add = lambda value, patterns, **options: check.check(
            "operating_plan", row["field"], "value", value, row["source_id"], row["page"], patterns, **options)
        if row["unit"] == "date":
            value = _iso(row["value"], f"운영계획 {row['field']}")
            add(row["value"], [rf"{value.year}\.{value.month}\.{value.day}\."])
            numbers.append(None)
        elif row["unit"] == "text":
            for item in row["value"].split("; "):
                add(item, [re.escape(_compact(item))])
            numbers.append(None)
        else:
            value = _integer(row["value"], f"운영계획 {row['field']}")
            add(value, [_isolated(value)], compact=False, short=value < SHORT_TOKEN)
            numbers.append(value)
    table["value_number"] = pd.array(numbers, dtype="Int64")
    table["plan_status"] = table.status.map(PLAN_STATUSES)
    return table


def _plan_value(plan, field):
    return plan.loc[plan.field.eq(field), "value"].iloc[0]


def _weekday_set(text):
    days = set()
    for part in re.split(r"\s*(?:또는|,|·)\s*", text):
        match = re.fullmatch(rf"([{WEEKDAYS}])(?:~([{WEEKDAYS}]))?", part.strip())
        _require(match is not None, f"운영 요일 형식 오류: {text!r}")
        first, last = WEEKDAYS.index(match[1]), WEEKDAYS.index(match[2] or match[1])
        _require(first <= last, f"운영 요일 범위 역전: {text!r}")
        days.update(WEEKDAYS[first:last + 1])
    return "".join(day for day in WEEKDAYS if day in days)


def _schedule(frame, plan_sites, check, checks):
    table = frame.copy()
    table["planned_site_count"] = [_integer(v, "계획 거점 수") for v in table.planned_site_count]
    table["days_per_week"] = [_integer(v, "주당 운영일") for v in table.days_per_week]
    table["weekdays"] = [_weekday_set(v) for v in table.days]
    _require(int(table.planned_site_count.sum()) == plan_sites, "운영 유형별 계획 거점 합계가 계획 총 거점 수와 다릅니다.")
    for row in table.to_dict("records"):
        _require(all(re.fullmatch(r"[0-2][0-9]:[0-5][0-9]", row[c]) for c in ("start_time", "end_time"))
                 and row["start_time"] < row["end_time"], f"{row['site_type']} 운영시간 형식 오류")
        _require(1 <= row["days_per_week"] <= len(row["weekdays"]), f"{row['site_type']} 주당 운영일이 운영 요일과 맞지 않습니다.")
        add = lambda field, value, patterns: check.check("operating_schedule", row["site_type"], field, value,
                                                          row["source_id"], row["page"], patterns)
        add("planned_site_count·days_per_week", f"{row['planned_site_count']}·{row['days_per_week']}",
            [rf"{_number(row['planned_site_count'])}개소주{row['days_per_week']}회"])
        add("time", f"{row['start_time']}~{row['end_time']}", [re.escape(f"{row['start_time']}~{row['end_time']}")])
    table["in_dong_weekday_table"] = [set(days) <= set(WEEKDAY_GROUPS) for days in table.weekdays]
    checks.append(("계획 거점 유형별 합계 = 계획 총 거점", "operating_schedule", "일치", f"{len(table)}개 유형(계획)"))
    table["schedule_status"] = "계획"
    return table


def _staff(frame, plan_staff, monthly, check, checks):
    table = frame.copy()
    _require(table.status.isin(("plan", "reported_common")).all(), "인력 status는 plan 또는 reported_common이어야 합니다.")
    table["count"] = [_integer(v, "인력 수") for v in table["count"]]
    plan, reported = table.loc[table.status.eq("plan")], table.loc[table.status.eq("reported_common")]
    _require(not plan.empty and not reported.empty, "계획 인력과 보고 인력이 모두 있어야 합니다.")
    _require(int(plan["count"].sum()) == plan_staff, "계획 역할별 인력 합계가 계획 총인력과 다릅니다.")
    totals = {int(v) for v in monthly.reported_staff.dropna()}
    _require(totals == {int(reported["count"].sum())}, "보고 역할별 인력 합계가 월별 보고 총인력과 다릅니다.")
    for row in table.to_dict("records"):
        check.check("staff", f"{row['status']} {row['role']}", "count", row["count"], row["source_id"], row["page"],
                    [rf"{re.escape(row['role'])}{_number(row['count'])}명"])
    checks.append(("인력 역할별 합계", "staff", "일치", "계획 = 계획 총인력 · 보고 = 모든 제공월 보고 총인력"))
    table["staff_status"] = table.status.map({"plan": "계획", "reported_common": "보고(제공월 공통)"})
    return table


def _budget(frame, check, checks):
    table = frame.copy()
    table["amount_krw"] = [_integer(v, "예산") for v in table.amount_krw]
    _require(table.aggregation_group.isin(BUDGET_GROUPS).all(), "예산 집계 구분이 계약과 다릅니다.")
    _require(table.status.eq("plan").all(), "예산 행은 모두 계획(plan)이어야 합니다.")
    totals = table.loc[table.aggregation_group.eq("main_total")]
    _require(len(totals) == 1, "본예산 총액 행은 하나여야 합니다.")
    main = table.loc[table.aggregation_group.eq("main")]
    total = int(totals.amount_krw.iloc[0])
    _require(int(main.amount_krw.sum()) == total, "본예산 항목 합계가 계획 총액과 다릅니다.")
    for row in table.to_dict("records"):
        amount = row["amount_krw"]
        patterns = [_isolated(amount)]
        if amount % 1000 == 0:
            patterns.append(rf"(?<![\d,]){re.escape(f'{amount // 1000:,}')}천원")
        check.check("budget", row["category"], "amount_krw", amount, row["source_id"], row["page"], patterns,
                    compact=False)
    table["summed_in_total"] = table.aggregation_group.eq("main")
    table["share_of_main_total_pct"] = [100 * a / total if g == "main" else math.nan
                                        for a, g in zip(table.amount_krw, table.aggregation_group, strict=True)]
    table["budget_status"] = "계획(집행·실제 지출 미확인)"
    checks.append(("본예산 항목 합 = 계획 총액", "budget", "일치",
                   f"{len(main)}개 항목 · 별도·세부 {int((~table.aggregation_group.isin(('main', 'main_total'))).sum())}행 합산 제외"))
    return table, total


def _annual(frame, check):
    table = frame.copy()
    table["year"] = [_integer(v, "연간 실적 year") for v in table.year]
    _require(table.year.lt(YEAR).all(), f"연간 실적은 {YEAR}년 이전 연도여야 합니다.")
    for field in ANNUAL_FIELDS:
        table[field] = [_integer(v, f"연간 실적 {field}") for v in table[field]]
    for row in table.to_dict("records"):
        for field in ANNUAL_FIELDS:
            check.check("annual_history", row["year"], field, row[field], row["source_id"], row["page"],
                        [_isolated(row[field])], compact=False, short=row[field] < SHORT_TOKEN)
    return table.sort_values("year").reset_index(drop=True)


def _closures(frame, monthly, check):
    table = frame.copy()
    _require(table.status.isin(("plan", "reported")).all(), "휴무 기록 status는 plan 또는 reported여야 합니다.")
    starts = [_iso(v, "휴무 시작일", blank=True) for v in table.start_date]
    ends = [_iso(v, "휴무 종료일", blank=True) for v in table.end_date]
    observed = monthly.loc[monthly.data_status.str.startswith("관측")]
    source_month = dict(zip(observed.source_id, observed.month))
    months = []
    for row, start, end in zip(table.to_dict("records"), starts, ends, strict=True):
        _require(not (start and end) or end >= start, f"휴무 기간 역전: {row['event']}")
        event = re.escape(_compact(row["event"]))
        if start:
            patterns = [rf"{start.year}\.{start.month}\.{start.day}\.",
                        rf"(?<![\d.]){start.month}\.{start.day}\.(?:\([{WEEKDAYS}]\))?{event}"]
        else:
            patterns = [event]
        check.check("closure_events", row["event"], "start_date" if start else "event",
                    row["start_date"] or row["event"], row["source_id"], row["page"], patterns)
        months.append(start.month if start else source_month.get(row["source_id"]))
    table["start"], table["end"] = starts, ends
    table["month"] = pd.array(months, dtype="Int64")
    table["event_status"] = table.status.map({"plan": "계획", "reported": "보고"})
    return table


def _legal(frame, check):
    table = frame.copy()
    for row in table.to_dict("records"):
        check.check("legal_basis", f"{row['law']} {row['article']}", "law·article", row["article"], row["source_id"],
                    row["page"], [re.escape(_compact(row["law"] + row["article"]))])
    table["version_verified"] = False
    table["verification_note"] = "운영계획이 인용한 조문이며 당시 유효 법령 버전은 별도 검증 필요"
    return table


def _inventory(frame, counts_frame, check, checks):
    table = frame.copy()
    table["site_id"] = [_integer(v, "명부 site_id") for v in table.site_id]
    _require(sorted(table.site_id) == list(range(1, len(table) + 1)), "명부 site_id는 1부터 빠짐없이 이어져야 합니다.")
    table = table.sort_values("site_id").reset_index(drop=True)
    _require(table.label_type.isin(LABEL_TYPES).all(), "명부 label_type이 계약과 다릅니다.")
    dong_rows = table.label_type.eq("dong_label")
    unknown = sorted(set(table.loc[dong_rows, "source_label"]) - set(DONGS))
    _require(not unknown, f"명부 행정동 표기가 은평구 행정동이 아닙니다: {', '.join(unknown)}")
    _require(not table.loc[~dong_rows, "source_label"].isin(DONGS).any(), "종교시설 행의 명칭이 행정동 이름입니다.")
    _require(table.address_raw.ne("").all(), "명부 주소 누락")
    issues = []
    for row in table.to_dict("records"):
        check.check("site_inventory", row["site_id"], "source_label·address_raw",
                    f"{row['source_label']} {row['address_raw']}", row["source_id"], row["page"],
                    [re.escape(_compact(row["source_label"] + row["address_raw"]))])
        named = []
        if row["label_type"] == "dong_label":
            named = sorted({name for name in re.findall(r"([가-힣]+\d*동)주민센터", _compact(row["address_raw"]))
                            if name != row["source_label"]})
        issues.append("; ".join(f"{row['source_label']} 행 주소에 {name}주민센터 표기" for name in named))
    table["label_issue"] = issues
    table["geocoded"] = False
    table["snapshot_status"] = "명부 스냅샷(기준일·완전성 미상)"

    counts = counts_frame.copy()
    counts["listed_rows"] = [_integer(v, "명부 집계 listed_rows") for v in counts.listed_rows]
    observed = table.groupby("source_label").size()
    _require(set(counts.source_label) == set(observed.index), "명부 집계표의 명칭 구성이 명부와 다릅니다.")
    for row in counts.itertuples(index=False):
        _require(row.listed_rows == observed[row.source_label], f"명부 집계표 {row.source_label} 행 수가 명부와 다릅니다.")
    _require(int(counts.listed_rows.sum()) == len(table), "명부 집계표 합계가 명부 행 수와 다릅니다.")
    counts["label_type"] = counts.source_label.map(table.drop_duplicates("source_label").set_index("source_label").label_type)
    checks.append(("명부 집계표 = 명부 행 수", "site_counts·site_inventory", "일치", f"{len(counts)}개 명칭"))
    return table, counts


def _plan_religious(texts, plan_source):
    """Read the plan's numbered religious-site list (after the '참여목록' marker) from the source text."""
    rows = []
    for page, text in sorted(texts[plan_source].items()):
        parts = re.split(r"참\s*여\s*목\s*록", text, maxsplit=1)
        if len(parts) < 2:
            continue
        for line in parts[1].splitlines():
            match = re.match(r"^\s*(\d+)\s+(\S+)\s+(.+?)\s*$", line)
            if match:
                rows.append({"order": int(match[1]), "facility": match[2], "address_raw": match[3],
                             "source_id": plan_source, "page": page})
            elif rows:
                break
        if rows:
            break
    return pd.DataFrame(rows, columns=["order", "facility", "address_raw", "source_id", "page"])


def _religious_comparison(plan_list, inventory):
    listed = inventory.loc[inventory.label_type.eq("religious_site_label")]
    plan = plan_list.set_index("facility")
    roster = listed.set_index("source_label")
    rows = []
    for name in dict.fromkeys([*plan_list.facility, *listed.source_label]):
        in_plan, in_roster = name in plan.index, name in roster.index
        rows.append({
            "facility": name, "in_plan": in_plan, "in_inventory": in_roster,
            "plan_address": plan.loc[name, "address_raw"] if in_plan else "",
            "inventory_address": roster.loc[name, "address_raw"] if in_roster else "",
            "inventory_site_id": int(roster.loc[name, "site_id"]) if in_roster else None,
            "status": "계획·명부 모두" if in_plan and in_roster else ("계획에만" if in_plan else "명부에만"),
        })
    table = pd.DataFrame(rows, columns=["facility", "in_plan", "in_inventory", "plan_address", "inventory_address",
                                        "inventory_site_id", "status"])
    table["inventory_site_id"] = pd.array(table.inventory_site_id.tolist(), dtype="Int64")
    return table


# ---------------------------------------------------------------------------
# Descriptive tables


def _monthly_series(monthly, closures, plan_start):
    notes = defaultdict(list)
    if plan_start.day > 1:
        notes[plan_start.month].append(f"사업 개시 부분월({plan_start.month}/{plan_start.day} 시작)")
    for row in closures.itertuples(index=False):
        if pd.isna(row.month):
            continue
        when = ""
        if row.start:
            when = f"{row.start.month}/{row.start.day}" + (
                f"~{row.end.month}/{row.end.day}" if row.end and row.end != row.start else ("~" if not row.end else ""))
        notes[int(row.month)].append(f"{when} {row.event}({row.event_status}·{row.scope})".strip())
    rows = []
    for row in monthly.itertuples(index=False):
        observed = row.data_status.startswith("관측")
        kg = float(row.reported_collection_kg) if observed else math.nan
        people = float(row.reported_participation_count) if observed else math.nan
        rows.append({
            "month": row.month, "label": f"{YEAR}-{row.month:02d}", "data_status": row.data_status,
            "period_start": row.period_start, "period_end": row.period_end,
            "collection_kg": kg, "collection_t": kg / 1000, "participation_count": people,
            "kg_per_participation": _ratio(kg, people) if observed else math.nan,
            "reported_sites": row.reported_sites, "table_scope_label": row.table_scope_label,
            "note": "; ".join(notes.get(row.month, [])), "source_id": row.source_id, "page": row.page,
        })
    return pd.DataFrame(rows)


def _dong_summary(panel):
    total_kg, total_people = panel.collection_kg.sum(), panel.participation_count.sum()
    rows = []
    for dong in DONGS:
        part = panel.loc[panel.dong.eq(dong)].sort_values("month")
        kg, people = part.collection_kg.astype(float), part.participation_count.astype(float)
        months = part.month.to_numpy()
        rows.append({
            "dong": dong, "weekday_group": part.reported_weekday_group.iloc[0], "observed_months": len(part),
            "collection_kg_total": int(kg.sum()), "collection_kg_mean": kg.mean(), "collection_kg_sd": kg.std(ddof=1),
            "collection_kg_cv_pct": _ratio(100 * kg.std(ddof=1), kg.mean()),
            "collection_kg_min": int(kg.min()), "collection_kg_min_month": int(months[kg.to_numpy().argmin()]),
            "collection_kg_max": int(kg.max()), "collection_kg_max_month": int(months[kg.to_numpy().argmax()]),
            "participation_total": int(people.sum()), "participation_mean": people.mean(),
            "participation_sd": people.std(ddof=1), "participation_cv_pct": _ratio(100 * people.std(ddof=1), people.mean()),
            "participation_min": int(people.min()), "participation_max": int(people.max()),
            "kg_per_participation": _ratio(kg.sum(), people.sum()),
            "collection_share_pct": _ratio(100 * kg.sum(), total_kg),
            "participation_share_pct": _ratio(100 * people.sum(), total_people),
        })
    return pd.DataFrame(rows)


def _monthly_dispersion(panel):
    rows = []
    for month, part in panel.groupby("month"):
        kg, people = part.collection_kg.astype(float), part.participation_count.astype(float)
        rows.append({
            "month": month, "dong_count": len(part), "collection_kg_mean": kg.mean(), "collection_kg_median": kg.median(),
            "collection_kg_sd": kg.std(ddof=1), "collection_kg_cv_pct": _ratio(100 * kg.std(ddof=1), kg.mean()),
            "collection_kg_min": int(kg.min()), "collection_kg_min_dong": part.dong.iloc[kg.to_numpy().argmin()],
            "collection_kg_max": int(kg.max()), "collection_kg_max_dong": part.dong.iloc[kg.to_numpy().argmax()],
            "participation_mean": people.mean(), "participation_sd": people.std(ddof=1),
            "participation_cv_pct": _ratio(100 * people.std(ddof=1), people.mean()),
        })
    return pd.DataFrame(rows)


def _correlations(x, y):
    x, y = pd.Series(x, dtype=float).reset_index(drop=True), pd.Series(y, dtype=float).reset_index(drop=True)
    if len(x) < 3 or x.std() == 0 or y.std() == 0:
        return math.nan, math.nan
    return float(x.corr(y)), float(x.rank().corr(y.rank()))


def _association(panel):
    rows = []

    def add(scope, unit, frame, guard):
        pearson, spearman = _correlations(frame.participation_count, frame.collection_kg)
        rows.append({"scope": scope, "unit_of_observation": unit, "n": len(frame), "pearson_r": pearson,
                     "spearman_rho": spearman, "significance": "미산출(반복측정·비독립 관측)", "interpretation_guard": guard})

    columns = ["participation_count", "collection_kg"]
    add("동-월 전체", "행정동×월", panel, "동 간 규모 차이와 월 변동이 섞인 기술적 연관. " + CORRELATION_NOTE)
    add("행정동 평균", "행정동(제공월 평균)", panel.groupby("dong")[columns].mean(),
        "동 간 단면 연관. 동 인구·가구·운영 거점 수 차이를 통제하지 않았습니다.")
    within = panel[columns].astype(float) - panel.groupby("dong")[columns].transform("mean")
    add("동 내 월별 변동", "행정동×월(동 평균 차감)", within, "같은 동 안의 월별 동조. 계절·운영일수 차이를 포함합니다.")
    for month, part in panel.groupby("month"):
        add(f"{month}월 단면", "행정동", part, "월별 단면 연관")
    return pd.DataFrame(rows)


def _weekday_comparison(panel):
    rows = []

    def add(period, month, group, part):
        kg, people = part.collection_kg.sum(), part.participation_count.sum()
        rows.append({"period": period, "month": month, "weekday_group": group, "dong_count": part.dong.nunique(),
                     "observations": len(part), "collection_kg_total": int(kg), "participation_total": int(people),
                     "collection_kg_per_dong_month": kg / len(part), "participation_per_dong_month": people / len(part),
                     "kg_per_participation": _ratio(kg, people), "interpretation_guard": WEEKDAY_NOTE})

    for month in OBSERVED_MONTHS:
        for group in WEEKDAY_GROUPS:
            add(f"{month}월", month, group, panel.loc[panel.month.eq(month) & panel.reported_weekday_group.eq(group)])
    for group in WEEKDAY_GROUPS:
        add(f"제공 {len(OBSERVED_MONTHS)}개월", None, group, panel.loc[panel.reported_weekday_group.eq(group)])
    table = pd.DataFrame(rows)
    table["month"] = pd.array(table.month.tolist(), dtype="Int64")
    composition = pd.DataFrame([
        {"weekday_group": group,
         "dongs": "·".join(d for d in DONGS if d in set(panel.loc[panel.reported_weekday_group.eq(group), "dong"])),
         "dong_count": int(panel.loc[panel.reported_weekday_group.eq(group), "dong"].nunique()),
         "operating_sessions": "미제공(운영회차 자료 없음)"}
        for group in WEEKDAY_GROUPS])
    return table, composition


def _annual_scope(annual, summary):
    rows = [{
        "period": f"{row.year}년 연간", "source": "운영계획 인용 실적", "sites": f"{row.sites}개소(원문 표)",
        "staff": f"{row.staff_reported}명(원문 표의 인력)", "operation_count": f"{row.operation_count}회",
        "collection_kg": row.collection_kg, "people": row.visit_count, "people_definition": "방문인원(원문 표기)",
        "level": "직접 관측(계획 문서 인용 실적)", "source_id": row.source_id, "page": row.page,
    } for row in annual.itertuples(index=False)]
    rows.append({
        "period": f"{YEAR}년 제공월 합계({_months(summary['reported_months'])})",
        "source": f"월별 결과보고 {summary['reported_month_count']}건",
        "sites": f"월별 보고 {'/'.join(map(str, summary['reported_sites_values']))}거점(유형 구성 미기재)",
        "staff": f"보고 {'/'.join(map(str, summary['reported_staff_values']))}명",
        "operation_count": "미제공", "collection_kg": summary["collection_kg_total"],
        "people": summary["participation_total"], "people_definition": "보고 참여인원(중복 참여 가능)",
        "level": "기술통계(직접 관측 합산)", "source_id": "월별 결과보고", "page": "1",
    })
    table = pd.DataFrame(rows)
    table["comparison_rule"] = ("기간·거점 범위·인원 정의가 같다고 검증되지 않아 증감률·연간 환산을 산출하지 않음; "
                                f"{_months(MISSING_MONTHS)} 미포함")
    return table


def _site_staff_counts(plan, schedule, monthly, inventory, staff, plan_source):
    plan_sites, plan_staff = int(_plan_value(plan, "sites")), int(_plan_value(plan, "staff"))
    plan_page = plan.loc[plan.field.eq("sites"), "page"].iloc[0]
    reported_sites = sorted({int(v) for v in monthly.reported_sites.dropna()})
    reported_staff = sorted({int(v) for v in monthly.reported_staff.dropna()})
    dong_rows = int(inventory.label_type.eq("dong_label").sum())
    religious_rows = int(inventory.label_type.eq("religious_site_label").sum())
    sites_label = "/".join(map(str, reported_sites))
    rows = [("거점", "계획", "운영계획 총 거점", plan_sites, "개소", plan_source, plan_page, "계획")]
    rows += [("거점", "계획", f"계획 {r.site_type}", r.planned_site_count, "개소", r.source_id, r.page,
              f"주 {r.days_per_week}회 {r.days} {r.start_time}~{r.end_time}") for r in schedule.itertuples(index=False)]
    rows += [
        ("거점", "직접 관측", "월별 결과보고 운영장소", sites_label, "거점", "월별 결과보고", "1",
         "모든 제공월 같은 값" if len(reported_sites) == 1 else "월별로 다름"),
        ("거점", "직접 관측(명부 스냅샷)", "명부 행정동 표기 행", dong_rows, "행", "명부", "", "기준일 미상"),
        ("거점", "직접 관측(명부 스냅샷)", "명부 종교시설 행", religious_rows, "행", "명부", "", "기준일 미상"),
        ("거점", "직접 관측(명부 스냅샷)", "명부 전체 행", len(inventory), "행", "명부", "", "기준일 미상"),
    ]
    if len(reported_sites) == 1:
        rows += [
            ("거점", "차이(파생)", "계획 − 보고", plan_sites - reported_sites[0], "개", "", "", "차이 원인 원문 미기재; 추정하지 않음"),
            ("거점", "차이(파생)", "보고 − 명부", reported_sites[0] - len(inventory), "개", "", "", "차이 원인 원문 미기재; 추정하지 않음"),
        ]
    rows.append(("거점", "차이(파생)", "계획 − 명부", plan_sites - len(inventory), "개", "", "", "차이 원인 원문 미기재; 추정하지 않음"))
    rows.append(("인력", "계획", "운영계획 총인력", plan_staff, "명", plan_source, plan_page, "계획"))
    rows += [("인력", "계획" if r.status == "plan" else "직접 관측", f"{r.staff_status} {r.role}", r.count, "명",
              r.source_id, r.page, "") for r in staff.itertuples(index=False)]
    rows.append(("인력", "직접 관측", "월별 결과보고 총인력", "/".join(map(str, reported_staff)), "명", "월별 결과보고", "1", ""))
    if len(reported_staff) == 1:
        rows.append(("인력", "차이(파생)", "계획 − 보고", plan_staff - reported_staff[0], "명", "", "", "차이 원인 원문 미기재"))
    table = pd.DataFrame(rows, columns=["kind", "level", "item", "value", "unit", "source_id", "page", "note"])
    table["value"] = table.value.astype(object)
    return table


def _per_site_scope(monthly, headers, breakdowns, schedule):
    restricted = sorted(m for m, label in headers.items() if label == "기존거점 운영")
    unlabeled = sorted(m for m, label in headers.items() if label != "기존거점 운영")
    no_breakdown = sorted(m for m, stated in breakdowns.items() if not stated)
    outside = schedule.loc[~schedule.in_dong_weekday_table]
    sites = sorted({int(v) for v in monthly.reported_sites.dropna()})
    rows = [
        ("동별 실적표 제목의 거점 유형", not restricted,
         f"'기존거점 운영' {_months(restricted)} · 유형 미기재 '거점운영' {_months(unlabeled)}",
         "표 제목이 일부 유형으로 한정된 달이 있으면 총계와 보고 거점 수의 범위가 같다고 볼 수 없음"),
        ("보고 거점 수의 유형별 구성 기재", not no_breakdown, f"유형 구성 미기재 {_months(no_breakdown)}",
         "보고 거점 수가 어느 유형을 포함하는지 확인되어야 함"),
        ("계획 거점 유형의 운영 요일 ⊂ 동별 표 요일(목·금)", outside.empty,
         "목·금 외 운영 계획: " + (", ".join(f"{r.site_type}({r.days})" for r in outside.itertuples()) or "없음"),
         "동별 표는 목·금 집단만 보고하므로 다른 요일 운영 거점의 실적 포함 여부를 확인할 수 없음"),
        ("보고 거점 수가 제공월 전체에서 같음", len(sites) == 1, f"보고 거점 {'/'.join(map(str, sites))}",
         "월별로 다르면 월별 분모를 따로 확인해야 함"),
    ]
    table = pd.DataFrame(rows, columns=["criterion", "satisfied", "evidence", "rule"])
    confirmed = bool(table.satisfied.all())
    table["result"] = table.satisfied.map({True: "충족", False: "불충족"})
    reference = pd.DataFrame(columns=["month", "reported_collection_kg", "reported_sites", "kg_per_reported_site",
                                      "level", "interpretation_guard"])
    if confirmed:
        observed = monthly.loc[monthly.data_status.str.startswith("관측")]
        reference = pd.DataFrame({
            "month": observed.month, "reported_collection_kg": observed.reported_collection_kg.astype(int),
            "reported_sites": observed.reported_sites.astype(int),
            "kg_per_reported_site": observed.reported_collection_kg.astype(float) / observed.reported_sites.astype(float),
            "level": "참고 지표(기술통계)",
            "interpretation_guard": "보고 거점 수로 나눈 산술값이며 운영회차·거점별 실적·효율이 아님"})
    reasons = [f"{r.criterion} 불충족: {r.evidence}" for r in table.itertuples() if not r.satisfied]
    return table, reference, confirmed, reasons


def _readme_claims(directory, summary, budget):
    path = directory / "README.md"
    columns = ["claim", "expected_text", "found"]
    if not path.is_file():
        return pd.DataFrame(columns=columns)
    text = _compact(path.read_text(encoding="utf-8"))
    main = budget.loc[budget.aggregation_group.eq("main"), "amount_krw"]
    claims = [
        ("동-월 관측 수", f"{summary['dong_count']}개행정동×{summary['reported_month_count']}개월={summary['dong_month_rows']}개관측"),
        ("제공월 수거량 합계", f"수거{summary['collection_kg_total']:,}kg"),
        ("제공월 보고 참여인원 합계", f"보고참여인원합계{summary['participation_total']:,}명"),
        ("계획 거점·인력", f"계획{summary['plan_sites']}거점·{summary['plan_staff']}명"),
        ("명부 행", f"명부에는{summary['inventory_rows']}행(종교시설{summary['inventory_religious_rows']}행포함)"),
        ("계획 예산", f"계획예산{summary['budget_main_total_krw']:,}원=" + "+".join(f"{v:,}" for v in main)),
        ("8월 보고서", f"{MISSING_MONTHS[0]}월보고서는미제공"),
    ]
    if len(summary["reported_sites_values"]) == 1 and len(summary["reported_staff_values"]) == 1:
        claims.append(("보고 거점·인력",
                       f"월별보고{summary['reported_sites_values'][0]}거점·{summary['reported_staff_values'][0]}명"))
    return pd.DataFrame([(label, token, token in text) for label, token in claims], columns=columns)


def _quality(tables, summary, extracts, plan_source, inventory_source, scope_reasons, audit_mismatches, readme):
    rows = []

    def add(category, subject, evidence, source_id, page, handling, level):
        rows.append({"category": category, "subject": subject, "evidence": evidence, "source_id": source_id,
                     "page": str(page), "handling": handling, "level": level})

    closures = tables["closure_events"]
    summer = closures.loc[closures.status.eq("plan") & closures.month.isin(MISSING_MONTHS)]
    for month in MISSING_MONTHS:
        evidence = f"{month}월 결과보고 없음"
        if not summer.empty:
            row = summer.iloc[0]
            evidence += f"; 운영계획 {row.scope} 휴무 {row.start_date}~{row.end_date}({row.event})"
        add("결측", f"{month}월 결과보고", evidence, plan_source, summer.page.iloc[0] if not summer.empty else "",
            "0 보간·그래프 선 연결 금지. 기존거점 계획 휴무는 AI 등 다른 거점 운영이 0이라는 뜻이 아님", "직접 관측(부재)")
    series = tables["monthly_series"]
    days_note = "월 간 비교 시 운영일수 차이 표시. 운영회차 미제공으로 회차당 실적 미산출"
    for row in series.loc[series.note.str.contains("부분월")].itertuples():
        add("운영일수 차이", f"{row.month}월", f"{row.note.split('; ')[0]}; 결과보고 운영기간 {row.period_start}~"
            f"{row.period_end}", row.source_id, row.page, days_note, "직접 관측")
    for row in closures.loc[closures.status.eq("reported")].itertuples():
        add("운영 중단", f"{row.month}월 {row.event}", f"{row.start_date or '날짜 미기재'} {row.event}({row.scope})",
            row.source_id, row.page, days_note, "직접 관측")
    labels = summary["table_scope_labels"]
    restricted = [int(m) for m, label in labels.items() if label == "기존거점 운영"]
    other = [int(m) for m, label in labels.items() if label != "기존거점 운영"]
    if restricted and other:
        add("표 제목 범위", "동별 실적표 제목", f"{_months(restricted)} '기존거점 운영' · {_months(other)} '거점운영'",
            "월별 결과보고", "1", "월 총계가 포함하는 거점 유형을 원문 이상으로 확정하지 않음", "직접 관측")
    sites = "/".join(map(str, summary["reported_sites_values"]))
    add("거점 수 차이", "계획·보고·명부",
        f"계획 {summary['plan_sites']}개소 · 월별 보고 {sites}거점 · 명부 {summary['inventory_rows']}행"
        f"(행정동 표기 {summary['inventory_dong_rows']} · 종교시설 {summary['inventory_religious_rows']})",
        f"{plan_source}·월별 결과보고·{inventory_source}", "", "세 값을 별도 보존. 차이 원인 원문 미기재로 보정·추정하지 않음",
        "계획·직접 관측")
    staff = tables["staff"]
    describe = lambda part: ", ".join(f"{r.role} {r.count}" for r in part.itertuples())
    add("인력 수 차이", "계획·보고",
        f"계획 {summary['plan_staff']}명({describe(staff.loc[staff.status.eq('plan')])}) · 보고 "
        f"{'/'.join(map(str, summary['reported_staff_values']))}명({describe(staff.loc[staff.status.eq('reported_common')])})",
        f"{plan_source}·월별 결과보고", "", "별도 보존", "계획·직접 관측")
    religious = tables["religious_sites"]
    if religious.empty:
        add("종교시설 목록", "계획 vs 명부", "운영계획 원문에서 종교시설 참여목록을 찾지 못함", plan_source, "",
            "비교 생략", "직접 관측(부재)")
    elif not religious.status.eq("계획·명부 모두").all():
        plan_only = religious.loc[religious.status.eq("계획에만"), "facility"].tolist()
        roster_only = religious.loc[religious.status.eq("명부에만"), "facility"].tolist()
        add("종교시설 목록 차이", "계획 참여목록 vs 명부",
            f"계획 {'·'.join(religious.loc[religious.in_plan, 'facility'])} · 명부 "
            f"{'·'.join(religious.loc[religious.in_inventory, 'facility'])}; 계획에만 {'·'.join(plan_only) or '없음'} · "
            f"명부에만 {'·'.join(roster_only) or '없음'}", f"{plan_source}·{inventory_source}", "",
            "두 목록을 그대로 보존. 기준일이 달라 어느 쪽이 맞는지 판단하지 않음", "계획·직접 관측")
    inventory = tables["site_inventory"]
    for row in inventory.loc[inventory.label_issue.ne("") | inventory.note.ne("")].itertuples():
        add("명부 표기", f"site_id {row.site_id} {row.source_label}", "; ".join(filter(None, (row.label_issue, row.note))),
            row.source_id, row.page, "원문 행정동 표기 보존(미보정)", "직접 관측")
    add("명부 기준", "기준일·완전성", "명부 문서에 기준일과 완전성 진술이 없음", inventory_source, "",
        "월별 거점 수로 소급 적용하지 않음. 검증된 주소·별도 승인 없이는 지오코딩 생략", "직접 관측(명부 스냅샷)")
    add("측정 정의", "참여인원", PARTICIPATION_NOTE, "월별 결과보고", "1", "참여율·고유 참여자 수 미산출", "직접 관측")
    add("측정 정의", "연간 실적 인원", "2022~2023년은 '방문인원', 2024년 결과보고는 '참여인원'", plan_source,
        tables["annual_history"].page.iloc[0], "증감률·연간 환산 미산출. 별도 표에 범위 차이 표시", "직접 관측")
    add("범위", "거점당 월 실적",
        "; ".join(scope_reasons) if scope_reasons else "범위 확인 기준 모두 충족", "월별 결과보고·운영계획", "",
        "미산출" if scope_reasons else "참고 지표로만 제시", "가설(미확인)" if scope_reasons else "기술통계")
    budget = tables["budget"]
    others = budget.loc[~budget.aggregation_group.isin(("main", "main_total"))]
    add("예산", "계획 예산", f"본예산 {summary['budget_main_total_krw']:,}원; 합산 제외 "
        + ", ".join(f"{r.category} {r.amount_krw:,}원({r.note})" for r in others.itertuples()),
        plan_source, budget.loc[budget.aggregation_group.eq("main_total"), "page"].iloc[0],
        BUDGET_NOTE + " 별도 기금·세부 항목을 합산하지 않음", "계획")
    add("자료 공백", "운영회차·인시", "거점별 실제 운영회차·인시 자료 없음", "", "",
        "회차당 수거량·노동생산성 미산출", "직접 관측(부재)")
    add("자료 공백", "같은 코호트 G·I·F", "발생량·선별 투입·최종 산출 자료 없음", "", "",
        "H/S 미산출. 연간 생활폐기물 정책-성과 엄격 결합 건수 유지", "직접 관측(부재)")
    add("자료 공백", "2023년 월별 그래프", "운영계획의 월별 그래프에 정확한 수치 라벨이 없어 전사하지 않음", plan_source,
        tables["annual_history"].page.iloc[0], "연간 합계만 사용", "직접 관측(부재)")
    add("법적 근거", "조문 버전", "운영계획이 인용한 조문", plan_source, tables["legal_basis"].page.iloc[0],
        "당시 유효 법령 버전 별도 검증 필요", "계획")
    for row in tables["source_documents"].itertuples():
        if row.access_mark != "대국민 공개":
            add("공개 표시", row.source_id, row.access_mark, row.source_id, "1",
                "원본·파생물 Git 제외, 로컬 전용", "직접 관측")
    for name in ("annual_history", "budget", "operating_schedule"):
        for row in extracts[name].to_dict("records"):
            if row["note"]:
                subject = " ".join(row[key] for key in KEYS[name])
                add("전사 주석", f"{name} · {subject}", row["note"], row["source_id"], row["page"], "원문 표기 보존", "직접 관측")
    for month in audit_mismatches:
        add("원문 합계", f"{month}월", "공식 총계와 행정동 합계가 다름", "월별 결과보고", "1", "원문 값 보존", "직접 관측")
    for row in readme.loc[~readme.found].itertuples():
        add("README 진술", row.claim, f"README에서 '{row.expected_text}'를 찾지 못함", "README.md", "",
            "계산값 우선, README 진술 확인 필요", "기술통계")
    return pd.DataFrame(rows, columns=["category", "subject", "evidence", "source_id", "page", "handling", "level"])


def _key_metrics(summary):
    months = f"{_months(summary['reported_months'])}"
    per_site = summary["per_site_metric_presented"]
    rows = [
        ("제공 월별 결과보고", f"{YEAR}년 운영기간 중", summary["reported_month_count"], "건", "직접 관측", "월별 결과보고",
         f"{_months(MISSING_MONTHS)} 결과보고 미제공(0으로 보간하지 않음)"),
        ("동-월 관측", f"{summary['dong_count']}개 행정동 × 제공월", summary["dong_month_rows"], "행", "직접 관측",
         "결과보고 1쪽 표", "키 유일 · 월별 합계 = 공식 총계"),
        ("제공월 수거량 합계", months, summary["collection_kg_total"], "kg", "기술통계", "결과보고 공식 총계의 합",
         f"연간 실적 아님 · {_months(MISSING_MONTHS)} 미포함"),
        ("제공월 보고 참여인원 합계", months, summary["participation_total"], "명(보고 참여)", "기술통계",
         "결과보고 공식 총계의 합", PARTICIPATION_NOTE),
        ("참여 1건당 수거량", "제공월 합계 기준", round(summary["kg_per_participation"], 3), "kg/보고 참여", "기술통계",
         "수거량 ÷ 보고 참여인원", RATIO_NOTE),
        ("월 수거량 최소", f"{summary['monthly_collection_min_month']}월", summary["monthly_collection_min_kg"], "kg",
         "직접 관측", "결과보고", "부분월·휴무 월 포함"),
        ("월 수거량 최대", f"{summary['monthly_collection_max_month']}월", summary["monthly_collection_max_kg"], "kg",
         "직접 관측", "결과보고", ""),
        ("참여인원–수거량 Pearson r", f"동-월 n={summary['dong_month_rows']}", round(summary["pearson_r_dong_month"], 3), "",
         "기술통계", "동-월 관측", CORRELATION_NOTE + " 유의확률 미산출"),
        ("참여인원–수거량 Pearson r(동 내 변동)", "동 평균 차감", round(summary["pearson_r_within_dong"], 3), "", "기술통계",
         "동-월 관측", "동 규모 차이를 뺀 월별 동조"),
        ("월별 보고 거점", "결과보고 운영장소", "/".join(map(str, summary["reported_sites_values"])), "거점", "직접 관측",
         "결과보고", "유형별 구성 미기재"),
        ("계획 거점", "운영계획", summary["plan_sites"], "개소", "계획", "운영계획", "운영 실적 아님"),
        ("거점 명부 행", "명부 스냅샷", summary["inventory_rows"], "행", "직접 관측(명부 스냅샷)", "운영장소 명부",
         "기준일·완전성 미상 · 월별 소급 적용 안 함 · 지오코딩 안 함"),
        ("계획 예산(본예산)", "운영계획", summary["budget_main_total_krw"], "원", "계획", "운영계획", BUDGET_NOTE),
        ("거점당 월 실적", "범위 확인", "참고 지표 표 참조" if per_site else "미산출", "kg/보고 거점",
         "기술통계(참고)" if per_site else "미산출", "결과보고·운영계획",
         "범위 일치 확인 시에만 참고" if per_site else "보고 총계와 보고 거점 수의 범위 일치 미확인"),
    ]
    frame = pd.DataFrame(rows, columns=["항목", "기준", "값", "단위", "검증 수준", "원문", "해석 범위"], dtype=object)
    frame["값"] = [_plain(value) for value in frame["값"]]
    return frame


# ---------------------------------------------------------------------------
# Figures


def _figures(tables, summary, monthly_source):
    association = tables["association"].set_index("scope")
    series = tables["monthly_series"]
    observed = series.loc[series.data_status.str.startswith("관측")]
    closures = tables["closure_events"]
    reported_closures = closures.loc[closures.status.eq("reported") & closures.month.notna()]
    closure_months = _months(sorted({int(m) for m in reported_closures.month}))
    period = f"은평구 · {YEAR}년 결과보고 {summary['reported_month_count']}건({_months(MISSING_MONTHS)} 미제공)"
    missing_note = f"{_months(MISSING_MONTHS)}은 결과보고 미제공으로 값과 선을 비워 두며 0으로 보간하지 않습니다."

    def result(key, title, question, table, plot, kind, x, y, series_name, unit, interpretation, limits, extra=None):
        return AnalysisResult(
            analysis_id=f"{CASE_ID}_{key}", category=CATEGORY, title=title, question=question, table=table,
            plot=plot, kind=kind, x=x, y=y, series=series_name, unit=unit, year_label=period,
            sources=[monthly_source], interpretation=interpretation, limitations=list(limits),
            code_source=CODE_SOURCE, measurement_type=MEASUREMENT_TYPE,
            extra={"source_local": True, "plot_note": limits[0], "figure_key": key, **(extra or {})},
        )

    monthly_plot = pd.DataFrame({
        MONTH: series.month, "자료 상태": series.data_status, "수거량(kg)": series.collection_kg,
        "수거량(t)": series.collection_t, "보고 참여인원(명)": series.participation_count,
        "참여 1건당 수거량(kg/보고 참여)": series.kg_per_participation, "비고": series.note,
    })
    panel = tables["dong_month_panel"]
    summary_table = tables["dong_summary"]
    variation_plot = pd.DataFrame({
        "행정동": summary_table.dong, "요일 집단": summary_table.weekday_group, "관측월 수": summary_table.observed_months,
        "월평균 수거량(kg)": summary_table.collection_kg_mean, "최소 수거량(kg)": summary_table.collection_kg_min,
        "최대 수거량(kg)": summary_table.collection_kg_max, "수거량 변동계수(%)": summary_table.collection_kg_cv_pct,
        "월평균 보고 참여인원(명)": summary_table.participation_mean,
        "최소 보고 참여인원(명)": summary_table.participation_min,
        "최대 보고 참여인원(명)": summary_table.participation_max,
        "참여인원 변동계수(%)": summary_table.participation_cv_pct,
    })
    grid = pd.MultiIndex.from_product([DONGS, PLAN_MONTHS], names=["행정동", MONTH]).to_frame(index=False)
    heat = grid.merge(panel.rename(columns={"dong": "행정동", "month": MONTH}), how="left", on=["행정동", MONTH])
    heatmap_plot = pd.DataFrame({
        "행정동": heat["행정동"], MONTH: heat[MONTH],
        "자료 상태": np.where(heat[MONTH].isin(MISSING_MONTHS), "결측(결과보고 미제공)", "관측(결과보고)"),
        "수거량(kg)": heat.collection_kg.astype(float), "보고 참여인원(명)": heat.participation_count.astype(float),
    })
    scatter_plot = pd.DataFrame({
        "행정동": panel.dong, MONTH: panel.month, "요일 집단": panel.reported_weekday_group,
        "보고 참여인원(명)": panel.participation_count, "수거량(kg)": panel.collection_kg,
        "참여 1건당 수거량(kg/보고 참여)": panel.collection_kg / panel.participation_count.replace(0, np.nan),
    })
    weekday = tables["weekday_comparison"].loc[lambda t: t.month.notna()]
    weekday_rows = []
    for month in PLAN_MONTHS:
        for group in WEEKDAY_GROUPS:
            match = weekday.loc[weekday.month.eq(month) & weekday.weekday_group.eq(group)]
            row = match.iloc[0] if not match.empty else None
            weekday_rows.append({
                MONTH: month, "요일 집단": group,
                "자료 상태": "관측(결과보고)" if row is not None else "결측(결과보고 미제공)",
                "동 수": row.dong_count if row is not None else math.nan,
                "동 평균 수거량(kg)": row.collection_kg_per_dong_month if row is not None else math.nan,
                "동 평균 보고 참여인원(명)": row.participation_per_dong_month if row is not None else math.nan,
                "참여 1건당 수거량(kg/보고 참여)": row.kg_per_participation if row is not None else math.nan,
            })
    weekday_plot = pd.DataFrame(weekday_rows)
    pooled, within, means = (association.loc[scope] for scope in ("동-월 전체", "동 내 월별 변동", "행정동 평균"))
    composition = tables["weekday_composition"].set_index("weekday_group")
    low, high = observed.loc[observed.collection_kg.idxmin()], observed.loc[observed.collection_kg.idxmax()]
    stats = {"pearson_r": _plain(pooled.pearson_r), "spearman_rho": _plain(pooled.spearman_rho), "n": int(pooled.n),
             "pearson_r_within": _plain(within.pearson_r), "pearson_r_dong_mean": _plain(means.pearson_r)}
    return (
        result("monthly_trend", "월별 수거량·보고 참여인원·참여 1건당 수거량",
               f"{YEAR}년 제공월의 수거량과 보고 참여인원은 어떻게 변했는가?",
               series, monthly_plot, "line", MONTH, "수거량(t)", None, "t",
               f"제공 {summary['reported_month_count']}개월 수거량은 {int(low.month)}월 {low.collection_kg:,.0f}kg부터 "
               f"{int(high.month)}월 {high.collection_kg:,.0f}kg까지이고, 참여 1건당 수거량은 "
               f"{observed.kg_per_participation.min():.2f}~{observed.kg_per_participation.max():.2f}kg/보고 참여입니다.",
               [missing_note,
                f"사업 개시 부분월과 {closure_months} 미운영 보고가 있어 월 간 수치에는 운영일수 차이가 포함됩니다.",
                PARTICIPATION_NOTE, RATIO_NOTE, "운영회차 자료가 없어 회차당 실적을 산출하지 않습니다."]),
        result("dong_variation", "행정동별 월 수거량·보고 참여인원의 평균과 범위",
               "행정동별 수거량과 참여 규모, 월별 편차는 어떠한가?",
               summary_table, variation_plot, "interval", "행정동", "월평균 수거량(kg)", "요일 집단", "kg·명",
               f"동별 월평균 수거량은 {summary_table.collection_kg_mean.min():,.0f}~"
               f"{summary_table.collection_kg_mean.max():,.0f}kg, 동 내 변동계수는 "
               f"{summary_table.collection_kg_cv_pct.min():.0f}~{summary_table.collection_kg_cv_pct.max():.0f}%입니다.",
               ["동별 인구·가구·운영 거점 수가 달라 동 간 차이를 성과 순위로 해석하지 않으며 행정동 공식 순서로 표시합니다.",
                "명부의 동별 거점 수는 기준일 미상이라 월별 실적의 분모로 쓰지 않습니다.",
                f"범위는 제공 {summary['reported_month_count']}개월의 최소–최대이며 표본 신뢰구간이 아닙니다.",
                PARTICIPATION_NOTE]),
        result("dong_month_heatmap", "행정동×월 수거량", "행정동별 수거량은 월마다 어떻게 달라지는가?",
               panel, heatmap_plot, "heatmap", MONTH, "수거량(kg)", "행정동", "kg",
               f"{summary['dong_count']}개 동 × 제공 {summary['reported_month_count']}개월의 수거량을 같은 색 척도로 표시했습니다.",
               [f"{_months(MISSING_MONTHS)} 열은 결과보고 미제공이며 0이 아닙니다.",
                "색 척도는 kg이며 동별 인구·거점 수를 보정하지 않았습니다.", "행정동은 공식 행정동 순서입니다."]),
        result("participation_scatter", "보고 참여인원과 수거량(동-월)",
               "동-월 단위에서 보고 참여인원과 수거량은 어떤 기술적 연관을 보이는가?",
               tables["association"], scatter_plot, "scatter", "보고 참여인원(명)", "수거량(kg)", "요일 집단", "명·kg",
               f"동-월 {int(pooled.n)}개에서 Pearson r={pooled.pearson_r:.2f}, Spearman ρ={pooled.spearman_rho:.2f}, "
               f"행정동 평균 {int(means.n)}개에서 r={means.pearson_r:.2f}, 동 평균을 뺀 동 내 월별 변동에서 "
               f"r={within.pearson_r:.2f}입니다.",
               [CORRELATION_NOTE,
                "같은 동의 반복 관측이라 독립 표본 가정이 성립하지 않아 유의확률·신뢰구간을 산출하지 않습니다.",
                "세 상관계수의 차이에 대한 설명(동 규모, 동별 참여 1건당 수거량 수준, 월별 운영일수)은 검증되지 않은 가설입니다.",
                RATIO_NOTE],
               extra={"association": stats}),
        result("weekday_groups", "목·금 요일 집단의 동 평균 수거량·보고 참여인원",
               "목·금 요일 집단의 동 평균 수거량과 보고 참여인원은 월별로 어떻게 나타나는가?",
               tables["weekday_comparison"], weekday_plot, "weekday_lines", MONTH, "동 평균 수거량(kg)", "요일 집단", "kg/동",
               "목 집단 " + composition.loc["목", "dongs"] + ", 금 집단 " + composition.loc["금", "dongs"]
               + "으로 구성이 다릅니다.",
               [WEEKDAY_NOTE, missing_note, "동 평균은 해당 요일 집단의 동-월 평균이며 운영회차당 값이 아닙니다."]),
    )


# ---------------------------------------------------------------------------
# Case assembly


def load_case(root=ROOT):
    """Return the validated local case, ``None`` when absent; invalid inputs raise ``ValueError``."""
    directory = input_directory(root)
    if directory is None:
        return None
    checks = []
    manifest, paths, page_counts = _read_manifest(directory, checks)
    texts = source_texts(paths)
    for source_id, count in page_counts.items():
        _require(len(texts.get(source_id, {})) == count, f"{source_id} PDF 쪽수가 원문 목록과 다릅니다.")
    checks.append(("원문 쪽수", "source_manifest.csv", "일치", f"{len(page_counts)}건"))
    check = _Crosscheck(texts)
    _marks(manifest, check)
    extracts = _read_extracts(directory, page_counts)

    plan = _plan(extracts["operating_plan"], check)
    plan_source = plan.source_id.iloc[0]
    plan_sites, plan_staff = int(_plan_value(plan, "sites")), int(_plan_value(plan, "staff"))
    plan_start, plan_end = _iso(_plan_value(plan, "start"), "계획 시작일"), _iso(_plan_value(plan, "end"), "계획 종료일")
    _require(plan_start.year == plan_end.year == YEAR and plan_start.month == PLAN_MONTHS[0]
             and plan_end.month == PLAN_MONTHS[-1], "운영계획 기간이 월별 결과의 운영기간과 다릅니다.")
    monthly, headers, breakdowns = _monthly(extracts["monthly_results"], manifest, extracts["staff"], check)
    panel = _panel(extracts["dong_month_panel"], monthly, check, checks)
    audit, mismatches = _sum_audit(extracts["sum_audit"], monthly, panel, checks)
    weekday_aggregates = _weekday_aggregates(extracts["weekday_aggregates"], panel, check, checks)
    schedule = _schedule(extracts["operating_schedule"], plan_sites, check, checks)
    staff = _staff(extracts["staff"], plan_staff, monthly, check, checks)
    budget, budget_total = _budget(extracts["budget"], check, checks)
    annual = _annual(extracts["annual_history"], check)
    closures = _closures(extracts["closure_events"], monthly, check)
    legal = _legal(extracts["legal_basis"], check)
    inventory, counts = _inventory(extracts["site_inventory"], extracts["site_counts"], check, checks)
    inventory_source = inventory.source_id.iloc[0]
    plan_religious = _plan_religious(texts, plan_source)
    religious = _religious_comparison(plan_religious, inventory)
    planned_religious = schedule.loc[schedule.site_type.str.contains("종교"), "planned_site_count"]
    if not plan_religious.empty and not planned_religious.empty:
        _require(len(plan_religious) == int(planned_religious.iloc[0]),
                 "운영계획 종교시설 참여목록 행 수가 계획 종교시설 거점 수와 다릅니다.")
    scope, per_site, confirmed, reasons = _per_site_scope(monthly, headers, breakdowns, schedule)

    series = _monthly_series(monthly, closures, plan_start)
    observed = series.loc[series.data_status.str.startswith("관측")]
    association = _association(panel)
    weekday, composition = _weekday_comparison(panel)
    pooled = association.set_index("scope")
    low, high = observed.loc[observed.collection_kg.idxmin()], observed.loc[observed.collection_kg.idxmax()]
    summary = {
        "year": YEAR, "plan_period": f"{plan_start}~{plan_end}",
        "reported_month_count": len(observed), "reported_months": [int(m) for m in observed.month],
        "missing_months": list(MISSING_MONTHS), "dong_count": len(DONGS), "dong_month_rows": len(panel),
        "collection_kg_total": int(observed.collection_kg.sum()),
        "participation_total": int(observed.participation_count.sum()),
        "kg_per_participation": _ratio(observed.collection_kg.sum(), observed.participation_count.sum()),
        "kg_per_participation_range": [float(observed.kg_per_participation.min()),
                                       float(observed.kg_per_participation.max())],
        "monthly_collection_min_kg": int(low.collection_kg), "monthly_collection_min_month": int(low.month),
        "monthly_collection_max_kg": int(high.collection_kg), "monthly_collection_max_month": int(high.month),
        "monthly_totals_match": not mismatches, "totals_mismatch_months": mismatches,
        "pearson_r_dong_month": pooled.loc["동-월 전체", "pearson_r"],
        "spearman_rho_dong_month": pooled.loc["동-월 전체", "spearman_rho"],
        "pearson_r_dong_mean": pooled.loc["행정동 평균", "pearson_r"],
        "pearson_r_within_dong": pooled.loc["동 내 월별 변동", "pearson_r"],
        "weekday_group_dong_counts": dict(zip(composition.weekday_group, composition.dong_count)),
        "reported_sites_values": sorted({int(v) for v in monthly.reported_sites.dropna()}),
        "reported_staff_values": sorted({int(v) for v in monthly.reported_staff.dropna()}),
        "plan_sites": plan_sites, "plan_staff": plan_staff,
        "inventory_rows": len(inventory), "inventory_dong_rows": int(inventory.label_type.eq("dong_label").sum()),
        "inventory_religious_rows": int(inventory.label_type.eq("religious_site_label").sum()),
        "inventory_label_issues": int(inventory.label_issue.ne("").sum()),
        "religious_plan_only": religious.loc[religious.status.eq("계획에만"), "facility"].tolist(),
        "religious_inventory_only": religious.loc[religious.status.eq("명부에만"), "facility"].tolist(),
        "table_scope_labels": {str(m): label for m, label in sorted(headers.items())},
        "missing_month_plan_closure": _missing_closure(closures),
        "per_site_scope_confirmed": confirmed, "per_site_metric_presented": confirmed,
        "per_site_reasons": reasons, "budget_main_total_krw": budget_total,
        "annual_years": [int(y) for y in annual.year],
        "session_metric_presented": False, "august_interpolated": False, "geocoded": False,
        "household_join_eligible": False, "final_recovery_identified": False, "same_cohort_gif_available": False,
        "causal_effect_estimated": False, "cross_case_ranking": False,
        "measurement_stage": "사업 거점 수거 C(일부 채널, kg)·보고 참여인원",
        "disclosure_marks": dict(zip(manifest.source_id, manifest.access_mark, strict=True)),
        "public_release": False,
    }
    readme = _readme_claims(directory, summary, budget)
    tables = {
        "monthly_series": series,
        "dong_month_panel": panel,
        "dong_summary": _dong_summary(panel),
        "monthly_dong_dispersion": _monthly_dispersion(panel),
        "association": association,
        "weekday_comparison": weekday,
        "weekday_composition": composition,
        "annual_scope": _annual_scope(annual, summary),
        "site_staff_counts": _site_staff_counts(plan, schedule, monthly, inventory, staff, plan_source),
        "religious_sites": religious,
        "per_site_scope": scope,
        "per_site_reference": per_site,
        "site_inventory": inventory,
        "site_counts": counts,
        "operating_plan": plan,
        "operating_schedule": schedule,
        "staff": staff,
        "budget": budget,
        "closure_events": closures,
        "legal_basis": legal,
        "annual_history": annual,
        "monthly_results": monthly,
        "sum_audit": audit,
        "weekday_aggregates": weekday_aggregates,
        "source_documents": manifest.assign(sha256_verified=True),
    }
    crosscheck = pd.DataFrame(check.rows)
    checks.append(("전사값 원문 텍스트 대조", f"{len(FILES)}개 CSV·원문 목록", "불일치 0건",
                   "; ".join(f"{key} {value}건" for key, value in crosscheck.status.value_counts().items())))
    checks.append(("README 진술 대조", "README.md", "일치" if readme.found.all() else
                   f"불일치 {int((~readme.found).sum())}건(자료 품질 표)", f"{len(readme)}개 진술"))
    summary.update({
        "crosscheck_status": {key: int(value) for key, value in crosscheck.status.value_counts().items()},
        "readme_claims_checked": len(readme), "readme_claims_matched": int(readme.found.sum()),
    })
    tables.update({
        "data_quality": _quality(tables, summary, extracts, plan_source, inventory_source, reasons, mismatches, readme),
        "evidence_levels": pd.DataFrame(EVIDENCE_LEVELS, columns=["item", "level", "basis", "limitation"]),
        "case_comparison": pd.DataFrame(CASE_COMPARISON, columns=["case", "reference_period", "measurement_stage",
                                                                  "unit", "population"])
                             .assign(comparison_rule="단위·모집단·측정 단계가 달라 순위·성과 비교 금지; 구조만 나란히 표시"),
        "readme_claims": readme,
        "validation_checks": pd.DataFrame(checks, columns=["rule", "target", "result", "detail"]),
        "source_crosscheck": crosscheck,
    })
    monthly_ids = manifest.loc[manifest.source_id.isin(observed.source_id)]
    monthly_source = (f"은평구 월별 결과보고 {len(monthly_ids)}건({monthly_ids.approval_date.min()}~"
                      f"{monthly_ids.approval_date.max()} 결재) 1쪽 표")
    figures = _figures(tables, summary, monthly_source)
    tables = {"key_metrics": _key_metrics(_plain(summary)), **tables}
    summary["case_paragraphs"] = _paragraphs(tables, summary)
    summary = _plain(summary)
    marks = manifest.access_mark.value_counts()
    source_title = (f"은평구 은평그린모아모아 원문 {len(manifest)}건("
                    + ", ".join(f"{mark} {count}건" for mark, count in marks.items()) + ")")
    inputs = (directory / "source_manifest.csv", *paths.values(), *(directory / f"{PREFIX}{name}.csv" for name in FILES),
              *((directory / "README.md",) if (directory / "README.md").is_file() else ()))
    digest = sha256("".join(manifest.sort_values("source_id").sha256).encode()).hexdigest()
    return EunpyeongCase(tuple(inputs), source_title, digest, extracts, tables, figures, summary)


def _correlation_reading(summary):
    """Describe how the three correlations order, without asserting a cause."""
    within, pooled, means = (summary[key] for key in ("pearson_r_within_dong", "pearson_r_dong_month",
                                                       "pearson_r_dong_mean"))
    if None in (within, pooled, means) or any(math.isnan(v) for v in (within, pooled, means)):
        return "상관계수 일부를 계산할 수 없습니다."
    if within > max(pooled, means):
        reading = ("동 안의 월별 동조가 동 간 연관보다 강합니다. 월별 운영일수·계절 같은 공통 요인이 두 값을 함께 움직였을 "
                   "가능성과 동마다 참여 1건당 수거량 수준이 달라 동 간 연관이 약해졌을 가능성은")
    elif within < min(pooled, means):
        reading = "동 간 연관이 동 안의 월별 동조보다 강합니다. 동 인구·운영 거점 규모 차이가 연관의 일부를 만들었을 가능성은"
    else:
        reading = "세 범위의 연관 크기가 엇갈립니다. 그 원인에 대한 설명은"
    return reading + " 동별 인구·운영회차 자료가 없어 가설로 둡니다."


def _missing_closure(closures):
    planned = closures.loc[closures.status.eq("plan") & closures.month.isin(MISSING_MONTHS)]
    if planned.empty:
        return None
    row = planned.iloc[0]
    return f"{row.scope} {row.start_date}~{row.end_date}({row.event})"


def _paragraphs(tables, summary):
    composition = tables["weekday_composition"].set_index("weekday_group")
    religious = tables["religious_sites"]
    labels = summary["table_scope_labels"]
    restricted = [int(m) for m, label in labels.items() if label == "기존거점 운영"]
    issues = tables["site_inventory"].loc[lambda t: t.label_issue.ne(""), "label_issue"].tolist()
    sites = "/".join(map(str, summary["reported_sites_values"]))
    scope = ("거점당 월 실적은 범위 확인 기준을 모두 충족해 참고 지표로만 제시했습니다." if summary["per_site_metric_presented"]
             else f"보고 거점은 매월 {sites}개로 기재됐지만 "
                  + (f"{_months(restricted)} 실적표 제목은 '기존거점 운영'이고 " if restricted else "")
                  + "보고 거점의 유형별 구성과 목·금 외 요일에 운영하는 거점 유형의 포함 여부가 확인되지 않아 "
                    "거점당 월 실적은 산출하지 않았습니다.")
    religious_note = ""
    if not religious.empty and not religious.status.eq("계획·명부 모두").all():
        religious_note = (" 운영계획 종교시설 참여목록과 명부의 종교시설 목록이 다릅니다(계획에만: "
                          f"{'·'.join(summary['religious_plan_only']) or '없음'}, 명부에만: "
                          f"{'·'.join(summary['religious_inventory_only']) or '없음'}).")
    return (
        f"은평구 은평그린모아모아 {YEAR}년 월별 결과보고 {summary['reported_month_count']}건은 "
        f"{summary['dong_count']}개 행정동의 목·금 요일 집단별 수거량(kg)과 보고 참여인원을 기록했습니다. "
        f"{_months(MISSING_MONTHS)} 결과보고는 없습니다. "
        + (f"운영계획은 {summary['missing_month_plan_closure']} 휴무를 계획했으며 다른 거점 유형의 운영 여부는 확인되지 않습니다. "
           if summary["missing_month_plan_closure"] else "결측 사유는 원문에 기재되지 않았습니다. ")
        + "제공월 합계는 수거 "
        f"{summary['collection_kg_total']:,}kg, 보고 참여 {summary['participation_total']:,}명이고 행정동 합계는 "
        + ("모든 제공월에서 공식 총계와 일치합니다." if summary["monthly_totals_match"] else "일부 월에서 공식 총계와 다릅니다."),
        f"월 수거량은 {summary['monthly_collection_min_month']}월 {summary['monthly_collection_min_kg']:,}kg부터 "
        f"{summary['monthly_collection_max_month']}월 {summary['monthly_collection_max_kg']:,}kg까지였고 참여 1건당 수거량은 "
        f"{summary['kg_per_participation_range'][0]:.2f}~{summary['kg_per_participation_range'][1]:.2f}kg/보고 참여입니다. "
        f"참여인원과 수거량의 Pearson 상관은 동-월 {summary['pearson_r_dong_month']:.2f}, 행정동 평균 "
        f"{summary['pearson_r_dong_mean']:.2f}, 동 평균을 뺀 동 내 월별 변동 {summary['pearson_r_within_dong']:.2f}입니다. "
        + _correlation_reading(summary) + " 목 집단(" + composition.loc["목", "dongs"] + ")과 금 집단("
        + composition.loc["금", "dongs"] + ")은 동 구성과 운영회차가 달라 요일 효과로 해석하지 않습니다.",
        scope + f" 계획 {summary['plan_sites']}개소, 보고 {sites}거점, 명부 {summary['inventory_rows']}행의 차이는 "
        "원인이 기재되지 않아 보정하지 않았습니다." + religious_note
        + (" 명부 표기 문제(" + "; ".join(issues) + ")는 원문 그대로 두고 자료 품질 표에 기록했습니다." if issues else ""),
        "2022~2023년 연간 실적은 방문인원 기준이고 기간·거점 범위가 2024년 제공월과 같다고 검증되지 않아 증감률을 "
        f"계산하지 않습니다. {BUDGET_NOTE} 운영회차 자료가 없어 회차당 실적을, 같은 코호트의 G·I·F가 없어 H/S 최종 "
        "회수율을 산출하지 않습니다.",
    )
