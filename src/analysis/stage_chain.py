"""수거 단계 행정통계(KOSIS)와 최종 회수 지표 H를 잇는 단계 분해.

    H = F/G = (C/G) x (I/C) x (F/I)

- C/G 수거: KOSIS 물질재활용 처리량 / 발생량. 분리배출 경로는 선별 잔재를 빼지 않고 거의 전량을
  재활용으로 기록하므로, 기존 R은 최종 회수율이 아니라 이 수거 단계 값으로 해석한다.
- I/C 선별 회수: 지역별 관측이 없다. 구로구 2022~2024 행정실적의 범위를 모든 지역에 같은
  시나리오로 적용한다. 지역에 같은 배율을 곱하므로 순위는 R과 같다.
- F/I 공정 수율: 한국 관측이 없어 물리적 한계 [0, 1]만 쓴다.

결과는 추정치가 아니라 시나리오 상한이다. 결측을 0으로 채우지 않는다.
"""
import hashlib
import json
from pathlib import Path
import numpy as np
import pandas as pd
from src.model import ROOT

SEPARATED, MIXED = "재활용 가능자원 분리배출", "종량제방식 등 혼합배출"
MATERIALS = ["폐지류", "폐합성수지류", "폐금속류", "폐유리류"]
SCOPE_FLAG_RATIO = 3.0  # 1인당 발생량이 전국의 3배를 넘으면 집계 범위 확인 대상으로 표시한다.


def load_years(years, root=ROOT, kind="materials"):
    name = {"materials": "kosis_materials_{}.csv", "routes": "kosis_material_routes_{}.csv"}[kind]
    frames = []
    for year in years:
        frame = pd.read_csv(Path(root) / "data/processed" / name.format(year), encoding="utf-8-sig")
        frames.append(frame.assign(year=int(year)))
    return pd.concat(frames, ignore_index=True)


def separation_profile(routes):
    """지역·연도별 분리배출 비중과, 분리배출분 중 재활용으로 기록된 비율."""
    need = {"geography", "year", "emission_route", "generated_t", "recycling_total_t"}
    if not need.issubset(routes.columns):
        raise ValueError("배출경로별 발생량과 재활용 소계가 필요합니다.")
    if not set(routes.emission_route) <= {SEPARATED, MIXED}:
        raise ValueError("알 수 없는 배출경로가 있습니다.")
    rows = []
    for (geo, year), part in routes.groupby(["geography", "year"], sort=True):
        sep = part.loc[part.emission_route == SEPARATED]
        total = part.generated_t.sum()
        sep_gen = sep.generated_t.sum()
        mat = part.material_recycling_t if "material_recycling_t" in part else pd.Series(np.nan, index=part.index)
        rows.append(dict(geography=geo, year=int(year), generated_t=total, separated_t=sep_gen,
                         separated_share_pct=100 * sep_gen / total if total > 0 else np.nan,
                         separated_recorded_recycled_pct=100 * sep.recycling_total_t.sum() / sep_gen if sep_gen > 0 else np.nan,
                         material_rate_pct=100 * mat.sum(min_count=len(part)) / total if total > 0 else np.nan))
    return pd.DataFrame(rows)


def per_capita(materials, population, ratio=SCOPE_FLAG_RATIO):
    """1인당 발생량(kg)과 전국 대비 배율. 배율이 기준을 넘으면 집계 범위 확인 대상으로 표시한다."""
    pop = population[["geography", "reference_year", "population"]].rename(columns={"reference_year": "year"})
    data = materials.merge(pop, on=["geography", "year"], how="left", validate="many_to_one")
    if data.population.isna().any():
        missing = sorted(set(data.loc[data.population.isna(), "geography"]))
        raise ValueError(f"인구가 없는 지역: {missing}")
    data["kg_per_person"] = 1000 * data.generated_t / data.population
    national = data.loc[data.geography == "전국", ["year", "material", "kg_per_person"]].rename(columns={"kg_per_person": "national_kg_per_person"})
    data = data.merge(national, on=["year", "material"], how="left", validate="many_to_one")
    data["ratio_to_national"] = data.kg_per_person / data.national_kg_per_person
    data["scope_flag"] = (data.geography != "전국") & (data.ratio_to_national > ratio)
    return data[["geography", "year", "material", "generated_t", "population", "kg_per_person",
                 "national_kg_per_person", "ratio_to_national", "scope_flag"]]


