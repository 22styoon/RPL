"""Publication tables, charts and offline report for the Jeju City case."""

import json
import os
from datetime import datetime
from hashlib import sha256
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

import plotly.io as pio

from src.model import ROOT

from .case_artifacts import current_report_path, source_records
from .jeju_recycling_center import (
    CASE_ID, CASE_PARAGRAPHS, CLEANHOUSE_NOTE, JOIN_NOTE, TITLE, load_case,
)


REPRODUCTION = r".\.venv\Scripts\python run_statistical_analysis.py"
TABLE_TITLES = {
    "key_metrics": "발표용 핵심 수치",
    "installations": "연도별 신규·누적 설치와 실제 운영 수",
    "collection_totals": "6품목 연간 수거량과 전년 대비 증감률",
    "collection_material": "품목별 수거량·구성비·전년 대비 변화",
    "center_locations": "센터 설치 입지",
    "cleanhouse_snapshots": "클린하우스 두 기준일 원표",
    "cleanhouse_change": "클린하우스 유형·설치 장소별 순변화",
    "cleanhouse_composition": "유형·설치 장소별 구성비",
    "operations": "2026년 운영 기준과 인력 구조",
    "reward_rules": "2026년 회수통합보상제",
    "special_programs": "특수시책과 무상 배출 품목",
    "policy_context": "원문에 기록된 추진 배경과 사업 설명",
}
DISPLAY_FIELDS = {
    "year": "연도", "as_of": "기준", "source_page": "원문 쪽",
    "installed_count": "신규 설치(개소)", "cumulative_installed_count": "누적 설치(개소)",
    "operating_count": "실제 운영(개소)", "partial_year": "부분연도",
    "reported_total_kg": "원문 합계(kg)", "sum_material_kg": "품목 합계(kg)",
    "difference_kg": "합계 차이(kg)", "yoy_change_pct": "전년 대비(%)",
    "material": "원문 품목", "mass_kg": "수거량(kg)", "share_pct": "구성비(%)",
    "share_change_pp": "전년 대비 구성비(%p)", "scope": "범위", "measurement_stage": "측정단계",
    "area": "지역 유형", "total": "합계(개소)", "road": "도로", "parking_lot": "주차장",
    "park": "공원", "other": "기타", "roofed": "비가림", "rack": "거치대", "source_note": "원문 표기",
    "classification": "구분", "item": "항목", "count": "개소 수",
    "net_change": "순변화(개소)", "change_pct": "변화율(%)",
    "parameter": "운영 항목", "value": "값", "unit": "단위", "note": "비고",
    "regime": "보상 구분", "min_kg_inclusive": "하한 포함(kg)", "max_kg_exclusive": "상한 미만(kg)",
    "bags_10l": "10L 봉투(매)", "point_krw": "현금성 포인트(원)",
    "program": "특수시책", "description": "설명", "category": "구분",
    "statement": "원문 내용", "evidence_type": "근거 유형",
}


def display_table(name, frame):
    result = frame.copy()
    if name == "reward_rules":
        result["max_kg_exclusive"] = result.max_kg_exclusive.astype("Int64").astype("string").fillna("상한 없음")
    return result.rename(columns=DISPLAY_FIELDS)


def summary_text(case):
    row = case.summary
    return (
        f"2026년 11월 설치 {row['installed_count']}개소, 실제 운영 {row['operating_count']}개소, "
        f"채용 {row['staff_count']}명입니다. 2024년 센터 6품목 수거량은 "
        f"{row['collection_kg_by_year']['2024']:,}kg으로 전년 대비 {row['collection_2024_yoy_pct']:+.2f}%였습니다. "
        f"클린하우스는 두 기준일 사이 {abs(row['cleanhouse_net_change']):,}개소 "
        f"({abs(row['cleanhouse_change_pct']):.2f}%) 순감소했습니다."
    )


