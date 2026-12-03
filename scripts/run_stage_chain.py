"""수거 단계(R)와 최종 회수 지표(H)를 잇는 단계 분해 표를 만든다. 기본 실행은 네트워크를 쓰지 않는다."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.model import ROOT
from src.analysis.stage_chain import run


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="KOSIS 수거 단계 통계와 H 시나리오 상한")
    parser.add_argument("--collect-population", action="store_true", help="KOSIS 시도 인구(12월 말)를 먼저 수집")
    parser.add_argument("--output-root", type=Path, default=ROOT / "outputs")
    args = parser.parse_args(argv)
    years = ("2021", "2022", "2023", "2024")  # 보고서 범위: 2021년 이후
    if args.collect_population:
        from src.kosis_population import collect_sido_population
        collect_sido_population(years)
    _, manifest = run(output_root=args.output_root, years=years)
    print(json.dumps(manifest["summary"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
