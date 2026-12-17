"""Offline contract for the isolated public workflow."""
from pathlib import Path
import unittest

class PublicWorkflowTest(unittest.TestCase):
    def test_isolation_and_explicit_activation(self):
        text = (Path(__file__).resolve().parents[1] / ".github/workflows/public-v1-publish.yml").read_text()
        self.assertIn("vars.PUBLIC_V1_ENABLED == 'true'", text)
        self.assertIn("github.event.workflow_run.conclusion == 'success'", text)
        self.assertIn("github.event.workflow_run.head_repository.full_name == github.repository", text)
        self.assertIn("Verify public operating scores", text)
        self.assertIn("V3 Morning Full-Market Refresh Guard", text)
        self.assertIn("V3 Global Rank History", text)
        self.assertIn('--verify-served --out', text)
        self.assertIn('git/trees/main', text)
        self.assertNotIn('/contents/', text)
        self.assertLess(
            text.index('git add -- index.html ranks.json'),
            text.index('git/trees/main'),
        )
        self.assertLess(text.index('git/trees/main'), text.index('git push origin HEAD:main'))
        self.assertIn("git add -- index.html ranks.json", text)
        self.assertIn("cmp -s", text)
        self.assertNotIn("contents: write", text)
        self.assertNotIn("schedule:", text)
        self.assertNotIn("git push origin HEAD:main", text.split("Push the verified destination commit")[0])

    def test_destination_must_match_approved_record(self):
        import json
        import subprocess
        import sys
        from tempfile import TemporaryDirectory
        from textwrap import dedent
        text = (Path(__file__).resolve().parents[1] / ".github/workflows/public-v1-publish.yml").read_text()
        section = text.split("# Approval must identify the actual destination", 1)[1]
        script = dedent(section.split("<<'PY'\n", 1)[1].split("          PY\n", 1)[0])
        with TemporaryDirectory() as temp:
            record = Path(temp) / "rights.json"
            for approval, expected in [
                ({"approved": True, "destination": "owner/approved"}, 0),
                ({"approved": True, "destination": "OWNER/APPROVED"}, 0),
                ({"approved": True, "destination": "owner/other"}, 1),
                ({"approved": True}, 1),
                ({"approved": False, "destination": "owner/approved"}, 1),
            ]:
                with self.subTest(approval=approval):
                    record.write_text(json.dumps(approval), encoding="utf-8")
                    result = subprocess.run([sys.executable, "-c", script, str(record), "owner/approved"],
                                            capture_output=True, text=True)
                    self.assertEqual(result.returncode, expected, result.stderr)
                    if expected:
                        self.assertIn("Destination is not covered", result.stderr)

if __name__ == "__main__":
    unittest.main()
