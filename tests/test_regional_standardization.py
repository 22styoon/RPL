import numpy as np
import pandas as pd
import pytest

from src.analysis.standardization import MATERIALS, REGIONS, compute_standardization
from src.analysis.regional_indicator_report import run as run_regional_report
from src.analysis.sigungu_indicator_report import run as run_sigungu_report
from src.regional_data.geocodes import normalize_mois


def synthetic_frame():
    rows=[]
    rates={m:r for m,r in zip(MATERIALS,(.2,.4,.6,.8))}
    for i,region in enumerate(REGIONS):
        amounts={m:float((i+1)*(j+2+((i+j)%5)*.3)*100) for j,m in enumerate(MATERIALS)}
        for material in MATERIALS:
            generated=amounts[material]
            rows.append({"geography":region,"material":material,"reference_year":2024,
                         "generated_t":generated,"material_recycling_t":generated*rates[material]})
    for material in MATERIALS:
        generated=sum(r["generated_t"] for r in rows if r["material"]==material)
        recycled=sum(r["material_recycling_t"] for r in rows if r["material"]==material)
        rows.append({"geography":"전국","material":material,"reference_year":2024,
                     "generated_t":generated,"material_recycling_t":recycled})
    return pd.DataFrame(rows)


def test_same_material_rates_produce_invariant_standardized_scores():
    scores, *_ = compute_standardization(synthetic_frame())
    assert np.ptp(scores["전국 고정가중 표준화 S_r(%)"].to_numpy()) < 1e-10
    assert scores["수거 단계 비율 R_r(%)"].nunique() > 1


def test_contribution_identity_weights_and_bounds():
    scores, contributions, sensitivity, summary, weights = compute_standardization(synthetic_frame())
    total=contributions.groupby("시도")["R-S 기여도(%p)"].sum().reindex(scores["시도"]).to_numpy()
    assert np.allclose(total,scores["구성 차이 R-S(%p)"].to_numpy())
    assert np.isclose(weights["전국 발생량 가중치"].sum(),1)
    assert sensitivity["표준화 처리비율(%)"].between(0,100).all()
    assert len(summary)==4


def test_materialwise_monotonicity():
    frame=synthetic_frame()
    before=compute_standardization(frame)[0].set_index("시도")["전국 고정가중 표준화 S_r(%)"]
    idx=frame.index[(frame.geography==REGIONS[0])&(frame.material==MATERIALS[0])][0]
    frame.loc[idx,"material_recycling_t"] += frame.loc[idx,"generated_t"]*.05
    after=compute_standardization(frame)[0].set_index("시도")["전국 고정가중 표준화 S_r(%)"]
    assert after.loc[REGIONS[0]] >= before.loc[REGIONS[0]]


@pytest.mark.parametrize("change",["year","missing","above_generated","negative"])
def test_invalid_measurements_are_rejected(change):
    frame=synthetic_frame()
    idx=frame.index[0]
    if change=="year":frame.loc[idx,"reference_year"]=2023
    elif change=="missing":frame.loc[idx,"generated_t"]=np.nan
    elif change=="above_generated":frame.loc[idx,"material_recycling_t"]=frame.loc[idx,"generated_t"]+1
    else:frame.loc[idx,"material_recycling_t"]=-1
    with pytest.raises(ValueError):compute_standardization(frame)


def test_actual_kosis_produces_17_sido_rows():
    frame=pd.read_csv("data/processed/kosis_materials_2024.csv")
    scores,contributions,sensitivity,_,_=compute_standardization(frame)
    assert len(scores)==17 and len(contributions)==68 and len(sensitivity)==68


def test_mois_special_city_unit_maps_to_workbook_name_explicitly():
    state={"records":[{"admmCd":"3611000000","ctpvNm":"세종특별자치시","sggNm":"",
                       "statsYm":"202412","totNmprCnt":"390685","hhCnt":"163432"}],
           "retrieved_at":"2026-11-16T10:40:56+09:00"}
    row=normalize_mois(state).iloc[0]
    assert row.sigungu_name=="세종시"
    assert row.code_verified


