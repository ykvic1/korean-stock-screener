import copy
import unittest
from v3_liquidity_saved_reference import diagnose

DAYS = ["2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08"]


def catalogs():
    return [{"date": d, "listed_total": 4, "rows": [
        {"code": "000010", "name": "A", "market": "KOSPI", "reference_trading_value_eok": 30},
        {"code": "000020", "name": "B", "market": "KOSDAQ", "reference_trading_value_eok": .3},
        {"code": "000030", "name": "C", "market": "KOSDAQ", "reference_trading_value_eok": 0},
        {"code": "000040", "name": "D", "market": "KOSPI", "reference_trading_value_eok": 10},
    ]} for d in DAYS]


class ReferenceTest(unittest.TestCase):
    def test_saved_reference_diagnostic_not_production(self):
        data = catalogs()
        before = copy.deepcopy(data)
        result = diagnose(data, DAYS)
        self.assertEqual(before, data)
        self.assertEqual(result["observed_count"], 3)
        self.assertEqual(result["rows"]["000010"]["points"], 3)
        self.assertEqual(result["rows"]["000020"]["points"], -3)
        self.assertEqual(result["rows"]["000030"]["status"], "all_rounded_zero")
        self.assertIsNone(result["rows"]["000030"]["points"])
        self.assertFalse(result["production_scoring_allowed"])
        self.assertFalse(result["venue_scope_verified"])

    def test_marketwide_missing_day_is_not_zero(self):
        data = catalogs()
        for row in data[1]["rows"]:
            row["reference_trading_value_eok"] = None
        result = diagnose(data, DAYS)
        self.assertEqual(result["day_reference_counts"][DAYS[1]], 0)
        self.assertEqual(result["observed_count"], 0)
        self.assertTrue(all(r["points"] is None for r in result["rows"].values()))

    def test_identity_date_and_rounded_ties(self):
        data = catalogs()
        for d in data:
            d["rows"][1]["reference_trading_value_eok"] = 30
        result = diagnose(data, DAYS)
        self.assertEqual(result["rows"]["000010"], result["rows"]["000020"])
        data[0]["rows"][0]["name"] = "X"
        self.assertIsNone(diagnose(data, DAYS)["rows"]["000010"]["points"])
        data[0]["date"] = DAYS[1]
        with self.assertRaises(ValueError):
            diagnose(data, DAYS)


if __name__ == "__main__":
    unittest.main()