def sorting_range(guro):
    """구로구 행정실적의 선별 회수율(선별량/처리대상량) 범위. 한 자치구의 혼합 재활용품 흐름이다."""
    if not {"reference_year", "handled_t", "sorted_t"}.issubset(guro.columns):
        raise ValueError("구로구 처리대상량과 선별량이 필요합니다.")
    rates = guro.sorted_t / guro.handled_t
    if not ((rates > 0) & (rates <= 1)).all():
        raise ValueError("선별 회수율은 0보다 크고 1 이하여야 합니다.")
    years = guro.reference_year.astype(int)
    return dict(low=float(rates.min()), high=float(rates.max()),
                by_year={int(y): float(r) for y, r in zip(years, rates)},
                source="서울 구로구 재활용 수거·선별 행정실적 " + f"{years.min()}~{years.max()}")


# 잔재물 배출계수표에서 4재질에 대응하는 생활폐기물 분류. 유리는 발생량이 큰 유리병을 쓴다.
YIELD_CLASSES = {"폐지류": "생활 > 폐지류(종이팩을 포함한다)", "폐합성수지류": "생활 > 폐합성수지(폴리염화비닐은 제외한다)",
                 "폐금속류": "생활 > 고철 및 금속캔류", "폐유리류": "생활 > 유리병"}


def process_yield_range(coefficients):
    """재처리 수율 F/I 범위: 상한은 원료제조 잔재만, 하한은 중간가공 후 원료제조를 거친 경우.

    잔재물만 손실로 보므로 수분 증발·감모는 빠진 낙관적 범위다.
    """
    lookup = coefficients.set_index("class_1_path").value
    rows = []
    for material, prefix in YIELD_CLASSES.items():
        try:
            raw, inter = float(lookup[prefix + " > 재활용 > 원료제조"]), float(lookup[prefix + " > 재활용 > 중간가공폐기물 제조"])
        except KeyError:
            raise ValueError(f"{material}: 원료제조·중간가공 잔재물 계수가 필요합니다.") from None
        if not (0 <= raw <= 1 and 0 <= inter <= 1):
            raise ValueError("잔재물 배출계수는 0~1이어야 합니다.")
        rows.append(dict(material=material, residue_raw_material=raw, residue_intermediate=inter,
                         yield_low=(1 - inter) * (1 - raw), yield_high=1 - raw))
    return pd.DataFrame(rows).set_index("material")


def h_scenario_range(materials, year, sorting, yields, basket=MATERIALS):
    """H = Σ C_m x s x y_m / Σ G_m. 선별률과 재질별 재처리 수율의 낮은·높은 값을 각각 함께 쓴 시나리오 구간."""
    data = materials.loc[materials.year == year]
    if data.material_recycling_t.isna().any():
        raise ValueError("물질재활용 처리량이 있는 연도(2023년 이후)만 계산합니다.")
    rows = []
    for geo, part in data.groupby("geography", sort=False):
        part = part.set_index("material").reindex(basket)
        g = part.generated_t.sum()
        lo = (part.material_recycling_t * sorting["low"] * yields.yield_low.reindex(basket)).sum()
        hi = (part.material_recycling_t * sorting["high"] * yields.yield_high.reindex(basket)).sum()
        rows.append(dict(geography=geo, year=int(year), collection_rate_R_pct=100 * part.material_recycling_t.sum() / g,
                         H_scenario_low_pct=100 * lo / g, H_scenario_high_pct=100 * hi / g))
    return pd.DataFrame(rows)


