"""Render the local Jeonju policy case as a self-contained, non-distributable report."""

import json
import os
from datetime import datetime
from hashlib import sha256
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.io as pio

from .case_artifacts import current_report_path, source_records
from .jeonju_figures import export_static, plotly_case_figure
from .jeonju_recycling_policy import CASE_ID, JOIN_NOTE, TITLE


REPRODUCTION = "python run_statistical_analysis.py"
PRIVACY_NOTE = (
    "원문 4건은 공개여부 비공개(5) 표시 또는 공개 여부 미확인이며 배포 권한이 확인되지 않았습니다. "
    "이 보고서와 파생 표·그림은 로컬 검토용이며 공개 저장소나 외부로 배포하지 않습니다."
)
COMPARISON_NOTE = (
    "네 지자체는 측정 단계와 단위(t·kg·L·설문 %)와 관측 기간이 서로 달라 성과 수치를 비교하지 않고 "
    "정책 수단·시민 배출 요구·수거 측 장치·인력 구조만 나란히 놓습니다."
)
TABLE_TITLES = {
    "key_metrics": "발표용 핵심 수치",
    "validation_checks": "검증 규칙과 결과",
    "source_documents": "원문 문서와 해시·공개 표시",
    "source_crosscheck": "전사값의 원문 대조",
    "source_issues": "원문 차이·오기·미확인 기록",
    "source_review": "원문 검토 원장",
    "municipal_comparison": "4개 지자체 운영 구조 비교",
    "socio_technical": "사회기술시스템 계층별 해석",
    "burden_bottleneck": "시민 부담과 수거·선별 병목",
    "policy_timeline": "정책 시간선",
    "policy_rules": "시행 규칙(계획·시행 기록 구분)",
    "dong_schedule_summary": "배출 요일 조합별 동 수와 품목",
    "dong_schedule": "동별 배출 요일·품목",
    "pilot_program": "시범운영 계획",
    "promotion_budget": "홍보 계획 예산",
    "enforcement_staff": "계도·단속 인력 계획",
    "penalty_plan": "과태료 부과 기준(원문 표기)",
    "waste_2023": "2023년 배출량(시행 이전)",
    "survey_questions": "설문 문항별 분모와 응답 형식",
    "survey_demographics": "응답자 특성",
    "survey_awareness": "제도 인지",
    "survey_inconvenience": "생활 불편 정도",
    "survey_causes": "불편 원인(복수응답)",
    "survey_preferences": "개선 요구(복수응답)",
    "operational_problems": "운영 진단(문서 기록)",
    "policy_revision": "개선 검토안(시행 미확인)",
}
SECTION_TABLES = (
    ("4개 지자체 운영 구조 비교", "municipal_comparison", COMPARISON_NOTE),
    ("사회기술시스템 해석", "socio_technical",
     "규칙·인프라·수거 조직·선별·시민 실천·홍보·측정 계층을 나누고 각 근거의 성격(계획·시행 기록·설문·운영 진단)을 표시합니다."),
    ("시민 부담과 수거·선별 병목", "burden_bottleneck",
     "설문 응답 비율은 시민이 체감한 부담이고, 운영 진단은 수거·운반·선별장 반입 측 제약입니다. 두 근거는 측정 방식이 달라 합산하지 않습니다."),
    ("원문 차이·오기·미확인 기록", "source_issues",
     "전사 CSV 주석, 자동 대조, 원문 검토 원장에서 나온 차이를 원문 위치와 처리 방식과 함께 기록합니다."),
    ("검증 규칙과 결과", "validation_checks",
     "원본 해시, 열 계약, 고유 키, 문항별 분모, 단위, 합계 검증 결과입니다."),
)
DISPLAY_FIELDS = {
    "period": "시점", "event": "사건", "evidence_status": "근거 성격", "source_id": "원문", "locator": "위치",
    "note": "주석", "start": "시작", "end": "종료", "period_type": "시점 유형", "source_order": "원문 순서",
    "year": "연도", "category": "구분", "reported_mass_t": "보고 배출량(t)", "frequency": "배출 주기",
    "share_of_reported_pct": "보고 구분 내 비중(%)", "before_policy": "시행 이전",
    "parameter": "항목", "before": "변경 전", "after": "변경 후", "status": "상태",
    "dong": "동", "operator": "운영 주체", "start_date": "시작일", "end_date": "종료일",
    "combined_households": "합계 세대", "planned_krw": "계획 예산(원)", "level": "수준", "parent": "상위 항목",
    "share_of_total_pct": "총계 대비(%)", "budget_status": "예산 성격", "role": "역할",
    "planned_people": "계획 인원(명)", "schedule": "활동 시간", "planned_budget_krw": "계획 예산(원)",
    "budget_type": "예산 유형", "dimension": "특성", "count": "응답 수", "reported_percent": "보고 비율(%)",
    "denominator": "분모(명)", "recomputed_percent": "재계산 비율(%)", "difference_pp": "차이(%p)",
    "response": "응답", "multiple_response": "복수응답", "row_type": "행 유형",
    "label_verified": "라벨 확인", "burden_layer": "부담 유형",
    "factor": "요인", "observation": "문서 기록", "burden_side": "구분", "system_layer": "계층",
    "current": "현행", "proposed": "개선안", "interpretation_guard": "해석 제한",
    "first_day": "1회차 요일", "second_day": "2회차 요일", "first_materials": "1회차 품목",
    "second_materials": "2회차 품목", "day_pair": "요일 조합", "dong_count": "동 수",
    "first_krw": "1차(원)", "second_krw": "2차(원)", "third_or_more_krw": "3차 이상(원)",
    "legal_reference_as_reported": "근거(원문 표기)", "question": "문항", "table": "표",
    "response_type": "응답 형식", "rows": "행 수", "reported_percent_sum": "보고 비율 합(%)",
    "counts_available": "응답 수 제공", "filename": "파일", "document_date": "문서일자",
    "document_number": "문서번호", "disclosure_mark": "공개여부", "sha256": "SHA-256",
    "redistribution": "배포 범위", "sha256_verified": "해시 검증", "rule": "규칙", "target": "대상",
    "result": "결과", "detail": "세부", "key": "키", "field": "필드", "value": "값", "method": "대조 방법",
    "origin": "출처 구분", "subject": "대상", "description": "내용", "handling": "처리",
    "review_id": "검토 ID", "evidence_type": "근거 유형", "source_quote": "원문 인용",
    "stated_value": "원문 값", "compare_with": "비교 대상", "finding": "판단", "quote_status": "인용 대조",
    "computed_value": "자료 값", "difference": "차이", "case": "사례", "reference_period": "관측 시점",
    "instrument": "정책 수단", "citizen_task": "시민 배출 요구", "system_side": "수거·선별 측 장치",
    "staffing": "인력", "measurement_stage": "측정 단계", "unit": "단위", "comparison_rule": "비교 규칙",
    "layer": "계층", "jeonju_evidence": "전주 근거", "side": "구분", "limitation": "해석 한계",
    "item": "항목", "evidence": "근거",
}


