import copy
import unittest
from v3_liquidity_saved_reference import diagnose, compare_reference, to_csv, repair_dec03, select_saved_catalogs, candidate_operational_report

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

    def test_select_exact_saved_sessions_without_substitution(self):
        data = catalogs()
        older = copy.deepcopy(data[1])
        data[1]["rows"][0]["reference_trading_value_eok"] = None
        self.assertEqual(select_saved_catalogs(DAYS, list(reversed(data)) + [older]), data)
        with self.assertRaisesRegex(ValueError, "missing_saved_catalog_session"):
            select_saved_catalogs(DAYS, [data[0]] + data[2:])

    def test_dec03_only_repair_preserves_other_days_and_valid_values(self):
        data = catalogs()
        replacement = copy.deepcopy(data[1])
        data[1]["rows"][0]["reference_trading_value_eok"] = None
        replacement["rows"][1]["reference_trading_value_eok"] = 99
        data[1]["rows"][3]["reference_trading_value_eok"] = None
        replacement["rows"][3]["name"] = "wrong issuer"
        before = copy.deepcopy(data)
        repaired = repair_dec03(data, replacement)
        self.assertEqual(data, before)
        self.assertEqual(repaired[1]["rows"][0]["reference_trading_value_eok"], 30)
        self.assertEqual(repaired[1]["rows"][1]["reference_trading_value_eok"], .3)
        self.assertIsNone(repaired[1]["rows"][3]["reference_trading_value_eok"])
        self.assertEqual(repaired[0], data[0])
        self.assertEqual(repaired[2:], data[2:])
        with self.assertRaises(ValueError):
            repair_dec03(data, data[0])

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

    def test_candidate_operational_rows_and_missing_day(self):
        data = catalogs()
        report = {"asof": DAYS[-1], "rows": {
            row["code"]: {"name": row["name"], "market": row["market"],
                          "score": 50, "base": 50, "capital_deduction": 0,
                          "risk_deduction": 0, "available": 100, "rank": i+1}
            for i, row in enumerate(data[-1]["rows"])}}
        before = copy.deepcopy(report)
        c = candidate_operational_report(report, data, DAYS)
        self.assertEqual(report, before)
        self.assertFalse(c["liquidity_adjustment"]["production_applied"])
        self.assertEqual(c["rows"]["000010"]["score"], 53)
        self.assertEqual(c["rows"]["000010"]["baseline_operational_score"], 50)
        self.assertEqual(c["rows"]["000010"]["available"], 100)
        self.assertIsNone(c["rows"]["000030"]["liquidity_points"])
        for row in data[1]["rows"]:
            row["reference_trading_value_eok"] = None
        self.assertIsNone(candidate_operational_report(report, data, DAYS))

    def test_reference_export(self):
        data = catalogs()
        report = {"asof": DAYS[-1], "rows": {
            row["code"]: {"name": row["name"], "market": row["market"],
                          "score": 50, "base": 50, "capital_deduction": 0,
                          "risk_deduction": 0, "rank": i+1, "available": 100}
            for i, row in enumerate(data[-1]["rows"])}}
        before = copy.deepcopy(report)
        result = compare_reference(report, data, DAYS)
        self.assertEqual(result["status"], "reference_comparison")
        self.assertEqual(result["rows"]["000010"]["candidate_score"], 53)
        self.assertEqual(result["rows"]["000010"]["liquidity"]["average_reference_eok"], 30)
        self.assertIn("000010", to_csv(result))
        self.assertEqual(before, report)
        for row in data[1]["rows"]:
            row["reference_trading_value_eok"] = None
        result = compare_reference(report, data, DAYS)
        self.assertEqual(result["status"], "waiting_for_complete_window")
        self.assertTrue(all(r["candidate_rank"] is None and r["candidate_score"] is None
                            for r in result["rows"].values()))


if __name__ == "__main__":
    unittest.main()
