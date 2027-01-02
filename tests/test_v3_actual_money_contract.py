import copy
import unittest
from unittest.mock import patch

import v3_actual_money_contract as money
from v3_actual_money_structure import COMPONENT_MAX, COMPONENT_SCHEMA


def receipt():
    day = '2026-12-30'
    week = '2026-12-24'
    catalog = {'date': day, 'rows': [
        {'code': '000001', 'name': 'A', 'market': 'KOSPI'},
        {'code': '000002', 'name': 'B', 'market': 'KOSDAQ'}]}
    row = {'market': 'KOSPI', 'issuer_name': 'A', 'asof': week,
           'daily_asof': day, 'computed_asof': day, 'weekly_session_end': week,
           'model': money.MODEL}
    observation = {'schema': COMPONENT_SCHEMA, 'growth6': None,
        'components': {k: [0, 1] if k == 'concentration_quality' else None
                       for k in COMPONENT_MAX}, 'correction_window_cohorts': None,
        'missing_weight_not_renormalized': True,
        'derived_from_private_reported_acc_trdval': True,
        'original_amounts_or_paths_exported': False,
        'intrabucket_boundary_price_sign_known': False,
        'independent_regular_session_verified': False,
        'investment_score_certified': False}
    report = {'asof': day, 'daily_asof': day, 'schema': money.SCHEMA,
        'model': money.MODEL, 'points_budget': 6,
        'source_catalog_sha256': 'a' * 64, 'source_private_revision': 'b' * 40,
        'source_checkpoint_sha256': {str(i): 'c' * 64 for i in range(3)},
        'daily_windows': list(money.DAILY), 'calendar_week_windows': list(money.WEEKLY_WINDOWS),
        'daily_cohorts_inspected': 96, 'calendar_weeks_inspected': 240,
        'calendar_week_end': money.closed_week_end(day), 'weekly_session_end': week,
        'single_day_money_component_points': 0, 'missing_or_zero_baseline_is_unavailable': True,
        'original_amounts_or_bars_published': False, 'independent_regular_session_verified': False,
        'corporate_actions_and_pit_verified': False, 'investment_score_certified': False,
        'provisional_personal_use_only': True, 'listed_total': 2, 'eligible_issuers': 1,
        'records': {'000001': dict(row, points=0)},
        'component_contract': COMPONENT_SCHEMA, 'component_eligible_issuers': 1,
        'component_records': {'000001': dict(row, component_observations=observation)}}
    return report, catalog


class JointMoneyAdmissionTests(unittest.TestCase):
    def assert_joint(self, report, catalog, expected):
        original = copy.deepcopy((report, catalog))
        separate = (money.usable_records(report, catalog),
                    money.usable_component_records(report, catalog))
        with patch.object(money, '_validated_records',
                          wraps=money._validated_records) as validate:
            joint = money.usable_record_sets(report, catalog)
            self.assertEqual(validate.call_count, 1)
        self.assertEqual(joint, separate)
        self.assertEqual(tuple(set(view) for view in joint), expected)
        self.assertEqual((report, catalog), original)

    def test_valid_zero_and_components(self):
        self.assert_joint(*receipt(), ({'000001'}, {'000001'}))

    def test_valid_empty_legacy_does_not_deny_components(self):
        r, c = receipt()
        r.update(records={}, eligible_issuers=0)
        self.assert_joint(r, c, (set(), {'000001'}))

    def test_missing_or_invalid_common_receipt_denies_both(self):
        r, c = receipt()
        for invalid in (None, {}, dict(r, source_private_revision='bad'),
                        dict(r, eligible_issuers=2), dict(r, asof='2027-01-01')):
            with self.subTest(invalid=invalid is None):
                self.assert_joint(invalid, c, (set(), set()))

    def test_component_error_does_not_deny_legacy(self):
        r, c = receipt()
        for bad in (dict(r, component_eligible_issuers=2),
                    dict(r, component_contract='bad'), dict(r, component_records=None)):
            self.assert_joint(bad, c, ({'000001'}, set()))

    def test_issuer_identity_filters_each_map_and_revision_is_revalidated(self):
        r, c = receipt()
        r['records']['000001']['issuer_name'] = 'not A'
        self.assert_joint(r, c, (set(), {'000001'}))
        r['component_records']['000001']['market'] = 'KOSDAQ'
        self.assert_joint(r, c, (set(), set()))
        r, c = receipt()
        self.assert_joint(r, c, ({'000001'}, {'000001'}))
        r['source_private_revision'] = 'invalid'
        self.assert_joint(r, c, (set(), set()))

    def test_new_maps_not_cached(self):
        r, c = receipt()
        legacy, components = money.usable_record_sets(r, c)
        legacy.clear()
        components.clear()
        self.assert_joint(r, c, ({'000001'}, {'000001'}))


if __name__ == '__main__':
    unittest.main()
