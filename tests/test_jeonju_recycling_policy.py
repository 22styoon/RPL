"""Jeonju policy case: contract tests on a synthetic bundle, plus invariants on the local originals.

The supplied documents carry a non-disclosure mark, so every value below is synthetic.
"""

import csv
import json
import re
from hashlib import sha256
from pathlib import Path

import pandas as pd
import pytest

from src.analysis import jeonju_recycling_policy as jeonju
from src.analysis.jeonju_recycling_policy import CASE_ID, FILES, input_directory, load_case, strip_export_stamp
from src.analysis.jeonju_report import case_report_path, write_case
from src.analysis.pipeline import _build_analyses
from src.model import ROOT

SOURCES = {"P": "sources/plan.pdf", "E": "sources/enforcement.pdf", "R": "sources/review.hwpx", "S": "sources/survey.pdf"}
ROWS = {
    "policy_timeline": [
        ("2024-01", "규칙 개정", "문서상 기록", "P", "1쪽", "원문 미검증"),
        ("2024-03-01~2024-04-30", "시범운영", "계획", "P", "2쪽", "실제 운영 실적 미확인"),
        ("2024-05-01", "정식 시행", "시행 기록", "R", "Ⅰ", ""),
        ("2024-06-01~2024-06-30", "설문조사", "관측", "S", "1쪽", "다른 문서는 6~7월 표기"),
        ("2024-07~", "과태료 단속", "계획", "E", "2쪽", "집행 실적 미확인"),
        ("", "개선안 검토", "제안", "R", "Ⅲ", "시행 미확인"),
    ],
    "waste_2023": [("2023", "종량제", "1234", "매일", "P", "1쪽"), ("2023", "재활용", "321", "주2회", "P", "1쪽")],
    "policy_rules": [
        ("배출시간", "20:00~06:00", "18:00~06:00", "계획", "P", "1쪽", ""),
        ("재활용 배출", "주2회", "요일별·품목별 주2회", "시행 기록", "R", "Ⅰ", ""),
        ("배출장소", "", "내 집 앞", "계획", "E", "1쪽", ""),
        ("재활용 용기", "", "투명 비닐봉투", "계획", "E", "1쪽", ""),
        ("단독주택 세대", "", "5000", "계획", "E", "1쪽", ""),
    ],
    "pilot_program": [
        ("가동", "운영단체A", "2024-03-01", "2024-04-30", "", "계획", "P", "2쪽"),
        ("나동", "운영단체B", "2024-03-01", "2024-04-30", "", "계획", "P", "2쪽"),
        ("2개 동 합계", "", "2024-03-01", "2024-04-30", "1500", "계획; 기준월", "P", "2쪽"),
    ],
    "promotion_budget": [
        ("안내문", "3000000", "소계", "P", "2쪽"), ("전단지", "1100000", "세부", "P", "2쪽"),
        ("자석형", "1900000", "세부", "P", "2쪽"), ("현수막", "1200000", "소계", "P", "2쪽"),
        ("합계", "4200000", "총계", "P", "2쪽"),
    ],
    "enforcement_staff": [("직원", "10", "매일", "", "", "E", "2쪽"),
                          ("기간제 근로자", "4", "주5회", "20000000", "인건비", "E", "2쪽")],
    "survey_demographics": [
        ("성별", "남성", "40", "40", "100", "S", "1쪽", ""), ("성별", "여성", "60", "60", "100", "S", "1쪽", ""),
        ("생활 유형", "상가", "", "55", "100", "S", "1쪽", "복수응답"),
        ("생활 유형", "단독주택", "", "50", "100", "S", "1쪽", "복수응답"),
    ],
    "survey_awareness": [("그렇다", "90", "100", "", "S", "2쪽"), ("아니다", "10", "100", "", "S", "2쪽")],
    "survey_inconvenience": [
        ("매우 불편", "30", "30", "100", "S", "2쪽", ""), ("불편", "30", "30", "100", "S", "2쪽", ""),
        ("보통", "20", "20", "100", "S", "2쪽", ""), ("불편하지 않다", "10", "10", "100", "S", "2쪽", ""),
        ("전혀 불편하지 않다", "10", "10", "100", "S", "2쪽", ""),
        ("불편 합계", "60", "60", "100", "S", "2쪽", "본문 집계; 중복 합산 금지"),
        ("불편하지 않음 합계", "20", "20", "100", "S", "2쪽", "본문 집계; 중복 합산 금지"),
    ],
    "survey_causes": [
        ("배출 횟수 부족", "40", "50", "80", "True", "S", "2쪽", ""),
        ("품목 숙지 어려움", "30", "37.5", "80", "True", "S", "2쪽", ""),
        ("보관 어려움", "20", "25", "80", "True", "S", "2쪽", ""),
        ("기타 항목(라벨 미확인)", "2", "2.5", "80", "True", "S", "2쪽", "판독 불가"),
    ],
    "survey_preferences": [("배출 횟수 증가", "60", "60", "100", "True", "S", "2쪽"),
                           ("품목 구분 없이 배출", "50", "50", "100", "True", "S", "2쪽")],
    "operational_problems": [("하차", "선별장 반입 지연", "문서상 운영 진단", "R", "Ⅰ"),
                             ("시민", "품목 숙지 불편", "문서상 운영 진단", "R", "Ⅰ"),
                             ("수거 일정", "요일 불일치", "문서상 운영 진단", "R", "Ⅰ")],
    "policy_revision": [("배출 품목", "품목별", "품목 구분 없이 배출", "검토안; 시행 미확인", "R", "Ⅲ", "혼합봉투 허용 여부 미확인"),
                        ("배출 횟수", "주2회", "주1~6회", "검토안; 시행 미확인", "R", "Ⅲ", "")],
    "dong_schedule": [("가동", "일", "화", "플라스틱", "종이", "R", "Ⅰ"), ("나동", "월", "수", "플라스틱", "종이", "R", "Ⅰ"),
                      ("다동", "월", "수", "플라스틱", "종이", "R", "Ⅰ")],
    "penalty_plan": [("주거", "50000", "70000", "90000", "법 제0조", "E", "3쪽")],
}
REVIEW = [
    ("D1", "E", "2쪽", "원문 텍스트", "동 4명", "4", "dong_schedule_count", "동 수 전제가 다름", "보완하지 않음"),
    ("Q1", "S", "2쪽 그림", "그림 판독", "", "", "", "그림 판독 메모", "수동 검토"),
]
TEXTS = {
    "P": {1: "종량제 1,234 재활용 321 규칙 개정\n저장 : 홍길동 / 부서", 2: "가동(운영단체A) 나동(운영단체B) 1,500세대 "
          "안내문 3,000천원 전단지 1,100천원 자석형 1,900천원 현수막 1,200천원 합계 4,200천원"},
    "E": {1: "단독주택 5,000세대", 2: "직원 10명 기간제 근로자 4명 20백만원 동 4명", 3: "위반 5 7 9"},
    "R": {0: "가동 나동 다동 하차"},
    "S": {1: "남성 40명 여성 60명", 2: "그렇다(90%) 아니다(10%)"},
}


