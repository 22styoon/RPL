"""재질구성 표준화 지표·진단표·오프라인 보고서 생성."""
from datetime import datetime
from zoneinfo import ZoneInfo
import hashlib, html, json
from pathlib import Path
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio
import yaml
from src.model import ROOT
from src.regional_data.followup_reporting import followup_report
from .standardization import MATERIALS, compute_standardization, compute_indirect_standardization
from src.regional_data.audit_reporting import current_audit_fields,audit_note
from src.regional_data.ordinance_evidence import current_ordinance_fields
from src.visualization.charts import dumbbell, heatmap, interval, label_axes, new_chart, slope, stacked_barh
from src.visualization.export import FigureCaption, export_figure
from src.visualization.fonts import KOREAN_CSS_FONT_STACK
from src.visualization.palette import MATERIAL_COLORS, MATERIAL_HATCHES
from src.visualization.style import paper_style

TITLE = "2024년 시도별 재활용 처리비율: 재질 구성 표준화"
SOURCE = "KOSIS 폐기물 발생량 및 처리현황_생활폐기물 (https://kosis.kr/statHtml/statHtml.do?orgId=106&tblId=DT_106N_29_2020005)"
PERIOD = "2024년 연간, 17개 시도, 생활폐기물 대응 4재질"
RATE_LIMIT = "분자는 물질재활용 처리량입니다. 지역별 처리시설, 반입·반출, 정책 시행 여부는 이 비교에서 통제하지 않았습니다."
OBSERVED = "수거 단계 비율 R_r(%)"
STANDARDIZED = "전국 고정가중 표준화 S_r(%)"
WEIGHT_METHODS = {
    "전국 발생량 비중(기준)": "전국 기준",
    "17개 시도 재질비중 평균": "지역 평균",
    "4재질 균등": "균등",
    "해당 시도 제외 전국 비중": "해당 지역 제외",
}


def _plot_figures(scores, contributions, sensitivity):
    ordered = scores.sort_values("수거 단계 비율 R_r(%)")
    paired = ordered.melt(id_vars="시도", value_vars=["수거 단계 비율 R_r(%)", "전국 고정가중 표준화 S_r(%)"],
                          var_name="지표", value_name="처리비율(%)")
    fig1 = px.bar(paired, x="처리비율(%)", y="시도", color="지표", barmode="group", orientation="h",
                  title="관측 비율 R과 전국 고정 가중 표준화 비율 S")
    fig1.update_layout(template="plotly_white", font={"family": KOREAN_CSS_FONT_STACK}, height=680,
                       legend_title_text="", margin={"l":100,"r":30,"t":80,"b":50})

    pivot = contributions.pivot(index="시도", columns="재질", values="R-S 기여도(%p)").reindex(ordered.시도)
    fig2 = go.Figure()
    colors = ["#127c80", "#315b96", "#d39745", "#9a5973"]
    for material, color in zip(pivot.columns, colors):
        fig2.add_bar(y=pivot.index, x=pivot[material], name=material, orientation="h", marker_color=color)
    fig2.update_layout(title="재질별 구성 차이 기여도 (합계 = R-S)", barmode="relative", template="plotly_white",
                       font={"family": KOREAN_CSS_FONT_STACK}, height=680, xaxis_title="기여도 (%p)",
                       legend_title_text="재질", margin={"l":100,"r":30,"t":80,"b":50})

    wide = sensitivity.pivot(index="시도", columns="가중치 기준", values="표준화 처리비율(%)").reindex(ordered.시도)[list(WEIGHT_METHODS)]
    fig3 = px.imshow(wide, aspect="auto", color_continuous_scale="Tealrose", text_auto=".1f",
                     labels={"x":"고정 재질 가중치 기준","y":"시도","color":"S (%)"},
                     title="가중치 선택에 따른 표준화 점수 민감도")
    fig3.update_layout(template="plotly_white", font={"family": KOREAN_CSS_FONT_STACK}, height=650,
                       margin={"l":100,"r":30,"t":80,"b":100})
    return {"scores": fig1, "contributions": fig2, "weight_sensitivity": fig3}, paired