def display_table(name, frame):
    return frame.rename(columns=DISPLAY_FIELDS)


def case_report_path(root, output, case):
    return current_report_path(root, output, case, CASE_ID)


def summary_text(case):
    row = case.summary
    return (
        f"설문 응답 {row['survey_respondents']:,}명(비확률 표집 가능)에서 제도 인지 {row['awareness_pct']:g}%, "
        f"불편(매우 불편·불편) {row['inconvenient_pct']:g}%입니다(별도 문항). 불편 원인은 분모 "
        f"{row['cause_denominator']:,}명의 복수응답입니다. 홍보 예산 {row['promotion_budget_krw']:,}원과 "
        f"계도 인력은 계획이며, 동별 요일표는 {row['dong_schedule_count']}개 동입니다."
    )


def summary_block(case, csv_link, case_link=None, *, heading=2, title=TITLE):
    links = [("발표용 핵심 수치 CSV", csv_link)]
    if case_link:
        links.append(("전주시 사례 전체 보고서", case_link))
    paragraphs = (summary_text(case), case.summary["case_paragraphs"][1], JOIN_NOTE, PRIVACY_NOTE,
                  f"출처 · {case.source_title}")
    md_links = " · ".join(f"[{label}]({href})" for label, href in links)
    html_links = " · ".join(f'<a href="{escape(href, quote=True)}">{label}</a>' for label, href in links)
    return (
        f"{'#' * heading} {title}\n\n" + "\n\n".join(paragraphs) + f"\n\n{md_links}\n",
        f"<h{heading}>{escape(title)}</h{heading}>" + "".join(f"<p>{escape(p)}</p>" for p in paragraphs)
        + f"<p>{html_links}</p>",
    )