def _write(path, columns, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        writer.writerows(rows)


def _read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        return reader.fieldnames, list(reader)


def _edit(directory, name, change):
    path = directory / (f"jeonju_{name}.csv" if name in FILES else name)
    columns, rows = _read(path)
    change(rows)
    _write(path, columns, [[row[c] for c in columns] for row in rows])


def build_bundle(root):
    directory = Path(root) / "data/raw" / CASE_ID
    manifest = []
    for source_id, name in SOURCES.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f"synthetic {source_id}".encode())
        manifest.append((source_id, name, "" if source_id == "R" else "2024-02-01",
                         "" if source_id == "R" else f"문서-{source_id}",
                         "미확인" if source_id == "R" else "비공개(5)", sha256(path.read_bytes()).hexdigest(), "미확인; 로컬 전용"))
    _write(directory / "source_manifest.csv", jeonju.MANIFEST_SCHEMA.split(), manifest)
    for name, schema in FILES.items():
        _write(directory / f"jeonju_{name}.csv", schema.split(), ROWS[name])
    _write(directory / jeonju.REVIEW_FILE, jeonju.REVIEW_SCHEMA.split(), REVIEW)
    return directory


@pytest.fixture
def synthetic(tmp_path, monkeypatch):
    monkeypatch.setattr(jeonju, "source_texts",
                        lambda paths: {sid: {k: strip_export_stamp(v) for k, v in TEXTS[sid].items()} for sid in paths})
    return tmp_path, build_bundle(tmp_path)