def summary_block(case, csv_link, case_link=None, *, heading=2, title=TITLE):
    """A compact case section usable in both statistical and regional reports."""
    link = [("발표용 핵심 수치 CSV", csv_link)]
    if case_link:
        link.append(("제주시 사례 전체 보고서", case_link))
    links_md = " · ".join(f"[{label}]({href})" for label, href in link)
    links_html = " · ".join(f'<a href="{escape(href, quote=True)}">{label}</a>' for label, href in link)
    source = f"출처 · {case.source_title} 1~4쪽"
    paragraphs = (summary_text(case), CASE_PARAGRAPHS[1], JOIN_NOTE, source)
    md = f"{'#' * heading} {title}\n\n" + "\n\n".join(paragraphs) + f"\n\n{links_md}\n"
    html = (f'<h{heading}>{escape(title)}</h{heading}>'
            + "".join(f"<p>{escape(note)}</p>" for note in paragraphs)
            + f"<p>{links_html}</p>")
    return md, html


def case_report_path(root, output, case):
    """Only link a previously generated case report if its sources match."""
    return current_report_path(root, output, case, CASE_ID)


def write_case(root, output, case):
    # Reuse the statistical pipeline's renderers rather than defining a second style.
    from .pipeline import _markdown_table, plotly_figure, save_static
    from src.visualization.fonts import KOREAN_CSS_FONT_STACK

    reports = output / "reports" / CASE_ID
    figures = output / "figures" / CASE_ID
    tables = output / "tables" / CASE_ID
    raw = tables / "source_csv"
    for directory in (reports, figures, raw):
        directory.mkdir(parents=True, exist_ok=True)

    def relative(path):
        return Path(os.path.relpath(path, reports)).as_posix()

    def output_name(path):
        return path.relative_to(output).as_posix()

    original_csv = {}
    for path in case.inputs:
        if path.suffix == ".csv":
            export = raw / path.name
            export.write_bytes(path.read_bytes())
            original_csv[path.name] = export

    table_paths = {}
    for name, frame in case.tables.items():
        path = tables / f"{name}.csv"
        frame.to_csv(path, index=False, encoding="utf-8-sig")
        table_paths[name] = path

    sections = []
    md = [f"# {TITLE}", summary_text(case), JOIN_NOTE, f"출처 · {case.source_title} 1~4쪽",
          "## 사회기술시스템 사례", *CASE_PARAGRAPHS, CLEANHOUSE_NOTE]
    figure_entries = []
    for index, result in enumerate(case.figures):
        base = figures / result.analysis_id
        plot = tables / f"{result.analysis_id}_plot.csv"
        plot_data = result.plot.assign(
            source=case.source_title, source_page=result.extra["source_page"],
            reference_scope=result.year_label, unit=result.unit, limitation=result.extra["plot_note"],
        )
        plot_data.to_csv(plot, index=False, encoding="utf-8-sig")
        static = save_static(result, base, output_root=output, caption_number=f"제주 {index + 1}")
        figure = plotly_figure(result)
        figure.write_json(base.with_suffix(".json"))
        fragment = pio.to_html(figure, full_html=False, include_plotlyjs=index == 0, div_id=result.analysis_id)
        links = [(label, relative(static[key])) for key, label in
                 (("png", "PNG"), ("svg", "SVG"), ("pdf", "논문용 PDF"), ("caption", "그림 캡션"))]
        links.append(("그래프 수치 CSV", relative(plot)))
        actions = " · ".join(f'<a href="{href}">{label}</a>' for label, href in links)
        notes = "".join(f"<li>{escape(note)}</li>" for note in result.limitations)
        sections.append(f"<section><h2>{escape(result.title)}</h2><p>{escape(result.interpretation)}</p>"
                        f"{fragment}<p>{actions}</p><ul>{notes}</ul></section>")
        md.extend([f"## {result.title}", result.interpretation,
                   f"![{result.title}]({relative(base.with_suffix('.png'))})",
                   " · ".join(f"[{label}]({href})" for label, href in links), *result.limitations])
        figure_entries.append({
            "id": result.analysis_id, "title": result.title,
            "figure_json": output_name(base.with_suffix(".json")),
            "png": output_name(base.with_suffix(".png")), "svg": output_name(base.with_suffix(".svg")),
            "static": {key: output_name(path) for key, path in static.items()},
            "plot_csv": output_name(plot), "interpretation": result.interpretation,
            "source": result.sources[0], "unit": result.unit, "scope": result.year_label,
            "limitations": result.limitations,
        })

    table_entries = {}
    table_sections = []
    for name, path in table_paths.items():
        shown = display_table(name, case.tables[name])
        title = TABLE_TITLES[name]
        table_entries[name] = {"title": title, "path": output_name(path)}
        table_sections.append(f'<details><summary>{title}</summary>'
                              f'{shown.to_html(index=False, na_rep="미상", float_format=lambda value: f"{value:,.2f}")}'
                              f'<p><a href="{relative(path)}">{title} CSV</a></p></details>')
        md.extend([f"## {title}", f"[{title} CSV]({relative(path)})", _markdown_table(shown)])
    original_links = " · ".join(f'<a href="{relative(p)}">{p.name}</a>' for p in sorted(original_csv.values()))
    cases_html = "".join(f"<p>{escape(paragraph)}</p>" for paragraph in (*CASE_PARAGRAPHS, CLEANHOUSE_NOTE, JOIN_NOTE))
    metrics = case.tables["key_metrics"].to_html(index=False)
    page = (
        '<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{TITLE}</title><style>body{{font:16px/1.65 {KOREAN_CSS_FONT_STACK};background:#f2f5f5;"
        "color:#162d36;margin:0}main{max-width:1160px;margin:auto;padding:24px}section{background:white;"
        "padding:24px;margin:18px 0;border-radius:12px;overflow:auto}a{color:#126c78}"
        "table{border-collapse:collapse;font-size:13px}th,td{border-bottom:1px solid #ddd;padding:6px;text-align:left}"
        "summary{padding:8px 0;cursor:pointer}</style><main>"
        f"<header><h1>{TITLE}</h1><p>{escape(summary_text(case))}</p>"
        f"<p>출처 · {escape(case.source_title)} 1~4쪽 · PDF SHA-256 <code>{case.source_hash}</code></p>"
        '<p><a href="report.md">Markdown 보고서</a></p></header>'
        f'<section><h2>발표용 핵심 수치</h2>{metrics}<p><a href="{relative(table_paths["key_metrics"])}">핵심 수치 CSV</a></p></section>'
        f"<section><h2>사회기술시스템 사례</h2>{cases_html}</section>"
        + "".join(sections) + "<section><h2>분석표와 수록 원자료 CSV</h2>" + "".join(table_sections)
        + f"<p>{original_links}</p><p>재현 · <code>{escape(REPRODUCTION)}</code></p></section></main></html>"
    )
    (reports / "index.html").write_text(page, encoding="utf-8")
    (reports / "report.md").write_text("\n\n".join([*md, "## 재현", f"`{REPRODUCTION}`"]) + "\n", encoding="utf-8")
    manifest = {
        "status": "complete", "title": TITLE,
        "generated_at": datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
        "summary": case.summary, "source_title": case.source_title, "source_sha256": case.source_hash,
        "source_files": source_records(root, case), "figures": figure_entries, "tables": table_entries,
        "original_csv": {name: output_name(path) for name, path in sorted(original_csv.items())},
        "case_paragraphs": CASE_PARAGRAPHS, "join_note": JOIN_NOTE, "cleanhouse_note": CLEANHOUSE_NOTE,
        "reproduction_command": REPRODUCTION,
    }
    manifest["artifacts"] = {output_name(p): sha256(p.read_bytes()).hexdigest()
                             for path in (reports, figures, tables)
                             for p in sorted(path.rglob("*")) if p.is_file() and p.name != "manifest.json"}
    (reports / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                                           encoding="utf-8")
    return manifest
