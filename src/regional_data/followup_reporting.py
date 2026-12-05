"""Display program performance and GIS evidence alongside regional outcomes."""
from hashlib import sha256
from html import escape

from src.analysis.jeju_recycling_center import CASE_ID as JEJU_CASE_ID, load_case as load_jeju_case
from src.analysis.case_artifacts import current_report_path, source_records
from src.analysis.jeju_report import summary_block as jeju_summary_block
from src.analysis.suwon_recycling_stations import CASE_ID as SUWON_CASE_ID, load_case as load_suwon_case
from src.analysis.suwon_report import summary_block as suwon_summary_block
from src.analysis.jeonju_recycling_policy import CASE_ID as JEONJU_CASE_ID, load_case as load_jeonju_case
from src.analysis.jeonju_report import summary_block as jeonju_summary_block
from src.analysis.eunpyeong_green_moamoa import CASE_ID as EUNPYEONG_CASE_ID, load_case as load_eunpyeong_case
from src.analysis.eunpyeong_report import summary_block as eunpyeong_summary_block

from .gis_boundary import assess_gis_boundary
from .operating_policy import load_operating_policy_evidence

POLICY_CONFIG = "configs/regional_operating_policy_evidence_2024.yaml"
POLICY_TABLES = (
    "operating_policy_performance",
    "operating_policy_household_join_exclusions",
)
TITLE = "운영정책과 자체 성과"
POLICY_SCOPE = (
    "사업 참여 매장의 판매·반환 집계입니다. 시군구 전체 연간 생활폐기물 "
    "물질재활용 처리량과는 대상, 기간, 단위가 달라 별도 집계합니다. "
    "아래 컵 수량은 공표치의 만 개 단위를 개수로 표시합니다."
)
DISPLAY_FIELDS = {
    "policy_name": "정책",
    "geography": "지역",
    "period_start": "집계 시작일",
    "period_end": "집계 종료일",
    "cups_sold": "판매량(개)",
    "cups_returned": "반환량(개)",
    "cup_return_rate_percent": "반환율(%)",
}


def program_evidence(root):
    path = root / POLICY_CONFIG
    return load_operating_policy_evidence(path) if path.is_file() else None


def program_summary(evidence):
    return {
        "operating_policy_verified_count": len(evidence.policies) if evidence else 0,
        "operating_policy_performance_rows": len(evidence.performance) if evidence else 0,
    }


def program_display(evidence):
    return evidence.performance[list(DISPLAY_FIELDS)].rename(columns=DISPLAY_FIELDS)


def write_program_tables(evidence, directory):
    frames = dict(zip(POLICY_TABLES, (evidence.performance, evidence.household_join_exclusions)))
    for name, frame in frames.items():
        frame.to_csv(directory / f"{name}.csv", index=False, encoding="utf-8-sig")
    return frames


def gis_note(gis):
    if gis["verified"]:
        summary = gis["summary"]
        return (
            f"GIS {summary['reference_date']} 자료에서 "
            f"{summary['statistical_unit_count']}개 통계단위의 도형을 확인했습니다. "
            "기준일의 도형과 통계지역 대응을 다룹니다."
        )
    if gis["status"] == "source_pending":
        return "공식 2024년 GIS 도형 원본과 기준일 정보 확보가 필요합니다."
    return "GIS 검증 보류 (" + gis["status"] + "). " + " / ".join(gis["reasons"])


def followup_report(root, tables, summary, files, *, gis=None):
    """Expose results and CSV lineage in both offline report formats."""
    evidence = program_evidence(root)
    if gis is None:
        gis = assess_gis_boundary(root)
    summary.update(program_summary(evidence))
    summary["gis_boundary_status"] = gis["status"]
    summary["gis_boundary_verified"] = gis["verified"]
    summary["gis_boundary_summary"] = gis.get("summary", {})
    summary["gis_boundary_reasons"] = gis["reasons"]
    markdown = [f"\n## GIS 경계\n\n{gis_note(gis)}\n"]
    section = f"<section><h2>GIS 경계</h2><p>{escape(gis_note(gis))}</p></section>"
    if evidence is None:
        return _with_local_cases(root, tables, summary, files, markdown, section)

    source_bytes = (root / POLICY_CONFIG).read_bytes()
    summary["source_files"][POLICY_CONFIG] = {"sha256": sha256(source_bytes).hexdigest(), "bytes": len(source_bytes)}
    files.update(write_program_tables(evidence, tables))

    link_prefix = f"../../tables/{tables.name}"
    labels = ("사업 자체 성과 CSV", "생활폐기물 결합 보류 사유 CSV")
    links = [(label, f"{link_prefix}/{name}.csv") for label, name in zip(labels, POLICY_TABLES)]
    display = program_display(evidence)
    header = "| " + " | ".join(display.columns) + " |"
    divider = "| " + " | ".join("---" for _ in display.columns) + " |"
    rows = ["| " + " | ".join(str(value).replace("|", "&#124;") for value in row) + " |"
            for row in display.itertuples(index=False, name=None)]
    markdown.extend([
        f"\n## {TITLE}\n\n{POLICY_SCOPE}\n",
        "\n".join([header, divider, *rows]) + "\n",
        " · ".join(f"[{label}]({url})" for label, url in links) + "\n",
    ])
    html_links = " · ".join(f'<a href="{url}">{label}</a>' for label, url in links)
    section += (
        f"<section><h2>{TITLE}</h2><p>{POLICY_SCOPE}</p>"
        f"{display.to_html(index=False)}<p>{html_links}</p></section>"
    )
    return _with_local_cases(root, tables, summary, files, markdown, section)


def _with_local_cases(root, tables, summary, files, markdown, section):
    output = tables.parent.parent
    for case_id, key, city, load_case, summary_block in (
        (JEJU_CASE_ID, "jeju_case", "제주시", load_jeju_case, jeju_summary_block),
        (SUWON_CASE_ID, "suwon_case", "수원시", load_suwon_case, suwon_summary_block),
        (JEONJU_CASE_ID, "jeonju_case", "전주시", load_jeonju_case, jeonju_summary_block),
        (EUNPYEONG_CASE_ID, "eunpyeong_case", "은평구", load_eunpyeong_case, eunpyeong_summary_block),
    ):
        case = load_case(root)
        if case is None:
            continue
        name = f"{case_id}_key_metrics"
        files[name] = case.tables["key_metrics"]
        files[name].to_csv(tables / f"{name}.csv", index=False, encoding="utf-8-sig")
        summary["source_files"].update(source_records(root, case))
        summary[key] = {**case.summary, "source_title": case.source_title, "source_sha256": case.source_hash}
        full_report = current_report_path(root, output, case, case_id)
        report_link = f"../{case_id}/index.html" if full_report else None
        md, block = summary_block(case, f"../../tables/{tables.name}/{name}.csv", report_link, heading=3)
        heading = f"운영정책과 자체 성과 · {city} 사례"
        markdown.extend([f"\n## {heading}\n", md])
        section += f"<section><h2>{heading}</h2>{block}</section>"
    return markdown, section