def test_missing_bundle_is_unavailable_and_keeps_base_analyses(tmp_path):
    assert input_directory(tmp_path) is None and load_case(tmp_path) is None
    results, _, unavailable = _build_analyses(ROOT, None, None, None)
    assert {"guro_flows", "guro_budgets"} <= {result.analysis_id for result in results}
    assert any(row["topic"] == "전주시 요일별 배출제" for row in unavailable)


def test_synthetic_bundle_keeps_denominators_and_plan_status(synthetic):
    root, _ = synthetic
    case = load_case(root)
    summary, tables = case.summary, case.tables
    assert summary["survey_respondents"] == 100 and summary["cause_denominator"] == 80
    assert summary["inconvenient_pct"] == 60 and summary["awareness_counts_available"] is False
    assert summary["cause_share_sum_pct"] == pytest.approx(115.0)  # multiple response, not normalised
    assert tables["survey_causes"].reported_percent.tolist() == [50, 37.5, 25, 2.5]
    assert summary["household_join_eligible"] is False and summary["final_recovery_identified"] is False
    assert summary["public_release"] is False and summary["policy_launch"] == "2024-05-01"
    assert tables["promotion_budget"].budget_status.eq("계획(집행 미확인)").all()
    assert summary["promotion_budget_krw"] == 4_200_000 and summary["enforcement_budget_krw"] == 20_000_000
    scale = tables["survey_inconvenience"]
    assert scale.loc[scale.row_type.eq("척도 응답"), "count"].sum() == 100
    assert len(case.figures) == 6 and case.figures[0].kind == "bar"
    assert not tables["source_crosscheck"].status.str.startswith("원문 불일치").any()
    assert bool(tables["waste_2023"].before_policy.all())


def test_issues_record_name_list_gap_denominators_and_review(synthetic):
    root, _ = synthetic
    issues = load_case(root).tables["source_issues"]
    automatic = issues.loc[issues.origin.eq("자동 대조")]
    assert set(automatic.category) == {"동 명단", "문항 분모", "복수응답"}
    assert "3개 명칭" in automatic.loc[automatic.category.eq("동 명단"), "description"].item()
    assert {"D1", "Q1"} <= set(issues.loc[issues.origin.eq("검토 원장"), "subject"])
    assert issues.description.str.contains("6~7월 표기").any()


def test_burden_and_revision_tables_separate_citizen_load_from_bottlenecks(synthetic):
    root, _ = synthetic
    tables = load_case(root).tables
    burden = tables["burden_bottleneck"]
    assert set(burden.side) == {"시민 부담", "수거·선별 병목"}
    assert burden.loc[burden.item.eq("하차"), "layer"].item() == "선별장 반입"
    assert not burden.item.str.contains("라벨 미확인").any()
    guards = tables["policy_revision"].set_index("parameter").interpretation_guard
    assert "혼합봉투 허용이 아님" in guards["배출 품목"] and "실적이 아님" in guards["배출 횟수"]
    comparison = tables["municipal_comparison"]
    assert comparison.case.tolist() == ["구로구", "제주시", "수원시", "전주시"]
    assert comparison.comparison_rule.str.contains("비교 금지").all()


