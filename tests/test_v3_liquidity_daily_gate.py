import copy
from datetime import datetime
from zoneinfo import ZoneInfo
import unittest

from tests.test_v3_liquidity_overlay import fixture, DAYS
from v3_liquidity_daily_gate import daily_shadow, digest

KST=ZoneInfo("Asia/Seoul")


def inputs():
    c,r=fixture()
    c["listed_total"]=len(c["rows"])
    report={"asof":DAYS[-1],"rows":{m["code"]:{
        "name":m["name"],"market":m["market"],"base":55,
        "capital_deduction":3 if i%2 else 0,"risk_deduction":0,
        "score":52 if i%2 else 55,"available":100,"rank":i//2+1+(5 if i%2 else 0)}
        for i,m in enumerate(c["rows"])}}
    evidence={"asof":DAYS[-1],"sessions":DAYS,"receipt_sha256":digest(r),
        "independent_scope_verified":True,"issuer_identity_verified":True,
        "private_use_permitted":True,"public_derived_permission_verified":False}
    return c,r,report,evidence


class DailyGateTest(unittest.TestCase):
    def call(self,c,r,s,e,hour=14):
        return daily_shadow(c,s,DAYS,receipt=r,evidence=e,
            now=datetime(2026,12,9,hour,tzinfo=KST))
    def test_morning_afternoon_pending_preserves_baseline(self):
        c,r,s,e=inputs()
        for hour,status in [(7,"pending_morning"),(14,"pending_after_1400")]:
            result=self.call(c,None,s,None,hour)
            self.assertEqual(result["status"],status)
            self.assertEqual(result["baseline_sha256"],digest(s))
            self.assertFalse(result["production_scoring_allowed"])
    def test_verified_shadow_no_issuer_export_or_weight_change(self):
        c,r,s,e=inputs()
        saved=copy.deepcopy(s)
        result=self.call(c,r,s,e)
        self.assertEqual(result["status"],"shadow_compared")
        self.assertEqual(result["observed_count"],10)
        self.assertEqual(result["diagnostics"]["available_weight_changed_count"],0)
        self.assertEqual(result["diagnostics"]["capital_double_tilt"]["capital_deduction_positive"]["count"],5)
        self.assertFalse(result["public_issuer_output_allowed"])
        self.assertFalse(result["production_scoring_allowed"])
        self.assertEqual(saved,s)
        self.assertNotIn("rows",result)
    def test_tamper_and_scope_fail_closed(self):
        c,r,s,e=inputs()
        for field in ("independent_scope_verified","issuer_identity_verified","private_use_permitted"):
            bad=dict(e,**{field:False})
            self.assertEqual(self.call(c,r,s,bad)["status"],"blocked_unverified_source")
        r["daily"][DAYS[0]]["rows"]["000000"]["amount_krw"]=1
        self.assertEqual(self.call(c,r,s,e)["status"],"blocked_unverified_source")
    def test_missing_source_never_earns_points(self):
        c,r,s,e=inputs()
        del r["daily"][DAYS[0]]["rows"]["000000"]
        e["receipt_sha256"]=digest(r)
        d=self.call(c,r,s,e)["diagnostics"]
        self.assertEqual(d["market_coverage"]["KOSDAQ"]["missing"],1)
        self.assertEqual(d["unobserved_candidate_top100"],1)
    def test_stale_report_rejected(self):
        c,r,s,e=inputs()
        s["asof"]=DAYS[-2]
        with self.assertRaises(ValueError):
            self.call(c,r,s,e)


if __name__=="__main__":
    unittest.main()
