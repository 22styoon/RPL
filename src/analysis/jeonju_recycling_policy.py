"""Validate the local Jeonju policy bundle and derive descriptive case tables.

The four source documents carry a non-disclosure mark. This module therefore
holds only the file contract and generic checks: every document value is read at
run time from the Git-excluded bundle under ``data/raw/jeonju_recycling_policy``.
"""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from pathlib import Path, PurePosixPath
import re
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

import pandas as pd

from src.model import ROOT

from .common import AnalysisResult


CASE_ID = "jeonju_recycling_policy"
TITLE = "전주시 일몰 후 배출제·재활용품 요일별 배출제 정책 사례"
CATEGORY = "전주시 요일별 배출제"
CODE_SOURCE = "src/analysis/jeonju_recycling_policy.py"
MEASUREMENT_TYPE = "전주시 행정문서·설문 집계(비공개 표시 원문)"
DIRECTORY = Path("data/raw") / CASE_ID
REVIEW_FILE = Path("review/source_review.csv")

MANIFEST_SCHEMA = "source_id filename document_date document_number disclosure_mark sha256 redistribution"
REVIEW_SCHEMA = "review_id source_id locator evidence_type source_quote stated_value compare_with finding handling"
FILES = {
    "policy_timeline": "period event evidence_status source_id locator note",
    "waste_2023": "year category reported_mass_t frequency source_id locator",
    "policy_rules": "parameter before after status source_id locator note",
    "pilot_program": "dong operator start_date end_date combined_households status source_id locator",
    "promotion_budget": "category planned_krw level source_id locator",
    "enforcement_staff": "role planned_people schedule planned_budget_krw budget_type source_id locator",
    "survey_demographics": "dimension category count reported_percent denominator source_id locator note",
    "survey_awareness": "response reported_percent denominator count source_id locator",
    "survey_inconvenience": "response count reported_percent denominator source_id locator note",
    "survey_causes": "response count reported_percent denominator multiple_response source_id locator note",
    "survey_preferences": "response count reported_percent denominator multiple_response source_id locator",
    "operational_problems": "factor observation status source_id locator",
    "policy_revision": "parameter current proposed status source_id locator note",
    "dong_schedule": "dong first_day second_day first_materials second_materials source_id locator",
    "penalty_plan": "category first_krw second_krw third_or_more_krw legal_reference_as_reported source_id locator",
}
KEYS = {
    "policy_timeline": ("period", "event"),
    "waste_2023": ("year", "category"),
    "policy_rules": ("parameter", "source_id", "status"),
    "pilot_program": ("dong",),
    "promotion_budget": ("category",),
    "enforcement_staff": ("role",),
    "survey_demographics": ("dimension", "category"),
    "survey_awareness": ("response",),
    "survey_inconvenience": ("response",),
    "survey_causes": ("response",),
    "survey_preferences": ("response",),
    "operational_problems": ("factor",),
    "policy_revision": ("parameter",),
    "dong_schedule": ("dong",),
    "penalty_plan": ("category",),
}
EVIDENCE_TYPES = ("원문 텍스트", "산술 검토", "원문 부재", "그림 판독")
QUOTED_EVIDENCE = {"원문 텍스트", "산술 검토", "원문 부재"}
TIMELINE_STATUSES = {"문서상 기록", "계획", "시행 기록", "운영 기록", "관측", "보고", "제안"}
SCALE = ("매우 불편", "불편", "보통", "불편하지 않다", "전혀 불편하지 않다")
SCALE_GROUPS = {"불편 합계": SCALE[:2], "불편하지 않음 합계": SCALE[3:]}
WEEKDAYS = "월화수목금토일"
BUDGET_LEVELS = ("소계", "세부", "총계")
PROBLEM_LAYERS = {
    "시민": ("시민 부담", "시민 배출 실천"),
    "수거 일정": ("수거·선별 병목", "수거 일정 이행"),
    "직영권역": ("수거·선별 병목", "수거 운영"),
    "대행권역": ("수거·선별 병목", "수거 운영"),
    "수집운반": ("수거·선별 병목", "수집·운반"),
    "하차": ("수거·선별 병목", "선별장 반입"),
    "원가산정": ("제도·계약 설계", "원가·과업 설계"),
}
CAUSE_LAYERS = (
    ("횟수", "배출 기회(수거 일정과 연동)"),
    ("숙지", "규칙 복잡성(품목·요일)"),
    ("보관", "가정 내 보관"),
    ("장소", "배출 장소·용기"),
)
COMPARABLE_VALUES = ("dong_schedule_count", "survey_respondents")
EXPORT_STAMP = re.compile(r"^\s*저장\s*:")
ISSUE_NOTE = re.compile(r"미확인|미검증|오기|표기|판독|중복 합산|구분|계획은|별도|복수응답")
PAGE = re.compile(r"(\d+)(?:\s*~\s*(\d+))?\s*쪽")
PERIOD = re.compile(r"(\d{4}-\d{2}(?:-\d{2})?)(?:(~)(\d{4}-\d{2}(?:-\d{2})?)?)?")

JOIN_NOTE = (
    "전주시 자료는 정책 계획·시행 기록·설문 응답·운영 진단으로, 수거량·선별량·최종 재생원료 실적이 없습니다. "
    "시군구 연간 생활폐기물 성과와의 엄격 결합, 최종 회수율 H/S, 정책 인과효과는 산출하지 않으며 "
    "2023년 배출량은 시행 이전 값입니다."
)
SURVEY_LIMITS = (
    "온라인과 상가 방문을 포함한 조사로 비확률 표집 가능성이 있어 전체 시민 대표성을 추정하지 않습니다.",
    "문항별 집계만 있어 개인별 인지-불편 교차관계를 추정하지 않습니다.",
)
PLAN_LIMIT = "계획 문서의 예산·인력이며 집행 실적이 아닙니다."


@dataclass(frozen=True)
class JeonjuCase:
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
        raise ValueError(f"전주시 정책 사례: {message}")


def _read_csv(path, schema, label):
    _require(path.is_file(), f"{label} 누락")
    try:
        frame = pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeError) as exc:
        raise ValueError(f"전주시 정책 사례: {label} CSV 해석 오류") from exc
    _require(list(frame.columns) == schema.split(), f"{label} 열 구성이 계약과 다릅니다.")
    _require(not frame.empty, f"{label}에 관측 행이 없습니다.")
    return frame.apply(lambda column: column.str.strip()).astype(object)


def _unique(frame, keys, label):
    _require(not frame.duplicated(list(keys), keep=False).any(), f"{label} 고유 키 중복: {', '.join(keys)}")


def _integer(value, label, *, blank=False):
    text = str(value).strip()
    if blank and text == "":
        return None
    _require(re.fullmatch(r"[0-9]{1,13}", text) is not None, f"{label}: 정수 값이 아닙니다({text!r}).")
    return int(text)


def _percent(text, label, *, blank=False):
    text = str(text).strip()
    if blank and text == "":
        return None
    _require(re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,2})?", text) is not None, f"{label}: 비율 형식 오류({text!r}).")
    number = float(text)
    _require(0 <= number <= 100, f"{label}: 0~100% 범위를 벗어났습니다.")
    return number


def _rounding_matches(count, denominator, reported_text):
    decimals = len(reported_text.split(".")[1]) if "." in reported_text else 0
    return abs(100 * count / denominator - float(reported_text)) <= 0.5 * 10 ** -decimals + 1e-9


def _compact(text):
    return re.sub(r"\s+", "", str(text))


def _spaced(text):
    return re.sub(r"\s+", " ", str(text))


def _boolean(value, label):
    _require(value in ("True", "False"), f"{label}: True/False 값이어야 합니다.")
    return value == "True"


# ---------------------------------------------------------------------------
# Source documents


