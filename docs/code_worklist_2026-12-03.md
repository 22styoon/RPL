# 코드 작업 목록 — 수거 통계와 최종 지표 H 연결

작성일: 2026-12-03 · 상태: 아래 "반영한 변경"은 작업 트리에만 있고 아직 커밋하지 않았다.

## 왜 이 작업이 필요한가

기존 실측 분석은 모두 수거 단계(KOSIS 물질재활용 처리량)에 머물렀고, 연구가 제안한 지표 H/S는 최종 재생원료 단계에서 정의된다. 두 단계를 숫자로 잇는 코드가 없었다.

이번 점검에서 확인한 사실:

- 시도별 R과 분리배출 비중의 상관계수는 0.952이다. 분리배출분은 2020~2024년 모든 해에 중앙값 100%가 재활용으로 기록된다. 따라서 R은 수거 단계 비율(C/G)이다.
- 구로구 선별 회수율 58.6~63.0%를 적용하면 전국 H 상한은 25.2~27.1%이다(R 43.06%).
- 제주 금속은 1인당 전국의 16.2배(2024년)이고 2020~2024년 내내 전국 금속의 9.8~21.5%이다. 금속을 빼면 제주 R은 61.01%에서 47.63%로 떨어지고 순위는 1위에서 5위가 된다.
- KOSIS 2020~2022년 표에는 물질재활용과 에너지회수의 구분(처리방법 10008·10009)이 없다.

## 이번에 반영한 변경

| 파일 | 변경 | 검증 |
|---|---|---|
| `src/kosis_analysis.py` | 물질재활용·에너지회수 구분이 원표 전체에 없는 해(2020~2022)는 해당 열을 결측으로 집계한다. 다른 처리방법이 빠지면 계속 오류를 낸다. | `tests/test_stage_chain.py`, 기존 `tests/test_kosis_analysis.py` |
| `collect_kosis.py` | `--years 2020 2021 …` 옵션으로 여러 해를 수집한다. | 2020~2023 실제 수집 |
| `src/kosis_population.py` (신규) | KOSIS 주민등록인구(시도, 12월 말)를 수집하고 시도 명칭을 폐기물 원표 표기에 맞춘다. | 단위 테스트 |
| `src/analysis/stage_chain.py` (신규) | 분리배출 비중, 1인당 발생량과 집계 범위 플래그, 구로구 선별률 범위, H 시나리오 상한, 금속 제외 바스켓 민감도 | 단위 테스트 8개 + 실데이터 테스트 2개 |
| `scripts/run_stage_chain.py` (신규) | 위 분석 실행. `--collect-population`일 때만 네트워크 사용 | 실행 확인 |
| 데이터(신규) | `data/raw/kosis/DT_106N_29_2020005_{2020..2023}.json`·manifest, `data/processed/kosis_materials_{2020..2023}.csv`, `kosis_material_routes_{2020..2023}.csv`, `kosis_population_sido.csv`, `data/raw/kosis/DT_1B040A3_{2020..2024}12.json`·manifest | SHA-256을 manifest에 기록 |
| 산출물(Git 제외) | `outputs/tables/stage_chain/` 아래 CSV 4개와 `manifest.json` | — |

재현:

```bash
.venv/bin/python collect_kosis.py --years 2020 2021 2022 2023
.venv/bin/python scripts/run_stage_chain.py --collect-population
.venv/bin/python -m pytest -q tests/test_stage_chain.py
```

## 남은 코드 작업

### P1 — 지표 연결과 해석 정정

**상태(2026-12-03): 1~5 완료.** R 표시 문구를 "수거 단계 비율"로 바꿨고, 단계 분해를 `run_statistical_analysis.py`와 앱 "재활용 지표 연구" 메뉴에 연결했다. 시도 보고서에 "집계 범위 점검"(제주 종이·금속 경고, 금속 제외 바스켓)을 넣었고, 17개 시도 회귀(`regional_inference.py`)는 보고서·앱·테스트에서 제거했다. 가중치 강건성 설명에 범위 한계를 적었다. 시군구 보고서는 지역 원자료가 없어 다시 생성하지 못했다.

