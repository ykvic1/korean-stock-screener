import copy
import unittest
from v3_liquidity_krx_reference import compare_krx_reference, collect_reference
from v3_krx_money_5day import SCHEMA, MONEY_BUCKET_KRW

DAYS = ["2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08"]


def fixtures():
    members = [{"code": f"{i:06}", "name": str(i), "market": "KOSPI" if i%2 else "KOSDAQ"}
               for i in range(1, 5)]
    catalog = {"date": DAYS[-1], "listed_total": 4, "rows": members}
    report = {"asof": DAYS[-1], "rows": {
        r["code"]: {"market": r["market"], "name": r["name"], "score": 50, "base": 50,
                    "available": 100, "capital_deduction": 0, "risk_deduction": 0, "rank": i}
        for i,r in enumerate(members, 1)}}
    factors = {r["market"]+":"+r["code"]: {
        "issuer_code":r["code"], "market":r["market"], "observed_sessions":5,
        "money_amount_is_explicit_acc_trdval":True, "score_authorized":False,
        "total_actual_amount_100k_krw":i*100, "positive_amount_days":5 if i else 0}
        for i,r in enumerate(members[:3])}
    cohort = {"schema":SCHEMA, "source":"KRX_OPEN_API_ACC_TRDVAL_AGGREGATE_UNVERIFIED",
              "window_start":DAYS[0], "window_end":DAYS[-1], "source_api_calls":10,
              "amount_bucket_krw":MONEY_BUCKET_KRW, "daily_amount_or_price_bars_retained":False,
              "raw_vendor_source_retained":False, "publicly_published":False,
              "investment_scoring_allowed":False, "complete_five_session_issuer_market_pairs":len(factors),
              "derived_issuer_money_factors":factors,
              "market_date_coverage":{f"{d}/{m}":{"source_rows":2,"amount_usable":2,
                  "amount_missing_or_invalid":0} for d in DAYS for m in ("KOSPI","KOSDAQ")}}
    return catalog, report, cohort


class KRXReferenceTest(unittest.TestCase):
    def test_exact_window_aggregate_only(self):
        c,r,f = fixtures()
        before = copy.deepcopy((c,r,f))
        x = compare_krx_reference(c,r,DAYS,f)
        self.assertEqual(x["observed_count"],2)
        self.assertEqual(x["status_counts"],{"missing":1,"zero_or_rounded_zero_reference":1,
                                           "krx_reference_observed":2})
        self.assertEqual(x["tier_counts"],{"3":1,"-3":1})
        self.assertFalse(x["production_scoring_allowed"])
        self.assertFalse(x["source_scope_verified"])
        self.assertNotIn("rows",x)
        self.assertEqual(before,(c,r,f))
    def test_missing_dec3_and_nonrolling_cohort(self):
        c,r,f = fixtures()
        f["market_date_coverage"].pop("2026-12-03/KOSPI")
        with self.assertRaises(ValueError):
            compare_krx_reference(c,r,DAYS,f)
        c,r,f = fixtures()
        f["window_start"]="2026-12-01"
        with self.assertRaises(ValueError):
            compare_krx_reference(c,r,DAYS,f)
        c,r,f = fixtures()
        f["market_date_coverage"]["2026-12-03/KOSDAQ"].update(amount_usable=0,amount_missing_or_invalid=2)
        with self.assertRaises(ValueError):
            compare_krx_reference(c,r,DAYS,f)
    def test_mismatched_roster_precedes_live_calls(self):
        c,r,f = fixtures()
        r["rows"]["000001"]["name"]="changed"
        with self.assertRaises(ValueError):
            collect_reference(None,c,r,DAYS)
    def test_reject_unsupported_source_or_tampered_factor(self):
        c,r,f = fixtures()
        f["source"]="FDR"
        with self.assertRaises(ValueError):
            compare_krx_reference(c,r,DAYS,f)
        c,r,f = fixtures()
        f["derived_issuer_money_factors"]["KOSDAQ:000002"]["score_authorized"]=True
        with self.assertRaises(ValueError):
            compare_krx_reference(c,r,DAYS,f)


if __name__ == "__main__":
    unittest.main()