def _read_manifest(directory, checks):
    manifest = _read_csv(directory / "source_manifest.csv", MANIFEST_SCHEMA, "source_manifest.csv")
    _unique(manifest, ("source_id",), "source_manifest.csv")
    paths = {}
    for row in manifest.itertuples(index=False):
        relative = PurePosixPath(row.filename)
        _require(not relative.is_absolute() and ".." not in relative.parts and relative.parts[:1] == ("sources",),
                 f"{row.source_id} 원문 경로는 sources/ 아래 상대경로여야 합니다.")
        path = directory.joinpath(*relative.parts)
        _require(path.is_file(), f"{row.source_id} 원문 파일 누락")
        _require(path.suffix.lower() in (".pdf", ".hwpx"), f"{row.source_id} 원문은 PDF 또는 HWPX여야 합니다.")
        _require(re.fullmatch(r"[0-9a-f]{64}", row.sha256) is not None, f"{row.source_id} SHA-256 형식 오류")
        _require(sha256(path.read_bytes()).hexdigest() == row.sha256, f"{row.source_id} 원문 SHA-256 불일치")
        _require(bool(row.disclosure_mark), f"{row.source_id} 공개 여부 표시 누락")
        _require("로컬 전용" in row.redistribution, f"{row.source_id} 배포 범위는 '로컬 전용'이어야 합니다.")
        if row.document_date:
            try:
                date.fromisoformat(row.document_date)
            except ValueError as exc:
                raise ValueError(f"전주시 정책 사례: {row.source_id} 문서일자 형식 오류") from exc
        paths[row.source_id] = path
        checks.append(("원문 SHA-256", row.source_id, "일치", row.sha256))
    return manifest, paths


def _pdf_pages(path, source_id):
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        pages = [page.extract_text() or "" for page in PdfReader(path).pages]
    except (PdfReadError, OSError, ValueError, KeyError) as exc:
        raise ValueError(f"전주시 정책 사례: {source_id} PDF를 읽을 수 없습니다.") from exc
    return {number: strip_export_stamp(text) for number, text in enumerate(pages, 1)}


def strip_export_stamp(text):
    """Drop the per-page document-system save stamp, which names a staff member; it is never retained."""
    return "\n".join(line for line in str(text).splitlines() if not EXPORT_STAMP.match(line))


def _hwpx_text(path, source_id):
    texts = []
    try:
        with ZipFile(path) as archive:
            members = sorted(
                (item for item in archive.infolist() if re.fullmatch(r"Contents/section[0-9]+\.xml", item.filename)),
                key=lambda item: int(re.search(r"([0-9]+)\.xml$", item.filename)[1]),
            )
            _require(bool(members), f"{source_id} HWPX 본문 XML 누락")
            for member in members:
                _require(member.file_size <= 20_000_000, f"{source_id} HWPX 본문 크기 초과")
                document = ET.fromstring(archive.read(member))
                texts.extend("".join(node.itertext()) for node in document.iter()
                             if node.tag.rsplit("}", 1)[-1] == "t")
    except (BadZipFile, ET.ParseError, KeyError) as exc:
        raise ValueError(f"전주시 정책 사례: {source_id} HWPX를 읽을 수 없습니다.") from exc
    return {0: "\n".join(texts)}


def source_texts(paths):
    """Return page-keyed text; HWPX is a single key 0 because it has no fixed pages."""
    return {source_id: _pdf_pages(path, source_id) if path.suffix.lower() == ".pdf" else _hwpx_text(path, source_id)
            for source_id, path in paths.items()}


def _locator_text(texts, source_id, locator):
    _require(source_id in texts, f"원문 목록에 없는 source_id: {source_id}")
    pages = texts[source_id]
    match = PAGE.search(locator)
    if match and 0 not in pages:
        first, last = int(match[1]), int(match[2] or match[1])
        _require(1 <= first <= last <= max(pages), f"{source_id} {locator}: 원문 쪽 범위를 벗어났습니다.")
        return "\n".join(pages[number] for number in range(first, last + 1))
    return "\n".join(pages.values())


class _Crosscheck:
    """Record how each transcribed value was compared with the source text."""

    def __init__(self, texts):
        self.texts = texts
        self.rows = []

    def _add(self, table, key, field, value, row, method, status):
        self.rows.append({"table": table, "key": key, "field": field, "value": str(value),
                          "source_id": row["source_id"], "locator": row["locator"],
                          "method": method, "status": status})

    def token(self, table, key, field, value, row, tokens, *, spaced=False, note=""):
        text = _locator_text(self.texts, row["source_id"], row["locator"])
        haystack = _spaced(text) if spaced else _compact(text)
        found = any((token if spaced else _compact(token)) in haystack for token in tokens)
        if not found:
            _require(bool(note), f"{table} {key} {field}={value}: 원문 {row['source_id']} {row['locator']}에서 값을 "
                                 "확인하지 못했습니다. 오류를 고치거나 주석을 기록하세요.")
        self._add(table, key, field, value, row, "값 토큰 대조",
                  "원문 텍스트 일치" if found else "원문 불일치 · 주석 처리")

    def survey(self, table, key, field, value, row, tokens):
        text = _compact(_locator_text(self.texts, row["source_id"], row["locator"]))
        found = any(_compact(token) in text for token in tokens)
        self._add(table, key, field, value, row, "본문 수치 대조(같은 쪽)",
                  "본문 수치 확인" if found else "그림 수치 · 수동 판독")

    def narrative(self, table, key, row):
        self._add(table, key, "서술", "", row, "출처 위치 기록", "서술 요약 · 원문 위치 기록")


# ---------------------------------------------------------------------------
# Validation of each extract


def _read_extracts(directory, source_ids):
    extracts = {}
    for name, schema in FILES.items():
        frame = _read_csv(directory / f"jeonju_{name}.csv", schema, f"jeonju_{name}.csv")
        _unique(frame, KEYS[name], f"jeonju_{name}.csv")
        unknown = sorted(set(frame.source_id) - set(source_ids))
        _require(not unknown, f"jeonju_{name}.csv에 원문 목록에 없는 source_id: {', '.join(unknown)}")
        _require(frame.locator.ne("").all(), f"jeonju_{name}.csv 원문 위치 누락")
        extracts[name] = frame
    return extracts


def _month_end(year, month):
    return date(year, month, monthrange(year, month)[1])


def _period(text):
    if text == "":
        return None, None, "시점 미기재"
    match = PERIOD.fullmatch(text)
    _require(match is not None, f"정책 시간선 시점 형식 오류: {text!r}")

    def parse(value, *, end=False):
        parts = [int(part) for part in value.split("-")]
        if len(parts) == 3:
            return date(*parts)
        return _month_end(*parts) if end else date(parts[0], parts[1], 1)

    start = parse(match[1])
    if match[2] and match[3]:
        end = parse(match[3], end=True)
        _require(end >= start, f"정책 시간선 기간 역전: {text}")
        return start, end, "기간"
    if match[2]:
        return start, None, "개시 이후"
    return start, (start if len(match[1]) == 10 else parse(match[1], end=True)), (
        "일자" if len(match[1]) == 10 else "월")


def _timeline(frame, check):
    rows = []
    for order, row in enumerate(frame.to_dict("records")):
        _require(row["evidence_status"] in TIMELINE_STATUSES, f"정책 시간선 근거 성격 미정의: {row['evidence_status']}")
        start, end, kind = _period(row["period"])
        rows.append({**row, "start": start, "end": end, "period_type": kind, "source_order": order})
        check.narrative("policy_timeline", row["event"], row)
    table = pd.DataFrame(rows)
    table["sort_date"] = pd.to_datetime(table.start)
    return table.sort_values(["sort_date", "source_order"], na_position="last").drop(columns="sort_date").reset_index(drop=True)