def test_offline_regional_report_has_hashed_tables_and_figures(tmp_path):
    from src.model import ROOT
    manifest=run_regional_report(root=ROOT,output_root=tmp_path)
    assert manifest["status"]=="complete"
    assert manifest["summary"]["sido_rows"]==17
    assert manifest["summary"]["verified_join_rows"]==0
    assert (tmp_path/"reports/regional_indicator/index.html").exists()
    assert (tmp_path/"reports/regional_indicator/report.md").exists()
    assert "tables/regional_indicator/scores.csv" in manifest["artifacts"]
    assert "figures/regional_indicator/regional_scores.png" in manifest["artifacts"]


def test_standardization_supports_many_named_areas_without_inference():
    frame=synthetic_frame()
    regions=frame.loc[frame.geography!="전국","geography"].drop_duplicates().tolist()
    frame["geography"]=frame.geography.where(frame.geography=="전국",frame.geography+"시")
    expected=[name+"시" for name in regions]
    scores,contributions,sensitivity,_,_=compute_standardization(frame,expected_regions=expected,region_label="시군구")
    assert len(scores)==17 and set(scores["시군구"])==set(expected)
    assert len(contributions)==68 and len(sensitivity)==68


def test_offline_sigungu_report_uses_229_real_regions(tmp_path):
    from src.model import ROOT
    if not (ROOT/"data/processed/regional_2024/sigungu_2024_materials_verified.csv").exists():
        pytest.skip("시군구 원자료는 저장소 배포 대상이 아님. 지역 원표 수집·전처리 후 실자료 통합 검증 가능")
    manifest=run_sigungu_report(root=ROOT,output_root=tmp_path)
    assert manifest["status"]=="complete"
    assert manifest["summary"]["sigungu_count"]==229
    assert manifest["summary"]["material_rows"]==916
    assert manifest["summary"]["verified_join_rows"]==0
    assert (tmp_path/"reports/regional_indicator_sigungu/index.html").exists()
    assert "tables/regional_indicator_sigungu/scores.csv" in manifest["artifacts"]


def test_indirect_standardization_decomposes_gap():
    from src.analysis.standardization import compute_indirect_standardization
    frame=pd.read_csv("data/processed/kosis_materials_2024.csv")
    out=compute_indirect_standardization(frame).set_index("시도")
    gap=out["수거 단계 비율 R_r(%)"]-out["전국 R(%)"]
    assert np.allclose(gap,out["구성 효과 E-전국(%p)"]+out["성과 차이 R-E(%p)"])
    assert out.loc["제주","기대 비율 E_r(%)"]>out.drop("제주")["기대 비율 E_r(%)"].max()
    # R/E는 재질별 상대성과 p_rm/p_전국,m의 가중평균이므로 그 최소·최대 사이에 있다.
    nat=frame[frame.geography=="전국"].set_index("material")
    jeju=frame[frame.geography=="제주"].set_index("material")
    ratio=(jeju.material_recycling_t/jeju.generated_t)/(nat.material_recycling_t/nat.generated_t)
    assert ratio.min()<=out.loc["제주","실제/기대 R/E"]<=ratio.max()


def test_variance_inflation_is_at_least_one_and_one_at_national_mix():
    from src.analysis.standardization import compute_indirect_standardization
    frame=pd.read_csv("data/processed/kosis_materials_2024.csv")
    out=compute_indirect_standardization(frame).set_index("시도")
    assert (out["S 분산 팽창 D"]>=1-1e-12).all()
    assert out.loc["제주","S 분산 팽창 D"]==out["S 분산 팽창 D"].max()
    # 구성이 전국과 같으면 D=1 (Cauchy–Schwarz 등호 조건)
    nat=frame[frame.geography=="전국"].copy()
    clone=nat.assign(geography="서울",generated_t=nat.generated_t/2,material_recycling_t=nat.material_recycling_t/2)
    synthetic=pd.concat([nat,clone,*(frame[frame.geography==g] for g in ["부산","대구"])])
    d=compute_indirect_standardization(synthetic,expected_regions=["서울","부산","대구"]).set_index("시도")
    assert abs(d.loc["서울","S 분산 팽창 D"]-1)<1e-12
