"""Render the supplied Suwon case as a local, self-contained Plotly report."""

import json
import os
from datetime import datetime
from hashlib import sha256
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

import plotly.io as pio

from .case_artifacts import current_report_path, source_records
from .suwon_recycling_stations import CASE_ID, CASE_PARAGRAPHS, FACILITY_NOTE, JOIN_NOTE, TITLE


REPRODUCTION = r".\.venv\Scripts\python run_statistical_analysis.py"
REPORT_NOTES = (*CASE_PARAGRAPHS, FACILITY_NOTE)
TABLE_TITLES = {
    "key_metrics": "발표용 핵심 수치",
    "facility_counts": "구별·유형별 시설 수",
    "facility_locations": "전체 시설 주소",
    "facility_changes": "2024년 신규 설치 주소",
    "operation_standards": "운영 및 도우미 근무 기준",
    "accepted_materials": "시설별 배출 가능 품목",
    "operations_comparison": "시설 유형별 운영 기준과 배출 품목 비교",
    "collection_totals": "분기 및 연간 4품목 수거량 합계(L)",
    "collection_by_material": "품목별 수거량(L)",
    "collection_annual_audit": "연간 값과 분기 합산 대조(L)",
    "annual_composition": "연간 4품목 내부 수거 구성비",
    "quarterly_composition": "분기별 4품목 내부 수거 구성비",
    "policy_comparison": "구로·제주·수원 정책 구조 비교",
}
DISPLAY_FIELDS = {
    "year": "연도", "month": "월", "facility_type": "시설 유형", "district": "구",
    "count": "시설 수(개소)", "facility_id": "시설 ID", "city": "시", "dong": "동",
    "address_original": "원문 주소", "target": "대상", "note": "비고", "change": "변동",
    "exact_date": "정확한 설치일", "parameter": "운영 항목", "value": "값",
    "unit": "단위", "source_section": "원문 절", "material": "원문 품목",
    "period": "기간", "scope": "관측 범위", "reported_total_L": "원문 합계(L)",
    "material_sum_L": "품목 합계(L)", "difference_L": "차이(L)", "volume": "수거량(L)",
    "field": "항목", "annual_reported_L": "원문 연간(L)", "quarter_sum_L": "분기 합(L)",
    "share_pct": "4품목 구성비(%)",
    "case": "사례", "reference_period": "관측 시점", "discharge": "배출 방식",
    "operating_hours": "시설 개방시간", "staffing": "인력", "materials": "대상 품목",
    "measurement_stage": "측정단계", "source": "출처",
}


def display_table(name, frame):
    if name == "facility_changes":
        frame = frame.assign(exact_date=frame.exact_date.replace("", "미확인").fillna("미확인"))
    return frame.rename(columns=DISPLAY_FIELDS)


def case_report_path(root, output, case):
    return current_report_path(root, output, case, CASE_ID)


def summary_text(case):
    row = case.summary
    return (
        f"2024년 12월 시설 {row['facility_count']}개소, "
        f"2024년 신규 설치 {row['new_facilities_count']}개소입니다. "
        f"두 유형의 2024년 수거량은 원문 네 품목 합계 {row['annual_volume_L']:,}L입니다."
    )


def summary_block(case, csv_link, case_link=None, *, heading=2, title=TITLE):
    links = [("발표용 핵심 수치 CSV", csv_link)]
    if case_link:
        links.append(("수원시 사례 전체 보고서", case_link))
    paragraphs = (summary_text(case), CASE_PARAGRAPHS[1], JOIN_NOTE, f"출처 · {case.source_title} 1~3절")
    md_links = " · ".join(f"[{label}]({href})" for label, href in links)
    html_links = " · ".join(f'<a href="{escape(href, quote=True)}">{label}</a>' for label, href in links)
    return (
        f"{'#' * heading} {title}\n\n" + "\n\n".join(paragraphs) + f"\n\n{md_links}\n",
        f"<h{heading}>{escape(title)}</h{heading}>"
        + "".join(f"<p>{escape(text)}</p>" for text in paragraphs)
        + f"<p>{html_links}</p>",
    )