def h_regional_range(materials, year, sorting_rates, yields, basket=MATERIALS):
    """지역별 선별률(엄격~완화)과 재질별 재처리 수율(낮음~높음)로 계산한 H 구간과 순위 범위."""
    rates = sorting_rates.set_index("geography")
    data = materials.loc[(materials.year == year) & materials.geography.isin(rates.index)]
    if data.material_recycling_t.isna().any():
        raise ValueError("물질재활용 처리량이 있는 연도(2023년 이후)만 계산합니다.")
    rows = []
    for geo, part in data.groupby("geography", sort=False):
        part = part.set_index("material").reindex(basket)
        g, c = part.generated_t.sum(), part.material_recycling_t
        rate = rates.loc[geo]
        rows.append(dict(geography=geo, year=int(year), collection_rate_R_pct=100 * c.sum() / g,
                         sorting_strict=rate.sorting_strict, sorting_lenient=rate.sorting_lenient, sorting_source=rate.source,
                         H_low_pct=100 * (c * rate.sorting_strict * yields.yield_low.reindex(basket)).sum() / g,
                         H_high_pct=100 * (c * rate.sorting_lenient * yields.yield_high.reindex(basket)).sum() / g))
    out = pd.DataFrame(rows)
    regions = out.geography != "전국"
    out["H_mid_pct"] = (out.H_low_pct + out.H_high_pct) / 2
    out.loc[regions, "rank_R"] = out.loc[regions, "collection_rate_R_pct"].rank(ascending=False, method="min")
    out.loc[regions, "rank_H_mid"] = out.loc[regions, "H_mid_pct"].rank(ascending=False, method="min")
    # 구간이 겹치는 지역은 순위를 확정할 수 없다: 각 지역이 가질 수 있는 가장 좋은·나쁜 순위.
    lo, hi = out.loc[regions, "H_low_pct"], out.loc[regions, "H_high_pct"]
    out.loc[regions, "rank_best"] = [1 + int((lo > h).sum()) for h in hi]
    out.loc[regions, "rank_worst"] = [int((hi >= l).sum()) for l in lo]
    return out


def reference_weights(materials, year):
    nat = materials.loc[(materials.geography == "전국") & (materials.year == year)].set_index("material")
    w = nat.generated_t.reindex(MATERIALS)
    if w.isna().any():
        raise ValueError("전국 4재질 발생량이 모두 필요합니다.")
    return w / w.sum()


def h_upper_bounds(materials, year, sorting, weights=None, basket=MATERIALS):
    """C/G(=R)와 같은 바스켓의 H 시나리오 상한. 하한은 공정 수율 미관측으로 0이다."""
    data = materials.loc[materials.year == year]
    if data.material_recycling_t.isna().any():
        raise ValueError("물질재활용 처리량이 있는 연도(2023년 이후)만 계산합니다.")
    w = (weights if weights is not None else reference_weights(materials, year)).reindex(basket)
    w = w / w.sum()
    rows = []
    for geo, part in data.groupby("geography", sort=False):
        part = part.set_index("material").reindex(basket)
        if part.generated_t.isna().any() or (part.generated_t <= 0).any():
            raise ValueError(f"{geo}: 바스켓의 모든 재질에 양의 발생량이 필요합니다.")
        r = 100 * part.material_recycling_t.sum() / part.generated_t.sum()
        s = 100 * float((w * part.material_recycling_t / part.generated_t).sum())
        rows.append(dict(geography=geo, year=int(year), basket="+".join(basket),
                         collection_rate_R_pct=r, standardized_S_pct=s,
                         H_lower_pct=0.0, H_upper_low_sorting_pct=r * sorting["low"], H_upper_high_sorting_pct=r * sorting["high"],
                         S_upper_low_sorting_pct=s * sorting["low"], S_upper_high_sorting_pct=s * sorting["high"]))
    out = pd.DataFrame(rows)
    regions = out.geography != "전국"
    out["rank_R"] = out.loc[regions, "collection_rate_R_pct"].rank(ascending=False, method="min")
    out["rank_H_upper"] = out.loc[regions, "H_upper_high_sorting_pct"].rank(ascending=False, method="min")
    return out


def basket_sensitivity(materials, year, drop):
    """한 재질을 뺀 바스켓에서 R/S와 순위가 어떻게 바뀌는지. 다른 바스켓이므로 값끼리 직접 비교하지 않는다."""
    full = h_upper_bounds(materials, year, dict(low=1.0, high=1.0))
    reduced_basket = [m for m in MATERIALS if m != drop]
    reduced = h_upper_bounds(materials, year, dict(low=1.0, high=1.0), basket=reduced_basket)
    cols = ["geography", "collection_rate_R_pct", "standardized_S_pct"]
    out = full[cols].merge(reduced[cols], on="geography", suffixes=("_4", f"_without_{drop}"))
    regions = out.geography != "전국"
    for col in [c for c in out.columns if "_pct" in c]:
        out.loc[regions, col.replace("_pct", "_rank")] = out.loc[regions, col].rank(ascending=False, method="min")
    return out


