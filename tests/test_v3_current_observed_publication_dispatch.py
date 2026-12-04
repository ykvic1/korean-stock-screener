"""No-network contract for immediate observed-source -> R1d replay handoff."""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
OBSERVED = ROOT / ".github/workflows/v3-current-observed-scorecard.yml"
OPERATIONAL = ROOT / ".github/workflows/v3-operational-research-score.yml"


class ObservedPublicationDispatchTests(unittest.TestCase):
    def test_dispatch_follows_verified_nonforce_publication_only(self):
        source = OBSERVED.read_text(encoding="utf8")
        publication = source.split("      - name: Publish current-day CSV", 1)[1]
        dispatch = publication.split("      - name: Recalculate R1d immediately", 1)
        self.assertEqual(len(dispatch), 2)
        writer, downstream = dispatch
        self.assertIn("id: publication", writer)
        self.assertIn("python v3_current_observed_scorecard.py --mode verify", writer)
        self.assertIn("python v3_near_100_observed_gap.py --mode verify", writer)
        self.assertIn("if git push origin HEAD:main; then", writer)
        self.assertIn('echo "changed=true" >> "$GITHUB_OUTPUT"', writer)
        self.assertLess(writer.index("python v3_near_100_observed_gap.py --mode verify"),
                        writer.index("if git push origin HEAD:main; then"))
        self.assertIn("if: steps.publication.outputs.changed == 'true'", downstream)
        self.assertIn('gh workflow run v3-operational-research-score.yml', downstream)
        self.assertIn('GH_TOKEN: ${{ github.token }}', downstream)

    def test_dispatch_has_bounded_access_and_no_event_loop(self):
        source = OBSERVED.read_text(encoding="utf8")
        operational = OPERATIONAL.read_text(encoding="utf8")
        self.assertIn("permissions:\n  contents: write\n", source)
        self.assertIn("  actions: write", source)
        self.assertIn("  workflow_dispatch:", operational)
        triggers = operational.split("  workflow_run:", 1)[1].split("  schedule:", 1)[0]
        self.assertNotIn("V3 Current Close All-Listed Observed Partial CSV (live source ceiling)", triggers)
        self.assertIn("cron: '23 * * * *'", operational)
        self.assertIn("Full-Market 100-Stock Batches", triggers)

        self.assertIn("group: v3-operational-research-score-publisher", operational)
        self.assertNotIn("docs/v3-operational-research-scores.json", source.split("  push:", 1)[1].split("  schedule:", 1)[0])
        self.assertNotIn("git push --force", source)


    def test_duplicate_gate_uses_exact_checkout_and_short_lived_key(self):
        source = OBSERVED.read_text(encoding="utf8")
        gate = source.split("      - name: Look up identical successful no-change replay", 1)[1]
        gate = gate.split("      - name: Record redundant source replay", 1)[0]
        self.assertIn("github.event_name == 'workflow_run'", gate)
        self.assertIn("github.event.workflow_run.name != 'Full-Market 100-Stock Batches'", gate)
        self.assertIn("lookup-only: true", gate)
        self.assertIn("continue-on-error: true", gate)
        self.assertNotIn("restore-keys", gate)
        self.assertIn("key=current-observed-noop-v1-$(git rev-parse HEAD)-$(date -u +%Y%m%d%H)", source)
        self.assertLess(source.index("id: cached_noop"),
                        source.index("Install existing offline source computation dependencies"))
        self.assertIn("steps.cached_noop.outputs.cache-hit != 'true' && (github.event_name != 'workflow_dispatch' || inputs.mode == 'write')", source)
        self.assertEqual(source.count("steps.cached_noop.outputs.cache-hit != 'true' && (github.event_name != 'workflow_dispatch' || inputs.mode == 'write')"), 2)

    def test_cache_only_seeded_after_successful_unchanged_publication(self):
        source = OBSERVED.read_text(encoding="utf8")
        writer = source.split("      - name: Publish current-day CSV", 1)[1]
        writer = writer.split("      - name: Recalculate R1d immediately", 1)[0]
        self.assertIn("if ! git diff --cached --quiet; then", writer)
        self.assertIn("elif git diff --quiet; then", writer)
        self.assertLess(writer.index("elif git diff --quiet; then"),
                        writer.index('echo "unchanged=true"'))
        save = source.split("      - name: Remember verified no-change replay", 1)[1]
        self.assertIn("success() && steps.publication.outputs.unchanged == 'true'", save)
        self.assertIn("steps.cached_noop.outputs.cache-hit != 'true'", save)
        self.assertIn("continue-on-error: true", save)
        self.assertIn("actions/cache/save@v4", save)
        self.assertIn("steps.replay_identity.outputs.key", save)
        self.assertIn("cancel-in-progress: false", source)
        self.assertIn("queue: max", source)


if __name__ == "__main__":
    unittest.main()
