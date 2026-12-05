"""Render the local Eunpyeong Green Moamoa case as a self-contained, non-distributable report."""

import json
import math
import os
from datetime import datetime
from hashlib import sha256
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.io as pio

from .case_artifacts import current_report_path, source_records
from .eunpyeong_figures import export_static, plotly_case_figure
from .eunpyeong_green_moamoa import CASE_ID, JOIN_NOTE, TITLE


REPRODUCTION = "python run_statistical_analysis.py"
PRIVACY_NOTE = (
    "운영계획은 공개여부 비공개(5), 거점 명부는 공개 여부 미표기이며 배포 권한이 확인되지 않았습니다. 월별 결과보고는 "
    "대국민 공개 표시이지만 묶음 전체를 로컬 전용으로 다룹니다. 이 보고서와 파생 표·그림은 로컬 검토용이며 공개 "
    "저장소나 외부로 배포하지 않습니다."
)
COMPARISON_NOTE = (
    "구로·제주·수원·전주·은평 사례는 측정 단계, 단위(t·kg·L·설문 %·보고 참여인원), 모집단이 서로 달라 성과 수치를 "
    "비교하거나 순위를 매기지 않고 측정 구조만 나란히 둡니다."
)
LEVEL_NOTE = "검증 수준 · 직접 관측(원문 값) · 계획(운영계획) · 기술통계(관측값의 산술) · 가설(자료로 검증하지 않은 해석)"
TABLES = {
    # name: (title, nature)
    "key_metrics": ("발표용 핵심 수치", "관측·계획·기술통계 구분"),
    "data_quality": ("자료 품질 표", "검증"),
    "evidence_levels": ("검증 수준별 분석 범위", "해석 기준"),
    "monthly_series": ("월별 수거량·보고 참여인원(8월 결측 보존)", "관측 + 파생"),
    "dong_month_panel": ("행정동×월 관측", "관측"),
    "dong_summary": ("행정동별 규모·편차", "파생(기술통계)"),
    "monthly_dong_dispersion": ("월별 행정동 간 분산", "파생(기술통계)"),
    "association": ("참여인원–수거량 상관(기술적 연관)", "파생(기술통계)"),
    "weekday_comparison": ("목·금 요일 집단 비교(인과 해석 금지)", "파생(기술통계)"),
    "weekday_composition": ("요일 집단의 행정동 구성", "관측"),
    "annual_scope": ("2022~2023 연간 실적과 2024 제공월 실적(별도 표시)", "관측·계획 문서 인용"),
    "site_staff_counts": ("계획·보고·명부 거점과 인력", "계획·관측·파생"),
    "religious_sites": ("계획 종교시설 참여목록과 명부 비교", "계획·관측"),
    "per_site_scope": ("거점당 실적 범위 확인", "검증"),
    "per_site_reference": ("거점당 월 실적(범위 확인 시에만 참고)", "파생(참고)"),
    "site_inventory": ("거점 명부 스냅샷(지오코딩 안 함)", "관측(명부 스냅샷)"),
    "site_counts": ("명부 명칭별 행 수", "관측(명부 스냅샷)"),
    "operating_plan": ("운영계획 항목", "계획"),
    "operating_schedule": ("거점 유형별 운영 계획", "계획"),
    "staff": ("계획·보고 인력", "계획·관측"),
    "budget": ("계획 예산(실제 지출 아님)", "계획"),
    "closure_events": ("휴무·미운영 기록", "계획·관측"),
    "legal_basis": ("운영계획 인용 법적 근거", "계획"),
    "annual_history": ("2022~2023 연간 실적(원문)", "관측(계획 문서 인용)"),
    "monthly_results": ("월별 결과보고 원표", "관측"),
    "sum_audit": ("월별 합계 감사", "검증"),
    "weekday_aggregates": ("요일 집계 재계산 대조", "검증"),
    "case_comparison": ("5개 지역 사례의 측정 구조(순위 없음)", "해석 기준"),
    "readme_claims": ("자료 묶음 README 진술 대조", "검증"),
    "source_documents": ("원문 문서·해시·공개 표시", "검증"),
    "validation_checks": ("검증 규칙과 결과", "검증"),
    "source_crosscheck": ("전사값의 원문 텍스트 대조", "검증"),
}
SECTION_TABLES = (
    ("자료 품질 표", "data_quality",
     "결측, 운영일수 차이, 표 제목 범위, 계획·보고·명부 거점 수 차이, 종교시설 목록 차이, 명부 표기 문제, 측정 정의와 자료 공백을 "
     "원문 위치·처리 방식·검증 수준과 함께 기록합니다."),
    ("검증 수준별 분석 범위", "evidence_levels", LEVEL_NOTE),
    ("거점당 실적 범위 확인", "per_site_scope",
     "보고 총계와 보고 거점 수의 범위가 같다고 확인될 때만 거점당 월 실적을 참고 지표로 제시합니다."),
    ("2022~2023 연간 실적과 2024 제공월 실적", "annual_scope",
     "기간·거점 범위·인원 정의가 달라 같은 축의 증감으로 비교하지 않습니다."),
    ("5개 지역 사례의 측정 구조", "case_comparison", COMPARISON_NOTE),
    ("검증 규칙과 결과", "validation_checks", "원본 해시, 쪽수, 열 계약, 고유 키, 관측월·결측월, 비음수, 합계, 원문 텍스트 대조 결과입니다."),
)
DISPLAY_FIELDS = {
    "month": "월", "label": "연-월", "data_status": "자료 상태", "period_start": "운영 시작일", "period_end": "운영 종료일",
    "collection_kg": "수거량(kg)", "collection_t": "수거량(t, 단위 환산)", "participation_count": "보고 참여인원(명)",
    "kg_per_participation": "참여 1건당 수거량(kg/보고 참여, 파생)", "reported_sites": "보고 거점",
    "table_scope_label": "동별 실적표 제목", "note": "비고", "source_id": "원문", "page": "쪽",
    "year": "연도", "dong": "행정동", "reported_weekday_group": "요일 집단", "weekday_group": "요일 집단",
    "observed_months": "관측월 수", "collection_kg_total": "수거량 합계(kg)", "collection_kg_mean": "월평균 수거량(kg)",
    "collection_kg_sd": "수거량 표준편차(kg)", "collection_kg_cv_pct": "수거량 변동계수(%)",
    "collection_kg_min": "최소 수거량(kg)", "collection_kg_min_month": "최소 월", "collection_kg_max": "최대 수거량(kg)",
    "collection_kg_max_month": "최대 월", "collection_kg_median": "수거량 중앙값(kg)",
    "collection_kg_min_dong": "최소 행정동", "collection_kg_max_dong": "최대 행정동",
    "participation_total": "보고 참여인원 합계(명)", "participation_mean": "월평균 보고 참여인원(명)",
    "participation_sd": "참여인원 표준편차(명)", "participation_cv_pct": "참여인원 변동계수(%)",
    "participation_min": "최소 참여인원(명)", "participation_max": "최대 참여인원(명)",
    "collection_share_pct": "수거량 비중(%)", "participation_share_pct": "참여인원 비중(%)", "dong_count": "행정동 수",
    "scope": "범위", "unit_of_observation": "관측 단위", "n": "n", "pearson_r": "Pearson r", "spearman_rho": "Spearman ρ",
    "significance": "유의확률", "interpretation_guard": "해석 제한", "period": "기간", "observations": "관측 수",
    "collection_kg_per_dong_month": "동-월 평균 수거량(kg)", "participation_per_dong_month": "동-월 평균 참여인원(명)",
    "dongs": "행정동", "operating_sessions": "운영회차", "source": "자료", "sites": "거점", "staff": "인력",
    "operation_count": "운영횟수", "people": "인원", "people_definition": "인원 정의", "level": "검증 수준",
    "comparison_rule": "비교 규칙", "kind": "구분", "item": "항목", "value": "값", "unit": "단위",
    "facility": "시설", "in_plan": "계획 목록", "in_inventory": "명부", "plan_address": "계획 주소",
    "inventory_address": "명부 주소", "inventory_site_id": "명부 site_id", "status": "상태", "criterion": "기준",
    "satisfied": "충족", "evidence": "근거", "rule": "규칙", "result": "결과", "reported_collection_kg": "보고 수거량(kg)",
    "kg_per_reported_site": "보고 거점당 수거량(kg, 참고)", "site_id": "site_id", "source_label": "원문 표기",
    "address_raw": "주소(원문)", "label_type": "표기 유형", "label_issue": "표기 문제", "geocoded": "지오코딩",
    "snapshot_status": "명부 성격", "listed_rows": "명부 행 수", "field": "항목", "value_number": "수치",
    "plan_status": "성격", "site_type": "거점 유형", "planned_site_count": "계획 거점 수", "days_per_week": "주당 운영일",
    "days": "운영 요일(원문)", "start_time": "시작", "end_time": "종료", "weekdays": "운영 요일",
    "in_dong_weekday_table": "동별 표 요일 안", "schedule_status": "성격", "role": "역할", "count": "인원(명)",
    "staff_status": "성격", "category": "구분", "amount_krw": "금액(원)", "fund": "재원",
    "aggregation_group": "집계 구분", "summed_in_total": "총액 합산", "share_of_main_total_pct": "본예산 대비(%)",
    "budget_status": "예산 성격", "start_date": "시작일", "end_date": "종료일", "event": "사건", "start": "시작",
    "end": "종료", "event_status": "성격", "law": "법령", "article": "조문", "description": "내용",
    "version_verified": "버전 검증", "verification_note": "검증 메모", "staff_reported": "인력(원문 표)",
    "visit_count": "방문인원(명)", "approval_date": "결재일자", "document_number_suffix": "문서번호",
    "reported_staff": "보고 인력", "reported_participation_count": "보고 참여인원(명)",
    "reported_kg": "공식 수거량(kg)", "reported_participation": "공식 참여인원(명)", "dong_sum_kg": "동 합계 수거량(kg)",
    "dong_sum_participation": "동 합계 참여인원(명)", "difference_kg": "차이(kg)", "difference_participation": "차이(명)",
    "audit_status": "감사 결과", "case": "사례", "reference_period": "관측 시점", "measurement_stage": "측정 단계",
    "population": "모집단·채널", "claim": "진술", "expected_text": "확인한 표현", "found": "일치", "filename": "파일",
    "access_mark": "공개 표시", "document_number": "문서번호", "sha256": "SHA-256", "pages": "쪽수",
    "sha256_verified": "해시 검증", "target": "대상", "detail": "세부", "table": "표", "key": "키", "basis": "근거",
    "limitation": "해석 한계", "subject": "대상", "handling": "처리",
}


