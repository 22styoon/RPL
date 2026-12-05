# 2024년 운영정책 증빙과 GIS 경계 감사

## 제주·세종 일회용컵 보증금제

자원순환보증금관리센터는 2022년 12월 2일부터 제주·세종 선도지역의 제도 적용 매장에서 개당 300원을 부과하고, 지정 반납처를 통해 돌려주는 제도를 운영했다. [운영 안내](https://eng.cosmo.or.kr/menu.es?mid=a10202000000)

| 집계 대상 | 집계 기간 | 보증금 대상 컵 판매 | 컵 반환 | 공표 반환율 |
|---|---|---:|---:|---:|
| 제주·세종 선도지역 합계 | 2022-12-02 ~ 2024-11-30 누적 | 2,011만 개 | 1,004만 개 | 49.9% |

환경부가 보고한 만 개 단위의 수량과 공표 반환율을 그대로 사용했다. 지역, 적용 매장의 거래, 품목, 반환 경로와 기간이 맞는 운영 근거와 성과 관측을 1행으로 연결했다. [환경부 2024년도 자체평가 결과보고서 268쪽](https://www.evaluation.go.kr/upload2/atch/eval/20250429100704260.pdf)

시군구 연간 생활폐기물 처리량에 결합 가능한 행은 0행이다. 결합하려면 행정구역 단위, 전체 생활폐기물 모집단과 재질, 연간 관측기간, 물질재활용 처리 단계가 모두 일치해야 한다. 사업의 컵 반환율은 사업 참여 매장의 반환 실적과 모집단을 설명한다.

```powershell
python scripts/join_regional_policy.py --year 2024
python scripts/run_regional_indicator.py --year 2024 --level sido
python scripts/run_regional_indicator.py --year 2024 --level sigungu
```

보고서 **운영정책과 자체 성과**에서 결과를 보고, CSV에서 운영·실적의 공식 URL과 본문 위치를 확인할 수 있다. `operating_policy_household_join_exclusions.csv`에 연간 생활폐기물과 결합하지 않은 근거를 기록한다.

## 제주시 재활용도움센터

제공 문서의 2022~2024년 6품목 수거량은 센터 자체 운영의 관측 실적이다. 2026년 11월 운영 기준과 채용 집계를 별도로 표시한다. 해당 센터 채널을 시군구 전체 연간 생활폐기물의 처리단계 관측과 연결할 근거가 부족하므로 기존 엄격 결합 건수는 그대로 유지한다. [운영 방식, 수거 실적 및 측정범위](jeju_recycling_center_case.md)

## 수원시 자원순환역·에코스테이션

수원시 정보공개 자료는 2024년 12월 시설 명부와 2024년에 두 유형에서 수거한 네 품목의 합산 부피를 제시한다. 시설 개방시간과 도우미 근무시간을 각각 표시한다. 구로·제주·수원을 운영 구조로 비교하되 성과는 각자의 측정 단계와 단위를 유지한다. 수거 부피에 시군구 전체 성과를 결합할 근거는 부족하다. [운영정책 비교 및 원문 절별 출처](suwon_recycling_stations_case.md)

## 전주시 일몰 후 배출제·재활용품 요일별 배출제

전주시 문서는 배출 규칙, 시범운영·홍보·계도 계획, 설문, 운영 진단을 담고 있지만 수거·선별 실적은 없다. 설문 응답 비율은 시민이 체감한 부담이고, 운영 진단은 수거 운영·수집운반·선별장 반입 측 제약이다. 보고서는 두 근거를 구분해 기록한다. 구로·제주·수원과는 정책 수단과 운영 구조만 비교한다. 성과 결합이나 정책 효과는 계산하지 않으며 기존 엄격 결합 건수를 유지한다. 원문에 비공개 표시가 있어 결과는 로컬 보고서에서만 확인한다. [방법·검증·재현](jeonju_recycling_policy_case.md)

## 은평구 은평그린모아모아

은평구 월별 결과보고는 사업 거점에서 보고된 행정동별 월 수거량(kg)과 보고 참여인원이다. 같은 코호트의 발생량·선별 투입·최종 산출이 없어 수거 C 중 한 채널의 일부로만 다룬다. 보고 총계와 보고 거점 수의 범위 일치가 확인되지 않아 거점당 실적은 산출하지 않는다. 시군구 연간 생활폐기물과의 엄격 결합 건수는 늘리지 않으며, 다른 사례와 단위·모집단이 달라 순위를 매기지 않는다. 운영계획에 비공개 표시가 있어 결과는 로컬 보고서에서만 확인한다. [방법·검증·재현](eunpyeong_green_moamoa_case.md)

## GIS 경계 감사

MOIS 2024년 12개월 코드·명칭과 229개 폐기물 통계지역 목록을 대조 기준으로 사용한다. 교육부 데이터 목록에 보존된 공공데이터포털 파일은 2023년 통계와 2024년 경계를 담고 있다. 이 ZIP에서 2024년 2분기 시군구 경계의 도형 252개를 추출했다. 모든 도형의 `BASE_DATE`는 2024년 6월 30일이며, 좌표계는 EPSG:5179다. [2024년 경계 보존 목록](https://data.edmgr.kr/dataView.do?id=www-data-go-kr-data-filedata-15129688) · [공공데이터포털 원본 ZIP](https://www.data.go.kr/cmm/cmm/fileDownload.do?atchFileId=FILE_000000003169215&fileDetailSn=1&insertDataPrcus=N)

ZIP의 SHA-256은 `bff76c956926e5a6c8ffa01931a28d7d302fac10410eb04cfbe90bb14f88757b`, `bnd_sigungu_00_2024_2Q.shp`의 SHA-256은 `7da236261196a62885246ab405f86b91f0b264582634abbbe35f75a47262062d`이다.

공개 배포본과 이후 제공받은 도형의 SHP·SHX·DBF·PRJ·CPG 해시가 각각 일치했다. 제공본의 도형 252개를 다시 읽고 일반구 35개를 12개 시로 통합해 폐기물 통계단위 229개를 모두 연결했다. 무효 도형과 1㎡ 초과 단위 간 겹침은 0건이었다. 확인 범위는 단일 기준일의 도형과 통계지리 연결이다. [제공본 및 수거정책 근거 조사](f_output_and_collection_evidence_2026-11-22.md)

1. 원본 ZIP의 `2. 경계/2. 2024년 2분기 기준 시군구 경계/`에서 SHP, SHX, DBF, PRJ, CPG를 함께 추출한다. 별도 배포본은 SGIS **자료제공 → 자료신청 → 센서스용 행정구역 경계(시군구) → 2024년 전국**에서 받을 수 있다. [SGIS 자료 목록](https://sgis.mods.go.kr/view/pss/openDataIntrcn)
2. 대응표 초안을 생성하고 해당 행정구역의 명칭과 코드를 확인한다. 대응표에는 `gis_code,mois_code` 열을 사용한다. 기준일과 출처 URL, `boundary_file`과 `crosswalk_file`, 파일별 SHA-256을 JSON에 기록한다. 기본 경로는 `data/raw/regional_2024/gis_boundary/source_manifest.json`이다. 파일 경로와 `sha256` 항목의 이름은 모두 JSON 파일 기준 상대 경로다.
3. 아래 명령으로 현재 월별 감사, 기준일·해시, GIS 코드·이름, 좌표계와 폴리곤 유효성, 일반구의 상위시 통합, 통계지역 대응 및 도형 겹침을 확인한다. 같은 출처 계열에서 기준일이 다른 두 자료가 있을 때 `--compare-manifest`를 추가해 두 도형의 차이를 비교할 수 있다.

```powershell
python -m pip install -r requirements-gis.txt
python scripts/audit_regional_boundaries.py --check-only
python scripts/audit_regional_gis.py --propose-crosswalk data/raw/regional_2024/gis_boundary/bnd_sigungu_00_2024_2Q.shp --crosswalk-output data/raw/regional_2024/gis_boundary/crosswalk.csv --code-field SIGUNGU_CD --name-field SIGUNGU_NM
python scripts/audit_regional_gis.py
```

출처 JSON의 필수 필드는 `source_url`, `reference_date` (YYYY-MM-DD), `boundary_file`, `crosswalk_file`, `sha256` 객체다. 지문은 `Get-FileHash <파일> -Algorithm SHA256`의 해시를 소문자로 기록한다. 이 배포본은 `code_field`에 `SIGUNGU_CD`, `name_field`에 `SIGUNGU_NM`을 지정한다. 날짜 열은 `BASE_DATE`다.

기본 상태 `source_pending`은 원본 또는 원본 증빙을 기다리고 있다는 뜻이다. 한 파일의 검증이 통과하면 해당 기준일의 센서스 도형과 229개 통계단위 대응을 확인한 것으로 기록한다. 연중 경계 변동은 여러 기준일의 동종 자료가 있어야 조사할 수 있다.