def _html_table(frame):
    return display_table("", frame).to_html(index=False, na_rep="미확인", float_format=lambda x: f"{x:,.2f}")


def _markdown(frame):
    from .pipeline import _markdown_table

    return _markdown_table(display_table("", frame))


def write_case(root, output, case):
    from src.visualization.fonts import KOREAN_CSS_FONT_STACK

    root, output = Path(root), Path(output)
    report, tables, figures = (output / kind / CASE_ID for kind in ("reports", "tables", "figures"))
    for folder in (report, tables, figures):
        folder.mkdir(parents=True, exist_ok=True)

    def relative(path):
        return Path(os.path.relpath(path, report)).as_posix()

    def output_name(path):
        return path.relative_to(output).as_posix()

    written, figure_entries, sections = [], [], []
    markdown = [f"# {TITLE}", PRIVACY_NOTE, summary_text(case), JOIN_NOTE, f"출처 · {case.source_title}",
                "## 사례 해석", *case.summary["case_paragraphs"]]
    for index, result in enumerate(case.figures, 1):
        base = figures / result.analysis_id
        csv = tables / f"{result.analysis_id}_plot.csv"
        result.plot.assign(source=" · ".join(result.sources), reference_scope=result.year_label, unit=result.unit,
                           limitation=result.extra["plot_note"]).to_csv(csv, index=False, encoding="utf-8-sig")
        static = export_static(result, base, output_root=output, number=f"전주 {index}")
        figure = plotly_case_figure(result)
        plot_json = base.with_suffix(".json")
        figure.write_json(plot_json)
        written.extend([csv, plot_json, *static.values()])
        fragment = pio.to_html(figure, include_plotlyjs=index == 1, full_html=False, div_id=result.analysis_id)
        links = [("그래프 수치 CSV", csv), ("PNG 600 DPI", static["png"]), ("SVG", static["svg"]),
                 ("논문용 PDF", static["pdf"]), ("그림 캡션", static["caption"])]
        sections.append(
            f"<section><h2>그림 전주 {index}. {escape(result.title)}</h2><p>{escape(result.interpretation)}</p>"
            f"{fragment}<p>" + " · ".join(f'<a href="{relative(p)}">{label}</a>' for label, p in links) + "</p><ul>"
            + "".join(f"<li>{escape(note)}</li>" for note in result.limitations) + "</ul></section>")
        markdown.extend([f"## 그림 전주 {index}. {result.title}", result.interpretation,
                         f"![{result.title}]({relative(static['png'])})",
                         " · ".join(f"[{label}]({relative(p)})" for label, p in links), *result.limitations])
        figure_entries.append({
            "id": result.analysis_id, "number": f"전주 {index}", "title": result.title, "scope": result.year_label,
            "source": " · ".join(result.sources), "unit": result.unit, "interpretation": result.interpretation,
            "limitations": result.limitations, "png": output_name(static["png"]), "svg": output_name(static["svg"]),
            "pdf": output_name(static["pdf"]), "caption": output_name(static["caption"]),
            "static": {key: output_name(path) for key, path in static.items()},
            "figure_json": output_name(plot_json), "plot_csv": output_name(csv),
        })

    table_entries, table_html = {}, []
    for name, frame in case.tables.items():
        path = tables / f"{name}.csv"
        frame.to_csv(path, index=False, encoding="utf-8-sig")
        written.append(path)
        table_entries[name] = {"title": TABLE_TITLES[name], "path": output_name(path), "rows": int(len(frame))}
        table_html.append(f"<details><summary>{TABLE_TITLES[name]} ({len(frame)}행)</summary>{_html_table(frame)}"
                          f'<p><a href="{relative(path)}">표 CSV</a></p></details>')
    detail_sections = []
    for heading, name, note in SECTION_TABLES:
        detail_sections.append(f"<section><h2>{heading}</h2><p>{escape(note)}</p>{_html_table(case.tables[name])}</section>")
        markdown.extend([f"## {heading}", note, _markdown(case.tables[name])])
    markdown.extend(["## 분석표", *(f"- [{entry['title']}]({relative(output / entry['path'])})"
                                    for entry in table_entries.values())])
    status = "".join(f"<li>{escape(key)} {value}건</li>" for key, value in case.summary["crosscheck_status"].items())
    html = (
        '<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<meta name="robots" content="noindex"><title>{escape(TITLE)}</title>'
        f"<style>body{{margin:0;background:#f2f5f5;color:#162d36;font:16px/1.65 {KOREAN_CSS_FONT_STACK}}}"
        "main{max-width:1180px;margin:auto;padding:24px}section{background:white;margin:18px 0;padding:24px;"
        "overflow:auto;border-radius:12px}table{border-collapse:collapse;font-size:12.5px}"
        "th,td{border-bottom:1px solid #d5dbdb;padding:6px;text-align:left;vertical-align:top}a{color:#126c78}"
        ".private{background:#fff4e5;border-left:5px solid #b45f06;padding:12px 16px}"
        "summary{padding:8px 0;cursor:pointer}@media(max-width:650px){main,section{padding:14px}}</style><main>"
        f'<header><h1>{escape(TITLE)}</h1><p class="private">{escape(PRIVACY_NOTE)}</p>'
        f"<p>{escape(summary_text(case))}</p><p>{escape(JOIN_NOTE)}</p>"
        f"<p>출처 · {escape(case.source_title)}</p><p>원문 대조 결과</p><ul>{status}</ul>"
        '<p><a href="report.md">Markdown 보고서</a></p></header>'
        "<section><h2>사례 해석</h2>" + "".join(f"<p>{escape(p)}</p>" for p in case.summary["case_paragraphs"])
        + "</section>" + "".join(sections) + "".join(detail_sections)
        + "<section><h2>분석표</h2>" + "".join(table_html)
        + f"<p>재현 · <code>{escape(REPRODUCTION)}</code> (로컬 원본 필요)</p></section></main></html>"
    )
    html_path, md_path = report / "index.html", report / "report.md"
    html_path.write_text(html, encoding="utf-8")
    md_path.write_text("\n\n".join([*markdown, "## 재현", f"`{REPRODUCTION}` (로컬 원본 필요)"]) + "\n",
                       encoding="utf-8")
    written.extend([html_path, md_path])
    key_metrics = case.tables["key_metrics"].to_dict("records")
    manifest = {
        "title": TITLE, "status": "complete",
        "generated_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
        "summary": {key: value for key, value in case.summary.items() if key != "case_paragraphs"},
        "key_metrics": key_metrics,
        "source_title": case.source_title, "source_sha256": case.source_hash,
        "source_files": source_records(root, case),
        "privacy": {"public_release": False, "redistribution": "로컬 전용",
                    "disclosure_marks": case.summary["disclosure_marks"],
                    "git_excluded": ["data/raw/jeonju_recycling_policy/", "data/processed/jeonju_recycling_policy/",
                                     "outputs/"]},
        "figures": figure_entries, "tables": table_entries,
        "case_paragraphs": list(case.summary["case_paragraphs"]), "join_note": JOIN_NOTE,
        "comparison_note": COMPARISON_NOTE, "reproduction_command": REPRODUCTION,
        "artifacts": {output_name(path): sha256(path.read_bytes()).hexdigest() for path in written},
    }
    (report / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False, default=_json_default) + "\n",
        encoding="utf-8")
    return manifest


def _json_default(value):
    if pd.isna(value):
        return None
    if hasattr(value, "item"):
        return value.item()
    if hasattr(value, "isoformat"):
        return value.isoformat()
    raise TypeError(f"JSON 직렬화 불가: {type(value).__name__}")