def _save_static(scores, contributions, sensitivity, figure_dir, output):
    titles = {}

    def save(fig, name, data, title, limitations):
        caption = FigureCaption(title=title, source=SOURCE, period=PERIOD, limitations=limitations,
                                number=f"R-{len(titles) + 1}")
        export_figure(fig, figure_dir / name, data=data, caption=caption, output_root=output)
        titles[name] = title

    ordered = scores.sort_values(OBSERVED)
    with paper_style():
        fig, ax = new_chart(height_mm=145)
        dumbbell(ax, ordered["시도"], ordered[OBSERVED], ordered[STANDARDIZED])
        label_axes(ax, "물질재활용 처리비율 (%)", "시도", horizontal=True)
        ax.set_xlim(0, 100)
        save(fig, "regional_scores", ordered[["시도", OBSERVED, STANDARDIZED]],
             "시도별 수거 단계 R과 표준화 S의 비교", RATE_LIMIT)

        pivot = contributions.pivot(index="시도", columns="재질", values="R-S 기여도(%p)").reindex(
            index=ordered["시도"], columns=MATERIALS)
        fig, ax = new_chart(height_mm=150)
        stacked_barh(ax, pivot, styles=lambda material, _: (MATERIAL_COLORS[material], MATERIAL_HATCHES[material]))
        ax.axvline(0, color="#454545", linewidth=0.8)
        label_axes(ax, "재질별 구성 차이 기여도 (%p)", "시도", horizontal=True)
        save(fig, "regional_contributions", contributions[["시도", "재질", "R-S 기여도(%p)"]],
             "시도별 구성 차이 R−S에 대한 재질별 기여도",
             "재질별 기여도의 합이 R−S입니다. 구성비와 처리비율의 산술적 분해입니다.")

        wide = sensitivity.pivot(index="시도", columns="가중치 기준", values="표준화 처리비율(%)").reindex(
            index=ordered["시도"], columns=list(WEIGHT_METHODS))
        endpoints = pd.DataFrame({"가중치별 최솟값(%)": wide.min(axis=1),
                                  "가중치별 최댓값(%)": wide.max(axis=1),
                                  "전국 기준점(%)": wide.iloc[:, 0]})
        fig, ax = new_chart(height_mm=145)
        interval(ax, endpoints.index, endpoints.iloc[:, 0], endpoints.iloc[:, 1],
                 centers=endpoints.iloc[:, 2], center_label="전국 기준")
        label_axes(ax, "표준화 비율 S (%)", "시도", horizontal=True)
        ax.set_xlim(0, 100)
        save(fig, "regional_weight_sensitivity", endpoints.reset_index(),
             "가중치 선택에 따른 시도별 표준화 처리비율 범위",
             "선분은 네 가지 가중치에서 계산한 최솟값과 최댓값입니다. 표본 불확실성은 추정하지 않았습니다.")

        rates = contributions.pivot(index="시도", columns="재질", values="재질별 수거 단계 비율 p_rm(%)").reindex(
            index=ordered["시도"], columns=MATERIALS)
        fig, ax = new_chart(height_mm=155)
        heatmap(ax, rates, colorbar_label="물질재활용 처리비율 (%)", annotate=True)
        ax.set(xlabel="재질", ylabel="시도")
        save(fig, "regional_material_rates", contributions[["시도", "재질", "재질별 수거 단계 비율 p_rm(%)"]],
             "시도와 재질별 관측 물질재활용 처리비율", RATE_LIMIT)

        ranks = sensitivity.pivot(index="시도", columns="가중치 기준", values="순위(높은 값=1)").loc[:, list(WEIGHT_METHODS)]
        ranks = ranks.sort_values(ranks.columns[0], kind="stable")
        fig, ax = new_chart(height_mm=145)
        slope(ax, np.arange(len(WEIGHT_METHODS)), {name: row.to_numpy() for name, row in ranks.iterrows()},
              labels=list(WEIGHT_METHODS.values()))
        label_axes(ax, "가중치 기준", "시도 순위 (높은 비율=1위)")
        final_method = ranks.columns[-1]
        endpoint = len(WEIGHT_METHODS) - 1
        ax.set(xlim=(-0.18, endpoint + 0.56), ylim=(len(ranks) + 0.5, 0.5))
        ax.set_yticks([1, 5, 9, 13, 17])
        for rank, tied_regions in ranks.groupby(final_method):
            ax.annotate("·".join(tied_regions.index), (endpoint, rank), xytext=(6, 0),
                        textcoords="offset points", ha="left", va="center", fontsize=9)
        save(fig, "regional_weight_ranks", sensitivity[["시도", "가중치 기준", "순위(높은 값=1)"]],
             "가중치 선택에 따른 시도별 처리비율 순위 변화",
             "순위는 네 가지 가중치별 표준화 처리비율을 내림차순으로 비교합니다. 정책 성과 순위는 산정하지 않았습니다.")
    return titles


