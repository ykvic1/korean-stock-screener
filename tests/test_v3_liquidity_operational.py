import copy
import unittest
from unittest.mock import patch
from tests.test_v3_liquidity_saved_reference import DAYS, catalogs
from v3_liquidity_operational import apply_points, make_ledger, refresh_ledger, pending_ledger


def report(data):
    return {"asof":DAYS[-1],"rows":{r["code"]:{"name":r["name"],"market":r["market"],
        "score":50,"base":50,"rank":i+1,"available":100,"capital_deduction":0,"risk_deduction":0}
        for i,r in enumerate(data[-1]["rows"])}}


class TestOperatingLiquidity(unittest.TestCase):
    def test_applied_and_pending(self):
        data=catalogs()
        ledger=make_ledger(data,DAYS)
        base=report(data)
        original=copy.deepcopy(base)
        self.assertTrue(apply_points(base,ledger))
        self.assertEqual(base["rows"]["000010"]["score"],53)
        self.assertEqual(base["rows"]["000010"]["baseline_operational_score"],50)
        self.assertEqual(base["rows"]["000010"]["available"],100)
        self.assertEqual(base["liquidity_adjustment"]["observed_count"],3)
        for row in data[1]["rows"]:
            row["reference_trading_value_eok"]=None
        self.assertIsNone(make_ledger(data,DAYS))
        self.assertFalse(apply_points(original,None))
        self.assertTrue(all(r["score"]==50 and r["liquidity_points"] is None for r in original["rows"].values()))

    def test_invalid_points_and_stale_date(self):
        data=catalogs()
        ledger=make_ledger(data,DAYS)
        ledger["rows"]["000010"]["points"]=9
        with self.assertRaises(ValueError):
            apply_points(report(data),ledger)
        ledger["asof"]="2026-12-07"
        self.assertFalse(apply_points(report(data),ledger))


    def test_legacy_mixed_source_is_not_applied(self):
        data = catalogs()
        ledger = make_ledger(data, DAYS)
        ledger["source"] = "saved_catalog_plus_dec03_KRX_reference"
        base = report(data)
        self.assertFalse(apply_points(base, ledger))
        self.assertEqual(base["liquidity_adjustment"]["status"], "pending")
        self.assertTrue(all(r["score"] == 50 and r["liquidity_points"] is None
                            for r in base["rows"].values()))
        with self.assertRaisesRegex(ValueError, "mixed_source_liquidity_not_admitted"):
            make_ledger(data, DAYS, repaired=True)

    def test_missing_day_replaces_previous_ledger_without_provider(self):
        data = catalogs()
        for row in data[1]["rows"]:
            row["reference_trading_value_eok"] = None
        with patch("v3_liquidity_operational.saved_git_catalogs", return_value=data):
            ledger = refresh_ledger(data[-1], DAYS, repo_dir=".")
        self.assertEqual(ledger["status"], "pending")
        self.assertEqual(ledger["reason"], "incomplete_same_source_window")
        self.assertFalse(apply_points(report(data), ledger))

    def test_missing_archive_and_restored_same_source(self):
        data = catalogs()
        with patch("v3_liquidity_operational.saved_git_catalogs",
                   side_effect=ValueError("missing_saved_catalog_session")):
            ledger = refresh_ledger(data[-1], DAYS, repo_dir=".")
        self.assertEqual(ledger, pending_ledger(DAYS[-1], "missing_or_invalid_saved_sessions"))
        with patch("v3_liquidity_operational.saved_git_catalogs", return_value=data):
            ledger = refresh_ledger(data[-1], DAYS, repo_dir=".")
        self.assertEqual(ledger["source"], "saved_operating_catalog")
        self.assertTrue(apply_points(report(data), ledger))



if __name__=="__main__":
    unittest.main()
