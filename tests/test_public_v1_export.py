import copy
import unittest
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from public_v1_export import (
    AREAS, FIELDS, RANK_HISTORY, REGULAR_CLOSES, REQUIRED, SNAPSHOT_FILES,
    atomic_write, preopen_window, project, verified_projection,
)

class PublicV1Test(unittest.TestCase):
    def setUp(self):
        self.day = "2026-12-16"
        self.report = {"asof": self.day, "version": "v3-stable-r1e-operational-research",
                       "source_digest": "example", "listed_total": 2, "rows": {}}
        for code, rank in [("000001", 1), ("0088M0", 2)]:
            self.report["rows"][code] = {"name": "테스트", "market": "KOSPI", "asof": self.day,
                "score": 42.1, "rank": rank, "price": 12345, "volume": 123, "secret": "never",
                "areas": {k: {"points": 1, "raw": 123} for k in AREAS}}
        self.history = {"schema": "v3-rank-history-1", "version": self.report["version"], "days": [
            {"asof": "2026-12-15", "source_digest": "old", "ranks": {"000001": 2}},
            {"asof": self.day, "source_digest": "example", "ranks": {"000001": 1, "0088M0": 2}}]}
    def run_projection(self, fields=FIELDS):
        return project(self.report, self.history, self.day, fields)
    def test_allowlist(self):
        out = self.run_projection()
        self.assertEqual(set(out["rows"][0]), FIELDS)
        self.assertEqual(out["rows"][1]["history"], [None, 2])
        self.assertEqual(out["rows"][0]["score"], 42.1)
        self.assertEqual(set(out["rows"][0]["areas"]), set(AREAS))
    def test_optional_fields(self):
        out = self.run_projection(REQUIRED)
        self.assertEqual(set(out["rows"][0]), REQUIRED)
        self.assertNotIn("history_dates", out)
    def test_denied_field(self):
        with self.assertRaises(ValueError):
            self.run_projection(FIELDS | {"price"})
    def test_stale_history(self):
        self.history["days"][-1]["source_digest"] = "wrong"
        with self.assertRaises(ValueError):
            self.run_projection()
    def test_rank_difference(self):
        self.history["days"][-1]["ranks"]["000001"] = 3
        with self.assertRaises(ValueError):
            self.run_projection()
    def test_future_row(self):
        self.report["rows"]["000001"]["asof"] = "2026-12-17"
        with self.assertRaises(ValueError):
            self.run_projection()
    def test_nan(self):
        self.report["rows"]["000001"]["score"] = float("nan")
        with self.assertRaises(ValueError):
            self.run_projection()
    def test_duplicate_rank(self):
        self.report["rows"]["0088M0"]["rank"] = 1
        with self.assertRaises(ValueError):
            self.run_projection()
    def test_preopen_window_skips_weekend_and_holiday(self):
        friday = datetime(2026, 12, 18)
        tuesday = datetime(2026, 12, 22)
        calendar = SimpleNamespace(date_to_session=Mock(return_value=friday),
                                   next_session=Mock(return_value=tuesday))
        self.assertEqual(
            preopen_window(date(2026, 12, 21), calendar),
            ("2026-12-18", "2026-12-23T08:00:00+09:00"),
        )
        calendar.date_to_session.assert_called_once_with("2026-12-20", direction="previous")
        calendar.next_session.assert_called_once_with(friday)

    def test_served_snapshot_must_match_all_verified_inputs(self):
        output, csv = SNAPSHOT_FILES[:2]
        verifier = SimpleNamespace(
            CSV=csv, OUTPUT=output, verify=lambda *_: None,
            verify_preopen=lambda *_: {"preopen_search_ready": True},
            _load=json.loads,
        )
        with TemporaryDirectory() as temp:
            docs = Path(temp)
            (docs / output).write_text(json.dumps(self.report))
            (docs / RANK_HISTORY).write_text(json.dumps(self.history))
            (docs / csv).write_bytes(b"csv")
            (docs / "data.json").write_bytes(b"market")
            served_files = {path.name: path.read_bytes() for path in docs.iterdir()}

            def served(name):
                if name not in served_files:
                    raise FileNotFoundError(name)
                return served_files[name]

            with patch.dict("sys.modules", {"verify_public_operating_scores": verifier}):
                self.assertEqual(
                    verified_projection(docs, self.day, FIELDS, served=served),
                    self.run_projection(),
                )
                for filename in (RANK_HISTORY, "data.json", REGULAR_CLOSES):
                    with self.subTest(filename=filename):
                        original = served_files.copy()
                        served_files[filename] = b"changed independently of score JSON and CSV"
                        with self.assertRaisesRegex(ValueError, filename):
                            verified_projection(docs, self.day, FIELDS, served=served)
                        served_files = original

    def test_revoked_fields_are_removed(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "ranks.json"
            self.assertTrue(atomic_write(path, self.run_projection()))
            self.assertFalse(atomic_write(path, self.run_projection()))
            self.assertTrue(atomic_write(path, self.run_projection(REQUIRED)))
            self.assertNotIn("history_dates", json.loads(path.read_text()))
            self.assertNotIn("areas", json.loads(path.read_text())["rows"][0])
    def test_older_snapshot_keeps_previous(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "ranks.json"
            newer = self.run_projection()
            atomic_write(path, newer)
            old = dict(newer, asof="2026-12-15")
            with self.assertRaises(ValueError):
                atomic_write(path, old)
            self.assertEqual(json.loads(path.read_text())["asof"], self.day)
if __name__ == "__main__":
    unittest.main()