def display_table(name, frame):
    return frame.rename(columns=DISPLAY_FIELDS)


def case_report_path(root, output, case):
    return current_report_path(root, output, case, CASE_ID)


def summary_text(case):
    row = case.summary
    per_site = "참고 지표로 제시" if row["per_site_metric_presented"] else "범위 일치 미확인으로 산출하지 않음"
    return (
        f"{row['year']}년 결과보고 {row['reported_month_count']}건({', '.join(f'{m}월' for m in row['missing_months'])} 미제공)의 "
        f"{row['dong_count']}개 행정동 수거량 합계는 {row['collection_kg_total']:,}kg, 보고 참여인원 합계는 "
        f"{row['participation_total']:,}명(중복 참여 가능)이며 참여 1건당 {row['kg_per_participation']:.2f}kg입니다. "
        f"동-월 참여인원과 수거량의 Pearson r는 {row['pearson_r_dong_month']:.2f}(기술적 연관)입니다. "
        f"계획 {row['plan_sites']}개소·보고 {'/'.join(map(str, row['reported_sites_values']))}거점·명부 "
        f"{row['inventory_rows']}행은 별도 보존했고 거점당 월 실적은 {per_site}."
    )


def summary_block(case, csv_link, case_link=None, *, heading=2, title=TITLE):
    links = [("발표용 핵심 수치 CSV", csv_link)]
    if case_link:
        links.append(("은평구 사례 전체 보고서", case_link))
    paragraphs = (summary_text(case), case.summary["case_paragraphs"][2], JOIN_NOTE, PRIVACY_NOTE,
                  f"출처 · {case.source_title}")
    md_links = " · ".join(f"[{label}]({href})" for label, href in links)
    html_links = " · ".join(f'<a href="{escape(href, quote=True)}">{label}</a>' for label, href in links)
    return (
        f"{'#' * heading} {title}\n\n" + "\n\n".join(paragraphs) + f"\n\n{md_links}\n",
        f"<h{heading}>{escape(title)}</h{heading}>" + "".join(f"<p>{escape(p)}</p>" for p in paragraphs)
        + f"<p>{html_links}</p>",
    )


