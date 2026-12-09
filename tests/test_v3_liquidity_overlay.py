import copy
import unittest
from session_policy import required_volume_session
from v3_liquidity_overlay import band, overlay, shadow_scores

DAYS = ["2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08"]


def fixture(n=10):
    members = [{"code": f"{i:06}", "name": f"issuer{i}",
                "market": "KOSPI" if i % 2 else "KOSDAQ"} for i in range(n)]
    catalog = {"date": DAYS[-1], "rows": members}
    daily = {}
    for day in DAYS:
        daily[day] = {"asof": day, "final": True, "session_verified": True,
                      "session": required_volume_session(day), "rows": {
            m["code"]: dict(m, amount_krw=(n-i)*1000, status="traded")
            for i, m in enumerate(members)}}
    return catalog, {"asof": DAYS[-1], "unit": "KRW", "sessions": DAYS, "daily": daily}


class LiquidityTest(unittest.TestCase):
    def test_exact_bands(self):
        self.assertEqual([band(p) for p in (0, 9.99, 10, 30, 50, 70, 90, 100)],
                         [5, 5, 3, 1, -1, -3, -5, -5])

    def test_all_market_order(self):
        c, r = fixture()
        result = overlay(c, r, DAYS)
        self.assertEqual([v["points"] for v in result["rows"].values()],
                         [5, 3, 3, 1, 1, -1, -1, -3, -3, -5])
        self.assertFalse(result["original_amounts_published"])
        self.assertNotIn("amount_krw", str(result))

    def test_ties_and_input_order(self):
        c, r = fixture()
        for day in DAYS:
            r["daily"][day]["rows"]["000001"]["amount_krw"] = 10000
        a = overlay(c, r, DAYS)
        c["rows"].reverse()
        b = overlay(c, r, DAYS)
        self.assertEqual(a["rows"], b["rows"])
        self.assertEqual(a["rows"]["000000"], a["rows"]["000001"])

    def test_zero_missing_suspended_and_identity(self):
        c, r = fixture()
        for day in DAYS:
            r["daily"][day]["rows"]["000009"].update(amount_krw=0, status="zero")
        del r["daily"][DAYS[0]]["rows"]["000008"]
        r["daily"][DAYS[-1]]["rows"]["000007"]["status"] = "suspended"
        r["daily"][DAYS[2]]["rows"]["000006"]["name"] = "different"
        result = overlay(c, r, DAYS)
        self.assertEqual(result["observed_count"], 7)
        for code in ("000008", "000007", "000006"):
            self.assertIsNone(result["rows"][code]["points"])
        self.assertEqual(result["rows"]["000009"]["status"], "observed")
        self.assertEqual(result["rows"]["000007"]["status"], "suspended")

    def test_fail_closed_on_stale_or_wrong_scope(self):
        c, r = fixture()
        for change in ("asof", "scope", "pending", "unit", "missing_day"):
            x = copy.deepcopy(r)
            if change == "asof":
                x["asof"] = DAYS[-2]
            elif change == "scope":
                x["daily"][DAYS[-1]]["session"] = "KRX_ONLY"
            elif change == "pending":
                x["daily"][DAYS[-1]]["final"] = False
            elif change == "unit":
                x["unit"] = "EOK"
            else:
                del x["daily"][DAYS[1]]
            with self.assertRaises(ValueError):
                overlay(c, x, DAYS)

    def test_shadow_does_not_mutate_baseline_or_coverage(self):
        c, r = fixture()
        liq = overlay(c, r, DAYS)
        report = {"asof": DAYS[-1], "rows": {
            "000009": {"score": 56.9, "base": 61.5, "capital_deduction": 4.6,
                       "risk_deduction": 0, "rank": 1, "available": 100},
            "000000": {"score": 55, "base": 55, "capital_deduction": 0,
                       "risk_deduction": 0, "rank": 2, "available": 100},
            "999999": {"score": None, "rank": None, "available": 0}}}
        before = copy.deepcopy(report)
        result = shadow_scores(report, liq)
        self.assertEqual(report, before)
        self.assertAlmostEqual(result["rows"]["000009"]["candidate_score"], 51.9)
        self.assertEqual(result["rows"]["000000"]["candidate_rank"], 1)
        self.assertEqual(result["rows"]["000009"]["available"], 100)
        self.assertIsNone(result["rows"]["999999"]["candidate_score"])
        self.assertTrue(result["shadow_only"])


if __name__ == "__main__":
    unittest.main()
