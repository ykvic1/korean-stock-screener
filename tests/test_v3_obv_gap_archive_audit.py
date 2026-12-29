import unittest
from datetime import date, timedelta

from v3_official_nontrading_coverage_audit import obv_gap_audit, WINDOW


class ObvGapArchiveTests(unittest.TestCase):
    def setUp(self):
        day = '2026-12-28'
        codes = ['000001', '000002', '000003', '000004', '000005', '000006']
        statuses = ['priced', 'price_source_or_validation_error', 'insufficient_history',
                    'priced', 'priced', 'price_source_or_validation_error']
        members = [{'code': code, 'name': 'Issuer '+code, 'market': 'KOSPI',
                    'price_history_status': status}
                   for code, status in zip(codes, statuses)]
        self.catalog = {'date': day, 'listed_total': len(codes), 'rows': members}
        rows = {code: {'name': member['name'], 'market': member['market'],
                       'parts': {'volume': {}}}
                for code, member in zip(codes, members)}
        rows[codes[3]]['parts']['volume']['obv_price_divergence'] = [0, 4, day]
        rows[codes[4]]['parts']['volume']['obv_price_divergence'] = [4, 4, '2026-12-24']
        self.operational = {'asof': day, 'format': 'compact-parts-v1',
                            'missing_is_not_zero': True, 'rows': rows}
        def archive_rows():
            return {code: ['KOSPI', member['name'], 100, 100, 100, traded]
                    for code, member, traded in zip(codes, members, [True, False, None, True, True, False])}
        self.panels = [{'date': (date.fromisoformat(day)-timedelta(days=WINDOW-1-i)).isoformat(),
                        'rows': archive_rows()} for i in range(WINDOW)]
        # Same market but different identity must never be called zero volume.
        self.panels[-1]['rows'][codes[5]][1] = 'Another issuer'

    def test_missing_and_stale_obv_census_and_marker_scope(self):
        r = obv_gap_audit(self.catalog, self.operational, self.panels)
        self.assertEqual((r['current_obv_rows'], r['missing_obv_rows'], r['stale_obv_rows']), (1, 4, 1))
        self.assertEqual(r['no_current_obv_rows'], 5)
        self.assertEqual(r['gap_trade_marker_counts'], {
            'positive_acc_trdvol_marker': 2, 'zero_acc_trdvol_marker': 1,
            'unknown_acc_trdvol_marker': 1, 'archive_row_missing': 0,
            'archive_identity_mismatch': 1})
        self.assertEqual(r['gap_by_price_history_status']['priced']['positive_acc_trdvol_marker'], 2)
        self.assertEqual(r['gap_zero_marker_for_all_60_archived_sessions'], 1)
        self.assertFalse(r['regular_session_volume_verified'])
        self.assertFalse(r['nxt_volume_verified'])
        self.assertFalse(r['independent_obv_recoverability_proven'])
        self.assertFalse(r['official_halt_reason_certified'])
        self.assertFalse(r['scores_changed'])
        self.assertEqual(r['provider_calls'], 0)
        # Only counts, no issuer IDs/name/values from the archive.
        self.assertNotIn('000001', str(r))

    def test_missing_archive_row_and_misaligned_date(self):
        self.panels[-1]['rows'].pop('000002')
        r = obv_gap_audit(self.catalog, self.operational, self.panels)
        self.assertEqual(r['gap_trade_marker_counts']['archive_row_missing'], 1)
        self.assertEqual(r['gap_zero_marker_for_all_60_archived_sessions'], 0)
        self.panels[-1]['date'] = '2026-12-24'
        with self.assertRaisesRegex(ValueError, 'unaligned_current_obv_gap_audit'):
            obv_gap_audit(self.catalog, self.operational, self.panels)

    def test_malformed_or_future_part_cannot_classify_current(self):
        part = self.operational['rows']['000001']['parts']['volume']
        for bad in ([1, 3, '2026-12-28'], [0, 4, '2026-12-29'], [True, 4, '2026-12-28'], [4, 4, '2026-00-24']):
            part['obv_price_divergence'] = bad
            with self.assertRaisesRegex(ValueError, 'invalid_obv_gap_score_part'):
                obv_gap_audit(self.catalog, self.operational, self.panels)