def official_style_rates(raw_table):
    """KOSIS 원표 '지역 > 합계' 행에서 기존 방식 재활용률(재활용 소계/발생량)과 전체 품목 물질재활용 비율."""
    data = raw_table.copy()
    data["value"] = pd.to_numeric(data.value, errors="coerce")
    path = data.class_1_path.astype(str)
    total = data.loc[path.str.endswith(" > 합계") & path.str.count(" > ").eq(1)].copy()
    total["geography"] = total.class_1_path.str.split(" > ").str[0]
    pivot = total.pivot_table(index="geography", columns="processing_method", values="value", aggfunc="sum")
    need = {"발생량", "재활용 소계(물질+에너지)", "물질재활용"}
    if not need.issubset(pivot.columns):
        raise ValueError("원표 합계 행에 발생량·재활용 소계·물질재활용이 필요합니다.")
    return pd.DataFrame({"official_style_pct": 100 * pivot["재활용 소계(물질+에너지)"] / pivot["발생량"],
                         "all_items_material_pct": 100 * pivot["물질재활용"] / pivot["발생량"]})


def metric_comparison(materials, raw_table, year, h_range=None):
    """기존 재활용률 → 4재질 → R → S·R/E → H를 지역별로 한 표에 놓고 순위를 붙인다."""
    data = materials.loc[materials.year == year] if "year" in materials else materials
    nat = data.loc[data.geography == "전국"].set_index("material").reindex(MATERIALS)
    p_nat, w = nat.material_recycling_t / nat.generated_t, nat.generated_t / nat.generated_t.sum()
    rows = []
    for geo, part in data.groupby("geography", sort=False):
        part = part.set_index("material").reindex(MATERIALS)
        g = part.generated_t.sum()
        a, p = part.generated_t / g, part.material_recycling_t / part.generated_t
        r, e = 100 * (a * p).sum(), 100 * (a * p_nat).sum()
        rows.append(dict(geography=geo, four_materials_total_pct=100 * part.recycling_total_t.sum() / g,
                         R_pct=r, S_pct=100 * (w * p).sum(), E_pct=e, R_over_E=r / e))
    out = official_style_rates(raw_table).join(pd.DataFrame(rows).set_index("geography"), how="inner")
    if h_range is not None:
        h = h_range.set_index("geography")
        out["H_low_pct"], out["H_high_pct"] = h.H_low_pct.reindex(out.index), h.H_high_pct.reindex(out.index)
        out["H_mid_pct"] = (out.H_low_pct + out.H_high_pct) / 2
    regions = out.index != "전국"
    for column in [c for c in ("official_style_pct", "R_pct", "S_pct", "R_over_E", "H_mid_pct") if c in out]:
        out.loc[regions, "rank_" + column] = out.loc[regions, column].rank(ascending=False, method="min")
    return out.reset_index().rename(columns={"index": "geography"})


def scope_check(materials, population, year, drop="폐금속류"):
    """한 해의 집계 범위 경고(1인당 발생량이 전국의 3배 초과)와 한 재질을 뺀 바스켓의 R/S·순위."""
    data = materials.assign(year=int(year))
    pc = per_capita(data, population)
    flags = pc.loc[pc.scope_flag & pc.year.eq(int(year)),
                   ["geography", "material", "kg_per_person", "national_kg_per_person", "ratio_to_national"]]
    return flags.reset_index(drop=True), basket_sensitivity(data, int(year), drop)