def _html_table(frame):
    return display_table("", frame).to_html(index=False, na_rep="결측·해당 없음", float_format=lambda x: f"{x:,.3f}")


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
    markdown = [f"# {TITLE}", PRIVACY_NOTE, summary_text(case), JOIN_NOTE, LEVEL_NOTE, f"출처 · {case.source_title}",
                "## 사례 해석", *case.summary["case_paragraphs"]]
    for index, result in enumerate(case.figures, 1):
        base = figures / result.analysis_id
        csv = tables / f"{result.analysis_id}_plot.csv"
        result.plot.assign(source=" · ".join(result.sources), reference_scope=result.year_label, unit=result.unit,
                           limitation=result.extra["plot_note"]).to_csv(csv, index=False, encoding="utf-8-sig")
        static = export_static(result, base, output_root=output, number=f"은평 {index}")
        figure = plotly_case_figure(result)
        plot_json = base.with_suffix(".json")
        figure.write_json(plot_json)
        written.extend([csv, plot_json, *static.values()])
        fragment = pio.to_html(figure, include_plotlyjs=index == 1, full_html=False, div_id=result.analysis_id)
        links = [("그래프 수치 CSV", csv), ("PNG 600 DPI", static["png"]), ("SVG", static["svg"]),
                 ("논문용 PDF", static["pdf"]), ("그림 캡션", static["caption"])]
        sections.append(
            f"<section><h2>그림 은평 {index}. {escape(result.title)}</h2><p>{escape(result.interpretation)}</p>"
            f"{fragment}<p>" + " · ".join(f'<a href="{relative(p)}">{label}</a>' for label, p in links) + "</p><ul>"
            + "".join(f"<li>{escape(note)}</li>" for note in result.limitations) + "</ul></section>")
        markdown.extend([f"## 그림 은평 {index}. {result.title}", result.interpretation,
                         f"![{result.title}]({relative(static['png'])})",
                         " · ".join(f"[{label}]({relative(p)})" for label, p in links), *result.limitations])
        figure_entries.append({
            "id": result.analysis_id, "number": f"은평 {index}", "title": result.title, "scope": result.year_label,
            "source": " · ".join(result.sources), "unit": result.unit, "interpretation": result.interpretation,
            "limitations": result.limitations, "png": output_name(static["png"]), "svg": output_name(static["svg"]),
            "pdf": output_name(static["pdf"]), "caption": output_name(static["caption"]),
            "static": {key: output_name(path) for key, path in static.items()},
            "figure_json": output_name(plot_json), "plot_csv": output_name(csv),
        })

    table_entries, table_html = {}, []
    for name, frame in case.tables.items():
        title, nature = TABLES[name]
        path = tables / f"{name}.csv"
        frame.to_csv(path, index=False, encoding="utf-8-sig")
        written.append(path)
        table_entries[name] = {"title": title, "nature": nature, "path": output_name(path), "rows": int(len(frame))}
        table_html.append(f"<details><summary>{escape(title)} · {escape(nature)} ({len(frame)}행)</summary>"
                          f'{_html_table(frame)}<p><a href="{relative(path)}">표 CSV</a></p></details>')
    detail_sections = []
    for heading, name, note in SECTION_TABLES:
        detail_sections.append(f"<section><h2>{heading}</h2><p>{escape(note)}</p>{_html_table(case.tables[name])}</section>")
        markdown.extend([f"## {heading}", note, _markdown(case.tables[name])])
    markdown.extend(["## 분석표", *(f"- [{entry['title']}]({relative(output / entry['path'])}) · {entry['nature']}"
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
        f"<p>{escape(summary_text(case))}</p><p>{escape(JOIN_NOTE)}</p><p>{escape(LEVEL_NOTE)}</p>"
        f"<p>출처 · {escape(case.source_title)}</p><p>원문 텍스트 대조 결과</p><ul>{status}</ul>"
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
    manifest = {
        "title": TITLE, "status": "complete",
        "generated_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
        "summary": {key: value for key, value in case.summary.items() if key != "case_paragraphs"},
        "key_metrics": case.tables["key_metrics"].to_dict("records"),
        "source_title": case.source_title, "source_sha256": case.source_hash,
        "source_files": source_records(root, case),
        "privacy": {"public_release": False, "redistribution": "로컬 전용",
                    "disclosure_marks": case.summary["disclosure_marks"],
                    "git_excluded": [f"data/raw/{CASE_ID}/", f"data/processed/{CASE_ID}/", "outputs/"]},
        "figures": figure_entries, "tables": table_entries,
        "case_paragraphs": list(case.summary["case_paragraphs"]), "join_note": JOIN_NOTE,
        "comparison_note": COMPARISON_NOTE, "level_note": LEVEL_NOTE, "reproduction_command": REPRODUCTION,
        "artifacts": {output_name(path): sha256(path.read_bytes()).hexdigest() for path in written},
    }
    (report / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False, default=_json_default) + "\n",
        encoding="utf-8")
    return manifest


def _json_default(value):
    if value is None or (isinstance(value, float) and math.isnan(value)) or value is pd.NA:
        return None
    if hasattr(value, "item"):
        return value.item()
    if hasattr(value, "isoformat"):
        return value.isoformat()
    raise TypeError(f"JSON 직렬화 불가: {type(value).__name__}")