def _replace(rows, index, **values):
    rows[index].update(values)


@pytest.mark.parametrize(("file", "change", "message"), [
    ("survey_inconvenience", lambda r: _replace(r, 0, count="31"), "보고 비율"),
    ("survey_inconvenience", lambda r: _replace(r, 5, count="61", reported_percent="61"), "구성 응답의 합"),
    ("survey_inconvenience", lambda r: r.pop(2), "5점 척도"),
    ("survey_causes", lambda r: _replace(r, 0, multiple_response="False"), "복수응답"),
    ("survey_preferences", lambda r: [_replace(r, 0, denominator="120", reported_percent="50"),
                                      _replace(r, 1, denominator="120", reported_percent="41.7")], "응답자 수와 다릅니다"),
    ("promotion_budget", lambda r: _replace(r, 1, planned_krw="1200000"), "세부 합계"),
    ("promotion_budget", lambda r: _replace(r, 4, planned_krw="4300000"), "총계"),
    ("pilot_program", lambda r: _replace(r, 0, dong="라동"), "요일표에 없습니다"),
    ("dong_schedule", lambda r: _replace(r, 1, dong="가동"), "고유 키"),
    ("waste_2023", lambda r: _replace(r, 0, reported_mass_t="1235"), "원문"),
    ("waste_2023", lambda r: _replace(r, 0, reported_mass_t="1,234"), "정수"),
    ("penalty_plan", lambda r: _replace(r, 0, third_or_more_krw="60000"), "감소"),
    ("policy_revision", lambda r: _replace(r, 0, status="검토안"), "시행 미확인"),
    ("policy_timeline", lambda r: _replace(r, 2, evidence_status="성과"), "근거 성격"),
    ("policy_rules", lambda r: _replace(r, 0, source_id="X"), "source_id"),
    ("review/source_review.csv", lambda r: _replace(r, 0, source_quote="동 5명"), "인용문"),
    ("review/source_review.csv", lambda r: _replace(r, 0, evidence_type="추정"), "근거 유형"),
])
def test_tampered_bundle_is_rejected(synthetic, file, change, message):
    root, directory = synthetic
    _edit(directory, file, change)
    with pytest.raises(ValueError, match=message):
        load_case(root)


def test_schema_and_source_hash_are_contracts(synthetic):
    root, directory = synthetic
    (directory / SOURCES["S"]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="SHA-256"):
        load_case(root)
    build_bundle(root)
    path = directory / "jeonju_waste_2023.csv"
    path.write_text(path.read_text(encoding="utf-8-sig").replace("reported_mass_t", "mass"), encoding="utf-8-sig")
    with pytest.raises(ValueError, match="열 구성"):
        load_case(root)


def test_annotated_text_mismatch_is_kept_with_explicit_status(synthetic):
    root, directory = synthetic
    _edit(directory, "policy_rules", lambda r: _replace(r, 4, after="5001", note="원문 그림 판독값"))
    crosscheck = load_case(root).tables["source_crosscheck"]
    row = crosscheck.loc[crosscheck.key.eq("단독주택 세대")]
    assert row.status.item() == "원문 불일치 · 주석 처리"


def test_export_stamp_with_staff_name_is_never_retained():
    text = "저장 : 홍길동 / 부서 (2026-01-01)\n본문 1,234\n  저장: 다른 이름"
    assert strip_export_stamp(text) == "본문 1,234"