def run(root=ROOT, output_root=None, years=("2021", "2022", "2023", "2024"), year=2024):
    root = Path(root)
    output_root = Path(output_root or root / "outputs")
    tables = output_root / "tables/stage_chain"
    tables.mkdir(parents=True, exist_ok=True)
    materials, routes = load_years(years, root), load_years(years, root, "routes")
    population = pd.read_csv(root / "data/processed/kosis_population_sido.csv", encoding="utf-8-sig")
    guro = pd.read_csv(root / "data/processed/guro_recycling.csv", encoding="utf-8-sig")
    sorting = sorting_range(guro)
    results = {
        "separation_profile": separation_profile(routes),
        "per_capita_generation": per_capita(materials, population),
        "h_upper_bounds": h_upper_bounds(materials, year, sorting),
        "basket_without_metal": basket_sensitivity(materials, year, "폐금속류"),
    }
    yield_input = root / "data/processed/kosis_survey/DT_106N_09_0600056_2021.csv"
    if yield_input.exists():
        yields = process_yield_range(pd.read_csv(yield_input, encoding="utf-8-sig"))
        results["process_yield_range"] = yields.reset_index()
        results["h_scenario_range"] = h_scenario_range(materials, year, sorting, yields)
        from src.analysis.sorting_facilities import run as run_facilities
        cleaned, sorting_rates = run_facilities(root, years=(year - 1, year))
        if sorting_rates is not None:
            cleaned.to_csv(tables / "sorting_facilities_cleaned.csv", index=False, encoding="utf-8-sig")
            sorting_rates.to_csv(root / "data/processed/ris_sorting_rates_sido.csv", index=False, encoding="utf-8-sig")
        elif (root / "data/processed/ris_sorting_rates_sido.csv").exists():
            # RIS 원본(로컬 전용)이 없으면 저장소의 시도별 선별률을 쓴다.
            sorting_rates = pd.read_csv(root / "data/processed/ris_sorting_rates_sido.csv", encoding="utf-8-sig")
        if sorting_rates is not None:
            results["sorting_rates_sido"] = sorting_rates
            results["h_regional_range"] = h_regional_range(materials, year, sorting_rates, yields)
    raw_table_path = root / f"data/processed/kosis/DT_106N_29_2020005_{year}.csv"
    if raw_table_path.exists():
        results["metric_comparison"] = metric_comparison(materials, pd.read_csv(raw_table_path, dtype=str), year,
                                                         results.get("h_regional_range"))
    for name, frame in results.items():
        frame.to_csv(tables / f"{name}.csv", index=False, encoding="utf-8-sig")
    profile, bounds, pc = results["separation_profile"], results["h_upper_bounds"], results["per_capita_generation"]
    latest = profile.loc[(profile.year == year) & (profile.geography != "전국")]
    national = bounds.set_index("geography").loc["전국"]
    summary = dict(
        year=year, sorting_low_pct=100 * sorting["low"], sorting_high_pct=100 * sorting["high"], sorting_source=sorting["source"],
        national_R_pct=float(national.collection_rate_R_pct),
        national_H_upper_pct=[float(national.H_upper_low_sorting_pct), float(national.H_upper_high_sorting_pct)],
        corr_R_vs_separated_share=float(latest.material_rate_pct.corr(latest.separated_share_pct)),
        separated_recorded_recycled_median_pct=float(profile.loc[profile.geography != "전국", "separated_recorded_recycled_pct"].median()),
        rank_unchanged_under_uniform_sorting=bool(bounds.rank_R.equals(bounds.rank_H_upper)),
        scope_flags=pc.loc[pc.scope_flag, ["geography", "year", "material", "ratio_to_national"]].round(2).to_dict("records"),
    )
    if "h_scenario_range" in results:
        nat = results["h_scenario_range"].set_index("geography").loc["전국"]
        summary.update(national_H_scenario_pct=[float(nat.H_scenario_low_pct), float(nat.H_scenario_high_pct)])
    if "h_regional_range" in results:
        reg = results["h_regional_range"].set_index("geography")
        summary.update(national_H_regional_sorting_pct=[float(reg.loc["전국", "H_low_pct"]), float(reg.loc["전국", "H_high_pct"])],
                       national_sorting_facility_pct=[100 * float(reg.loc["전국", "sorting_strict"]), 100 * float(reg.loc["전국", "sorting_lenient"])],
                       regions_with_fixed_rank=int((reg.rank_best == reg.rank_worst).sum()))
        inputs_extra = [yield_input]
    else:
        inputs_extra = []
    inputs = [*(root / f"data/processed/kosis_materials_{y}.csv" for y in years),
              *(root / f"data/processed/kosis_material_routes_{y}.csv" for y in years),
              root / "data/processed/kosis_population_sido.csv", root / "data/processed/guro_recycling.csv",
              *inputs_extra, Path(__file__)]
    manifest = dict(summary=summary, inputs={str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},
                    note="H 상한은 구로구 선별률을 모든 지역에 적용한 시나리오이며 추정치·신뢰구간이 아니다.")
    (tables / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return results, manifest
