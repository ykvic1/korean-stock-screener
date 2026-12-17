"""Regression contract: R1e scores and rank history must publish together."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from v3_rank_history import VERSION, build, resolve

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/v3-operational-research-score.yml"


class AtomicRankPublicationTests(unittest.TestCase):
    def test_rank_is_validated_and_staged_before_any_push(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        step = workflow.split("      - name: Publish parallel model and append versioned observations", 1)[1].split("      - name:", 1)[0]
        loop = step.split("for attempt in 1 2 3; do", 1)[1]
        self.assertIn("set -euo pipefail", step)
        self.assertEqual(loop.count("git push origin HEAD:main"), 1)
        validate = loop.index("python v3_rank_history.py")
        stage = loop.index("git add docs/")
        commit = loop.index("git commit")
        push = loop.index("git push origin HEAD:main")
        self.assertLess(validate, stage)
        self.assertLess(stage, commit)
        self.assertLess(commit, push)
        staged = loop.split("git add ", 1)[1].splitlines()[0].split()
        for path in ("docs/v3-operational-research-scores.json",
                     "docs/v3-operational-research-scores.csv",
                     "docs/v3-operational-research-comparison.json",
                     "docs/v3-rank-history.json", "docs/score-history/"):
            self.assertIn(path, staged)
        self.assertNotIn("|| true", loop)
        self.assertNotIn("--force", loop)
        self.assertIn("if git diff --cached --quiet; then exit 0; fi", loop)

    def test_competing_writer_recomputes_against_fresh_main(self):
        step = WORKFLOW.read_text().split("      - name: Publish parallel model and append versioned observations", 1)[1].split("      - name:", 1)[0]
        self.assertIn('$(git rev-parse HEAD) != $(git rev-parse FETCH_HEAD)', step)
        self.assertIn("git reset --hard FETCH_HEAD", step)
        self.assertIn("git clean -fd -- docs/score-history/", step)
        self.assertNotIn("git pull --rebase", step)
        for first, second in (("git fetch origin main", "git reset --hard FETCH_HEAD"),
                              ("git reset --hard FETCH_HEAD", "python v3_operational_research_score.py"),
                              ("python v3_operational_publication_audit.py", "python v3_rank_history.py")):
            self.assertLess(step.index(first), step.index(second))
        self.assertIn("waiting_for_aligned_daily_sources", step)

    def test_provenance_only_repost_replaces_current_digest_not_prior_day(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "score-history" / VERSION
            archive.mkdir(parents=True)
            def fixture(day, digest, rows, current=False):
                (archive / f"{day}-{digest[:12]}.json").write_text(json.dumps({
                    "version": VERSION, "asof": day, "source_digest": digest, "rows": rows}))
                comparison = {"version": VERSION, "asof": day, "operational_coverage": {
                    "source_digest": digest, "listed_total": len(rows),
                    "ranked_count": sum(row[2] is not None for row in rows.values())}}
                if current:
                    (root / "v3-operational-research-comparison.json").write_text(json.dumps(comparison))
                    ranks = resolve(root, comparison)["ranks"]
                    (root / "v3-operational-research-scores.json").write_text(json.dumps({
                        "version": VERSION, "asof": day, "source_digest": digest,
                        "rows": {code: {"rank": ranks.get(code)} for code in rows}}))
                return comparison
            rows = {"000001": ["A", "KOSPI", 20, 100, 0, 0],
                    "0088M0": ["B", "KOSDAQ", 18, 95, 0, 0]}
            prior = fixture("2026-12-15", "a"*64, rows)
            fixture("2026-12-16", "b"*64, rows, True)
            first = build(root, [prior])
            history = root / "v3-rank-history.json"
            history.write_text(json.dumps(first))
            revised = fixture("2026-12-16", "c"*64, rows, True)
            second = build(root)
            self.assertEqual(first["days"][0], second["days"][0])
            self.assertEqual(first["days"][-1]["ranks"], second["days"][-1]["ranks"])
            self.assertEqual(second["days"][-1]["source_digest"], "c"*64)
            history.write_text(json.dumps(second))
            self.assertEqual(build(root), second)
            # Same numeric ranks cannot hide a source digest mismatch.
            score_path = root / "v3-operational-research-scores.json"
            stale = json.loads(score_path.read_text())
            stale["source_digest"] = "b"*64
            score_path.write_text(json.dumps(stale))
            with self.assertRaisesRegex(ValueError, "current_rank_reconciliation_failed"):
                build(root)
            self.assertEqual(json.loads(history.read_text()), second)
            fixture("2026-12-17", "d"*64, rows, True)
            third = build(root, [revised, prior])
            self.assertEqual(third["days"][-2], second["days"][-1])

if __name__ == "__main__":
    unittest.main()