def test_report_writes_publication_bundle_and_private_manifest(synthetic, tmp_path):
    root, _ = synthetic
    case = load_case(root)
    output = tmp_path / "outputs"
    manifest = write_case(root, output, case)
    assert manifest["privacy"]["public_release"] is False
    assert manifest["privacy"]["disclosure_marks"]["S"] == "비공개(5)"
    assert len(manifest["figures"]) == 6
    for figure in manifest["figures"]:
        for key in ("png", "svg", "pdf", "caption", "plot_csv"):
            assert (output / figure[key]).is_file()
        metadata = json.loads((output / figure["static"]["metadata"]).read_text(encoding="utf-8"))
        assert metadata["renderer"]["png_dpi"] == 600 and metadata["renderer"]["svg_text_as_paths"]
    causes = pd.read_csv(output / manifest["figures"][2]["plot_csv"])
    assert causes["응답 비율(%)"].sum() == pytest.approx(115.0)
    two = pd.read_csv(output / manifest["figures"][1]["plot_csv"])
    assert set(two["문항"]) == {"인지 여부", "생활 불편 정도"} and "개인" not in " ".join(two.columns)
    assert case_report_path(root, output, case) == output / "reports" / CASE_ID / "index.html"
    html = (output / "reports" / CASE_ID / "index.html").read_text(encoding="utf-8")
    assert "로컬 검토용" in html and "홍길동" not in html


def test_git_excludes_local_originals_derivatives_and_outputs():
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    for path in ("data/raw/jeonju_recycling_policy/", "data/processed/jeonju_recycling_policy/", "outputs/"):
        assert path in ignored


# ---------------------------------------------------------------------------
# Invariants on the local originals (skipped where the bundle is not supplied)


@pytest.fixture(scope="module")
def supplied():
    if input_directory(ROOT) is None:
        pytest.skip("전주시 원본 PDF·HWPX와 전사 CSV는 비공개 로컬 자료입니다.")
    return load_case(ROOT)


def test_supplied_bundle_matches_sources_and_its_own_totals(supplied):
    tables, summary = supplied.tables, supplied.summary
    assert not tables["source_crosscheck"].status.str.startswith("원문 불일치").any()
    review = tables["source_review"]
    assert review.loc[review.source_quote.ne(""), "quote_status"].eq("원문 인용 일치").all()
    assert summary["survey_respondents"] == tables["survey_awareness"].denominator.iloc[0]
    assert summary["cause_share_sum_pct"] == pytest.approx(tables["survey_causes"].reported_percent.sum())
    assert summary["dong_schedule_count"] == len(tables["dong_schedule"])
    assert summary["household_join_eligible"] is False and summary["public_release"] is False
    assert len(supplied.figures) == 6


def test_tracked_files_hold_no_values_from_the_local_originals(supplied):
    directory = input_directory(ROOT)
    numbers, hashes = set(), set(supplied.tables["source_documents"].sha256)
    for path in directory.glob("jeonju_*.csv"):
        for value in re.findall(r"\d{4,}", path.read_text(encoding="utf-8-sig")):
            if not 1900 <= int(value) <= 2100:
                numbers.update({value, f"{int(value):,}"})
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = re.search(r"^## 전주시[^\n]*\n.*?(?=^## |\Z)", readme, flags=re.M | re.S)
    assert section, "README에 전주시 사례 절이 있어야 합니다."
    tracked = {"README.md 전주시 절": section[0]}
    for path in [*ROOT.glob("docs/jeonju*.md"), *ROOT.glob("src/analysis/jeonju_*.py"), Path(__file__),
                 ROOT / "src/statistics_ui.py", ROOT / ".gitignore"]:
        tracked[path.name] = path.read_text(encoding="utf-8")
    for name, text in tracked.items():
        leaked = sorted(token for token in numbers | hashes if re.search(rf"(?<![\d,]){re.escape(token)}(?![\d,])", text))
        assert not leaked, f"{name}: {leaked}"


def test_supplied_report_is_generated_locally(supplied, tmp_path):
    manifest = write_case(ROOT, tmp_path, supplied)
    assert manifest["privacy"]["public_release"] is False
    assert manifest["source_files"] and all(len(item["sha256"]) == 64 for item in manifest["source_files"].values())
    assert {figure["number"] for figure in manifest["figures"]} == {f"전주 {i}" for i in range(1, 7)}
