import unittest
from short_term_outcome import evaluate

PLAN = {"date": "2026-11-20", "entry": 100, "stop": 95, "target": 110}
DAYS = ["2026-11-20", "2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26"]
def bar(o, h, l, c):
    return dict(open=o, high=h, low=l, close=c)

class ShortTermOutcomeTest(unittest.TestCase):
    def run_case(self, *bars, **kwargs):
        return evaluate(PLAN, dict(zip(DAYS[1:], bars)), DAYS[:len(bars)+1], **kwargs)

    def test_signal_bar_excluded(self):
        r = evaluate(PLAN, {DAYS[0]: bar(100, 115, 90, 100)}, DAYS[:1])
        self.assertEqual(r["state"], "pending_entry")
        self.assertIsNone(r["fill_price"])

    def test_target_first(self):
        r = self.run_case(bar(100, 105, 98, 103), bar(104, 111, 101, 110))
        self.assertEqual(r["state"], "target_first")
        self.assertEqual(r["gross_return_pct"], 10)
        self.assertEqual(r["holding_sessions"], 2)
        self.assertFalse(r["performance_certified"])

    def test_stop_gap(self):
        r = self.run_case(bar(100, 105, 98, 103), bar(92, 115, 90, 100))
        self.assertEqual(r["state"], "stop_first")
        self.assertEqual(r["gross_return_pct"], -8)

    def test_both_levels_ambiguous(self):
        r = self.run_case(bar(100, 112, 94, 105))
        self.assertEqual(r["state"], "ambiguous_both")
        self.assertIsNone(r["gross_return_pct"])

    def test_intraday_entry_order_unknown(self):
        r = self.run_case(bar(105, 112, 99, 108))
        self.assertEqual(r["state"], "ambiguous_entry_day")
        self.assertIsNone(r["gross_return_pct"])

    def test_no_fill_expiry(self):
        r = self.run_case(*[bar(105, 109, 101, 106)]*3)
        self.assertEqual(r["state"], "unfilled_expired")
        self.assertIsNone(r["gross_return_pct"])

    def test_pending_does_not_count_as_failure(self):
        self.assertEqual(self.run_case(bar(105, 109, 101, 106))["state"], "pending_entry")

    def test_gap_below_stop_before_entry(self):
        r = self.run_case(bar(93, 110, 91, 100))
        self.assertEqual(r["state"], "invalidated_before_entry")
        self.assertIsNone(r["fill_price"])

    def test_holding_expiry(self):
        r = self.run_case(bar(100, 105, 98, 103), bar(103, 108, 99, 104),
                          max_holding_sessions=2)
        self.assertEqual(r["state"], "holding_expired")
        self.assertEqual(r["gross_return_pct"], 4)

    def test_gap_in_calendar_is_not_skipped(self):
        r = evaluate(PLAN, {DAYS[2]: bar(100, 111, 98, 110)}, DAYS[:3])
        self.assertEqual(r["state"], "data_gap")
        self.assertEqual(r["event_date"], DAYS[1])

    def test_invalid_bar(self):
        self.assertEqual(self.run_case(bar(100, 90, 98, 100))["state"], "invalid_bar")

    def test_frozen_prices_not_mutated(self):
        original = PLAN.copy()
        self.run_case(bar(99, 105, 97, 103))
        self.assertEqual(PLAN, original)

    def test_reject_invalid_plan_and_calendar(self):
        with self.assertRaises(ValueError):
            evaluate({**PLAN, "stop": 101}, {}, DAYS)
        with self.assertRaises(ValueError):
            evaluate(PLAN, {}, [DAYS[1], DAYS[0]])
        with self.assertRaises(ValueError):
            evaluate(PLAN, {}, [DAYS[0], DAYS[0]])

if __name__ == "__main__":
    unittest.main()
