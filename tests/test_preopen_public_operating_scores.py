"""Exercise the actual --preopen CLI on isolated saved-source fixtures."""
from copy import deepcopy
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from v3_operational_research_score import OUTPUT, to_csv
from verify_public_operating_scores import CSV

ROOT = Path(__file__).resolve().parents[1]


class PreopenCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # CI may have recalculated its ephemeral saved-score snapshot. Derive a
        # two-issuer fixture from that snapshot, never from a provider or Pages.
        report = json.loads((ROOT / "docs" / OUTPUT).read_bytes())
        market = json.loads((ROOT / "docs/data.json").read_bytes())
        assert report["asof"] == market["date"]
        candidates = [
            (row, report["rows"][row["code"]]) for row in market["stocks"]
            if row["code"] in report["rows"]
            and report["rows"][row["code"]]["rank"] is not None
            and (report.get("liquidity_adjustment", {}).get("status") != "applied"
                 or report["rows"][row["code"]].get("liquidity_points") is not None)
            and row["price_date"] == market["date"] and row["price"] > 0
        ]
        candidates.sort(key=lambda pair: pair[1]["rank"])
        assert len(candidates) >= 2
        cls.market = {"date": market["date"], "eligible_count": 2,
                      "stocks": [deepcopy(x[0]) for x in candidates[:2]]}
        cls.report = deepcopy(report)
        cls.report["rows"] = {}
        for rank, (stock, score) in enumerate(candidates[:2], 1):
            cls.report["rows"][stock["code"]] = {**score, "rank": rank}
        cls.report["listed_total"] = 2
        if "liquidity_adjustment" in cls.report:
            cls.report["liquidity_adjustment"].update(
                listed_count=2,
                observed_count=sum(x.get("liquidity_points") is not None
                                   for x in cls.report["rows"].values()))
        cls.day = report["asof"]
        cls.prior = (date.fromisoformat(cls.day) - timedelta(days=1)).isoformat()
        cls.future = (date.fromisoformat(cls.day) + timedelta(days=1)).isoformat()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.docs = Path(tmp.name)
        self.write("data.json", self.market)
        self.write(OUTPUT, self.report)
        (self.docs / CSV).write_text(to_csv(self.report), encoding="utf-8")
        self.history = {"days": [{"asof": self.day,
                                  "source_digest": self.report["source_digest"],
                                  "ranks": {k: v["rank"] for k, v in self.report["rows"].items()}}]}
        self.write("v3-rank-history.json", self.history)

    def write(self, filename, obj):
        (self.docs / filename).write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")

    def overlay(self, count):
        rows = {}
        for stock in self.market["stocks"][:count]:
            rows[stock["code"]] = {"name": stock["name"], "market": stock["market"],
                                   "analysis_close": stock["price"], "close": stock["price"]}
        states = {"matched": count, "public_close_unavailable": 2 - count}
        return {"schema": "v3-current-corroborated-regular-closes-1",
                "source": "DATED_PUBLIC_FDR_CLOSE_CORROBORATED_WITH_KRX",
                "asof": self.day,
                "source_market_sha256": sha256((self.docs / "data.json").read_bytes()).hexdigest(),
                "public_cache_sha256": "b" * 64,
                "official_source_sha256": {"KOSPI": "c" * 64, "KOSDAQ": "d" * 64},
                "historical_ohlcv_regular_session_verified": False, "score_recalculated": False,
                "requested_count": 2, "matched_count": count, "states": states, "rows": rows}

    def run_cli(self, ready, verified=None):
        result = subprocess.run(
            [sys.executable, str(ROOT / "verify_public_operating_scores.py"),
             "--docs", str(self.docs), "--asof", self.day, "--preopen"],
            cwd=ROOT, capture_output=True, text=True, timeout=90)
        self.assertEqual(result.returncode == 0, ready, result.stdout + result.stderr)
        if ready:
            out = json.loads(result.stdout)
            self.assertTrue(out["preopen_search_ready"])
            self.assertTrue(out["rank_history_current"])
            self.assertEqual(out["regular_close_verified"], verified)
            self.assertEqual(out["regular_close_pending"], 2 - verified)
            self.assertEqual(out["regular_close_verification_complete"], verified == 2)

    def test_partial_and_full_and_zero_overlay(self):
        for count in (1, 2, 0):
            with self.subTest(count=count):
                self.write("v3-regular-close-prices.json", self.overlay(count))
                self.run_cli(True, count)

    def test_absent_and_valid_prior_overlay(self):
        self.run_cli(True, 0)
        previous = self.overlay(1)
        previous["asof"] = self.prior
        self.write("v3-regular-close-prices.json", previous)
        self.run_cli(True, 0)

    def test_stale_base_and_zero_prices_fail(self):
        for market in ({**self.market, "date": self.prior},
                       {**self.market, "stocks": []},
                       {**self.market, "stocks": [{**x, "price": 0}
                                                  for x in self.market["stocks"]]}):
            with self.subTest(market=market["date"], size=len(market["stocks"])):
                self.write("data.json", market)
                self.run_cli(False)

    def test_rank_and_digest_mismatch_fail(self):
        for field in ("source_digest", "ranks"):
            history = deepcopy(self.history)
            history["days"][0][field] = "a" * 64 if field == "source_digest" else {}
            self.write("v3-rank-history.json", history)
            self.run_cli(False)

    def test_csv_mismatch_fails(self):
        (self.docs / CSV).write_text("not the saved report", encoding="utf-8")
        self.run_cli(False)

    def test_malformed_future_and_source_mismatch_fail(self):
        for change in ({"schema": "unknown"}, {"asof": self.future},
                       {"source_market_sha256": "a" * 64}, {"matched_count": 2},
                       {"asof": self.prior, "states": {"matched": 1}},
                       {"rows": []}):
            with self.subTest(change=change):
                self.write("v3-regular-close-prices.json", {**self.overlay(1), **change})
                self.run_cli(False)
        (self.docs / "v3-regular-close-prices.json").write_text("{", encoding="utf-8")
        self.run_cli(False)

    def test_current_quote_identity_failure(self):
        overlay = self.overlay(1)
        next(iter(overlay["rows"].values()))["name"] = "wrong issuer"
        self.write("v3-regular-close-prices.json", overlay)
        self.run_cli(False)


if __name__ == "__main__":
    unittest.main()