def _waste(frame, check, launch):
    table = frame.copy()
    table["reported_mass_t"] = [_integer(v, "2023 배출량 reported_mass_t") for v in table.reported_mass_t]
    years = {_integer(v, "배출량 연도") for v in table.year}
    _require(len(years) == 1, "배출량 표는 한 기준연도여야 합니다.")
    year = years.pop()
    table["year"] = year
    total = int(table.reported_mass_t.sum())
    table["share_of_reported_pct"] = 100 * table.reported_mass_t / total
    table["before_policy"] = launch is not None and year < launch.year
    for row in frame.to_dict("records"):
        check.token("waste_2023", row["category"], "reported_mass_t", row["reported_mass_t"], row,
                    [f"{int(row['reported_mass_t']):,}"])
    return table, total, year


def _rules(frame, check):
    for row in frame.to_dict("records"):
        _require(bool(row["after"]) and bool(row["status"]), f"시행 규칙 {row['parameter']} 값·상태 누락")
        number = re.fullmatch(r"(?:약\s*)?([0-9]+)", row["after"])
        if number:
            check.token("policy_rules", row["parameter"], "after", row["after"], row,
                        [f"{int(number[1]):,}"], note=row["note"])
        else:
            check.narrative("policy_rules", f"{row['parameter']} · {row['status']}", row)
    return frame.copy()


def _pilot(frame, schedule, check):
    table = frame.copy()
    totals = table.dong.str.fullmatch(r"[0-9]+개 동 합계")
    _require(int(totals.sum()) <= 1, "시범운영 합계 행은 하나여야 합니다.")
    members = table.loc[~totals]
    for row in table.to_dict("records"):
        start, end = (date.fromisoformat(row[field]) for field in ("start_date", "end_date"))
        _require(end >= start, f"시범운영 기간 역전: {row['dong']}")
        _require(row["status"].startswith("계획"), "시범운영 행은 계획으로 표시해야 합니다.")
    table["combined_households"] = pd.array(
        [_integer(v, "시범운영 세대 수", blank=True) for v in table.combined_households], dtype="Int64")
    unknown = sorted(set(members.dong) - set(schedule.dong))
    _require(not unknown, f"시범운영 동이 동별 배출 요일표에 없습니다: {', '.join(unknown)}")
    if totals.any():
        total = table.loc[totals].iloc[0]
        _require(int(re.match(r"([0-9]+)", total.dong)[1]) == len(members), "시범운영 합계 행의 동 수가 명단과 다릅니다.")
        _require(pd.notna(total.combined_households), "시범운영 합계 세대 수 누락")
        check.token("pilot_program", total.dong, "combined_households", int(total.combined_households),
                    total.to_dict(), [f"{int(total.combined_households):,}세대"])
    for row in members.to_dict("records"):
        check.token("pilot_program", row["dong"], "dong", row["dong"], row, [row["dong"]])
        if row["operator"]:
            check.token("pilot_program", row["dong"], "operator", row["operator"], row, [row["operator"]])
    return table


def _budget(frame, check):
    table = frame.copy()
    _require(table.level.isin(BUDGET_LEVELS).all(), "홍보 예산 수준은 소계·세부·총계여야 합니다.")
    _require(int(table.level.eq("총계").sum()) == 1, "홍보 예산 총계 행은 하나여야 합니다.")
    table["planned_krw"] = [_integer(v, "홍보 계획 예산") for v in table.planned_krw]
    parents, parent = [], None
    for row in table.itertuples(index=False):
        if row.level == "소계":
            parent = row.category
        elif row.level == "세부":
            _require(parent is not None, f"세부 예산 {row.category}의 상위 소계가 없습니다.")
        parents.append(parent if row.level == "세부" else (row.category if row.level == "소계" else None))
    table["parent"] = parents
    subtotals = table.loc[table.level.eq("소계")]
    for name, amount in subtotals.set_index("category").planned_krw.items():
        details = table.loc[table.level.eq("세부") & table.parent.eq(name), "planned_krw"]
        if not details.empty:
            _require(int(details.sum()) == amount, f"홍보 예산 {name} 세부 합계와 소계가 다릅니다.")
    total = int(table.loc[table.level.eq("총계"), "planned_krw"].iloc[0])
    _require(int(subtotals.planned_krw.sum()) == total, "홍보 예산 소계 합과 총계가 다릅니다.")
    table["share_of_total_pct"] = 100 * table.planned_krw / total
    table["budget_status"] = "계획(집행 미확인)"
    for row in frame.to_dict("records"):
        amount = int(row["planned_krw"])
        _require(amount % 1000 == 0, f"홍보 예산 {row['category']}는 원문 천원 단위와 맞지 않습니다.")
        check.token("promotion_budget", row["category"], "planned_krw", amount, row, [f"{amount // 1000:,}천원"])
    return table, total


def _staff(frame, check):
    table = frame.copy()
    table["planned_people"] = [_integer(v, "계도 인력 planned_people") for v in table.planned_people]
    table["planned_budget_krw"] = pd.array(
        [_integer(v, "계도 인력 예산", blank=True) for v in table.planned_budget_krw], dtype="Int64")
    for row in frame.to_dict("records"):
        _require(bool(row["planned_budget_krw"]) == bool(row["budget_type"]), f"{row['role']} 예산과 예산 유형 표시 불일치")
        check.token("enforcement_staff", row["role"], "planned_people", row["planned_people"], row,
                    [f"{int(row['planned_people'])}명"])
        if row["planned_budget_krw"]:
            amount = int(row["planned_budget_krw"])
            tokens = [f"{amount:,}원"] + ([f"{amount // 1_000_000}백만원"] if amount % 1_000_000 == 0 else [])
            check.token("enforcement_staff", row["role"], "planned_budget_krw", amount, row, tokens)
    table["status"] = "계획(집행 미확인)"
    return table