def write_case(root, output, case):
    from .pipeline import _markdown_table, plotly_figure, save_static
    from src.visualization.fonts import KOREAN_CSS_FONT_STACK

    report = output / "reports" / CASE_ID
    tables = output / "tables" / CASE_ID
    figures = output / "figures" / CASE_ID
    original = tables / "source_csv"
    for folder in (report, original, figures):
        folder.mkdir(parents=True, exist_ok=True)

    def relative(path):
        return Path(os.path.relpath(path, report)).as_posix()

    def output_name(path):
        return path.relative_to(output).as_posix()

    written = []
    original_paths = {}
    for path in case.inputs:
        if path.suffix == ".csv":
            target = original / path.name
            target.write_bytes(path.read_bytes())
            original_paths[path.name] = output_name(target)
            written.append(target)
    sections = []
    markdown = [f"# {TITLE}", summary_text(case), JOIN_NOTE, f"출처 · {case.source_title} 1~3절",
                f"원문 SHA-256 · `{case.source_hash}`", "## 운영 방식과 비교 범위", *REPORT_NOTES]
    figure_entries = []
    for index, result in enumerate(case.figures):
        base = figures / result.analysis_id
        png, svg, plot_json = (base.with_suffix(ext) for ext in (".png", ".svg", ".json"))
        csv = tables / f"{result.analysis_id}_plot.csv"
        result.plot.assign(
            source=case.source_title, source_section=result.extra["source_section"],
            reference_scope=result.year_label, unit=result.unit, limitation=result.extra["plot_note"],
        ).to_csv(csv, index=False, encoding="utf-8-sig")
        figure = plotly_figure(result)
        figure.write_json(plot_json)
        static = save_static(result, base, output_root=output, caption_number=f"수원 {index + 1}")
        written.extend([csv, plot_json, *static.values()])
        fragment = pio.to_html(figure, include_plotlyjs=index == 0, full_html=False, div_id=result.analysis_id)
        links = [("수치 CSV", csv), ("PNG", png), ("SVG", svg),
                 ("논문용 PDF", static["pdf"]), ("그림 캡션", static["caption"])]
        html_links = " · ".join(f'<a href="{relative(path)}">{label}</a>' for label, path in links)
        md_links = " · ".join(f"[{label}]({relative(path)})" for label, path in links)
        limits = "".join(f"<li>{escape(note)}</li>" for note in result.limitations)
        sections.append(f"<section><h2>{escape(result.title)}</h2><p>{escape(result.interpretation)}</p>"
                        f"{fragment}<p>{html_links}</p><ul>{limits}</ul></section>")
        markdown.extend([f"## {result.title}", result.interpretation, f"![{result.title}]({relative(png)})",
                         md_links, *result.limitations])
        figure_entries.append({
            "id": result.analysis_id, "title": result.title, "scope": result.year_label,
            "source": result.sources[0], "unit": result.unit, "limitations": result.limitations,
            "interpretation": result.interpretation, "png": output_name(png), "svg": output_name(svg),
            "static": {key: output_name(path) for key, path in static.items()},
            "figure_json": output_name(plot_json), "plot_csv": output_name(csv),
        })

    table_entries = {}
    table_html = []
    for name, frame in case.tables.items():
        path = tables / f"{name}.csv"
        frame.to_csv(path, index=False, encoding="utf-8-sig")
        written.append(path)
        title = TABLE_TITLES[name]
        shown = display_table(name, frame)
        table_entries[name] = {"title": title, "path": output_name(path)}
        table_html.append(f'<details><summary>{title}</summary>'
                          f'{shown.to_html(index=False, na_rep="미확인", float_format=lambda x: f"{x:,.2f}")}'
                          f'<p><a href="{relative(path)}">표 CSV</a></p></details>')
        markdown.extend([f"## {title}", f"[표 CSV]({relative(path)})", _markdown_table(shown)])

    paragraphs = "".join(f"<p>{escape(note)}</p>" for note in (*REPORT_NOTES, JOIN_NOTE))
    html = (
        '<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{TITLE}</title>"
        f"<style>body{{margin:0;background:#f2f5f5;color:#162d36;font:16px/1.65 {KOREAN_CSS_FONT_STACK}}}"
        "main{max-width:1160px;margin:auto;padding:24px}section{background:white;margin:18px 0;padding:24px;"
        "overflow:auto;border-radius:12px}table{border-collapse:collapse;font-size:13px}"
        "th,td{border-bottom:1px solid #d5dbdb;padding:6px;text-align:left}a{color:#126c78}"
        "summary{padding:8px 0;cursor:pointer}@media(max-width:650px){main,section{padding:14px}}</style><main>"
        f"<header><h1>{TITLE}</h1><p>{escape(summary_text(case))}</p>"
        f"<p>출처 · {escape(case.source_title)} 1~3절 · SHA-256 <code>{case.source_hash}</code></p>"
        '<p><a href="report.md">Markdown 보고서</a></p></header>'
        f'<section><h2>운영 방식과 비교 범위</h2>{paragraphs}</section>'
        + "".join(sections) + '<section><h2>분석표</h2>' + "".join(table_html)
        + f"<p>재현 · <code>{escape(REPRODUCTION)}</code></p></section></main></html>"
    )
    html_path, md_path = report / "index.html", report / "report.md"
    html_path.write_text(html, encoding="utf-8")
    md_path.write_text("\n\n".join([*markdown, "## 재현", f"`{REPRODUCTION}`"]) + "\n", encoding="utf-8")
    written.extend([html_path, md_path])
    manifest = {
        "title": TITLE, "status": "complete",
        "generated_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
        "summary": case.summary, "source_title": case.source_title, "source_sha256": case.source_hash,
        "source_files": source_records(root, case), "figures": figure_entries, "tables": table_entries,
        "original_csv": original_paths,
        "case_paragraphs": REPORT_NOTES, "join_note": JOIN_NOTE, "reproduction_command": REPRODUCTION,
        "artifacts": {output_name(path): sha256(path.read_bytes()).hexdigest() for path in written},
    }
    (report / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8",
    )
    return manifest
