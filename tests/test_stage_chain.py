import json
import unittest
import numpy as np
import pandas as pd
from src.model import ROOT
from src.kosis import KosisError
from src.kosis_analysis import aggregate_materials
from src.kosis_population import normalize_population
from src.kosis_survey import normalize_survey
from src.analysis.stage_chain import (SEPARATED, MIXED, MATERIALS, YIELD_CLASSES, separation_profile, per_capita,
                                      sorting_range, h_upper_bounds, basket_sensitivity, load_years,
                                      process_yield_range, h_scenario_range)


def materials_frame(rows):
    return pd.DataFrame([dict(geography=g, year=2024, material=m, generated_t=gen, material_recycling_t=rec)
                         for g, m, gen, rec in rows])


class StageChainUnitTests(unittest.TestCase):
    def test_separation_profile_reports_share_and_recorded_recycling(self):
        routes = pd.DataFrame([
            dict(geography="A", year=2024, emission_route=SEPARATED, generated_t=40.0, recycling_total_t=40.0, material_recycling_t=40.0),
            dict(geography="A", year=2024, emission_route=MIXED, generated_t=60.0, recycling_total_t=3.0, material_recycling_t=1.0),
        ])
        row = separation_profile(routes).iloc[0]
        self.assertAlmostEqual(row.separated_share_pct, 40.0)
        self.assertAlmostEqual(row.separated_recorded_recycled_pct, 100.0)
        self.assertAlmostEqual(row.material_rate_pct, 41.0)

    def test_unknown_route_is_rejected(self):
        routes = pd.DataFrame([dict(geography="A", year=2024, emission_route="기타", generated_t=1.0, recycling_total_t=1.0)])
        with self.assertRaises(ValueError):
            separation_profile(routes)

    def test_sorting_range_uses_observed_ratios(self):
        guro = pd.DataFrame(dict(reference_year=[2022, 2023], handled_t=[100.0, 200.0], sorted_t=[60.0, 130.0]))
        result = sorting_range(guro)
        self.assertAlmostEqual(result["low"], 0.60)
        self.assertAlmostEqual(result["high"], 0.65)
        with self.assertRaises(ValueError):
            sorting_range(guro.assign(sorted_t=[120.0, 130.0]))

    def test_h_upper_is_collection_rate_times_sorting_and_lower_is_zero(self):
        rows = [("전국", m, 100.0, 50.0) for m in MATERIALS] + [("A", m, 100.0, 80.0) for m in MATERIALS] \
            + [("B", m, 100.0, 20.0) for m in MATERIALS]
        out = h_upper_bounds(materials_frame(rows), 2024, dict(low=0.5, high=0.6)).set_index("geography")
        self.assertAlmostEqual(out.loc["A", "collection_rate_R_pct"], 80.0)
        self.assertAlmostEqual(out.loc["A", "H_upper_low_sorting_pct"], 40.0)
        self.assertAlmostEqual(out.loc["A", "H_upper_high_sorting_pct"], 48.0)
        self.assertEqual(out.loc["A", "H_lower_pct"], 0.0)
        # 모든 지역에 같은 선별률을 곱하면 순위는 R과 같다.
        self.assertTrue(out.rank_R.dropna().equals(out.rank_H_upper.dropna()))

    def test_years_without_material_split_are_not_bounded(self):
        rows = materials_frame([("전국", m, 100.0, np.nan) for m in MATERIALS])
        with self.assertRaises(ValueError):
            h_upper_bounds(rows, 2024, dict(low=0.5, high=0.6))

    def test_basket_sensitivity_drops_one_material_and_ranks(self):
        rows = [("전국", m, 100.0, 50.0) for m in MATERIALS]
        rows += [("A", m, 100.0, 99.0 if m == "폐금속류" else 40.0) for m in MATERIALS]
        rows += [("B", m, 100.0, 45.0) for m in MATERIALS]
        out = basket_sensitivity(materials_frame(rows), 2024, "폐금속류").set_index("geography")
        self.assertEqual(out.loc["A", "collection_rate_R_rank_4"], 1)
        self.assertEqual(out.loc["A", "collection_rate_R_rank_without_폐금속류"], 2)

    def test_per_capita_flags_scope_outliers(self):
        materials = materials_frame([("전국", "폐금속류", 1000.0, 1.0), ("A", "폐금속류", 400.0, 1.0), ("B", "폐금속류", 100.0, 1.0)])
        population = pd.DataFrame(dict(geography=["전국", "A", "B"], reference_year=[2024] * 3, population=[1e6, 1e5, 1e5]))
        out = per_capita(materials, population).set_index("geography")
        self.assertAlmostEqual(out.loc["A", "ratio_to_national"], 4.0)
        self.assertTrue(out.loc["A", "scope_flag"])
        self.assertFalse(out.loc["B", "scope_flag"])
        with self.assertRaises(ValueError):
            per_capita(materials, population.iloc[:2])

    def test_population_requires_all_regions_and_matching_period(self):
        record = dict(ORG_ID="101", TBL_ID="DT_1B040A3", PRD_DE="202412", C1="11", C1_NM="서울특별시", DT="1", UNIT_NM="명")
        with self.assertRaises(KosisError):
            normalize_population([record], "2024", "t")
        with self.assertRaises(KosisError):
            normalize_population([dict(record, PRD_DE="202312")], "2024", "t")


