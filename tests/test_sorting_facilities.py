import tempfile
import unittest
from pathlib import Path
import pandas as pd
from src.analysis.sorting_facilities import read_public_other, clean_sorting, sido_sorting_rates
from src.analysis.stage_chain import MATERIALS, h_regional_range


def facility(sido, name, t, res, rr=0.0, cap=100.0, kind="선별시설(적환, 압축, 파쇄, 감용시설 등)", target="생활", year=2024):
    return dict(year=year, sido=sido, sigungu="x", facility=name, facility_type=kind, target_household=target,
                capacity_t_day=cap, throughput_t=t, residue_t=res, residue_recycled_t=rr, source_file="f.xlsx")


class CleaningTests(unittest.TestCase):
    def test_exclusion_reasons(self):
        frame = pd.DataFrame([
            facility("A", "재활용선별장", 1000, 300),
            facility("A", "구청 적환장", 1000, 0),
            facility("A", "재활용선별센터", 1_000_000, 300, cap=10),
            facility("A", "자원회수센터", 1000, 1000),
            facility("A", "재활용선별장", 0, 0),
            facility("A", "대형폐기물 선별", 1000, 300, target="대형폐기물"),
            facility("A", "소각장", 1000, 300, kind="소각시설"),
        ])
        reasons = clean_sorting(frame).excluded_reason.tolist()
        self.assertEqual(reasons, ["", "선별 외 시설명(적환·음식물·대형·파쇄 또는 불명)", "처리량이 용량의 1.5배 초과(단위 오입력 의심)",
                                   "잔재물 0 또는 전량 보고", "처리량 없음", "대형폐기물 대상"])

    def test_rates_are_weighted_and_fall_back_when_sparse(self):
        rows = [facility("A", "재활용선별장", 1000, 400, rr=100, year=y) for y in (2023, 2024)]
        rows += [facility("A", "재활용선별센터", 2000, 200, year=2024)]
        rows += [facility("B", "재활용선별장", 1000, 500, year=2024)]
        rates = sido_sorting_rates(clean_sorting(pd.DataFrame(rows)), [2023, 2024], min_facility_years=3).set_index("geography")
        self.assertAlmostEqual(rates.loc["A", "sorting_strict"], 1 - 1000 / 4000)
        self.assertAlmostEqual(rates.loc["A", "sorting_lenient"], 1 - 800 / 4000)
        self.assertEqual(rates.loc["B", "source"], "전국 값 대체(시설-연도 부족)")
        self.assertAlmostEqual(rates.loc["B", "sorting_strict"], rates.loc["전국", "sorting_strict"])
        self.assertAlmostEqual(rates.loc["전국", "sorting_strict"], 1 - 1500 / 5000)

    def test_read_public_other_checks_header_and_fills_sido(self):
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "1-나. 공공기타"
        blank = [None] * 15
        rows = [blank, blank, blank,
                ["연번", "시도", "시군구", "시설명", "소재지", "시설구분", "처리대상 폐기물", None, None, None, "시설용량", "가동", "2024년 처리량", "잔재물", None],
                blank, blank,
                [None] * 13 + ["계", "재활용"],
                ["1개소", "전국", "합계"] + [None] * 12,
                ["1개소", "서울", "소계"] + [None] * 12,
                ["1", None, "중구", "재활용선별장\n", "주소", "선별시설(적환 등)", "생활", None, None, None, 40, 8, 1000, 300, 100]]
        for row in rows:
            ws.append(row)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "02_06_2024.xlsx"
            wb.save(path)
            frame = read_public_other(path, 2024)
            self.assertEqual(len(frame), 1)
            self.assertEqual(frame.iloc[0].sido, "서울")
            self.assertEqual(frame.iloc[0].facility, "재활용선별장")
            with self.assertRaises(ValueError):
                read_public_other(path, 2023)


class RegionalRangeTests(unittest.TestCase):
    def test_overlapping_ranges_leave_ranks_open(self):
        materials = pd.DataFrame([dict(geography=g, year=2024, material=m, generated_t=100.0, material_recycling_t=c)
                                  for g, c in (("전국", 50.0), ("A", 60.0), ("B", 55.0), ("C", 10.0)) for m in MATERIALS])
        rates = pd.DataFrame(dict(geography=["전국", "A", "B", "C"], sorting_strict=[0.6] * 4, sorting_lenient=[0.8] * 4, source=["s"] * 4))
        yields = pd.DataFrame(dict(yield_low=[0.8] * 4, yield_high=[1.0] * 4), index=MATERIALS)
        out = h_regional_range(materials, 2024, rates, yields).set_index("geography")
        self.assertAlmostEqual(out.loc["A", "H_low_pct"], 60 * 0.6 * 0.8)
        self.assertAlmostEqual(out.loc["A", "H_high_pct"], 60 * 0.8)
        self.assertEqual((out.loc["A", "rank_best"], out.loc["A", "rank_worst"]), (1, 2))
        self.assertEqual((out.loc["C", "rank_best"], out.loc["C", "rank_worst"]), (3, 3))


if __name__ == "__main__":
    unittest.main()