def _penalty(frame, check):
    table = frame.copy()
    fields = ("first_krw", "second_krw", "third_or_more_krw")
    for field in fields:
        table[field] = [_integer(v, f"과태료 {field}") for v in table[field]]
    for row in table.to_dict("records"):
        values = [row[field] for field in fields]
        _require(values == sorted(values), f"과태료 {row['category']}: 위반 횟수에 따라 감소합니다.")
        _require(bool(row["legal_reference_as_reported"]), "과태료 근거 원문 표기 누락")
        tokens = [" ".join(str(v // 10_000) for v in values)] if all(v % 10_000 == 0 for v in values) else []
        check.token("penalty_plan", row["category"], "first/second/third", "/".join(map(str, values)),
                    row, tokens + [" ".join(f"{v:,}" for v in values)], spaced=True)
    table["status"] = "계획 문서의 부과 기준(부과 실적 미확인)"
    return table


def _schedule(frame, check):
    table = frame.copy()
    for row in table.to_dict("records"):
        _require(row["first_day"] in WEEKDAYS and row["second_day"] in WEEKDAYS and row["first_day"] != row["second_day"],
                 f"{row['dong']} 배출 요일 형식 오류")
        _require(bool(row["first_materials"]) and bool(row["second_materials"]), f"{row['dong']} 배출 품목 누락")
        check.token("dong_schedule", row["dong"], "dong", row["dong"], row, [row["dong"]])
    table["day_pair"] = table.first_day + "·" + table.second_day
    materials = table.groupby("day_pair")[["first_materials", "second_materials"]].nunique()
    _require(materials.le(1).all(axis=None), "같은 배출 요일 조합 안에서 품목 구성이 다릅니다.")
    summary = (table.groupby("day_pair", sort=False)
               .agg(dong_count=("dong", "size"), first_materials=("first_materials", "first"),
                    second_materials=("second_materials", "first"), source_id=("source_id", "first"),
                    locator=("locator", "first"))
               .reset_index())
    return table, summary


def _survey(frame, name, *, require_counts, multiple=None):
    table = frame.copy()
    reported_text = table.reported_percent.tolist()
    table["denominator"] = [_integer(v, f"{name} 분모") for v in table.denominator]
    table["count"] = pd.array([_integer(v, f"{name} 응답 수", blank=not require_counts) for v in table["count"]],
                              dtype="Int64")
    table["reported_percent"] = [_percent(v, f"{name} 보고 비율") for v in reported_text]
    _require(table.denominator.nunique() == 1 or name == "survey_demographics", f"{name} 문항 안에서 분모가 다릅니다.")
    _require(table.denominator.gt(0).all(), f"{name} 분모는 양수여야 합니다.")
    for row, text in zip(table.itertuples(index=False), reported_text, strict=True):
        if pd.notna(row.count):
            _require(row.count <= row.denominator, f"{name} {row[0]}: 응답 수가 분모보다 큽니다.")
            _require(_rounding_matches(int(row.count), row.denominator, text),
                     f"{name} {row[0]}: 응답 수/분모 비율이 보고 비율 {text}%와 다릅니다.")
    table["recomputed_percent"] = [100 * int(c) / d if pd.notna(c) else float("nan")
                                   for c, d in zip(table["count"], table.denominator, strict=True)]
    table["difference_pp"] = table.reported_percent - table.recomputed_percent
    if multiple is not None:
        flags = [_boolean(v, f"{name} multiple_response") for v in frame.multiple_response]
        _require(all(flag == multiple for flag in flags), f"{name} 복수응답 표시가 문항 정의와 다릅니다.")
        table["multiple_response"] = flags
    return table


def _survey_tokens(row, *, count=False):
    text = row["count"] if count else row["reported_percent"]
    if count:
        return [f"{int(text):,}명", f"{int(text):,}개"]
    value = float(text)
    return [f"{text}%", f"{value:g}%", f"({text})", f"({value:g}%)"]


def _check_survey_text(check, name, frame, label_field):
    for row in frame.to_dict("records"):
        key = row[label_field] if label_field != "dimension" else f"{row['dimension']} {row['category']}"
        check.survey(name, key, "reported_percent", row["reported_percent"], row, _survey_tokens(row))
        if row.get("count"):
            check.survey(name, key, "count", row["count"], row, _survey_tokens(row, count=True))


def _validate_survey(extracts, check, checks):
    awareness = _survey(extracts["survey_awareness"], "survey_awareness", require_counts=False)
    inconvenience = _survey(extracts["survey_inconvenience"], "survey_inconvenience", require_counts=True)
    causes = _survey(extracts["survey_causes"], "survey_causes", require_counts=True, multiple=True)
    preferences = _survey(extracts["survey_preferences"], "survey_preferences", require_counts=True, multiple=True)
    demographics = _survey(extracts["survey_demographics"], "survey_demographics", require_counts=False)
    total = int(awareness.denominator.iloc[0])
    for name, table in (("survey_inconvenience", inconvenience), ("survey_preferences", preferences),
                        ("survey_demographics", demographics)):
        _require(table.denominator.eq(total).all(), f"{name} 분모가 설문 응답자 수와 다릅니다.")
    _require(int(causes.denominator.iloc[0]) <= total, "불편 원인 문항 분모가 전체 응답자보다 큽니다.")
    _require(abs(awareness.reported_percent.sum() - 100) <= 0.1 + 1e-9, "인지 문항 비율 합계가 100%가 아닙니다.")
    checks.append(("인지 문항 비율 합계", "survey_awareness", "일치", f"{awareness.reported_percent.sum():.1f}%"))

    components = inconvenience.loc[inconvenience.response.isin(SCALE)]
    _require(components.response.tolist() == list(SCALE), "불편 정도 5점 척도 응답 구성·순서가 다릅니다.")
    extra = sorted(set(inconvenience.response) - set(SCALE) - set(SCALE_GROUPS))
    _require(not extra, f"불편 정도 표에 정의되지 않은 행: {', '.join(extra)}")
    _require(int(components["count"].sum()) == total, "불편 정도 5개 응답 합계가 분모와 다릅니다.")
    checks.append(("불편 정도 5개 응답 합계 = 분모", "survey_inconvenience", "일치", f"{total:,}명"))
    counts = components.set_index("response")["count"]
    for group, members in SCALE_GROUPS.items():
        rows = inconvenience.loc[inconvenience.response.eq(group)]
        if not rows.empty:
            _require(int(rows["count"].iloc[0]) == int(counts[list(members)].sum()),
                     f"{group} 행이 구성 응답의 합과 다릅니다.")
            checks.append((f"{group} = {'+'.join(members)}", "survey_inconvenience", "일치",
                           f"{int(rows['count'].iloc[0]):,}명(합산 대상 아님)"))
    inconvenience["row_type"] = ["척도 응답" if r in SCALE else "본문 집계 · 중복 합산 금지" for r in inconvenience.response]

    for dimension, part in demographics.groupby("dimension", sort=False):
        multiple = part.note.str.contains("복수응답").any()
        if part["count"].notna().all():
            _require(int(part["count"].sum()) == total or multiple, f"응답자 {dimension} 응답 수 합계가 분모와 다릅니다.")
        share = part.reported_percent.sum()
        _require(multiple or abs(share - 100) <= 0.1 * len(part) + 1e-9, f"응답자 {dimension} 비율 합계가 100%와 다릅니다.")
        checks.append((f"응답자 {dimension} 비율 합계", "survey_demographics", "복수응답 · 정규화 안 함" if multiple
                       else "반올림 범위 일치", f"{share:.1f}%"))
    demographics["multiple_response"] = demographics.note.str.contains("복수응답")
    for name, table in (("survey_causes", causes), ("survey_preferences", preferences)):
        checks.append((f"{name} 선택 비율 합계", name, "복수응답 · 100% 정규화 안 함",
                       f"{table.reported_percent.sum():.1f}% (분모 {int(table.denominator.iloc[0]):,}명)"))
    causes["label_verified"] = ~causes.response.str.contains("미확인")
    causes["burden_layer"] = [next((layer for word, layer in CAUSE_LAYERS if word in response), "기타·판독 제한")
                              for response in causes.response]

    _check_survey_text(check, "survey_awareness", extracts["survey_awareness"], "response")
    _check_survey_text(check, "survey_inconvenience", extracts["survey_inconvenience"], "response")
    _check_survey_text(check, "survey_causes", extracts["survey_causes"], "response")
    _check_survey_text(check, "survey_preferences", extracts["survey_preferences"], "response")
    _check_survey_text(check, "survey_demographics", extracts["survey_demographics"], "dimension")
    return {"survey_awareness": awareness, "survey_inconvenience": inconvenience, "survey_causes": causes,
            "survey_preferences": preferences, "survey_demographics": demographics}, total


def _problems(frame, check):
    table = frame.copy()
    table["burden_side"] = [PROBLEM_LAYERS.get(f, ("미분류", "미분류"))[0] for f in table.factor]
    table["system_layer"] = [PROBLEM_LAYERS.get(f, ("미분류", "미분류"))[1] for f in table.factor]
    for row in frame.to_dict("records"):
        check.narrative("operational_problems", row["factor"], row)
    return table


def _revision(frame, check):
    table = frame.copy()
    _require(table.status.str.contains("시행 미확인").all(), "개선안은 시행 미확인으로 표시해야 합니다.")
    guards = []
    for row in table.to_dict("records"):
        check.narrative("policy_revision", row["parameter"], row)
        if "품목" in row["parameter"]:
            guards.append("요일별 품목 제한 완화 제안이며 혼합봉투 허용이 아님(허용 여부 미확인)")
        elif "횟수" in row["parameter"]:
            guards.append("배출 안내 횟수 변경안이며 실제 수거 횟수 실적이 아님")
        else:
            guards.append("제안 단계; 시행·집행 미확인")
    table["interpretation_guard"] = guards
    return table


def _review(directory, texts, source_ids, computed, checks):
    path = directory / REVIEW_FILE
    if not path.is_file():
        return pd.DataFrame(columns=[*REVIEW_SCHEMA.split(), "quote_status", "computed_value", "difference"])
    frame = _read_csv(path, REVIEW_SCHEMA, REVIEW_FILE.as_posix())
    _unique(frame, ("review_id",), REVIEW_FILE.as_posix())
    rows = []
    for row in frame.to_dict("records"):
        label = f"검토 원장 {row['review_id']}"
        _require(row["source_id"] in source_ids, f"{label}: 원문 목록에 없는 source_id")
        _require(row["evidence_type"] in EVIDENCE_TYPES, f"{label}: 근거 유형 미정의")
        _require(bool(row["finding"]) and bool(row["handling"]), f"{label}: 판단과 처리 기록 누락")
        if row["evidence_type"] in QUOTED_EVIDENCE:
            _require(bool(row["source_quote"]), f"{label}: 원문 인용 누락")
        status = "그림 판독 · 수동 검토"
        if row["source_quote"]:
            found = _compact(row["source_quote"]) in _compact(_locator_text(texts, row["source_id"], row["locator"]))
            _require(found, f"{label}: 인용문을 원문 {row['source_id']} {row['locator']}에서 찾지 못했습니다.")
            status = "원문 인용 일치"
        computed_value, difference = None, None
        if row["compare_with"]:
            _require(row["compare_with"] in COMPARABLE_VALUES, f"{label}: 비교 대상 미정의")
            stated = _integer(row["stated_value"], f"{label} stated_value")
            computed_value = computed[row["compare_with"]]
            difference = stated - computed_value
        rows.append({**row, "quote_status": status, "computed_value": computed_value, "difference": difference})
    checks.append(("검토 원장 인용문 원문 대조", REVIEW_FILE.as_posix(), "일치",
                   f"{sum(r['quote_status'] == '원문 인용 일치' for r in rows)}건 인용 · "
                   f"{sum(r['quote_status'] != '원문 인용 일치' for r in rows)}건 그림 판독"))
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Derived tables


def _issues(extracts, review, survey, computed):
    rows = []
    for name, frame in extracts.items():
        for field in ("note", "status", "evidence_status"):
            if field not in frame:
                continue
            for row in frame.to_dict("records"):
                value = row[field]
                if ISSUE_NOTE.search(value) if field == "note" else "미확인" in value:
                    keys = KEYS[name][:1] if name == "survey_demographics" else KEYS[name]
                    subject = " ".join(row[key] for key in keys if row[key])
                    rows.append({"origin": "전사 CSV 주석", "category": "주석" if field == "note" else "미확인",
                                 "subject": f"{name} · {subject}", "source_id": row["source_id"],
                                 "locator": row["locator"], "description": value, "handling": "원문 표기 보존"})
    stated = review.loc[review.compare_with.eq("dong_schedule_count")] if not review.empty else review
    differs = stated.loc[stated.difference.fillna(0).ne(0)] if not stated.empty else stated
    if not differs.empty:
        values = sorted({int(v) for v in differs.stated_value})
        rows.append({"origin": "자동 대조", "category": "동 명단",
                     "subject": "동별 배출 요일표 행 수 vs 원문 동 수 전제",
                     "source_id": "·".join(sorted(set(differs.source_id))), "locator": "·".join(differs.review_id),
                     "description": f"동별 표 {computed['dong_schedule_count']}개 명칭, 계획·예산 문서는 "
                                    f"{'·'.join(map(str, values))}개 동을 전제",
                     "handling": "누락 동을 임의 보완하지 않음; 동별 비교는 명단 범위로 한정"})
    causes = survey["survey_causes"]
    inconvenient = survey["survey_inconvenience"].set_index("response")["count"]
    cause_n = int(causes.denominator.iloc[0])
    inconvenient_n = int(inconvenient[list(SCALE_GROUPS["불편 합계"])].sum())
    if cause_n > inconvenient_n:
        rows.append({"origin": "자동 대조", "category": "문항 분모",
                     "subject": "불편 원인 문항 응답자 vs 불편 응답자",
                     "source_id": causes.source_id.iloc[0], "locator": causes.locator.iloc[0],
                     "description": f"원인 문항 응답 {cause_n:,}명이 불편(매우 불편·불편) {inconvenient_n:,}명보다 많음",
                     "handling": "원인 비율을 불편 응답자 내부 분포로 해석하지 않음; 문항 분모 그대로 표기"})
    for name in ("survey_causes", "survey_preferences"):
        share = survey[name].reported_percent.sum()
        if share > 100:
            rows.append({"origin": "자동 대조", "category": "복수응답", "subject": name,
                         "source_id": survey[name].source_id.iloc[0], "locator": survey[name].locator.iloc[0],
                         "description": f"선택 비율 합계 {share:.1f}%", "handling": "100%로 정규화하지 않음"})
    for row in review.to_dict("records"):
        rows.append({"origin": "검토 원장", "category": row["evidence_type"], "subject": row["review_id"],
                     "source_id": row["source_id"], "locator": row["locator"],
                     "description": row["finding"], "handling": row["handling"]})
    table = pd.DataFrame(rows, columns=["origin", "category", "subject", "source_id", "locator", "description", "handling"])
    return table.drop_duplicates(["origin", "subject", "description"]).reset_index(drop=True)


def _rule_value(rules, parameter):
    values = rules.loc[rules.parameter.eq(parameter), "after"]
    return values.iloc[0] if not values.empty else "미기재"


def _municipal_comparison(tables, summary):
    rules, staff = tables["policy_rules"], tables["enforcement_staff"]
    pairs = " / ".join(f"{r.day_pair}({r.dong_count}개 동)" for r in tables["dong_schedule_summary"].itertuples())
    people = ", ".join(f"{r.role} {r.planned_people:,}명" for r in staff.itertuples())
    columns = ["case", "reference_period", "instrument", "citizen_task", "system_side", "staffing",
               "measurement_stage", "unit", "comparison_rule"]
    rule = "단위·기간·측정 단계가 달라 성과 수치 비교 금지; 운영 구조만 비교"
    return pd.DataFrame([
        ("구로구", "2022~2024년 행정자료", "혼합 재활용품 수거 후 공공 선별", "혼합 재활용품 배출(배출 규칙 원표 미확인)",
         "선별시설 투입·회수·잔재 흐름", "기존 원표에서 미확인", "시설 수거·선별 처리 흐름", "t", rule),
        ("제주시", "수거 2022~2024년 / 운영 2026년 11월", "재활용도움센터 거점 분리배출",
         "운영시간 내 센터 방문·품목별 분리", "도우미 상주·3교대, 센터 단위 수거", "도우미 상주·3교대 기준",
         "센터 수거 C(질량)", "kg", rule),
        ("수원시", "2024년 / 시설 12월 기준", "자원순환역·에코스테이션 거점 배출함",
         "거점 배출함 이용·종량제봉투 사용", "일반 주거지역과 같은 수집·운반 차량", "개소당 오전·오후 각 1명 교대",
         "거점 수거 C(부피)", "L", rule),
        ("전주시", summary["policy_period"], "일몰 후 배출 시간제 + 동별 요일·품목 지정 배출",
         f"배출시간 {_rule_value(rules, '배출시간')}, {_rule_value(rules, '배출장소')}, 재활용 {pairs}",
         "직영·대행 권역 수거와 선별장 반입(운영 진단 문서)", f"계획: {people}",
         "정책 계획·설문 응답·운영 진단(수거·선별 실적 없음)", "원·명·% (질량·부피 실적 없음)", rule),
    ], columns=columns)


def _burden_table(tables):
    rows = []
    causes = tables["survey_causes"]
    for row in causes.loc[causes.label_verified & ~causes.response.str.contains(r"\(기타 표기\)|없음")].itertuples():
        rows.append(("시민 부담", row.burden_layer, row.response,
                     f"{row.reported_percent:g}% ({int(row.count):,}/{row.denominator:,}명, 복수응답)", "설문 응답(비확률 가능)"))
    for row in tables["operational_problems"].itertuples():
        rows.append((row.burden_side, row.system_layer, row.factor, row.observation, "문서상 운영 진단(수치 없음)"))
    return pd.DataFrame(rows, columns=["side", "layer", "item", "evidence", "evidence_type"])


def _socio_technical(tables, summary):
    rules, causes = tables["policy_rules"], tables["survey_causes"].set_index("response")
    problems = tables["operational_problems"].set_index("factor")
    staff = tables["enforcement_staff"]

    def cause(word):
        match = causes.loc[causes.index.str.contains(word) & causes.label_verified]
        row = match.iloc[0] if not match.empty else None
        return f"{match.index[0]} {row.reported_percent:g}%" if row is not None else "설문 항목 없음"

    def problem(*factors):
        found = [f"{f}: {problems.loc[f, 'observation']}" for f in factors if f in problems.index]
        return "; ".join(found) or "문서 기록 없음"

    return pd.DataFrame([
        ("규칙·제도", f"배출시간 {_rule_value(rules, '배출시간')}; 재활용 {_rule_value(rules, '재활용 배출')}; "
         f"과태료 기준 {len(tables['penalty_plan'])}개 범주(계획)", "계획·시행 기록", "제도 설계",
         "조례·법령 원문 미대조; 부과 실적 미확인"),
        ("배출 인프라·가정 공간", f"{_rule_value(rules, '배출장소')}; 용기 {_rule_value(rules, '재활용 용기')}; "
         f"{cause('보관')}; {cause('장소')}", "계획·설문", "시민 부담", "설문 비율은 문항 분모 기준"),
        ("시민 인지·실천", f"인지 {summary['awareness_pct']:g}%; 불편(1·2점) {summary['inconvenient_pct']:g}%; "
         f"{cause('숙지')}", "설문", "시민 부담", "인지와 불편은 별도 문항; 교차관계 미산출"),
        ("수거·운반 조직", problem("직영권역", "대행권역", "수집운반", "수거 일정"), "운영 진단",
         "수거·선별 병목", "권역별 실제 수거 요일표(참고1) 미제공 시 미확인"),
        ("선별·처리", problem("하차"), "운영 진단", "수거·선별 병목", "선별량·선별률 수치 없음"),
        ("계약·원가", problem("원가산정"), "운영 진단", "제도·계약 설계", "과업지시서 원문 미제공"),
        ("홍보·계도·단속", f"홍보 계획 {summary['promotion_budget_krw']:,}원; 계도 인력 계획 "
         + "·".join(f"{r.role} {r.planned_people:,}명" for r in staff.itertuples())
         + "(역할 중복 가능, 합산하지 않음); 계도기간 계획 변경",
         "계획", "제도 설계", PLAN_LIMIT),
        ("측정·피드백", f"설문 {summary['survey_respondents']:,}명(비확률 가능); 시범운영 실적·선별률 수치 미제공",
         "설문·보고", "측정 공백", "정책 전후 성과 비교 불가"),
    ], columns=["layer", "jeonju_evidence", "evidence_status", "side", "limitation"])


def _paragraphs(tables, summary):
    causes = tables["survey_causes"]
    top = causes.loc[causes.label_verified].nlargest(3, "count").response.tolist()
    bottlenecks = tables["operational_problems"]
    system = bottlenecks.loc[bottlenecks.burden_side.eq("수거·선별 병목")]
    layers = [layer if len(part) == 1 and part.factor.iloc[0] in layer.replace("·", "")
              else f"{layer}({'·'.join(part.factor)})" for layer, part in system.groupby("system_layer", sort=False)]
    return (
        f"전주시는 {summary['policy_launch']} 단독주택·상가를 대상으로 일몰 후 배출과 재활용품 요일별 배출을 시행한 "
        f"기록을 남겼습니다. 동별 표는 {summary['dong_schedule_count']}개 동을 "
        f"{', '.join(summary['day_pairs'])} 배출 조합으로 나누고 회차마다 품목을 지정합니다.",
        f"설문에서 불편 원인은 {', '.join(top)} 순으로 많이 선택됐습니다(복수응답, 분모 {summary['cause_denominator']:,}명). "
        f"개선 검토 문서는 {', '.join(layers)} 문제를 운영 진단으로 기록했습니다. 시민이 체감한 배출 기회 부족은 수거 일정과 "
        "선별장 반입 용량이라는 수거·선별 측 제약과 연결되어 있어 시민 부담만으로 해석하지 않습니다.",
        "홍보 예산과 계도·단속 인력은 계획이며 집행 실적이 아닙니다. 개선안은 시행이 확인되지 않았고, "
        "요일별 품목 제한을 없애자는 제안은 혼합봉투 허용과 다른 정책입니다.",
        f"{SURVEY_LIMITS[0]} {SURVEY_LIMITS[1]} {summary['waste_year']}년 배출량은 시행 이전 값이고 수거·선별 실적이 "
        "없어 정책 전후 성과·H/S 최종 회수율·인과효과를 계산하지 않습니다.",
    )


def _key_metrics(tables, summary):
    survey_scope = "설문 응답자(비확률 가능) · 문항별 분모"
    rows = [
        ("설문 응답자", summary["survey_period_label"], summary["survey_respondents"], "명", "S", survey_scope),
        ("제도 인지(그렇다)", "인지 문항", summary["awareness_pct"], "%", "S", "분모 전체 응답자 · 원시 응답 수 미확인"),
        ("불편(매우 불편·불편)", "불편 정도 문항", summary["inconvenient_pct"], "%", "S", "분모 전체 응답자 · 인지 문항과 별도"),
        ("불편 원인 응답자", "원인 문항(복수응답)", summary["cause_denominator"], "명", "S", "불편 응답자 수와 다름"),
        ("동별 요일표 동 수", "개선 검토 문서", summary["dong_schedule_count"], "개 동", "R",
         "원문 일부는 " + "·".join(map(str, summary["dong_count_stated"])) + "개 동 전제" if summary["dong_count_stated"]
         else "원문 동 수 전제 미대조"),
        ("시범운영 세대(계획)", "3개월 계획", summary["pilot_households"], "세대", "P", "운영 실적 미확인"),
        ("홍보 예산(계획)", "추진계획", summary["promotion_budget_krw"], "원", "P", PLAN_LIMIT),
        ("계도 인력 예산(계획)", "홍보·계도 계획", summary["enforcement_budget_krw"], "원", "E",
         PLAN_LIMIT + " 홍보 예산과 합산하지 않음"),
        (f"{summary['waste_year']}년 재활용 배출량", "시행 이전", summary["recycling_mass_t"], "t", "P",
         "보고 배출량; 수거·선별·재생원료 실적 아님"),
    ]
    return pd.DataFrame(rows, columns=["항목", "기준", "값", "단위", "원문", "해석 범위"], dtype=object)


def _figures(tables, summary, sources):
    def source(source_id, locator):
        if isinstance(source_id, tuple):
            return " · ".join(sources[item] for item in source_id) + f" {locator}"
        return f"{sources[source_id]} {locator}"

    def result(analysis_id, title, question, table, plot, kind, x, y, series, unit, source_id, locator,
               interpretation, limits, **extra):
        return AnalysisResult(
            analysis_id=analysis_id, category=CATEGORY, title=title, question=question, table=table, plot=plot,
            kind=kind, x=x, y=y, series=series, unit=unit, year_label=f"전주시 · {summary[extra.pop('period')]}",
            sources=[source(source_id, locator)], interpretation=interpretation, limitations=list(limits),
            code_source=CODE_SOURCE, measurement_type=MEASUREMENT_TYPE,
            extra={"source_local": True, "plot_note": limits[0], **extra},
        )

    scale = tables["survey_inconvenience"].loc[lambda t: t.row_type.eq("척도 응답")]
    scale_plot = pd.DataFrame({"응답": scale.response, "응답 수": scale["count"].astype(int),
                               "응답 비율(%)": scale.reported_percent, "분모": scale.denominator})
    awareness = tables["survey_awareness"]
    groups = tables["survey_inconvenience"].set_index("response")
    grouped = [("불편(1·2점)", SCALE_GROUPS["불편 합계"]), ("보통(3점)", ("보통",)),
               ("불편하지 않음(4·5점)", SCALE_GROUPS["불편하지 않음 합계"])]
    two = pd.DataFrame(
        [("인지 여부", r.response, r.reported_percent, int(r.count) if pd.notna(r.count) else None, r.denominator,
          "보고 비율") for r in awareness.itertuples()]
        + [("생활 불편 정도", label, round(100 * int(groups.loc[list(members), "count"].sum()) / summary["survey_respondents"], 1),
            int(groups.loc[list(members), "count"].sum()), summary["survey_respondents"], "척도 응답 합산")
           for label, members in grouped],
        columns=["문항", "응답", "응답 비율(%)", "응답 수", "분모", "집계"])
    causes = tables["survey_causes"]
    cause_plot = pd.DataFrame({"응답": causes.response, "응답 수": causes["count"].astype(int),
                               "응답 비율(%)": causes.reported_percent, "분모": causes.denominator,
                               "라벨": ["확인" if v else "판독 불가" for v in causes.label_verified]})
    prefs = tables["survey_preferences"]
    pref_plot = pd.DataFrame({"응답": prefs.response, "응답 수": prefs["count"].astype(int),
                              "응답 비율(%)": prefs.reported_percent, "분모": prefs.denominator})
    budget = tables["promotion_budget"]
    segments = []
    for row in budget.loc[budget.level.eq("소계")].itertuples():
        details = budget.loc[budget.level.eq("세부") & budget.parent.eq(row.category)]
        for part in (details.itertuples() if not details.empty else [row]):
            segments.append((row.category, part.category, part.planned_krw, part.planned_krw / 1_000_000, part.level))
    budget_plot = pd.DataFrame(segments, columns=["구분", "세부 항목", "계획 예산(원)", "계획 예산(백만원)", "수준"])
    timeline = tables["policy_timeline"]
    timeline_plot = pd.DataFrame({"사건": timeline.event, "시작": timeline.start, "종료": timeline.end,
                                  "시점 표기": timeline.period.replace("", "시점 미기재"), "시점 유형": timeline.period_type,
                                  "근거 성격": timeline.evidence_status, "출처": timeline.source_id + " " + timeline.locator})
    n = summary["survey_respondents"]
    cause_n = summary["cause_denominator"]
    s_locator = tables["survey_inconvenience"].locator.iloc[0]
    return (
        result(f"{CASE_ID}_inconvenience_scale", "재활용품 요일별 배출제 불편 정도(5점 척도)",
               "요일별 배출제의 생활 불편 정도 응답은 5점 척도에서 어떻게 분포하는가?",
               tables["survey_inconvenience"], scale_plot, "bar", "응답", "응답 비율(%)", None, "%", "S", s_locator,
               f"전체 응답자 {n:,}명 중 1·2점(매우 불편·불편)은 {summary['inconvenient_pct']:g}%입니다.",
               ["척도 응답 5개만 표시하며 본문 합계 행은 중복 합산하지 않습니다.", *SURVEY_LIMITS,
                "그림 원문은 1~5 숫자 척도이며 끝점 라벨은 본문 합계와 일치하는 방향으로 배정했습니다."],
               period="survey_period_label"),
        result(f"{CASE_ID}_awareness_inconvenience", "제도 인지와 생활 불편 정도(별도 문항)",
               "제도 인지율과 불편 응답 비율은 각 문항 분모에서 어떻게 나타나는가?",
               tables["survey_awareness"], two, "two_panel", "응답", "응답 비율(%)", "문항", "%", "S", s_locator,
               f"인지 {summary['awareness_pct']:g}%와 불편 {summary['inconvenient_pct']:g}%는 서로 다른 문항의 비율입니다.",
               ["두 문항은 별도 패널이며 개인별 인지-불편 교차관계를 의미하지 않습니다.", SURVEY_LIMITS[0],
                "인지 문항의 원시 응답 수는 원문에서 확인되지 않아 비율만 표시합니다."],
               period="survey_period_label"),
        result(f"{CASE_ID}_inconvenience_causes", "요일별 배출제 불편 원인(복수응답)",
               "불편 원인 문항에서 각 항목을 선택한 응답자 비율은 얼마인가?",
               causes, cause_plot, "barh", "응답", "응답 비율(%)", None, "%", "S", causes.locator.iloc[0],
               f"원인 문항 분모는 {cause_n:,}명이며 선택 비율 합계 {causes.reported_percent.sum():.1f}%를 정규화하지 않았습니다.",
               [f"복수응답 문항으로 분모 {cause_n:,}명 대비 선택 비율이며 합계가 100%를 넘습니다.",
                "원인 문항 응답자 수는 불편 응답자 수와 달라 불편 응답자 내부 분포로 해석하지 않습니다.",
                "라벨을 판독할 수 없는 그림 항목은 빗금으로 구분해 원문 그대로 보존합니다.", SURVEY_LIMITS[0]],
               period="survey_period_label"),
        result(f"{CASE_ID}_improvement_requests", "요일별 배출제 개선 요구(복수응답)",
               "개선 요구 문항에서 각 개선 방향을 선택한 응답자 비율은 얼마인가?",
               prefs, pref_plot, "barh", "응답", "응답 비율(%)", None, "%", "S", prefs.locator.iloc[0],
               f"전체 응답자 {n:,}명 대비 선택 비율이며 합계 {prefs.reported_percent.sum():.1f}%를 정규화하지 않았습니다.",
               [f"복수응답 문항으로 분모 {n:,}명 대비 선택 비율입니다.",
                "'요일별 품목 구분 없이 배출'은 요일별 품목 제한 완화 요구이며 혼합봉투 허용과 다릅니다.", SURVEY_LIMITS[0]],
               period="survey_period_label"),
        result(f"{CASE_ID}_promotion_budget", "홍보 계획 예산 구성",
               "추진계획의 홍보 예산은 어떤 수단으로 구성되는가?",
               budget, budget_plot, "stacked_budget", "구분", "계획 예산(백만원)", "세부 항목", "백만원", "P",
               budget.locator.iloc[0],
               f"홍보 계획 예산 {summary['promotion_budget_krw']:,}원은 소계·세부 합계와 일치합니다.",
               [PLAN_LIMIT, "계도 인력 예산과 합산하지 않으며 사회적 비용으로 해석하지 않습니다.",
                "후속 홍보 계획의 수량은 예산 산출 수량과 달라 결합하지 않습니다."],
               period="plan_period_label"),
        result(f"{CASE_ID}_policy_timeline", "정책 시간선과 근거 성격",
               "계획·시행·조사·제안 사건은 어떤 순서와 근거 성격으로 기록되었는가?",
               timeline, timeline_plot, "timeline", "시작", "사건", "근거 성격", "시점", tuple(sorted(sources)),
               "(행별 원문 위치는 그래프 수치 CSV)",
               "계획·시행 기록·관측·제안을 서로 다른 표식으로 구분했습니다.",
               ["계획 사건은 실제 운영 실적이 아니며 개선안 검토는 시점이 기재되지 않았습니다.",
                "설문 조사기간은 문서마다 8월 또는 8~9월로 달라 두 표기를 보존합니다."],
               period="policy_period"),
    )


def load_case(root=ROOT):
    """Return the validated local case, ``None`` when absent; invalid inputs raise ``ValueError``."""
    directory = input_directory(root)
    if directory is None:
        return None
    checks = []
    manifest, paths = _read_manifest(directory, checks)
    texts = source_texts(paths)
    extracts = _read_extracts(directory, set(paths))
    check = _Crosscheck(texts)

    schedule, schedule_summary = _schedule(extracts["dong_schedule"], check)
    timeline = _timeline(extracts["policy_timeline"], check)
    executed = timeline.loc[timeline.evidence_status.eq("시행 기록") & timeline.start.notna()]
    launch = executed.start.min() if not executed.empty else None
    waste, waste_total, waste_year = _waste(extracts["waste_2023"], check, launch)
    survey, respondents = _validate_survey(extracts, check, checks)
    budget, budget_total = _budget(extracts["promotion_budget"], check)
    tables = {
        "policy_timeline": timeline,
        "waste_2023": waste,
        "policy_rules": _rules(extracts["policy_rules"], check),
        "pilot_program": _pilot(extracts["pilot_program"], schedule, check),
        "promotion_budget": budget,
        "enforcement_staff": _staff(extracts["enforcement_staff"], check),
        "penalty_plan": _penalty(extracts["penalty_plan"], check),
        "dong_schedule": schedule,
        "dong_schedule_summary": schedule_summary,
        **survey,
        "operational_problems": _problems(extracts["operational_problems"], check),
        "policy_revision": _revision(extracts["policy_revision"], check),
    }
    computed = {"dong_schedule_count": len(schedule), "survey_respondents": respondents}
    review = _review(directory, texts, set(paths), computed, checks)
    checks.extend([
        ("홍보 예산 세부·소계·총계 합계", "promotion_budget", "일치", f"{budget_total:,}원(계획)"),
        ("시범운영 동 ⊂ 동별 요일표", "pilot_program", "일치", f"{len(schedule)}개 동 명단"),
        ("동별 요일 조합 내 품목 일관성", "dong_schedule", "일치", f"{len(schedule_summary)}개 조합"),
        ("과태료 위반 횟수별 비감소", "penalty_plan", "일치", f"{len(tables['penalty_plan'])}개 범주"),
    ])
    crosscheck = pd.DataFrame(check.rows)
    mismatches = int(crosscheck.status.str.startswith("원문 불일치").sum())
    checks.append(("전사값 원문 대조", f"{len(FILES)}개 CSV",
                   f"주석 처리된 불일치 {mismatches}건" if mismatches else "불일치 0건",
                   "; ".join(f"{k} {v}건" for k, v in crosscheck.status.value_counts().items())))

    stated = sorted({int(v) for v in review.loc[review.compare_with.eq("dong_schedule_count"), "stated_value"]}) \
        if not review.empty else []
    staff = tables["enforcement_staff"]
    inconvenient = tables["survey_inconvenience"].set_index("response")
    survey_rows = extracts["policy_timeline"]
    survey_period = survey_rows.loc[survey_rows.evidence_status.eq("관측")]
    survey_period = survey_period.period + survey_period.note.map(lambda note: f" ({note})" if note else "")
    plan_dates = manifest.loc[manifest.document_date.ne(""), "document_date"].sort_values()
    pilot_total = tables["pilot_program"].combined_households.dropna()
    summary = {
        "survey_respondents": respondents,
        "survey_period_label": f"설문 {survey_period.iloc[0]}" if not survey_period.empty else "설문 기간 미기재",
        "awareness_pct": float(tables["survey_awareness"].reported_percent.iloc[0]),
        "awareness_counts_available": bool(tables["survey_awareness"]["count"].notna().all()),
        "inconvenient_pct": float(inconvenient.loc["불편 합계", "reported_percent"]) if "불편 합계" in inconvenient.index
        else round(100 * int(inconvenient.loc[list(SCALE_GROUPS["불편 합계"]), "count"].sum()) / respondents, 1),
        "inconvenient_count": int(inconvenient.loc[list(SCALE_GROUPS["불편 합계"]), "count"].sum()),
        "cause_denominator": int(tables["survey_causes"].denominator.iloc[0]),
        "cause_share_sum_pct": round(float(tables["survey_causes"].reported_percent.sum()), 1),
        "preference_share_sum_pct": round(float(tables["survey_preferences"].reported_percent.sum()), 1),
        "dong_schedule_count": len(schedule),
        "dong_count_stated": stated,
        "day_pairs": schedule_summary.day_pair.tolist(),
        "pilot_households": int(pilot_total.iloc[0]) if not pilot_total.empty else None,
        "promotion_budget_krw": budget_total,
        "enforcement_budget_krw": int(staff.planned_budget_krw.dropna().sum()),
        "waste_year": waste_year,
        "waste_reported_total_t": waste_total,
        "recycling_mass_t": int(waste.loc[waste.category.eq("재활용"), "reported_mass_t"].sum()),
        "policy_launch": launch.isoformat() if launch is not None else "미기재",
        "policy_period": f"{plan_dates.iloc[0][:7]}~{plan_dates.iloc[-1][:7]} 문서" if not plan_dates.empty else "문서일자 미기재",
        "plan_period_label": f"계획 {plan_dates.iloc[0]}" if not plan_dates.empty else "계획 문서",
        "measurement_stage": "정책 계획·설문·운영 진단(수거·선별 실적 없음)",
        "household_join_eligible": False,
        "final_recovery_identified": False,
        "causal_effect_estimated": False,
        "review_ledger_rows": int(len(review)),
        "crosscheck_status": {key: int(value) for key, value in crosscheck.status.value_counts().items()},
        "disclosure_marks": dict(zip(manifest.source_id, manifest.disclosure_mark, strict=True)),
        "public_release": False,
    }
    tables.update({
        "key_metrics": _key_metrics(tables, summary),
        "survey_questions": _survey_questions(tables),
        "source_documents": manifest.assign(sha256_verified=True),
        "validation_checks": pd.DataFrame(checks, columns=["rule", "target", "result", "detail"]),
        "source_crosscheck": crosscheck,
        "source_review": review,
        "source_issues": _issues(extracts, review, survey, computed),
        "burden_bottleneck": _burden_table(tables),
        "municipal_comparison": _municipal_comparison(tables, summary),
        "socio_technical": _socio_technical(tables, summary),
    })
    sources = {row.source_id: f"전주시 {Path(row.filename).stem}"
               + (f"({row.document_number})" if row.document_number else "") for row in manifest.itertuples()}
    paragraphs = _paragraphs(tables, summary)
    summary["case_paragraphs"] = paragraphs
    inputs = (directory / "source_manifest.csv", *paths.values(),
              *(directory / f"jeonju_{name}.csv" for name in FILES),
              *((directory / REVIEW_FILE,) if (directory / REVIEW_FILE).is_file() else ()))
    source_title = "전주시 청소지원과 문서 4건(" + ", ".join(
        f"{sid} {mark}" for sid, mark in summary["disclosure_marks"].items()) + ")"
    digest = sha256("".join(manifest.sort_values("source_id").sha256).encode()).hexdigest()
    return JeonjuCase(tuple(inputs), source_title, digest, extracts, tables,
                      _figures(tables, summary, sources), summary)


def _survey_questions(tables):
    rows = []
    for name, label in (("survey_demographics", "응답자 특성"), ("survey_awareness", "제도 인지"),
                        ("survey_inconvenience", "생활 불편 정도"), ("survey_causes", "불편 원인"),
                        ("survey_preferences", "개선 요구")):
        table = tables[name]
        if name == "survey_inconvenience":
            table = table.loc[table.row_type.eq("척도 응답")]
        multiple = bool(table.get("multiple_response", pd.Series([False])).any())
        rows.append((label, name, int(table.denominator.max()), "복수응답" if multiple else "단일응답",
                     len(table), round(float(table.reported_percent.sum()), 1),
                     "전체" if table["count"].notna().all() else ("일부" if table["count"].notna().any() else "없음")))
    return pd.DataFrame(rows, columns=["question", "table", "denominator", "response_type", "rows",
                                       "reported_percent_sum", "counts_available"])