class SurveyStageTests(unittest.TestCase):
    def test_process_yield_range_chains_intermediate_and_raw_losses(self):
        rows = []
        for prefix in YIELD_CLASSES.values():
            rows += [dict(class_1_path=prefix + " > 재활용 > 원료제조", value=0.1),
                     dict(class_1_path=prefix + " > 재활용 > 중간가공폐기물 제조", value=0.2)]
        out = process_yield_range(pd.DataFrame(rows))
        self.assertAlmostEqual(out.loc["폐지류", "yield_high"], 0.9)
        self.assertAlmostEqual(out.loc["폐지류", "yield_low"], 0.72)
        with self.assertRaises(ValueError):
            process_yield_range(pd.DataFrame(rows[:-1]))

    def test_h_scenario_range_multiplies_three_stages(self):
        rows = materials_frame([("A", m, 100.0, 50.0) for m in MATERIALS])
        yields = pd.DataFrame(dict(yield_low=[0.5] * 4, yield_high=[1.0] * 4), index=MATERIALS)
        out = h_scenario_range(rows, 2024, dict(low=0.6, high=0.8), yields).iloc[0]
        self.assertAlmostEqual(out.H_scenario_low_pct, 15.0)
        self.assertAlmostEqual(out.H_scenario_high_pct, 40.0)

    def test_survey_rejects_other_period(self):
        record = dict(ORG_ID="106", TBL_ID="DT_106N_09_0600056", PRD_DE="2016", C1="a", C2="b", DT="1")
        with self.assertRaises(KosisError):
            normalize_survey([record], [], "DT_106N_09_0600056", "2021", "t")


class StageChainRealDataTests(unittest.TestCase):
    def test_tables_before_2023_lack_material_split_and_stay_missing(self):
        metadata = json.loads((ROOT / "data/raw/kosis/DT_106N_29_2020005_metadata.json").read_text(encoding="utf-8"))
        frame = pd.read_csv(ROOT / "data/processed/kosis/DT_106N_29_2020005_2022.csv", dtype={"reference_year": str})
        _, combined = aggregate_materials(frame, metadata)
        self.assertEqual(len(combined), 72)
        self.assertTrue(combined.material_recycling_t.isna().all())
        self.assertFalse(combined.recycling_total_t.isna().any())

    def test_kosis_collection_stage_matches_separation_share(self):
        routes = load_years(["2024"], kind="routes")
        profile = separation_profile(routes)
        regions = profile.loc[profile.geography != "전국"]
        self.assertGreater(regions.material_rate_pct.corr(regions.separated_share_pct), 0.9)
        self.assertEqual(regions.separated_recorded_recycled_pct.median(), 100.0)


if __name__ == "__main__":
    unittest.main()


class ScopeCheckTests(unittest.TestCase):
    def test_scope_check_flags_and_drops_metal(self):
        from src.analysis.stage_chain import scope_check
        rows = [("전국", m, 1000.0, 500.0) for m in MATERIALS] + [("A", m, 100.0 if m != "폐금속류" else 1000.0, 50.0) for m in MATERIALS]
        materials = pd.DataFrame([dict(geography=g, material=m, generated_t=gen, material_recycling_t=rec) for g, m, gen, rec in rows])
        population = pd.DataFrame(dict(geography=["전국", "A"], reference_year=[2024, 2024], population=[1000.0, 100.0]))
        flags, without_metal = scope_check(materials, population, 2024)
        self.assertEqual(flags[["geography", "material"]].values.tolist(), [["A", "폐금속류"]])
        self.assertIn("collection_rate_R_pct_without_폐금속류", without_metal.columns)


class MetricComparisonTests(unittest.TestCase):
    def test_official_style_rates_use_region_total_rows(self):
        from src.analysis.stage_chain import official_style_rates
        raw = pd.DataFrame(dict(class_1_path=["전국 > 합계"] * 3 + ["전국 > 혼합 > 소계"],
                                processing_method=["발생량", "재활용 소계(물질+에너지)", "물질재활용", "발생량"],
                                value=["200", "120", "80", "999"]))
        out = official_style_rates(raw).loc["전국"]
        self.assertAlmostEqual(out.official_style_pct, 60.0)
        self.assertAlmostEqual(out.all_items_material_pct, 40.0)

    def test_metric_comparison_real_2024_matches_known_values(self):
        from src.analysis.stage_chain import metric_comparison
        materials = load_years(["2024"])
        raw = pd.read_csv(ROOT / "data/processed/kosis/DT_106N_29_2020005_2024.csv", dtype=str)
        out = metric_comparison(materials, raw, 2024).set_index("geography")
        self.assertAlmostEqual(out.loc["전국", "R_pct"], 43.06, places=2)
        self.assertAlmostEqual(out.loc["전국", "R_over_E"], 1.0)
        self.assertEqual(out.loc["경북", "rank_S_pct"], 17)
