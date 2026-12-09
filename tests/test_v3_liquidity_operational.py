import copy
import gzip
import json
import unittest
from hashlib import sha1
from types import SimpleNamespace
from unittest.mock import Mock, patch
from tests.test_v3_liquidity_saved_reference import DAYS, catalogs
from v3_liquidity_operational import (apply_points, make_ledger, refresh_ledger, pending_ledger,
                                      refresh_if_changed, input_digest, DEC03_BLOB_SHA, DEC03_SOURCE, private_dec03)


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
        approved = make_ledger(data, DAYS, repaired=True)
        self.assertEqual(approved["repair_blob_sha"], DEC03_BLOB_SHA)
        self.assertTrue(apply_points(report(data), approved))
        approved["sessions"][1] = "2026-12-01"
        approved["sessions"].sort()
        with self.assertRaisesRegex(ValueError, "unapproved_dec03_repair"):
            apply_points(report(data), approved)

    def test_missing_day_replaces_previous_ledger_without_provider(self):
        data = catalogs()
        for row in data[1]["rows"]:
            row["reference_trading_value_eok"] = None
        with patch("v3_liquidity_operational.saved_git_catalogs", return_value=data), \
             patch("v3_liquidity_operational.private_dec03", return_value=None):
            ledger = refresh_ledger(data[-1], DAYS, repo_dir=".")
        self.assertEqual(ledger["status"], "pending")
        self.assertEqual(ledger["reason"], "approved_dec03_reference_unavailable")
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


    def test_exact_cache_hit_skips_history_replay(self):
        data = catalogs()
        with patch("v3_liquidity_operational.input_digest", return_value="key"), \
             patch("v3_liquidity_operational.saved_git_catalogs", return_value=data) as replay:
            ledger, hit = refresh_if_changed(data[-1], DAYS, repo_dir=".")
            self.assertFalse(hit)
            again, hit = refresh_if_changed(data[-1], DAYS, repo_dir=".", previous=ledger)
            self.assertTrue(hit)
            self.assertEqual(again, ledger)
            self.assertEqual(replay.call_count, 1)
            self.assertTrue(apply_points(report(data), again))

    def test_changed_history_or_corrupt_cache_recomputes(self):
        data = catalogs()
        with patch("v3_liquidity_operational.input_digest", return_value="old"), \
             patch("v3_liquidity_operational.saved_git_catalogs", return_value=data):
            ledger, _ = refresh_if_changed(data[-1], DAYS, repo_dir=".")
        with patch("v3_liquidity_operational.input_digest", return_value="new"), \
             patch("v3_liquidity_operational.saved_git_catalogs", return_value=data) as replay:
            fresh, hit = refresh_if_changed(data[-1], DAYS, repo_dir=".", previous=ledger)
            self.assertFalse(hit)
            fresh["rows"]["000010"]["points"] = -5
            fixed, hit = refresh_if_changed(data[-1], DAYS, repo_dir=".", previous=fresh)
            self.assertFalse(hit)
            self.assertEqual(fixed["rows"]["000010"]["points"], 3)
            self.assertEqual(replay.call_count, 2)

    def test_dec03_pending_retries_but_success_is_cached(self):
        data = catalogs()
        replacement = copy.deepcopy(data[1])
        for row in data[1]["rows"]:
            row["reference_trading_value_eok"] = None
        with patch("v3_liquidity_operational.input_digest", return_value="key"), \
             patch("v3_liquidity_operational.saved_git_catalogs", return_value=data) as replay, \
             patch("v3_liquidity_operational.private_dec03", side_effect=[None, replacement]) as repair:
            pending, hit = refresh_if_changed(data[-1], DAYS, repo_dir=".")
            self.assertFalse(hit)
            self.assertEqual(pending["status"], "pending")
            self.assertNotIn("input_cache", pending)
            approved, hit = refresh_if_changed(data[-1], DAYS, repo_dir=".", previous=pending)
            self.assertFalse(hit)
            self.assertEqual(approved["source"], DEC03_SOURCE)
            self.assertTrue(apply_points(report(data), approved))
            self.assertTrue(refresh_if_changed(data[-1], DAYS, repo_dir=".", previous=approved)[1])
            self.assertEqual(replay.call_count, 2)
            self.assertEqual(repair.call_count, 2)
        with patch("v3_liquidity_operational.input_digest", return_value="key"), \
             patch("v3_liquidity_operational.saved_git_catalogs", side_effect=ValueError("missing")) as replay:
            pending, _ = refresh_if_changed(data[-1], DAYS, repo_dir=".")
            self.assertNotIn("input_cache", pending)
            self.assertFalse(refresh_if_changed(data[-1], DAYS, repo_dir=".", previous=pending)[1])
            self.assertEqual(replay.call_count, 2)

    def test_private_repair_requires_actual_pinned_blob_and_schema(self):
        replacement = catalogs()[1]
        data = {"schema": "v33-private-dec03-rounded-reference-1",
                "source": "KRX_ACC_TRDVAL_reference",
                "venue_scope_verified": False, "catalog": replacement}
        raw = gzip.compress(json.dumps(data).encode("utf-8"))
        blob = sha1(b"blob " + str(len(raw)).encode("ascii") + bytes([0]) + raw).hexdigest()
        storage = Mock()
        # Offline test runner intentionally has no requests dependency.
        module = SimpleNamespace(PrivateGitStorage=storage)
        with patch.dict("os.environ", {"V3_PRIVATE_ARCHIVE_REPO": "ykvic1/korean-stock-private-data",
                                       "V3_PRIVATE_ARCHIVE_TOKEN": "test-only"}), patch.dict(
                "sys.modules", {"v3_krx_private_github_backfill": module}), patch(
                "v3_liquidity_operational.DEC03_BLOB_SHA", blob):
            client = storage.return_value
            client.get_content.return_value = (raw, blob)
            self.assertEqual(private_dec03(), replacement)
            client.verify_private.assert_called_once()
            client.get_content.assert_called_once_with("derived/liquidity-dec03-repair/2026-12-03.json.gz")
            client.get_content.return_value = (raw + b"x", blob)
            with self.assertRaisesRegex(ValueError, "unapproved_dec03_blob"):
                private_dec03()
            client.get_content.return_value = (raw, "wrong")
            with self.assertRaisesRegex(ValueError, "unapproved_dec03_blob"):
                private_dec03()

    def test_repair_only_missing_dec03_and_preserves_identity(self):
        data = catalogs()
        replacement = copy.deepcopy(data[1])
        replacement["rows"][3]["name"] = "wrong issuer"
        for row in data[1]["rows"]:
            row["reference_trading_value_eok"] = None
        before = copy.deepcopy(data)
        with patch("v3_liquidity_operational.saved_git_catalogs", return_value=data), \
             patch("v3_liquidity_operational.private_dec03", return_value=replacement) as repair:
            ledger = refresh_ledger(data[-1], DAYS, repo_dir=".")
            self.assertEqual(data, before)
            self.assertEqual(ledger["source"], DEC03_SOURCE)
            self.assertIsNone(ledger["rows"]["000040"]["points"])
            self.assertTrue(apply_points(report(data), ledger))
            self.assertEqual(repair.call_count, 1)
            for row in data[0]["rows"]:
                row["reference_trading_value_eok"] = None
            self.assertEqual(refresh_ledger(data[-1], DAYS, repo_dir=".")["status"], "pending")
            self.assertEqual(repair.call_count, 1)

    def test_complete_window_does_not_read_repair_and_other_window_pending_is_cached(self):
        data = catalogs()
        with patch("v3_liquidity_operational.saved_git_catalogs", return_value=data), \
             patch("v3_liquidity_operational.private_dec03") as repair:
            self.assertEqual(refresh_ledger(data[-1], DAYS, repo_dir=".")["source"], "saved_operating_catalog")
            repair.assert_not_called()
        days = ["2026-12-04", "2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10"]
        for day, item in zip(days, data):
            item["date"] = day
        for row in data[1]["rows"]:
            row["reference_trading_value_eok"] = None
        with patch("v3_liquidity_operational.input_digest", return_value="key"), \
             patch("v3_liquidity_operational.saved_git_catalogs", return_value=data) as replay, \
             patch("v3_liquidity_operational.private_dec03") as repair:
            pending, hit = refresh_if_changed(data[-1], days, repo_dir=".")
            self.assertFalse(hit)
            self.assertEqual(pending["status"], "pending")
            self.assertTrue(refresh_if_changed(data[-1], days, repo_dir=".", previous=pending)[1])
            self.assertEqual(replay.call_count, 1)
            repair.assert_not_called()

    def test_digest_changes_with_revision_working_catalog_or_window(self):
        data = catalogs()
        with patch("v3_liquidity_operational.subprocess.check_output",
                   return_value="revision-a\\n"):
            original = input_digest(data[-1], DAYS, repo_dir=".")
            self.assertIsNotNone(original)
            self.assertNotEqual(original, input_digest(data[-1], DAYS[1:], repo_dir="."))
            changed = copy.deepcopy(data[-1])
            changed["rows"][0]["reference_trading_value_eok"] = 99
            self.assertNotEqual(original, input_digest(changed, DAYS, repo_dir="."))
        with patch("v3_liquidity_operational.subprocess.check_output",
                   return_value="revision-b\\n"):
            self.assertNotEqual(original, input_digest(data[-1], DAYS, repo_dir="."))


if __name__=="__main__":
    unittest.main()