1. **R의 이름과 설명 정정.** "관측 처리비율 R"을 "수거 단계 비율 R(C/G)"로 바꾼다. 대상: `src/analysis/standardization.py`, `regional.py`, `regional_indicator_report.py`, `sigungu_indicator_report.py`, `recycling_indicator_report.py`, `indicator_robustness.py`, `src/statistics_ui.py`, README와 `docs/regional_policy_indicator_method.md`. 열 이름을 바꾸면 테스트의 열 이름 기대값도 함께 바꾼다.
2. **stage_chain을 종합 파이프라인에 연결.** `run_statistical_analysis.py`에서 `stage_chain.run`을 호출한다. 지표 연구 보고서(`recycling_indicator_report.py`)에 "R → H 상한" 그림과 표를 추가하고, Streamlit "재활용 지표 연구" 메뉴에 같은 절을 넣는다.
3. **집계 범위 플래그를 시도 보고서에 반영.** `per_capita`의 `scope_flag`가 참인 지역·재질(제주 금속·종이)에 경고를 붙인다. 금속 제외 바스켓 결과를 기본 민감도 표로 출력한다.
4. **17개 시도 회귀 진단 제거 또는 부록 이동.** `src/analysis/regional_inference.py`, `regional_indicator_report.py` 251·261행, `tests/test_regional_standardization.py`. 지역 원자료가 있는 환경에서 보고서를 다시 생성해 확인해야 한다(이 Mac에는 없음).
5. **가중치 강건성 설명 보완.** `weight_robustness.py` 보고 문구에 "가중치 불확실성만 다루며, 순위를 더 크게 바꿀 수 있는 지역별 선별률·수율은 포함하지 않는다"를 넣는다.

### P2 — 추가 통계를 받을 코드

6. **지역별 선별 실적 입력 계약.** `data/raw/sorting_facilities/`에 지역·연도·반입량·선별량·잔재량·출처 열의 CSV를 받도록 검증기를 만든다. `sorting_range`를 지역별로 확장해, 관측이 있으면 그 값을, 없으면 구로구 시나리오를 쓰고 어느 쪽인지 표시한다.
7. **통계 기준 변경 탐지.** 분리배출 비중이 한 해에 10%p 넘게 바뀐 지역·연도를 표로 출력한다(2020→2021 광주 +23.0%p, 대구 −19.4%p 등).
8. **시군구 단계 분해.** 로컬 시군구 원표에 `separation_profile`과 `per_capita`를 적용한다. 시군구 인구는 행정안전부 코드 자료의 `totNmprCnt`를 쓴다.
9. **Eurostat 4재질 대응표.** `src/analysis/international.py`에서 Eurostat 재질 분류를 종이·플라스틱·금속·유리 바스켓에 대응시킨다.

### P3 — 재현성

10. README의 PowerShell 명령 옆에 macOS/Linux 명령을 함께 적는다.
11. 새 데이터 파일의 Git 추적 여부를 결정한다. 2024년 KOSIS 자료를 추적하고 있으므로 2020~2023년과 인구 자료도 추적하는 것이 일관된다.
12. 전체 테스트를 `outputs/` 생성 후 다시 돌려, 새 환경에서만 실패하는 테스트를 정리한다.

## 추가로 필요한 통계

| 통계 | 채우는 단계 | 보유 기관 | 확보 방법 | 상태 | 코드 반영 위치 |
|---|---|---|---|---|---|
| 시도·시군구 공공 선별시설 반입·선별·잔재량 | I/C 선별 | 각 지자체, 환경부·한국환경공단 | 정보공개 청구 | 구로구 1곳만 확보 | P2-6 |
| 재활용업체 제품 생산량(별지 제52호 뒷면 ⑦) | F/I 재처리 | 한국환경공단 자원순환통계부 | 비식별 집계 요청 | 미확보 | `recycling_indicator.evaluate_rates` 입력 |
| 재질별 수분·이물질 비율 | 무수 환산 | 환경부 전국폐기물통계조사 | 보고서·원자료 요청 | 미확보 | H/S 입력 계약 |
| 제주 금속·종이 집계 범위 설명 | 이상치 원인 | 제주특별자치도, 한국환경공단 | 문의 | 이상치 확인, 원인 미확인 | P1-3 |
| 2020→2021 분리배출 비중 급변 사유 | 시계열 비교 | KOSIS 통계표 주석, 작성기관 | 메타데이터·문의 | 미확인 | P2-7 |
| 제주 체류 관광객 수 | 1인당 보정 | 제주관광협회 | 공개 통계 | 미확보(16배 차이를 설명하기엔 부족할 가능성) | `per_capita` |
| KOSIS 2020~2023 생활폐기물 | 시계열 | KOSIS | API | **확보**(2022년 이전은 물질/에너지 구분 없음) | 반영 완료 |
| 시도 주민등록인구 2020~2024 | 1인당 | KOSIS | API | **확보** | 반영 완료 |
