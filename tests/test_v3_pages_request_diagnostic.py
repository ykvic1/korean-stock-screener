import unittest
from v3_pages_request_diagnostic import snapshot

HEAD = "a" * 40
OLD = "b" * 40

class PagesRequestDiagnosticTests(unittest.TestCase):
    def test_same_head_already_pending(self):
        def read(*cmd):
            if "/git/ref/" in cmd[-1]:
                return {"object": {"sha": HEAD}}
            return {"workflow_runs": [{"id": 1, "path": "dynamic/pages/pages-build-deployment",
                                        "head_sha": HEAD, "status": "queued", "conclusion": None}]}
        result = snapshot("owner/repo", HEAD, read)
        self.assertEqual(result["remote_main"], HEAD)
        self.assertEqual(result["same_head_pages"], [{"id": 1, "status": "queued", "conclusion": None}])

    def test_first_request_for_new_rank_head(self):
        def read(*cmd):
            if "/git/ref/" in cmd[-1]:
                return {"object": {"sha": HEAD}}
            return {"workflow_runs": [{"id": 2, "path": "dynamic/pages/pages-build-deployment",
                                        "head_sha": OLD, "status": "completed", "conclusion": "success"}]}
        result = snapshot("owner/repo", HEAD, read)
        self.assertEqual(result["same_head_pages"], [])

    def test_metadata_unavailable_is_not_empty(self):
        result = snapshot("owner/repo", HEAD, lambda *cmd: None)
        self.assertIsNone(result["same_head_pages"])
        self.assertEqual(result["remote_main"], "unknown")

    def test_non_pages_runs_are_not_attributed(self):
        result = snapshot("owner/repo", HEAD, lambda *cmd: {"workflow_runs": [
            {"id": 3, "head_sha": HEAD, "path": ".github/workflows/ci.yml", "status": "queued"}]})
        self.assertEqual(result["same_head_pages"], [])

if __name__ == "__main__":
    unittest.main()