def _md_table(frame):
    def cell(value):
        if pd.isna(value):return ""
        if isinstance(value,(float,np.floating)):return f"{value:.3f}"
        return str(value).replace("|","/").replace("\n"," ")
    columns=list(frame.columns)
    return "| "+" | ".join(columns)+" |\n| "+" | ".join("---" for _ in columns)+" |\n"+"\n".join("| "+" | ".join(cell(v) for v in row)+" |" for row in frame.itertuples(index=False,name=None))


def run(root=ROOT, output_root=None):
    root=Path(root).resolve(); output=Path(output_root or root/"outputs").resolve()
    report=output/"reports/regional_indicator"; tables=output/"tables/regional_indicator"; figures=output/"figures/regional_indicator"
    for directory in (report,tables,figures):directory.mkdir(parents=True,exist_ok=True)
    source=root/"data/processed/kosis_materials_2024.csv"
    regional=root/"data/processed/regional_2024/manifest.json"
    raw_dir=root/"data/raw/regional_2024/kr_waste_2024_detail"
    raw_meta_path=raw_dir/"latest.json"
    raw_meta=json.loads(raw_meta_path.read_text(encoding="utf-8")) if raw_meta_path.exists() else {}
    raw=root/str(raw_meta["raw_file"]).replace("\\","/") if raw_meta.get("raw_file") else None
    if raw is not None:
        if not raw.resolve().is_relative_to(root):raise ValueError("지역 원본 경로가 저장소 밖을 가리킵니다.")
        if not raw.exists() or hashlib.sha256(raw.read_bytes()).hexdigest()!=raw_meta.get("sha256"):
            raise ValueError("지역 원본 ZIP SHA-256 검증 실패")
    materials=pd.read_csv(source)
    scores,contributions,sensitivity,sensitivity_summary,weights=compute_standardization(materials)
    thresholds=yaml.safe_load((root/"configs/regional_indicator.yaml").read_text(encoding="utf-8")).get("instability_thresholds",{})
    score_wide=sensitivity.pivot(index="시도",columns="가중치 기준",values="표준화 처리비율(%)")
    rank_wide=sensitivity.pivot(index="시도",columns="가중치 기준",values="순위(높은 값=1)")
    stability=pd.DataFrame({"시도":score_wide.index,
        "가중치별 점수 범위(%p)":score_wide.max(axis=1)-score_wide.min(axis=1),
        "가중치별 순위 범위":rank_wide.max(axis=1)-rank_wide.min(axis=1)})
    stability["점수 민감"] = stability["가중치별 점수 범위(%p)"].gt(float(thresholds.get("score_span_pp",5.0)))
    stability["순위 민감"] = stability["가중치별 순위 범위"].gt(int(thresholds.get("rank_span",3)))
    stability["종합 민감"] = stability["점수 민감"]|stability["순위 민감"]
    inference={"status":"withheld","reason":"17개 시도 전수 집계이고 R이 같은 재질 구성비로 계산되어, 구성비 회귀는 산술적 연관만 보여 줄 뿐 지표 타당성이나 정책효과를 검증하지 못하므로 보고하지 않습니다.","n":len(scores)}
    files={"scores":scores,"contributions":contributions,"weight_sensitivity":sensitivity,
           "weight_stability_by_region":stability.reset_index(drop=True),
           "weight_sensitivity_summary":sensitivity_summary,"national_weights":weights}
    for name,frame in files.items():frame.to_csv(tables/f"{name}.csv",index=False,encoding="utf-8-sig")
    indirect = compute_indirect_standardization(materials)
    indirect.to_csv(tables/"indirect_standardization.csv", index=False, encoding="utf-8-sig")
    files["indirect_standardization"] = indirect
    comparison_md, comparison_html = [], ""
    raw_table_path = root/"data/processed/kosis/DT_106N_29_2020005_2024.csv"
    if raw_table_path.exists():
        from .stage_chain import metric_comparison
        h_path = output/"tables/stage_chain/h_regional_range.csv"
        comparison = metric_comparison(materials, pd.read_csv(raw_table_path, dtype=str), 2024,
                                       pd.read_csv(h_path) if h_path.exists() else None)
        labels = {"geography":"지역","official_style_pct":"기존 방식(전체 품목, 물질+에너지, %)","all_items_material_pct":"전체 품목 물질재활용(%)",
                  "four_materials_total_pct":"4재질 물질+에너지(%)","R_pct":"R 수거 단계(%)","S_pct":"S(%)","E_pct":"E(%)","R_over_E":"R/E",
                  "H_low_pct":"H 하한(%)","H_high_pct":"H 상한(%)","H_mid_pct":"H 중간(%)","rank_official_style_pct":"기존 순위",
                  "rank_R_pct":"R 순위","rank_S_pct":"S 순위","rank_R_over_E":"R/E 순위","rank_H_mid_pct":"H 중간 순위"}
        comparison = comparison.rename(columns=labels).sort_values("기존 방식(전체 품목, 물질+에너지, %)", ascending=False)
        comparison.to_csv(tables/"metric_comparison.csv", index=False, encoding="utf-8-sig")
        files["metric_comparison"] = comparison
        comparison_text = ("기존 재활용률은 생활폐기물 전체 품목의 재활용 소계(물질재활용+에너지회수)를 발생량으로 나눈 값입니다. "
                           "에너지회수 제외, 4재질 한정, 선별·재처리 손실 반영을 차례로 적용하면 같은 지역의 값과 순위가 달라집니다.")
        comparison_md = ["\n## 기존 재활용률과 새 지표 비교\n", comparison_text+"\n", _md_table(comparison)]
        comparison_html = "<h2>기존 재활용률과 새 지표 비교</h2><p>"+html.escape(comparison_text)+"</p>"+comparison.to_html(index=False,float_format=lambda x:f"{x:.2f}")
    indirect_text = ("간접표준화는 지역의 실제 재질 구성에 전국 재질별 비율을 적용해 기대 비율 E를 만들고, 실제 R과 비교합니다. "
                     "R-전국 차이는 구성 효과(E-전국)와 성과 차이(R-E)로 나뉩니다. "+'지표 선택: 시도 단위는 재질별 비율이 안정적이므로 같은 전국 구성을 적용하는 S(직접표준화)로 지역을 비교합니다. 시군구 단위는 재질별 비율이 작은 표본에 흔들리므로 전국 재질별 비율로 기대값을 만드는 E와 R/E(간접표준화)를 주 지표로 씁니다. R/E는 지역마다 자기 재질 구성을 가중치로 쓰므로 지역 간 엄밀한 우열이 아니라 기대 대비 성과로 읽습니다.')
    indirect_md = ["\n## 간접표준화: 기대 비율 E와 R/E\n", indirect_text+"\n", _md_table(indirect)]
    indirect_html = "<h2>간접표준화: 기대 비율 E와 R/E</h2><p>"+html.escape(indirect_text)+"</p>"+indirect.to_html(index=False,float_format=lambda x:f"{x:.3f}")
    scope_md, scope_html = [], ""
    population_path = root/"data/processed/kosis_population_sido.csv"
    if population_path.exists():
        from .stage_chain import scope_check
        flags, without_metal = scope_check(materials, pd.read_csv(population_path, encoding="utf-8-sig"), 2024)
        flags = flags.rename(columns={"geography":"시도","material":"재질","kg_per_person":"1인당 발생량(kg)",
                                      "national_kg_per_person":"전국 1인당(kg)","ratio_to_national":"전국 대비 배율"})
        without_metal = without_metal.rename(columns=lambda c: c.replace("collection_rate_R","R").replace("standardized_S","S")
                                             .replace("_pct","(%)").replace("_rank","(순위)").replace("geography","시도")
                                             .replace("_without_폐금속류"," 금속 제외").replace("_4"," 4재질"))
        flags.to_csv(tables/"scope_flags.csv", index=False, encoding="utf-8-sig")
        without_metal.to_csv(tables/"basket_without_metal.csv", index=False, encoding="utf-8-sig")
        files["scope_flags"], files["basket_without_metal"] = flags, without_metal
        scope_text = ("1인당 발생량이 전국의 3배를 넘는 지역·재질은 생활 방식보다 통계 집계 범위의 차이일 가능성이 큽니다. "
                      "아래 지역의 R-S 차이는 재질 구성 효과로 해석하지 말고, 금속을 뺀 3재질 바스켓 결과와 함께 봅니다.")
        scope_md = ["\n## 집계 범위 점검\n", scope_text+"\n", _md_table(flags), "\n### 금속 제외 3재질 바스켓\n", _md_table(without_metal)]
        scope_html = ("<h2>집계 범위 점검</h2><p>"+html.escape(scope_text)+"</p>"+flags.to_html(index=False,float_format=lambda x:f"{x:.2f}")
                      +"<h3>금속 제외 3재질 바스켓</h3>"+without_metal.to_html(index=False,float_format=lambda x:f"{x:.2f}"))
    for stale in ("inference_tests","inference_coefficients","inference_vif","inference_diagnostics","inference_leave_one_out"):
        if (tables/f"{stale}.csv").exists():(tables/f"{stale}.csv").unlink()
    pd.DataFrame([{"status":inference["status"],"reason":inference["reason"],"n":inference["n"]}]).to_csv(tables/"inference_withheld.csv",index=False,encoding="utf-8-sig")
    figs,paired=_plot_figures(scores,contributions,sensitivity)
    paired.to_csv(tables/"scores_plot.csv",index=False,encoding="utf-8-sig")
    for name,fig in figs.items():
        fig.write_json(figures/f"{name}.json")
        fig.write_html(figures/f"{name}.html",include_plotlyjs=True)
    static_titles = _save_static(scores, contributions, sensitivity, figures, output)
    generated=datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")
    data_manifest={}
    code_files=[root/path for path in ("configs/regional_indicator.yaml","configs/regional_recycling_sources.yaml",
        "src/analysis/standardization.py","src/analysis/regional_indicator_report.py",
        "src/regional_data/clients.py","src/regional_data/geocodes.py","src/regional_data/parsers.py",
        "src/regional_data/policy_records.py","src/regional_data/prepare.py","src/regional_data/validation.py",
        "src/regional_data/boundary_audit.py","src/regional_data/law_client.py","src/regional_data/policy_geography.py",
        "src/regional_data/audit_evidence.py","src/regional_data/audit_reporting.py","src/regional_data/ordinance_evidence.py",
        "scripts/collect_regional_recycling.py","scripts/prepare_regional_recycling.py",
        "scripts/audit_regional_boundaries.py","scripts/collect_law_ordinances.py","scripts/link_law_ordinances.py",
        "scripts/join_regional_policy.py","scripts/run_regional_indicator.py")]
    input_files=[source,regional,raw_meta_path,root/"data/processed/regional_2024/sido_2024_materials_verified.csv",
                 root/"data/processed/regional_2024/sigungu_2024_materials_verified.csv",
                 root/"data/processed/regional_2024/admin_codes_202412.csv",
                 root/"data/processed/regional_2024/admin_codes_monthly_2024.csv",
                 root/"data/raw/regional_2024/kr_admin_codes_2024/checkpoint.json",
                 root/"data/processed/regional_2024/boundary_audit_manifest.json",
                 root/"data/processed/regional_2024/policy_ordinance_candidate_summary.json",
                 root/"data/processed/regional_2024/policy_ordinance_candidates.csv",
                 root/"data/processed/regional_2024/policy_ordinance_geography_crosswalk.csv",
                 root/"data/processed/regional_2024/policy_ordinance_article_evidence.csv",
                 root/"data/raw/regional_2024/law_ordinances/latest.json",*code_files]
    if raw is not None:input_files.append(raw)
    for path in input_files:
        if path.exists():data_manifest[str(path.relative_to(root)).replace("\\","/")]={"sha256":hashlib.sha256(path.read_bytes()).hexdigest(),"bytes":path.stat().st_size}
    if regional.exists():regional_data=json.loads(regional.read_text(encoding="utf-8"))
    else:regional_data={"sido_rows":68,"sigungu_candidates":0,"sigungu_verified_rows":0,"sigungu_verified_regions":0,"policy_verified_rows":0,"verified_join_rows":0}
    summary={"reference_year":2024,"sido_rows":len(scores),"sigungu_candidates":regional_data.get("sigungu_candidates",0),
             "sigungu_verified_rows":regional_data.get("sigungu_verified_rows",0),"sigungu_verified_regions":regional_data.get("sigungu_verified_regions",0),
             "policy_candidates":regional_data.get("policy_candidates",0),"policy_verified_rows":regional_data.get("policy_verified_rows",0),
             "verified_join_rows":regional_data.get("verified_join_rows",0),"inference_status":inference["status"],
             "metadata_code_snapshot":regional_data.get("metadata_code_snapshot","unknown"),
             "administrative_boundary_audit_status":regional_data.get("administrative_boundary_audit_status","not_audited"),
             "administrative_boundary_audit_geometry_assessed":regional_data.get("administrative_boundary_audit_geometry_assessed",False),
             "source_files":data_manifest}
    summary.update(current_audit_fields(root,regional_data))
    summary.update(current_ordinance_fields(root))
    followup_md, followup_html = followup_report(root, tables, summary, files)
    if summary["law_linkage_verified"]:
        law_articles=root/"data/processed/regional_2024/policy_ordinance_article_evidence.csv"
        files["ordinance_article_evidence"]=pd.read_csv(law_articles,dtype=str).fillna("")
        files["ordinance_article_evidence"].to_csv(tables/"ordinance_article_evidence.csv",index=False,encoding="utf-8-sig")
    elif (tables/"ordinance_article_evidence.csv").exists():
        (tables/"ordinance_article_evidence.csv").unlink()
    manifest={"title":TITLE,"generated_at":generated,"status":"complete","summary":summary,
              "reproduction_command":r".\.venv\Scripts\python scripts/run_regional_indicator.py --year 2024 --level sido",
              "tables":{key:f"tables/regional_indicator/{key}.csv" for key in files},
              "figures":{name:f"figures/regional_indicator/{name}.png" for name in static_titles},
              "inference_status":inference["status"]}
    (report/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    weights_display=weights.copy();weights_display["전국 발생량 가중치"]*=100;weights_display=weights_display.rename(columns={"전국 발생량 가중치":"전국 발생 비중(%)"})
    sections=[]
    for name,fig in figs.items():
        svg_name={"scores":"regional_scores","contributions":"regional_contributions","weight_sensitivity":"regional_weight_sensitivity"}[name]
        fragment=pio.to_html(fig,full_html=False,include_plotlyjs=True if not sections else False)
        sections.append(f'<section><h2>{html.escape(fig.layout.title.text)}</h2>{fragment}<p><a href="../../tables/regional_indicator/{name}.csv">관련 CSV</a> · <a href="../../figures/regional_indicator/{svg_name}.svg">SVG</a></p></section>')
    publication = "../../final/figures/regional_indicator"
    static_links = "".join(
        f'<li>{html.escape(title)} · <a href="{publication}/{name}.pdf">PDF</a> · '
        f'<a href="{publication}/{name}.csv">CSV</a> · <a href="{publication}/{name}.md">캡션</a></li>'
        for name, title in static_titles.items()
    )
    sections.append(f"<section><h2>논문용 그림</h2><ul>{static_links}</ul></section>")
    # The report deliberately separates the verified 17-region indicator from the incomplete policy join.
    inference_html="<p>"+html.escape(inference["reason"])+"</p>"
    boundary_note=audit_note(summary)
    note=(f"시군구 원문 파싱 후보 {summary['sigungu_candidates']}행, 이름·2024년 말 행정코드 연결 자료 {summary['sigungu_verified_rows']}행 / {summary['sigungu_verified_regions']}개 시군구. "
          f"법제처 자치법규 연혁 후보 {summary['law_ordinance_version_candidates']}버전(고유 ID {summary['law_ordinance_unique_ids']}개), 2024 통계단위 코드 일치 {summary['law_ordinance_matched_statistical_unit_rows']}행, 본문 수집 {summary['law_ordinance_detail_json_count']}건. "
          f"법령 연결 상태 {summary['law_linkage_status']}, 버전 메타데이터 대조 {summary['law_verified_document_version_rows']}건, 조문 근거 {summary['law_article_evidence_rows']}행. "
          "2024년 시행일을 가진 연혁 버전의 제목 검색 결과이며, 2024년에 유효했던 전체 조례나 연중 적용기간을 확인한 목록은 아니다. "
          f"시군구 연간 생활폐기물 자료와 결합 가능한 정책 {summary['policy_verified_rows']}건, 검증 결합 {summary['verified_join_rows']}행. {boundary_note}")
    md=[f"# {TITLE}",f"\n생성: {generated}\n","## 질문과 해석 범위\n", "같은 2024년 시도에서 4재질의 실제 발생량 구성을 전국 기준으로 고정했을 때, 관측 물질재활용 처리비율이 어떻게 달라지는가? 이 값은 재질구성 표준화 비교지표이며 최종 재생원료 생산률이나 정책의 인과효과가 아닙니다.\n",
        "## 산식\n", "재질별 수거 단계 비율 `p_rm=M_rm/G_rm`, 지역 내 발생비중 `a_rm=G_rm/Σ_m G_rm`, 2024년 전국 발생량 기준비중 `w_m=G_전국,m/Σ_m G_전국,m`을 사용합니다. `R_r=100Σa_rm p_rm`, `S_r=100Σw_m p_rm`, 구성 차이 `R_r-S_r=100Σ(a_rm-w_m)p_rm`입니다. 전국 행은 17개 시도 합계에 더하지 않습니다.\n",
        "## 기준 가중치\n",_md_table(weights_display),"\n## 시도 결과\n",_md_table(scores),"\n## 구성 기여도\n",_md_table(contributions),"\n## 가중치 민감도\n",_md_table(sensitivity_summary),"\n## 회귀분석\n"]
    md.append(inference["reason"]+"\n")
    md.extend(comparison_md + indirect_md + scope_md)
    md.extend(["\n## 지역별 가중치 안정성\n",f"불안정 기준은 점수 범위 {thresholds.get('score_span_pp',5.0)}%p 초과 또는 순위 범위 {thresholds.get('rank_span',3)} 초과입니다. 이는 가중치 민감성 경고선이며 통계적 유의성 기준이 아닙니다.\n",_md_table(stability),"\n## 시군구·정책 자료 상태\n",note,"\n## 재현\n",f"`{manifest['reproduction_command']}`","\n출처: [KOSIS 2024 생활폐기물 통계](https://kosis.kr/statHtml/statHtml.do?orgId=106&tblId=DT_106N_29_2020005), [한국폐기물협회 2024 전국 통계 원문](https://kwaste.or.kr/data/01.php).\n","## 한계\n","- 대응 4품목만 포함하며 복합·영농폐기물 등은 제외했습니다. 처리비율 분자는 물질재활용 처리량이고 최종 재생원료 생산량이 아닙니다. 분리배출분은 선별 잔재를 빼지 않고 기록되므로 R은 수거 단계 비율(C/G)입니다. 최종 회수 지표 H는 단계 분해 결과(`scripts/run_stage_chain.py`)를 봅니다.\n- 표준화는 수거 단계 비율의 구성만 고정합니다. 지역 간 시설·반입·반출·집계경계·정책 차이는 통제하지 않습니다.\n- 민감도 기준은 전국 발생비중, 시도별 재질구성 평균, 균등, 해당 시도를 제외한 전국 구성입니다. 순위 변화는 가중치 선택에 대한 설명이지 정책 우열이 아닙니다.\n- 시도 17개는 관측 전수 집계이므로 회귀·p값은 보고하지 않습니다.\n- 정책 시행지역·대상범위의 공식 자료가 없으므로 정책별 비교는 하지 않습니다.\n"])
    if summary["law_linkage_verified"]:
        md.extend(["\n## 법령 조문 근거\n","[조문 근거 CSV](../../tables/regional_indicator/ordinance_article_evidence.csv)는 법령명·버전 일련번호·조문 위치·공식 원문 링크·원문 해시를 보존합니다. 재질·수거방식의 언급은 검토 단서이며 운영정책의 시행 증거가 아닙니다.\n"])
    md.extend(["\n## 논문용 그림\n", *(
        f"- {title} · [PDF]({publication}/{name}.pdf) · [CSV]({publication}/{name}.csv) · [캡션]({publication}/{name}.md)"
        for name, title in static_titles.items()
    )])
    md.extend(followup_md)
    (report/"report.md").write_text("\n".join(md)+"\n",encoding="utf-8")
    weights_html=weights_display.to_html(index=False,float_format=lambda x:f"{x:.3f}")
    scores_html=scores.to_html(index=False,float_format=lambda x:f"{x:.3f}")
    sensitivity_html=sensitivity_summary.to_html(index=False,float_format=lambda x:f"{x:.3f}")
    stability_html=stability.to_html(index=False)
    body=(f'<header><p>2024년 실제 KOSIS 행정통계 · 17개 시도 · 출처 해시 기록</p><h1>{TITLE}</h1><p>재질 구성을 전국 실측 발생량 비중으로 고정한 비교 지표입니다. 정책효과 또는 최종 재생원료 수율을 뜻하지 않습니다.</p><p><a href="report.md">Markdown 보고서</a></p></header><main><section><h2>기준 가중치와 시도별 지표</h2>'+weights_html+scores_html+'</section>'+"".join(sections)+'<section><h2>가중치 민감도 요약</h2>'+sensitivity_html+'<h2>시도별 안정성 표시</h2>'+stability_html+comparison_html+indirect_html+scope_html+'<h2>회귀분석</h2>'+inference_html+'<h2>시군구·정책 자료 상태</h2><p>'+html.escape(note)+'</p><h2>재현</h2><code>'+html.escape(manifest["reproduction_command"])+'</code></section><footer><p>자료: <a href="https://kosis.kr/statHtml/statHtml.do?orgId=106&amp;tblId=DT_106N_29_2020005">KOSIS 표</a> · <a href="https://kwaste.or.kr/data/01.php">2024 전국 폐기물 통계 원문</a></p></footer></main>')
    if summary["law_linkage_verified"]:
        body=body.replace("<footer>",'<section><h2>법령 조문 근거</h2><p><a href="../../tables/regional_indicator/ordinance_article_evidence.csv">조문 근거 CSV</a>에서 법령 버전·조문 위치·공식 원문·해시를 확인할 수 있습니다. 조문 언급을 실제 운영정책의 증거로 환산하지 않습니다.</p></section><footer>')
    page='<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+TITLE+'</title><style>body{margin:0;background:#f3f6f5;color:#172e35;font:16px/1.65 "Malgun Gothic",sans-serif}header,main{max-width:1200px;margin:auto;padding:28px}header{padding-top:44px}section{background:white;border:1px solid #dbe5e4;border-radius:12px;margin:22px 0;padding:24px;overflow:auto}h1{font-size:32px}table{border-collapse:collapse;font-size:12px;display:block;overflow:auto;max-height:480px}td,th{padding:7px;border-bottom:1px solid #e1e8e7;white-space:nowrap;text-align:right}th{position:sticky;top:0;background:#eef4f3}a{color:#126c78}footer{max-width:1200px;margin:auto;padding:24px;color:#52666c}</style>'+body+'</html>'
    page = page.replace('"Malgun Gothic",sans-serif', KOREAN_CSS_FONT_STACK)
    (report/"index.html").write_text(page.replace("<footer>", followup_html + "<footer>"),encoding="utf-8")
    manifest["artifacts"]={str(path.relative_to(output)).replace("\\","/"):{"sha256":hashlib.sha256(path.read_bytes()).hexdigest(),"bytes":path.stat().st_size}
        for base in (tables,figures,report) for path in sorted(base.iterdir()) if path.is_file() and path.name!="manifest.json"}
    (report/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    return manifest
