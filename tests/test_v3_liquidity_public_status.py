import csv
from io import StringIO
import unittest
from v3_liquidity_public_status import build, as_csv, BASELINE


class PublicStatusTest(unittest.TestCase):
    def setup_data(self):
        report={"asof":"2026-12-08","version":BASELINE,"rows":{
            "002290":{"name":"삼일기업공사","market":"KOSDAQ","score":56.9,"rank":1,"available":100},
            "000001":{"name":"=unsafe","market":"KOSPI","score":None,"rank":None,"available":0}}}
        catalog={"date":report["asof"],"rows":[{"code":k,"name":v["name"],"market":v["market"]}
            for k,v in report["rows"].items()]}
        return report,catalog
    def test_pending_not_zero_and_baseline_unchanged(self):
        r,c=self.setup_data()
        p=build(r,c)
        self.assertFalse(p["production_applied"])
        self.assertIsNone(p["rows"]["002290"]["liquidity_points"])
        self.assertIsNone(p["rows"]["002290"]["adjusted_score"])
        self.assertEqual(p["rows"]["002290"]["baseline_score"],56.9)
        out=list(csv.reader(StringIO(as_csv(p).lstrip("\ufeff"))))
        self.assertEqual(out[1][7:],[ "", "원천 검증 대기", "", ""])
        self.assertEqual(out[2][2],"'=unsafe")
    def test_stale_or_mismatched_source(self):
        r,c=self.setup_data()
        c["date"]="2026-12-07"
        with self.assertRaises(ValueError):
            build(r,c)
        r,c=self.setup_data()
        c["rows"][0]["name"]="other"
        with self.assertRaises(ValueError):
            build(r,c)
