"""Assert post-close V3 observability cannot mutate the legacy publication."""
import contextlib
from datetime import date, datetime
import io
import json
import os
import sys
import tempfile
import textwrap
import types
import unittest
from pathlib import Path
from unittest.mock import patch


class PostCloseSourceAuditWorkflowTests(unittest.TestCase):
    def test_readonly_workflow_only_runs_after_successful_scheduled_batch(self):
        source = Path(".github/workflows/v3-six-pillar-source-readiness.yml")
        text = source.read_text(encoding="utf-8")
        self.assertIn("workflows: ['Full-Market 100-Stock Batches']", text)
        self.assertIn("types: [completed]", text)
        self.assertIn("github.event.workflow_run.event == 'schedule'", text)
        self.assertIn("github.event.workflow_run.conclusion == 'success'", text)
        self.assertIn("contents: read", text)
        self.assertNotIn("contents: write", text)
        self.assertIn("ref: main", text)
        self.assertIn("persist-credentials: false", text)
        self.assertIn("python v3_six_pillar_source_readiness.py", text)
        self.assertIn("retention-days: 14", text)
        self.assertIn("actions/upload-artifact@v4", text)
        self.assertNotIn("actions/download-artifact", text)
        self.assertNotIn("DART_API_KEY", text)
        self.assertNotIn("KRX_API_KEY", text)
        self.assertNotIn("git push", text)
        self.assertNotIn("screener.py --", text)

    def test_source_audit_preserves_verified_overnight_schedule(self):
        full_market = Path(".github/workflows/full-market-batches.yml")
        text = full_market.read_text(encoding="utf-8")
        self.assertIn("cron: '30 17 * * 1-5'", text)
        # Published market dates and launch window are still guarded, but the
        # scheduled date is now the previous actual KRX session (not a
        # calendar-day approximation which requests an impossible holiday).
        self.assertIn("cron: '5 16 * * 1-5'", text)
        self.assertIn("cron: '50 21 * * 1-5'", text)
        self.assertIn('xcals.get_calendar("XKRX").date_to_session(day, direction="previous")', text)
        self.assertIn('SCHEDULED_ASOF: ${{ steps.census.outputs.asof }}', text)
        self.assertIn('python full_market_batch.py plan --date-pinned-roster --asof "$SCHEDULED_ASOF"', text)
        self.assertIn('10#$hour < 1 || 10#$hour >= 9 || weekday < 2 || weekday > 6', text)
        self.assertNotIn('python full_market_batch.py plan --date-pinned-roster --overnight-previous-day', text)
        self.assertIn("github.event_name", text)
        self.assertIn("Full-Market 100-Stock Batches", text)
        self.assertNotIn("cron: '30 12 * * 1-5'", text)


    def test_scheduled_census_uses_actual_session_and_skips_only_matching_snapshots(self):
        """Exercise the exact inline workflow decision with a deterministic KRX calendar."""
        workflow = Path(".github/workflows/full-market-batches.yml").read_text(encoding="utf-8")
        census = workflow.split("id: census\n", 1)[1].split(
            "      - name: Install full market listing dependencies", 1)[0]
        source = textwrap.dedent(census.split("python - <<'PY'\n", 1)[1].split("\n          PY", 1)[0])
        compiled = compile(source, "scheduled_census", "exec")
        cases = (
            # label, KST start, expected request day, prior KRX session,
            # stored market/catalog dates, expected outcome.
            ("Christmas maintenance", "2026-12-26T06:50:00", "2026-12-25", "2026-12-24",
             "2026-12-24", "2026-12-24", "already_published=true"),
            ("Christmas missing session", "2026-12-26T06:50:00", "2026-12-25", "2026-12-24",
             "2026-12-23", "2026-12-23", "already_published=false"),
            ("holiday morning first publication", "2026-12-25T02:30:00", "2026-12-24", "2026-12-24",
             "2026-12-23", "2026-12-23", "already_published=false"),
            ("ordinary session", "2026-12-29T01:05:00", "2026-12-28", "2026-12-28",
             "2026-12-24", "2026-12-24", "already_published=false"),
            ("late maintenance", "2026-12-26T10:49:00", "2026-12-25", "2026-12-24",
             "2026-12-24", "2026-12-24", "already_published=true"),
            ("late stale snapshot", "2026-12-26T10:49:00", "2026-12-25", "2026-12-24",
             "2026-12-23", "2026-12-23", "blocked: outside_overnight_market_batch_window_with_stale_market"),
            ("year-end closure", "2027-01-01T03:10:00", "2026-12-31", "2026-12-30",
             "2026-12-30", "2026-12-30", "already_published=true"),
            ("newer snapshot protected", "2026-12-26T06:50:00", "2026-12-25", "2026-12-24",
             "2026-12-26", "2026-12-24", "blocked: newer_market_date_or_calendar_mismatch"),
            ("misaligned catalog needs repair", "2026-12-26T06:50:00", "2026-12-25", "2026-12-24",
             "2026-12-24", "2026-12-23", "already_published=false"),
        )
        original_dir = Path.cwd()
        for label, start, requested, target, market, catalog, result in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmp:
                start_at = datetime.fromisoformat(start)

                class FixedDatetime(datetime):
                    @classmethod
                    def now(cls, tz=None):
                        self.assertEqual(str(tz), "Asia/Seoul")
                        return start_at.replace(tzinfo=tz)

                def date_to_session(day, direction):
                    self.assertEqual(day, requested)
                    self.assertEqual(direction, "previous")
                    return types.SimpleNamespace(date=lambda: date.fromisoformat(target))

                def get_calendar(name):
                    self.assertEqual(name, "XKRX")
                    return types.SimpleNamespace(date_to_session=date_to_session)

                fake_calendar = types.SimpleNamespace(get_calendar=get_calendar)
                try:
                    os.chdir(tmp)
                    Path("docs").mkdir()
                    Path("docs/data.json").write_text(json.dumps({"date": market}))
                    Path("docs/v22-market-catalog.json").write_text(json.dumps({"date": catalog}))
                    output = Path(tmp) / "outputs"
                    with patch.dict(sys.modules, {"exchange_calendars": fake_calendar}), \
                            patch("datetime.datetime", FixedDatetime), \
                            patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}), \
                            contextlib.redirect_stdout(io.StringIO()):
                        if result.startswith("blocked:"):
                            with self.assertRaises(SystemExit) as blocked:
                                exec(compiled, {})
                            self.assertEqual(str(blocked.exception), result)
                            self.assertFalse(output.exists())
                        else:
                            exec(compiled, {})
                            self.assertEqual(output.read_text().splitlines(),
                                             [f"asof={target}", result])
                finally:
                    os.chdir(original_dir)

    def test_date_pinned_listing_needs_no_secret_and_flow_secrets_remain_optional(self):
        """The overnight previous-day price-universe roster must not depend on KRX login.

        Public cache is selected by the exact market asof in BOTH plan and
        publish. Separate investor-flow research may still accept secrets;
        no credentials may be interpolated into shell commands or logs.
        """
        text = Path(".github/workflows/full-market-batches.yml").read_text(
            encoding="utf-8")
        plan = text.split("      - id: plan\n", 1)[1].split("      - uses: actions/upload-artifact@v4", 1)[0]
        combine = text.split(
            "      - name: Reconcile batch census; schedule publishes, manual audit is read-only\n",
            1)[1].split("        shell:", 1)[0]
        self.assertIn("python full_market_batch.py plan --date-pinned-roster", plan)
        self.assertNotIn("KRX_ID: ${{ secrets.KRX_ID }}", plan)
        self.assertNotIn("KRX_PW: ${{ secrets.KRX_PW }}", plan)
        for secret in ("KRX_ID", "KRX_PW"):
            self.assertIn(f"{secret}: ${{{{ secrets.{secret} }}}}", combine)
        self.assertIn("roster_source_sha256",
                      Path("full_market_batch.py").read_text(encoding="utf-8"))
        self.assertNotIn("echo $KRX", plan + combine)

if __name__ == "__main__":
    unittest.main()
