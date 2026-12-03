import unittest
from src.external_data.common import ExternalDataError
from src.external_data.eurostat_packaging import normalize

META = dict(source_id="eurostat_packaging", source_url="https://ec.europa.eu/x", retrieved_at="t", license="l")


def payload(values, unit="T"):
    dims = {"freq": ["A"], "waste": ["W150101", "W150103"], "wst_oper": ["GEN", "RCY"], "unit": [unit], "geo": ["BE"], "time": ["2023"]}
    return {"class": "dataset", "id": list(dims), "size": [len(v) for v in dims.values()],
            "dimension": {k: {"category": {"index": {c: i for i, c in enumerate(v)}}} for k, v in dims.items()},
            "value": values, "status": {"1": "e"}}


class EurostatPackagingTests(unittest.TestCase):
    def test_keeps_only_basket_materials_and_flags(self):
        rows = normalize(payload({"0": 100.0, "1": 80.0, "2": 50.0, "3": 10.0}), META)
        self.assertEqual({r["material"] for r in rows}, {"폐지류"})
        by_metric = {r["metric"]: r for r in rows}
        self.assertEqual(by_metric["generated_t"]["value"], 100.0)
        self.assertEqual(by_metric["recycled_t"]["value"], 80.0)
        self.assertEqual(by_metric["recycled_t"]["measurement_type"], "official_estimate")
        self.assertEqual(by_metric["generated_t"]["comparability_flag"], "packaging_scope_not_household_waste")

    def test_missing_value_stays_missing(self):
        rows = normalize(payload({"0": 100.0}), META)
        recycled = [r for r in rows if r["metric"] == "recycled_t"][0]
        self.assertIsNone(recycled["value"])
        self.assertTrue(recycled["missing"])

    def test_rejects_other_units_and_negative_values(self):
        with self.assertRaises(ExternalDataError):
            normalize(payload({"0": 1.0}, unit="KG_HAB"), META)
        with self.assertRaises(ExternalDataError):
            normalize(payload({"0": -1.0}), META)


if __name__ == "__main__":
    unittest.main()
