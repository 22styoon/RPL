"""관측 통계·시각화 보고서 재생성. 기본 실행은 네트워크를 사용하지 않는다."""
import argparse,json
from pathlib import Path
import sys
from src.model import ROOT

def main(argv=None):
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,"reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser=argparse.ArgumentParser(description="RPL 통계분석·논문용 그림·대화형 보고서")
    parser.add_argument("--output-root",type=Path,default=ROOT/"outputs")
    parser.add_argument("--refresh-external",action="store_true",help="분석 전 Eurostat·NEA·EPA 공식 자료 재수집")
    parser.add_argument("--skip-regional-indicator",action="store_true",help="별도 2024 시도 R/S 표준화 보고서 생성을 생략")
    args=parser.parse_args(argv)
    if args.refresh_external:
        from scripts.collect_international import collect_many
        results=collect_many(["eurostat","nea","epa"])
        if any(row["status"]=="failed" for row in results):
            print(json.dumps(results,ensure_ascii=False,indent=2),file=sys.stderr)
            return 2
    from src.analysis.pipeline import run
    manifest=run(output_root=args.output_root)
    from src.analysis.recycling_indicator_report import run as run_recycling_indicator
    run_recycling_indicator(output_root=args.output_root)
    from src.analysis.stage_chain import run as run_stage_chain
    _,stage_chain=run_stage_chain(output_root=args.output_root)
    regional=None
    regional_sigungu=None
    if not args.skip_regional_indicator:
        from src.analysis.regional_indicator_report import run as run_regional
        regional=run_regional(output_root=args.output_root)
        sigungu_input=ROOT/"data/processed/regional_2024/sigungu_2024_materials_verified.csv"
        if sigungu_input.exists():
            from src.analysis.sigungu_indicator_report import run as run_sigungu
            regional_sigungu=run_sigungu(output_root=args.output_root)
    from src.visualization.export import write_figure_catalog
    _, catalog = write_figure_catalog(args.output_root)
    print(json.dumps({"status":manifest["status"],"analysis_count":manifest["analysis_count"],
        "publication_figures":str(catalog),
        "report":str(args.output_root/"reports/statistical_analysis/index.html"),
        "markdown":str(args.output_root/"reports/statistical_analysis/report.md"),
        "recycling_indicator":str(args.output_root/"reports/recycling_indicator/index.html"),
        "stage_chain":str(args.output_root/"tables/stage_chain/manifest.json"),
        "jeju_recycling_center":str(args.output_root/manifest["jeju_case"]["report"]) if "jeju_case" in manifest else None,
        "suwon_recycling_stations":str(args.output_root/manifest["suwon_case"]["report"]) if "suwon_case" in manifest else None,
        "jeonju_recycling_policy":str(args.output_root/manifest["jeonju_case"]["report"]) if "jeonju_case" in manifest else None,
        "eunpyeong_green_moamoa":str(args.output_root/manifest["eunpyeong_case"]["report"]) if "eunpyeong_case" in manifest else None,
        "regional_indicator":str(args.output_root/"reports/regional_indicator/index.html") if regional else None,
        "regional_sigungu_indicator":str(args.output_root/"reports/regional_indicator_sigungu/index.html") if regional_sigungu else None},ensure_ascii=False,indent=2))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
