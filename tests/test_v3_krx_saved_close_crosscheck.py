"""KRX close crosscheck never silently changes market evidence or scores."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from v3_krx_saved_close_crosscheck import (
    build_verified_display, check, current_report, CrosscheckError, safe_failure_reason,
)
from v3_krx_history_collection import HistoryCollectionError
from v3_price_session_capture import capture_window
from official_probe.clients import KRXProbeError
from v3_regular_close_indicators import official_close_already_observed

DAY = '2026-11-10'


def item(code, close, *, day=DAY):
    return {'ISU_CD':code, 'BAS_DD':day.replace('-',''),
            'TDD_OPNPRC':str(close), 'TDD_HGPRC':str(close+5),
            'TDD_LWPRC':str(close-5), 'TDD_CLSPRC':str(close),
            'ACC_TRDVOL':'100'}


class Provider:
    def __init__(self, *, wrong_day=False):
        self.calls=[]
        self.rows={'KOSPI':[item('000001',100),item('000002',220)],
                   'KOSDAQ':[item('000003',300,day='2026-11-09' if wrong_day else DAY)]}

    def daily_market(self, market, day):
        self.calls.append((market,day))
        rows=self.rows[market]
        return rows,json.dumps({'OutBlock_1':rows},ensure_ascii=False).encode()


def saved():
    return {'date':DAY,'candidate_count':3,'stocks':[
        {'code':'000001','market':'KOSPI','price':100,'price_date':DAY},
        {'code':'000002','market':'KOSPI','price':200,'price_date':DAY},
        {'code':'000003','market':'KOSDAQ','price':300,'price_date':DAY},
    ]}


class SavedCloseSourceTests(unittest.TestCase):
    def test_complete_audit_and_pinned_cache_publish_only_the_public_close(self):
        from hashlib import sha256
        import pandas as pd

        market = saved()
        for stock in market['stocks']:
            stock['name'] = stock['code']
        raw = json.dumps(market).encode()
        market_digest = sha256(raw).hexdigest()
        frame = pd.DataFrame([
            {'Code': '000001', 'Market': 'KOSPI', 'Name': '000001', 'Close': 100},
            {'Code': '000002', 'Market': 'KOSPI', 'Name': '000002', 'Close': 220},
            {'Code': '000003', 'Market': 'KOSDAQ', 'Name': '000003', 'Close': 300},
        ])
        cache_digest = 'c' * 64
        audit = check(market, [], [], Provider(), snapshot_sha256=market_digest,
                      dated_cache_loader=lambda day: (frame, cache_digest))
        display = build_verified_display(market, market_digest, audit, frame, cache_digest)
        self.assertEqual(display['rows']['000002']['close'], 220)
        self.assertEqual(display['rows']['000002']['analysis_close'], 200)
        self.assertEqual(display['changed_display_price_count'], 1)
        self.assertFalse(display['score_recalculated'])
        with self.assertRaises(CrosscheckError):
            build_verified_display(market, market_digest, audit, frame, 'd' * 64)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'data.json').write_bytes(raw)
            (root / 'v3-krx-saved-close-crosscheck.json').write_text(json.dumps(audit))
            self.assertTrue(official_close_already_observed(root, DAY))
            (root / 'data.json').write_bytes(raw + b'\n')
            self.assertFalse(official_close_already_observed(root, DAY))

    def test_provider_failure_classification_is_bounded_and_has_no_raw_data(self):
        self.assertEqual(safe_failure_reason(KRXProbeError('KOSPI', 'empty_market_rows', 200)),
                         'krx_empty_market_rows')
        self.assertEqual(safe_failure_reason(KRXProbeError('KOSDAQ', 'http_forbidden', 403)),
                         'krx_http_forbidden')
        self.assertEqual(safe_failure_reason(CrosscheckError('untrusted_saved_market')),
                         'untrusted_saved_market')
        self.assertEqual(safe_failure_reason(CrosscheckError('secret=abc123')),
                         'krx_crosscheck_not_verified')
        self.assertEqual(safe_failure_reason(ValueError('secret=abc123')),
                         'krx_crosscheck_not_verified')

    def test_aftermarket_capture_is_exposure_not_regular_session_evidence(self):
        market=saved()
        market.update({'price_feed':'NAVER_FCHART_DAY_UNVERIFIED_SESSION',
                       'price_regular_session_verified':False,
                       'volume_regular_session_verified':False,
                       'aftermarket_close_contamination_possible':True,
                       'generated_kst':'2026-11-10 19:43 KST'})
        market['stocks'][0]['price_feed_observed_at_kst']='2026-11-10 15:35:20 KST'
        market['stocks'][1]['price_feed_observed_at_kst']='2026-11-10 19:40:05 KST'
        market['stocks'][2]['price_feed_observed_at_kst']='2026-11-10 20:04:00 KST'
        report=check(market,['000001'],['000002'],Provider(),snapshot_sha256='f'*64)
        exposure=report['capture_time_exposure']
        self.assertTrue(exposure['price_feed_declared'])
        self.assertEqual(exposure['snapshot_published_window'], 'aftermarket_1600_2000')
        self.assertEqual(exposure['individual_quote_windows']['aftermarket_1600_2000']['different_close'],1)
        self.assertEqual(exposure['individual_quote_windows']['post_regular_pre_aftermarket_1530_1540']['exact_close'],1)
        self.assertEqual(exposure['individual_quote_windows']['after_aftermarket']['exact_close'],1)
        self.assertEqual(sum(v['requested'] for v in exposure['individual_quote_windows'].values()),3)
        self.assertTrue(exposure['aftermarket_capture_is_not_proof_of_trade_session'])
        self.assertEqual(capture_window('2026-11-10 09:20:11 KST'),'regular_market')
        self.assertEqual(capture_window('2026-11-10 15:39:59 KST'),
                         'post_regular_pre_aftermarket_1530_1540')
        self.assertEqual(capture_window('2026-11-10 15:40:00 KST'),
                         'nxt_aftermarket_1540_1600')
        self.assertEqual(capture_window('2026-11-10 15:59:59 KST'),
                         'nxt_aftermarket_1540_1600')
        self.assertEqual(capture_window('2026-11-10 16:00:00 KST'),
                         'aftermarket_1600_2000')
        self.assertEqual(capture_window('2026-11-10 20:00:00 KST'),
                         'after_aftermarket')
        self.assertEqual(capture_window('bad-time'),'unknown')

    def test_capture_window_compares_the_kst_date_to_the_trade_date(self):
        market = saved()
        market['generated_kst'] = '2026-11-11 10:09 KST'
        market['stocks'][0]['price_feed_observed_at_kst'] = '2026-11-10 14:50:00 KST'
        market['stocks'][1]['price_feed_observed_at_kst'] = '2026-11-11 09:05:00 KST'
        market['stocks'][2]['price_feed_observed_at_kst'] = '2026-11-09 21:00:00 KST'
        report = check(market, [], [], Provider(), snapshot_sha256='f'*64)
        exposure = report['capture_time_exposure']
        counts = exposure['individual_quote_windows']
        self.assertEqual(exposure['snapshot_published_window'], 'after_trade_date')
        self.assertEqual(counts['regular_market']['exact_close'], 1)
        self.assertEqual(counts['after_trade_date']['different_close'], 1)
        self.assertEqual(counts['before_trade_date']['exact_close'], 1)
        self.assertEqual(capture_window('2026-11-11 02:30 KST', trade_day=DAY),
                         'after_trade_date')
        self.assertTrue(current_report(report, digest='f'*64, day=DAY))
        counts['after_trade_date']['different_close'] = 0
        self.assertFalse(current_report(report, digest='f'*64, day=DAY))

    def test_claim_of_regular_session_from_fchart_is_rejected(self):
        market=saved()
        market.update({'price_feed':'NAVER_FCHART_DAY_UNVERIFIED_SESSION',
                       'price_regular_session_verified':True,
                       'volume_regular_session_verified':False,
                       'aftermarket_close_contamination_possible':True})
        with self.assertRaises(CrosscheckError):
            check(market,[],[],Provider(),snapshot_sha256='a'*64)

    def test_all_market_and_priority_are_counted_without_ticker_export(self):
        provider=Provider()
        report=check(saved(),['000001'],['000002'],provider,
                     snapshot_sha256='a'*64)
        self.assertEqual(provider.calls,[('KOSPI',DAY),('KOSDAQ',DAY)])
        self.assertEqual(report['counts']['saved_market']['exact_close'],2)
        self.assertEqual(report['counts']['saved_market']['different_close'],1)
        self.assertEqual(report['counts']['below90_ma_priority']['exact_close'],1)
        self.assertEqual(report['counts']['ninety_plus_ma_priority']['different_close'],1)
        profile=report['mismatch_distance_profile']['saved_market']
        self.assertEqual(profile['different_close'],1)
        self.assertEqual(profile['absolute_close_gap_pct']['3_to_10pct'],1)
        self.assertEqual(profile['direction']['saved_below_krx'],1)
        self.assertEqual(profile['krx_daily_high_low_position']['outside_krx_daily_low_high'],1)
        self.assertEqual(profile['saved_equals_other_krx_ohlc']['open'],0)
        self.assertEqual(report['added_available_weight'],0)
        self.assertIs(report['krx_regular_only_volume_verified'],False)
        text=json.dumps(report)
        for code in ('000001','000002','000003'):
            self.assertNotIn(code,text)
        self.assertNotIn('TDD_CLSPRC',text)
        self.assertNotIn('"close":',text)
        self.assertNotIn('"price":',text)

    def test_public_historical_candidate_is_aggregate_only_and_not_promoted(self):
        class PublicProbe:
            def __init__(self):
                self.calls = []
            def daily_prices(self, code, day):
                self.calls.append((code, day))
                return (220, 200) if code == '000002' else None
        candidate = PublicProbe()
        report = check(saved(), ['000001'], ['000002'], Provider(),
                       snapshot_sha256='9'*64, candidate_probe=candidate)
        part = report['public_daily_price_candidate']
        self.assertEqual(part['status'], 'sampled')
        self.assertEqual(part['markets']['KOSPI']['sampled'], 1)
        self.assertEqual(part['markets']['KOSPI']['regular_matches_krx_and_final_matches_saved'], 1)
        self.assertEqual(part['markets']['KOSDAQ']['sampled'], 0)
        self.assertEqual(candidate.calls, [('000002', DAY)])
        self.assertFalse(part['regular_session_source_certified'])
        self.assertFalse(part['investment_score_or_coverage_promoted'])
        self.assertTrue(current_report(report, digest='9'*64, day=DAY))
        for code in ('000001', '000002', '000003'):
            self.assertNotIn(code, json.dumps(report))

    def test_dated_public_cache_corrobates_same_official_rows_without_more_krx_calls(self):
        import pandas as pd
        probe = Provider()
        cache_calls = []
        def loader(day):
            cache_calls.append(day)
            return pd.DataFrame([
                {'Code': '000001', 'Market': 'KOSPI', 'Close': 100},
                {'Code': '000002', 'Market': 'KOSPI', 'Close': 220},
                {'Code': '000003', 'Market': 'KOSDAQ', 'Close': 300},
            ]), 'b'*64
        report=check(saved(),['000001'],['000002'],probe,
                     snapshot_sha256='f'*64,dated_cache_loader=loader)
        part=report['dated_public_cache_official_crosscheck']
        self.assertEqual(probe.calls, [('KOSPI', DAY), ('KOSDAQ', DAY)])
        self.assertEqual(cache_calls, [DAY])
        self.assertEqual(part['status'], 'observed')
        self.assertEqual(part['counts']['requested'], 3)
        self.assertEqual(part['counts']['exact_close'], 3)
        self.assertEqual(part['counts']['different_close'], 0)
        self.assertTrue(part['regular_close_full_market_corroborated'])
        self.assertIs(part['historical_ohlcv_regular_session_certified'],False)
        self.assertIs(part['licensed_krx_data_republished'],False)
        self.assertTrue(current_report(report,digest='f'*64,day=DAY))
        for code in ('000001','000002','000003'):
            self.assertNotIn(code,json.dumps(report))

    def test_missing_dated_cache_does_not_block_valid_official_counts_but_retries(self):
        from v3_dated_market_roster import DatedRosterError
        def missing(day):
            raise DatedRosterError('dated_roster_unavailable')
        report=check(saved(),[],[],Provider(),
                     snapshot_sha256='c'*64,dated_cache_loader=missing)
        self.assertEqual(report['counts']['saved_market']['requested'],3)
        self.assertEqual(report['dated_public_cache_official_crosscheck']['status'],
                         'dated_cache_unavailable')
        self.assertFalse(current_report(report,digest='c'*64,day=DAY))

    def test_absent_code_never_becomes_zero_or_valid_close(self):
        provider=Provider()
        provider.rows['KOSDAQ']=[item('000004',350)]
        report=check(saved(),['000003'],[],provider,snapshot_sha256='b'*64)
        self.assertEqual(report['counts']['below90_ma_priority']['absent_in_krx'],1)
        self.assertEqual(report['counts']['saved_market']['exact_close'],1)
        self.assertEqual(report['counts']['saved_market']['different_close'],1)

    def test_cross_date_response_fails_whole_batch(self):
        with self.assertRaises(HistoryCollectionError):
            check(saved(),['000001'],[],Provider(wrong_day=True),
                  snapshot_sha256='c'*64)

    def test_priority_or_snapshot_identity_not_silently_relaxed(self):
        for first,second in [(['000001','000001'],[]),
                             (['000001'],['000001']),
                             (['999999'],[])]:
            with self.assertRaises(CrosscheckError):
                check(saved(),first,second,Provider(),
                      snapshot_sha256='d'*64)

    def test_unchanged_report_avoids_duplicate_live_source_calls(self):
        report=check(saved(),['000001'],['000002'],Provider(),
                     snapshot_sha256='e'*64)
        self.assertTrue(current_report(report,digest='e'*64,day=DAY))
        for update in ({'snapshot_sha256':'f'*64},
                       {'format_revision':1},
                       {'investment_score_certified':True},
                       {'added_available_weight':1}):
            stale={**report,**update}
            self.assertFalse(current_report(stale,digest='e'*64,day=DAY))
        self.assertFalse(current_report(report,digest='e'*64,day='2026-11-09'))


if __name__ == '__main__':
    unittest.main()
