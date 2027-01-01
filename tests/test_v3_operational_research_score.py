import copy
import csv
from io import StringIO
import json
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
import subprocess
import unittest
from unittest.mock import patch

import v3_operational_research_score as ops
from v3_actual_money_structure import SCHEMA as MONEY_SCHEMA
from v3_breakout_followthrough import observe as breakout_observe
from v3_krx_close_momentum_recovery import make_receipt, STOCK_FIELD
from v3_path_provisional_factors import preview as path_preview
from v3_unscored_path_observations import observe as observe_path
from datetime import date,timedelta

ROOT=Path(__file__).resolve().parents[1]


class OperationalScoreTests(unittest.TestCase):

    def test_compact_publication_matches_legacy_serialization_for_every_issuer(self):
        report = self.report
        legacy = json.loads(json.dumps(report))
        legacy['format'] = 'compact-parts-v1'
        for row in legacy['rows'].values():
            row['parts'] = {
                area: {key: [part['points'], part['available'], part['asof']]
                       for key, part in parts.items() if part}
                for area, parts in row['parts'].items()
            }
        original = json.dumps(report, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
        encode = lambda value: json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
        original_csv = ops.to_csv(report)
        self.assertEqual(encode(ops.compact_report(report)), encode(legacy))
        self.assertEqual(encode(report), original)
        self.assertEqual(ops.to_csv(report), original_csv)

    def test_compact_previous_expansion_matches_legacy_and_isolates_retained_factors(self):
        previous=json.loads((ROOT/'docs'/ops.OUTPUT).read_text())
        original=copy.deepcopy(previous)
        legacy=json.loads(json.dumps(previous))
        for row in legacy['rows'].values():
            row['parts']={area:{key:{'points':part[0],'available':part[1],'asof':part[2]}
                                for key,part in parts.items()}
                          for area,parts in row['parts'].items()}
        converted=ops.expand_compact_previous(previous)
        self.assertEqual(converted,legacy)
        row=next(row for row in converted['rows'].values()
                 if row['parts']['volume'] and 'risk_warnings' in row)
        next(iter(row['parts']['volume'].values()))['points']=999
        row['risk_warnings'].append('test-only')
        self.assertEqual(previous,original)

    def test_compact_previous_build_results_match_full_legacy_expansion(self):
        previous=json.loads((ROOT/'docs'/ops.OUTPUT).read_text())
        original=copy.deepcopy(previous)
        def legacy_expand(value):
            converted=json.loads(json.dumps(value))
            for row in converted['rows'].values():
                row['parts']={area:{key:{'points':part[0],'available':part[1],'asof':part[2]}
                                    for key,part in parts.items()}
                              for area,parts in row['parts'].items()}
            return converted
        with patch.object(ops,'expand_compact_previous',side_effect=legacy_expand):
            expected=ops.build(*self.inputs,previous=previous)
        actual=ops.build(*self.inputs,previous=previous)
        self.assertEqual(actual,expected)
        self.assertEqual(ops.to_csv(actual),ops.to_csv(expected))
        self.assertEqual(previous,original)

    def test_source_fingerprint_uses_exact_parsed_bytes(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'source.json'
            raw = b'{"value": 0, "missing": null}' + bytes((13, 10))
            path.write_bytes(raw)
            parsed, digest = ops.read_hashed_json(path)
            self.assertEqual(parsed, {'value': 0, 'missing': None})
            self.assertEqual(digest, sha256(raw).hexdigest())
            path.write_bytes(b'{"value": 1}')
            self.assertEqual(digest, sha256(raw).hexdigest())
            self.assertNotEqual(digest, ops.read_hashed_json(path)[1])

    def test_session_scope_reports_conflicting_targets_without_certifying_sources(self):
        scope=ops.session_scope('2026-11-13')
        self.assertEqual(scope['price_target'],'KRX_REGULAR_0900_1530_ASIA_SEOUL')
        self.assertEqual(scope['volume_target'],scope['price_target'])
        self.assertEqual(scope['turnover_target'],scope['price_target'])
        self.assertEqual(scope['obv_volume_target'],scope['price_target'])
        self.assertEqual(scope['overall_volume_target'],'KRX_NXT_ALL_SESSION_VOLUME_TO_2000')
        self.assertEqual(scope['overall_turnover_target'],scope['overall_volume_target'])
        self.assertEqual(scope['overall_volume_observation'],'UNVERIFIED')
        self.assertEqual(scope['overall_turnover_observation'],'UNVERIFIED')
        self.assertFalse(scope['overall_data_used_for_indicator_scoring'])
        self.assertEqual(ops.session_scope('2025-03-03')['overall_volume_target'],scope['price_target'])
        self.assertFalse(scope['legacy_volume_target_matches_operational'])
        for field in ('volume_observation','turnover_observation','obv_observation'):
            self.assertEqual(scope[field],'UNVERIFIED')
        self.assertFalse(scope['regular_only_market_history_verified'])
        self.assertFalse(scope['numeric_agreement_proves_session'])
        self.assertTrue(ops.session_scope('2025-03-03')['legacy_volume_target_matches_operational'])
        with self.assertRaises(ValueError):ops.session_scope('2026-02-30')

    def test_scope_annotations_leave_all_scores_ranks_and_csv_values_unchanged(self):
        baseline=ops.build(*self.inputs)
        with patch.object(ops,'session_scope',return_value={}):
            without=ops.build(*self.inputs)
        self.assertEqual(baseline['rows'],without['rows'])
        self.assertEqual(ops.to_csv(baseline),ops.to_csv(without))

    def test_short_annual_period_withholds_current_and_retained_flow_factors(self):
        market, catalog, ledger, history = self.inputs[:4]
        code = '005930'
        day = catalog['date']
        review = {**ops.REVIEWED_SHORT_PERIODS['154030'],
                  'receipt_id': '20260320000002'}
        history = {**history, 'records': dict(history['records'])}
        history['records'][code] = {'years': {
            str(year): {'CFS': {
                'receipt_id': review['receipt_id'] if year == 2025 else None,
                'values': {'revenue': 100, 'operating_income': -30,
                           'assets': 100, 'equity': 50},
            }} for year in (2023, 2024, 2025)
        }}
        previous = {'version': ops.VERSION, 'asof': day, 'rows': {
            code: copy.deepcopy(self.report['rows'][code])}}
        flow_factors = {
            'financial': ops.MULTI_PERIOD_FINANCIAL_FACTORS,
            'valuation': ('per_eps_quality_growth', 'fcf_yield', 'sales_to_cap'),
        }
        for area, keys in flow_factors.items():
            for key in keys:
                previous['rows'][code]['parts'][area][key] = {
                    'points': 0, 'available': ops.SPECS[area][key], 'asof': day}
        args = (market, catalog, ledger, history, *self.inputs[4:])
        with patch.object(ops, 'REVIEWED_SHORT_PERIODS', {}):
            normal = ops.build(*args, previous=previous)['rows'][code]
        with patch.object(ops, 'REVIEWED_SHORT_PERIODS', {code: review}):
            report = ops.build(*args, previous=previous)
            self.assertEqual(ops.reviewed_short_periods(history, None, '2026-03-19'), {})
            self.assertEqual(ops.reviewed_short_periods({'records': {}}, self.inputs[7], day), {})
        row = report['rows'][code]
        self.assertEqual(row['annual_period_review'], review)
        for area, keys in flow_factors.items():
            for key in keys:
                self.assertIsNotNone(normal['parts'][area][key])
                self.assertIsNone(row['parts'][area][key])
        for area in ('volume', 'technical', 'momentum'):
            self.assertEqual(row['parts'][area], normal['parts'][area])
        self.assertEqual(row['parts']['financial']['balance_sheet_strength'],
                         normal['parts']['financial']['balance_sheet_strength'])
        self.assertEqual(row['parts']['valuation']['pbr_equity_quality'],
                         normal['parts']['valuation']['pbr_equity_quality'])
        self.assertEqual(row['available'], round(normal['available'] - 19.5, 6))
        self.assertGreater(normal['risk_deduction'], 0)
        self.assertEqual(row['risk_deduction'], 0)

        # A shortened comparative period cannot score EPS growth, but current
        # earnings yield, FCF yield and sales/cap can still use the full year.
        historical_review = {**review, 'latest_annual_period': False,
                             'period_start': '2023-07-01', 'period_end': '2023-12-31'}
        history['records'][code]['years']['2023']['CFS']['receipt_id'] = review['receipt_id']
        history['records'][code]['years']['2025']['CFS']['receipt_id'] = None
        latest_yield = ledger['rows'][code]['components']['valuation']['earnings_yield_pct']
        with patch.object(ops, 'REVIEWED_SHORT_PERIODS', {code: historical_review}):
            historical = ops.build(*args, previous=previous)['rows'][code]
        self.assertEqual(historical['parts']['valuation']['per_eps_quality_growth'], {
            'points': round(latest_yield['points'] / 3, 6), 'available': 1.666667,
            'asof': latest_yield['asof']})
        for key in ('fcf_yield', 'sales_to_cap'):
            self.assertEqual(historical['parts']['valuation'][key], normal['parts']['valuation'][key])
        for key in ops.MULTI_PERIOD_FINANCIAL_FACTORS:
            self.assertIsNone(historical['parts']['financial'][key])

    def test_reviewed_full_year_requires_contiguous_duration_and_matching_stub(self):
        from v3_reviewed_annual_flows import (
            REVIEWED_WINDOWS, FCF_ASSETS, FCF_YIELD, GROWTH, window_metrics,
        )
        window = copy.deepcopy(REVIEWED_WINDOWS['154030'])
        stub = ops.REVIEWED_SHORT_PERIODS['154030']
        years = [2022, 2023, 2024, 2025]
        score_day = '2026-11-17'
        metrics = window_metrics(window, stub, years, score_day, 100)
        self.assertEqual(metrics[FCF_YIELD], 9.656446)
        self.assertEqual(metrics[GROWTH], round(100*((27806411703/24047390439)**(1/3)-1), 6))
        self.assertIn(FCF_ASSETS, metrics)
        self.assertEqual(window_metrics(window, {**stub, 'receipt_id': '20260320000002'},
                                        years, score_day, 100), {})
        self.assertEqual(window_metrics(window, stub, years, '2025-12-18', 100), {})
        invalid = copy.deepcopy(window)
        invalid['periods'][1]['start'] = '2022-10-02'
        self.assertEqual(window_metrics(invalid, stub, years, score_day, 100), {})
        window['periods'][-1]['investing_cash'] += 1
        unreconciled = window_metrics(window, stub, years, score_day, 100)
        self.assertIn(GROWTH, unreconciled)
        self.assertNotIn(FCF_ASSETS, unreconciled)
        self.assertNotIn(FCF_YIELD, unreconciled)

    def test_hlb_innovation_historical_nine_month_period_is_receipt_bound(self):
        review = ops.REVIEWED_SHORT_PERIODS['024850']
        historical = {'2023': {'OFS': {'receipt_id': '20240320001706'}}}
        history = {'records': {'024850': {'years': historical}}}
        self.assertEqual(ops.reviewed_short_periods(history, None, '2026-11-17'), {'024850': review})
        self.assertEqual(ops.reviewed_short_periods(history, None, '2024-03-19'), {})
        self.assertEqual((review['period_start'], review['period_end']), ('2023-04-01', '2023-12-31'))
        self.assertFalse(review['latest_annual_period'])
        historical['2023']['OFS']['receipt_id'] = '20240320001707'
        self.assertEqual(ops.reviewed_short_periods(history, None, '2026-11-17'), {})

    def test_regular_close_factors_replace_only_same_day_price_indicators(self):
        from hashlib import sha256
        from v3_ma240_cross_research import observe as ma_observe
        from v3_regular_close_contract import SCHEMA, SESSIONS, implementation_digest, last_completed_friday
        market,catalog = self.inputs[:2]
        member=next(m for m in catalog['rows'] if any(s['code']==m['code'] for s in market['stocks']))
        code=member['code']
        day=date.fromisoformat(catalog['date'])
        friday=last_completed_friday(day).isoformat()
        cross=ma_observe([100]*SESSIONS,[1]*SESSIONS,asof=catalog['date'],
            session_days=[day-timedelta(days=i) for i in range(SESSIONS-1,-1,-1)])
        self.assertIsNotNone(cross)
        source={'schema':SCHEMA,'asof':catalog['date'],'source':'KRX_OFFICIAL_REGULAR_CLOSE',
            'source_catalog_sha256':sha256(json.dumps(catalog,ensure_ascii=False,sort_keys=True,
                separators=(',',':')).encode()).hexdigest(),
            'implementation_sha256':implementation_digest(),
            'requested_sessions':SESSIONS,'archived_sessions':SESSIONS,'trade_status_sessions':SESSIONS,
            'listed_total':len(catalog['rows']),
            'full_corporate_action_history_certified':False,'performance_validated':False,
            'rows':{code:{'name':member['name'],'market':member['market'],'continuous_sessions':SESSIONS,
                'daily_rsi':{'rsi14':45,'rsi30_cross_recent':True,'rsi_bullish_divergence_recent':False},
                'daily_ma_turn':{'20':0.0,'60':0.0,'120':0.0},'daily_ma240_cross':cross}}}
        baseline=ops.build(*self.inputs)
        refreshed=ops.build(*self.inputs,previous=baseline,regular_close_source=source)
        row=refreshed['rows'][code]
        self.assertEqual(row['parts']['technical']['daily_rsi'],
            {'points':1.2,'available':1.2,'asof':catalog['date']})
        self.assertEqual(row['parts']['momentum']['daily_ma_slope_turn'],
            {'points':0.0,'available':2.0,'asof':catalog['date']})
        self.assertIn('daily_rsi',row['regular_close_recomputed_parts'])
        key='ma20_ma60_cross_near_ma240'
        self.assertEqual(row['parts']['technical'][key],{'points':0,'available':6,'asof':catalog['date']})
        self.assertIn(key,row['regular_close_recomputed_parts'])
        self.assertEqual(refreshed['regular_close_source_summary']['daily_ma240_cross_recomputed'],1)
        for area in ('volume','financial','valuation'):
            self.assertEqual(row['parts'][area],baseline['rows'][code]['parts'][area])
        self.assertEqual(refreshed['budgets'],baseline['budgets'])
        stale=ops.build(*self.inputs,regular_close_source={**source,'asof':'2026-11-12'})
        self.assertNotIn('regular_close_recomputed_parts',stale['rows'][code])

        # Bind 20-week recalculation to the matching weekly close and retain
        # independently observed 60/120-week points in the same receipt.
        market=copy.deepcopy(market)
        stock=next(s for s in market['stocks'] if s['code']==code)
        from v3_ma_slope_transition import SCHEMA as MA_SCHEMA
        stock['price_date']=catalog['date']
        stock['v3_ma_slope_transition']={
            'schema':MA_SCHEMA,'asof':catalog['date'],'weekly_asof':friday,
            'parts':{'daily':None,'weekly':{'20':0,'60':.4,'120':1.1}},
            'source_regular_session_verified':False,'source_corporate_action_adjusted_verified':False,
            'raw_ohlcv_exported':False,'investment_score_certified':False}
        source=copy.deepcopy(source)
        source['rows'][code]['weekly']={'asof':friday,'continuous_weeks':154,
            'ma_turn':{'20':.6,'60':.2,'120':None},
            'rsi':{'rsi14':45,'rsi30_cross_recent':True,'rsi_bullish_divergence_recent':False},
            'weekly_ma120_gap_pct':10}
        weekly=ops.build(market,*self.inputs[1:],regular_close_source=source)
        self.assertEqual(weekly['rows'][code]['parts']['momentum']['weekly_ma_slope_turn'],
                         {'points':1.9,'available':3.0,'asof':friday})
        self.assertEqual(weekly['rows'][code]['regular_close_continuous_weeks'],154)
        self.assertEqual(weekly['rows'][code]['regular_close_weekly_ma_periods'],['20','60'])
        self.assertEqual(weekly['rows'][code]['parts']['technical']['weekly_rsi']['points'],1.8)
        self.assertAlmostEqual(weekly['rows'][code]['parts']['technical']['long_ma_position']['points'],1.8)
        self.assertEqual(weekly['regular_close_source_summary']['weekly_ma20_turn_recomputed'],1)

    def test_exact_original_revenue_fills_only_missing_sales_factor(self):
        from v3_dart_bulk_history import _stable_digest
        from v3_dart_original_revenue_recovery import SCHEMA, choices
        from v3_dart_revenue_2022 import parse
        market,catalog,ledger,history = self.inputs[:4]
        ledger,history = copy.deepcopy((ledger,history))
        day = catalog['date']
        member = next(r for r in catalog['rows'] if r.get('reference_market_cap_eok')
                      and 'CFS' in history['records'].get(r['code'],{}).get('years',{}).get('2025',{}))
        code = member['code']
        for stmt in history['records'][code]['years']['2025'].values():
            stmt['values']['revenue'] = None
        ledger['rows'][code]['components'].get('valuation',{}).pop('sales_to_market_cap',None)
        identity = f'{code}:2025:CFS'
        base = choices(catalog,history)[identity]
        corp = '00000001'
        payload = {'status':'000','list':[{'corp_code':corp,'bsns_year':'2025',
            'reprt_code':'11011','fs_div':base['scope'],'sj_div':'IS',
            'account_id':'ifrs-full_Revenue','currency':'KRW',
            'rcept_no':base['receipt_id'],'thstrm_amount':'100000000000'}]}
        receipt = parse(payload,base,corp,day,fiscal_year=2025)
        receipt['digest'] = _stable_digest(receipt)
        source = {'schema':SCHEMA,'asof':day,'raw_provider_rows_published':False,
                  'records':{identity:receipt}}
        refreshed = ops.build(market,catalog,ledger,history,*self.inputs[4:],original_revenue_source=source)
        part = refreshed['rows'][code]['parts']['valuation']['sales_to_cap']
        self.assertEqual(part['available'],2.5)
        self.assertIsNone(history['records'][code]['years']['2025'][base['scope']]['values']['revenue'])

    def test_official_close_path_adds_only_existing_momentum_weight(self):
        day = '2026-11-12'
        dates = [date.fromisoformat(day)-timedelta(days=i) for i in range(180)]
        dates = sorted(d for d in dates if d.weekday() < 5)[-121:]
        close = [100 + i for i in range(121)]
        pairs = [(price, 1_000_000, price-1) for price in close]
        reason, receipt = make_receipt(pairs, asof=day)
        self.assertEqual(reason, 'recovered')
        stock = {'price_date': day, 'market': 'KOSPI', 'code': '000001'}
        ordinary = observe_path(close, [100]*121, asof=day, session_days=dates)
        expected = path_preview(dict(stock, v3_unscored_path_observations=ordinary), asof=day)
        saved = {'factors': {'momentum': {'asof': day, 'available': 8, 'points': 4}}}
        parts, _ = ops.score_issuer(dict(stock, **{STOCK_FIELD: receipt}), saved, day=day)
        self.assertEqual(parts['momentum']['existing_momentum'],
                         {'asof': day, 'available': 15,
                          'points': 4+expected['research_momentum_additional_points']})
        self.assertIsNone(parts['volume']['post_spike_absorption'])
        for bad in (pairs[:-1], [None, *pairs[1:]], [*pairs[:-1], (220, 2_000_000, 109)],
                    [*pairs[:-1], (220, 2_000_000, None)],
                    [*pairs[:-1], (220, 1_000_000, 109)],
                    [(1000, 1_000_000, None), *pairs[1:]]):
            self.assertIsNone(make_receipt(bad, asof=day)[1])
        self.assertEqual(make_receipt([*pairs[:-1], (220, 2_000_000, 219)], asof=day)[1],
                         receipt)
        saved['factors']['momentum']['asof'] = '2026-11-11'
        parts, _ = ops.score_issuer(dict(stock, **{STOCK_FIELD: receipt}), saved, day=day)
        self.assertEqual(parts['momentum']['existing_momentum']['available'], 8)

    def test_independent_weekly_rsi_observes_only_its_existing_weight(self):
        day = '2026-11-12'
        receipt = {'asof': '2026-11-06', 'rsi14': 45.,
                   'rsi30_cross_recent': True, 'rsi_bullish_divergence_recent': False}
        stock = {'price_date': day, 'market': 'KOSPI', 'code': '000001',
                 'v3_weekly_rsi_gap_recovery': receipt}
        parts, _ = ops.score_issuer(stock, {}, day=day)
        self.assertEqual(parts['technical']['weekly_rsi'],
                         {'asof': '2026-11-06', 'available': 1.8, 'points': 1.8})
        self.assertIsNone(parts['technical']['weekly_pattern'])
        receipt['rsi30_cross_recent'] = False
        parts, _ = ops.score_issuer(stock, {}, day=day)
        self.assertEqual(parts['technical']['weekly_rsi']['points'], 0)
        self.assertEqual(parts['technical']['weekly_rsi']['available'], 1.8)
        for change in ({'asof': '2026-10-30'}, {'asof': '2026-11-13'}, {'rsi14': 101},
                       {'rsi30_cross_recent': 1}):
            stock['v3_weekly_rsi_gap_recovery'] = {**receipt, **change}
            parts, _ = ops.score_issuer(stock, {}, day=day)
            self.assertIsNone(parts['technical']['weekly_rsi'])

    def test_name_change_retention_requires_same_close_and_unchanged_filing_sources(self):
        day='2026-11-06';code='148250'
        member={'market':'KOSDAQ','name':'new label'}
        prior={'market':'KOSDAQ','name':'old label'}
        hashes={'v3-dart-bulk-history.json':'a'*64,'v3-dart-book-reference.json':'b'*64}
        previous={'asof':day,'source_hashes':hashes.copy()}
        annual={'code':code,'status':'observed','annual':{'year':2025,'fs_div':'CFS','receipt_id':'20260323001654'}}
        book={'records':[annual]}
        history={'records':{code:{'years':{'2025':{'CFS':{'receipt_id':'20260323001654'}}}}}}
        def valid(prev=previous,current=hashes,reference=book,archive=history,old=prior):
            return ops.unchanged_fiscal_identity(code,member,old,day,prev,current,reference,archive)
        self.assertTrue(valid())
        self.assertFalse(valid(prev={**previous,'asof':'2026-11-05'}))
        self.assertFalse(valid(current={**hashes,'v3-dart-bulk-history.json':'c'*64}))
        self.assertFalse(valid(old={**prior,'market':'KOSPI'}))
        self.assertFalse(valid(reference={'records':[]}))
        changed=copy.deepcopy(history);changed['records'][code]['years']['2025']['CFS']['receipt_id']='20260323001655'
        self.assertFalse(valid(archive=changed))

    @classmethod
    def setUpClass(cls):
        names=['data.json','v22-market-catalog.json','v3-issuer-last-observed-factors.json',
            'v3-dart-bulk-history.json','v3-actual-money-participation.json','v3-personal-adjusted-score-summary.json','v3-dart-industry-classification.json',
            'v3-dart-book-reference.json','v3-dart-reported-eps.json']
        cls.inputs=[json.loads((ROOT/'docs'/n).read_text()) for n in names]
        cls.report=ops.build(*cls.inputs)

    def test_same_day_partial_eps_refresh_retains_previous_complete_factor(self):
        previous=json.loads((ROOT/'docs'/ops.OUTPUT).read_text())
        # These complete factors were admitted from audited original EPS.
        # A temporary absence while the reader refreshes must keep their date.
        with patch.object(ops,'verified_reported_eps',return_value={}):
            report=ops.build(*self.inputs,previous=previous)
        for code in ('011210','039030'):
            old=previous['rows'][code]['parts']['valuation']['per_eps_quality_growth']
            expected=old if isinstance(old,list) else [old['points'],old['available'],old['asof']]
            result=report['rows'][code]['parts']['valuation']['per_eps_quality_growth']
            self.assertEqual(result['available'],expected[1])
            self.assertEqual(result['asof'],expected[2])

    def test_obv_requires_current_observation_even_with_prior_receipt(self):
        # Missing daily OBV cannot retain four available points or a stale
        # bullish signal. Recovered fresh observation uses the original weight
        # and formula; a valid fresh zero is still an observed zero.
        day = self.inputs[1]['date']
        market = copy.deepcopy(self.inputs[0])
        stock = next(s for s in market['stocks']
                     if s.get('price_date') == day and
                     self.report['rows'][s['code']]['parts']['volume']['obv_price_divergence'] is not None)
        code = stock['code']
        prior_row = copy.deepcopy(self.report['rows'][code])
        key = 'obv_price_divergence'
        yesterday = (date.fromisoformat(day)-timedelta(days=1)).isoformat()
        previous = {'version': ops.VERSION, 'asof': day, 'rows': {code: prior_row}}
        stock['obv_rising'] = None
        stock['divergence'] = None
        args = [market, *self.inputs[1:]]
        prior_row['parts']['volume'][key] = None
        baseline = ops.build(*args, previous=previous)['rows'][code]
        for receipt_day in (yesterday, day):
            prior_row['parts']['volume'][key] = {'points': 4, 'available': 4, 'asof': receipt_day}
            current = ops.build(*args, previous=previous)['rows'][code]
            self.assertIsNone(current['parts']['volume'][key])
            self.assertEqual(current['areas']['volume'], baseline['areas']['volume'])
        stock['obv_rising'] = True
        stock['divergence'] = True
        stock['price60'] = 5
        recovered = ops.build(*args, previous=previous)['rows'][code]
        self.assertEqual(recovered['parts']['volume'][key], {'points': 4, 'available': 4, 'asof': day})
        stock['obv_rising'] = False
        stock['divergence'] = False
        observed_zero = ops.build(*args, previous=previous)['rows'][code]
        self.assertEqual(observed_zero['parts']['volume'][key], {'points': 0, 'available': 4, 'asof': day})

    def test_new_relative_momentum_only_retains_prior_complete_momentum(self):
        previous = json.loads((ROOT/'docs'/ops.OUTPUT).read_text())
        ledger = copy.deepcopy(self.inputs[2])
        code = next(code for code,row in previous['rows'].items()
                    if row['parts']['momentum'].get('existing_momentum', [None,0])[1]==15
                    and 'momentum' in ledger['rows'][code]['factors'])
        old = previous['rows'][code]['parts']['momentum']['existing_momentum']
        previous['rows'][code]['parts']['momentum']['existing_momentum'] = [
            old[0], 15, (date.fromisoformat(previous['asof'])-timedelta(days=1)).isoformat()]
        ledger['rows'][code]['factors']['momentum'].update(
            points=4, available=8, asof=previous['asof'])
        updated = ops.build(*self.inputs[:2], ledger, *self.inputs[3:], previous=previous)
        result = updated['rows'][code]['parts']['momentum']['existing_momentum']
        self.assertEqual([result['points'],result['available'],result['asof']],
                         previous['rows'][code]['parts']['momentum']['existing_momentum'])

    def test_weights_missing_new_signals_and_no_cross_double_count(self):
        self.assertEqual(sum(ops.BUDGET.values()),100)
        self.assertEqual(len(self.report['rows']),self.inputs[1]['listed_total'])
        for r in self.report['rows'].values():
            self.assertNotIn('ma20_ma60_cross_near_ma240',r['parts']['volume'])
            # The public market snapshot may advance after the next full scan.
            # Both genuinely missing and valid newly observed receipts must pass.
            for key,maximum in [('daily_ma_slope_turn',2),('weekly_ma_slope_turn',3)]:
                receipt=r['parts']['momentum'][key]
                if receipt is not None:
                    self.assertGreater(receipt['available'],0)
                    self.assertLessEqual(receipt['available'],maximum)
                    self.assertLessEqual(receipt['points'],receipt['available'])
            breakout=r['parts']['technical']['independent_breakout_confirmation']
            if breakout is not None:
                self.assertEqual(breakout['available'],1.2)
                self.assertIn(breakout['points'],(0,.6,1.2))
            self.assertLessEqual(r['risk_deduction'],5)
            self.assertNotEqual(r['risk_status'],'safe')

    def test_new_partial_ma_receipt_does_not_erase_prior_full_observation(self):
        previous=json.loads((ROOT/'docs'/ops.OUTPUT).read_text())
        market=copy.deepcopy(self.inputs[0])
        stock=next(stock for stock in market['stocks']
                   if stock.get('v3_ma_slope_transition',{}).get('parts',{}).get('weekly') is not None
                   and previous['rows'][stock['code']]['parts']['momentum'].get('weekly_ma_slope_turn'))
        code=stock['code']
        stock['v3_ma_slope_transition']['parts']['weekly']['120']=None
        partial,_=ops.score_issuer(stock,self.inputs[2]['rows'][code],day=market['date'])
        self.assertLess(partial['momentum']['weekly_ma_slope_turn']['available'],3)
        recovered=ops.build(*([market]+self.inputs[1:]),previous=previous)
        new=recovered['rows'][code]['parts']['momentum']['weekly_ma_slope_turn']
        old=previous['rows'][code]['parts']['momentum']['weekly_ma_slope_turn']
        self.assertEqual(new['available'],old[1])
        self.assertEqual(new['asof'],old[2])

    def test_ma240_receipt_survives_independent_volume_adapter_rejection(self):
        from v3_ma240_cross_research import observe as ma_observe
        end=date(2026,11,6)
        dates=[]
        day=end
        while len(dates)<260:
            if day.weekday()<5:dates.append(day)
            day-=timedelta(days=1)
        dates.reverse()
        cross=ma_observe([100.0]*260,[1000]*260,
                         asof=end.isoformat(),session_days=dates)
        self.assertIsNotNone(cross)
        stock={'market':'KOSPI','price_date':end.isoformat(),
               'volume_ratio':109.43,'obv_rising':False,
               'divergence':False,'price60':-62.0,
               'v3_ma240_cross_research':cross}
        saved={'code':'250030','name':'hypothetical','market':'KOSPI'}
        parts,_=ops.score_issuer(stock,saved,day=end.isoformat())
        self.assertEqual(parts['technical']['ma20_ma60_cross_near_ma240'],{
            'points':0,'available':6,'asof':end.isoformat()})
        self.assertIsNone(parts['volume']['long_horizon_growth'])
        self.assertEqual(parts['volume']['obv_price_divergence'],{
            'points':0,'available':4,'asof':end.isoformat()})
        forged={**cross,'certified_investment_points':6}
        stock['v3_ma240_cross_research']=forged
        stock['divergence']=True
        rejected,_=ops.score_issuer(stock,saved,day=end.isoformat())
        self.assertIsNone(rejected['technical']['ma20_ma60_cross_near_ma240'])
        self.assertIsNone(rejected['volume']['obv_price_divergence'])

    def test_score_first_ranking_and_csv_matches_every_row(self):
        ranked=sorted((r for r in self.report['rows'].values() if r['rank']),key=lambda r:r['rank'])
        self.assertEqual([r['score'] for r in ranked],sorted((r['score'] for r in ranked),reverse=True))
        records=list(csv.DictReader(StringIO(ops.to_csv(self.report))))
        self.assertEqual(len(records),len(self.report['rows']))
        for line in records:
            r=self.report['rows'][line['종목코드']]
            self.assertEqual(line['잠정운영점수'],'' if r['score'] is None else str(r['score']))
            self.assertEqual(line['모델버전'],ops.VERSION)

    def test_lightweight_r1d_coverage_meter_preserves_missing_weight(self):
        meter=ops.coverage_summary(self.report,'a'*64)
        rows=list(self.report['rows'].values())
        self.assertEqual(meter['listed_total'],len(rows))
        self.assertEqual(meter['ranked_count'],sum(r['rank'] is not None for r in rows))
        for field,threshold in [('available_100_count',100),
                                ('available_95_count',95),('available_90_count',90)]:
            self.assertEqual(meter[field],sum(r['available']>=threshold for r in rows))
        self.assertEqual(meter['budgets'],ops.BUDGET)
        self.assertFalse(meter['investment_score_certified'])
        self.assertFalse(meter['performance_validated'])
        self.assertTrue(meter['missing_is_not_zero'])
        self.assertEqual(meter['provider_calls'],0)

    def test_known_risk_lower_bound_is_continuous_and_never_claims_safe(self):
        def record(equity,loss_years):
            return {'years':{str(2022+i):{'CFS':{'values':{'assets':100,'equity':equity,
                'revenue':100,'operating_income':-30 if i>=4-loss_years else 10}}} for i in range(4)}}
        low=ops.risk_assessment(record(40,1));high=ops.risk_assessment(record(-1,4))
        self.assertGreater(high['deduction'],low['deduction'])
        self.assertEqual(high['deduction'],5)
        a=ops.risk_assessment(record(21.99,0))['deduction']
        b=ops.risk_assessment(record(22.01,0))['deduction']
        self.assertLess(abs(a-b),.01)
        bank=ops.risk_assessment(record(8,0),financial_sector=True)
        unknown=ops.risk_assessment(record(8,0),financial_sector=None)
        self.assertEqual(bank['deduction'],0)
        self.assertEqual(unknown['deduction'],0)

    def test_source_identity_future_and_missing_evidence(self):
        changed=copy.deepcopy(self.inputs)
        changed[3]['asof']='2099-01-01'
        with self.assertRaises(ValueError):ops.build(*changed)
        changed=copy.deepcopy(self.inputs)
        member=changed[1]['rows'][0]
        changed[2]['rows'][member['code']]['name']='different issuer'
        with self.assertRaises(ValueError):ops.build(*changed)
        parts,risk=ops.score_issuer(None,{'code':'000001','name':'x','market':'KOSPI'},day='2026-11-04')
        self.assertTrue(all(p is None for ps in parts.values() for p in ps.values()))
        self.assertEqual(risk['status'],'unknown')

    def test_new_market_day_does_not_destroy_prior_scores_during_ledger_lag(self):
        previous=json.loads((ROOT/'docs'/'v3-operational-research-scores.json').read_text())
        self.assertIn(previous['version'],ops.COMPATIBLE_PREVIOUS)
        market,catalog,ledger,history=copy.deepcopy(self.inputs[:4])
        market['date']=(date.fromisoformat(catalog['date'])+timedelta(days=1)).isoformat()
        self.assertTrue(ops.can_hold_previous_during_temporal_lag(
            market,catalog,ledger,history,previous))
        with self.assertRaisesRegex(ValueError,'unaligned_operational_sources'):
            ops.build(*[market,catalog,ledger,history]+self.inputs[4:])
        broken=copy.deepcopy(previous);broken['investment_score_certified']=True
        self.assertFalse(ops.can_hold_previous_during_temporal_lag(
            market,catalog,ledger,history,broken))
        broken=copy.deepcopy(ledger);broken['missing_is_not_zero']=False
        self.assertFalse(ops.can_hold_previous_during_temporal_lag(
            market,catalog,broken,history,previous))

    def test_new_market_day_holds_only_during_verified_annual_history_lag(self):
        from v3_dart_source_day_preflight import SourceDayGateError

        market, catalog, ledger, history = self.inputs[:4]
        previous = json.loads((ROOT/'docs'/ops.OUTPUT).read_text())
        day = date.fromisoformat(catalog['date'])
        stale = {**history, 'asof': (day-timedelta(days=1)).isoformat()}
        with self.assertRaisesRegex(ValueError, 'unaligned_operating_comparative_sources'):
            ops.build(market, catalog, ledger, stale, *self.inputs[4:],
                      operating_comparative_source={})
        self.assertTrue(ops.can_hold_previous_during_temporal_lag(
            market, catalog, ledger, stale, previous))
        self.assertFalse(ops.can_hold_previous_during_temporal_lag(
            market, catalog, ledger, history, previous))
        with self.assertRaises(SourceDayGateError):
            ops.can_hold_previous_during_temporal_lag(
                market, catalog, ledger, {**stale, 'schema': 'unknown'}, previous)

    def test_prior_receipts_migrate_without_relabeling_legacy_scores(self):
        old=json.loads((ROOT/'docs'/'v3-operational-research-scores.json').read_text())
        self.assertIn(old['version'],ops.COMPATIBLE_PREVIOUS)
        migrated=ops.build(*self.inputs,previous=old)
        self.assertEqual(migrated['version'],ops.VERSION)
        previous_version=(old.get('prior_operational_version') if old['version']==ops.VERSION
                          else old['version'])
        self.assertEqual(migrated['prior_operational_version'],previous_version)
        code='005930'
        self.assertEqual(migrated['rows'][code]['areas'],self.report['rows'][code]['areas'])
        previous_score=(old['rows'][code].get('prior_operational_score') if old['version']==ops.VERSION
                        else old['rows'][code]['score'])
        self.assertEqual(migrated['rows'][code]['prior_operational_score'],previous_score)
        records=list(csv.DictReader(StringIO(ops.to_csv(migrated))))
        self.assertEqual(next(r for r in records if r['종목코드']==code)['직전운영모델점수'],
                         '' if previous_score is None else str(previous_score))

    def test_r1c_money_structure_requires_independent_valid_receipt(self):
        structure={'schema':MONEY_SCHEMA,'growth6':4.2,'components':{
            'persistence':3.1,'concentration_quality':1.1,'up_down_asymmetry':.6,
            'correction_contraction':.3,'weekly_structure_increment':.8},
            'derived_from_private_reported_acc_trdval':True,
            'original_amounts_or_paths_exported':False,
            'intrabucket_boundary_price_sign_known':False,
            'independent_regular_session_verified':False,'investment_score_certified':False}
        money={'asof':'2026-11-04','weekly_session_end':'2026-10-30',
               'points':4.9,'r1c_structure':structure}
        stock={'price_date':'2026-11-04','market':'KOSPI',
               'obv_rising':True,'divergence':True,'price60':5}
        saved={'code':'005930','name':'삼성전자','market':'KOSPI'}
        parts,_=ops.score_issuer(stock,saved,day='2026-11-04',money=money)
        self.assertEqual(parts['volume']['long_horizon_growth']['points'],4.2)
        self.assertEqual(parts['volume']['persistence']['points'],3.1)
        self.assertEqual(parts['volume']['concentration_quality']['points'],1.1)
        self.assertEqual(parts['volume']['weekly_structure_increment']['points'],.8)
        self.assertEqual(parts['volume']['obv_price_divergence']['points'],4)
        corrupt=copy.deepcopy(money);corrupt['r1c_structure']['investment_score_certified']=True
        fallback,_=ops.score_issuer(stock,saved,day='2026-11-04',money=corrupt)
        self.assertEqual(fallback['volume']['long_horizon_growth']['points'],4.9)
        self.assertIsNone(fallback['volume']['persistence'])

    def test_recovered_weekly_position_fills_only_existing_long_ma_component(self):
        from v3_operational_research_score import score_issuer

        day = '2026-11-12'
        stock = {'price_date': day, 'market': 'KOSPI',
                 'v3_weekly_position_gap_recovery': {
                     'asof': '2026-11-06', 'weekly_ma120_gap_pct': 5.}}
        parts, _ = score_issuer(stock, {}, day=day)
        self.assertEqual(parts['technical']['long_ma_position'],
                         {'points': 1.8, 'available': 1.8, 'asof': '2026-11-06'})
        self.assertIsNone(parts['technical']['weekly_pattern'])
        self.assertIsNone(parts['technical']['weekly_rsi'])
        for wrong_day in ('2026-11-13', '2026-10-30', '2026-11-10', None):
            stock['v3_weekly_position_gap_recovery']['asof'] = wrong_day
            parts, _ = score_issuer(stock, {}, day=day)
            self.assertIsNone(parts['technical']['long_ma_position'])

    def test_price_only_breakout_confirmation_is_fifth_independent_observation(self):
        day='2026-11-04';last=date.fromisoformat(day)
        receipt=breakout_observe([100.]*82+[104.]*18,asof=day,
            session_days=[last-timedelta(days=99-i) for i in range(100)])
        stock={'price_date':day,'market':'KOSPI','v3_breakout_followthrough':receipt}
        saved={'code':'005930','name':'삼성전자','market':'KOSPI'}
        with patch.object(ops,'volume_observed',return_value=None),patch.object(ops,'path_preview',return_value=None),\
             patch.object(ops,'pattern_observed',return_value=None):
            parts,_=ops.score_issuer(stock,saved,day=day)
            self.assertEqual(parts['technical']['independent_breakout_confirmation']['points'],1.2)
            self.assertEqual(parts['technical']['independent_breakout_confirmation']['available'],1.2)
            corrupt=copy.deepcopy(stock)
            corrupt['v3_breakout_followthrough']['source_regular_session_verified']=True
            invalid,_=ops.score_issuer(corrupt,saved,day=day)
            self.assertIsNone(invalid['technical']['independent_breakout_confirmation'])

    def test_reported_eps_valuation_does_not_require_unrelated_fcf_or_pbr(self):
        # Fixed source fixture: a live annual book can advance before the
        # independently published EPS digest. That lag must not break CI.
        from test_v3_dart_reported_eps import inputs, payload, BASE, DAY
        from v3_dart_reported_eps import parse, snapshot
        catalog,book=inputs()
        record=parse(payload(),corp='00123456',base=BASE,on_day=DAY)
        source=snapshot(DAY,catalog,book,{BASE['code']:BASE},{BASE['code']:record})
        verified=ops.verified_reported_eps(catalog,book,source)
        self.assertEqual(set(verified),{BASE['code']})
        code=BASE['code'];member=catalog['rows'][0]
        # A verified source can observe EPS growth+stability with absolutely
        # no price/money/FCF/PBR baseline. The remaining 1/3 stays missing.
        stub={'code':code,'name':member['name'],'market':member['market']}
        parts,_=ops.score_issuer(None,stub,day=catalog['date'],reported_eps=verified[code])
        eps=parts['valuation']['per_eps_quality_growth']
        self.assertIsNotNone(eps)
        self.assertAlmostEqual(eps['available'],10/3,places=5)
        self.assertLessEqual(eps['points'],eps['available'])
        self.assertIsNone(parts['valuation']['fcf_yield'])
        self.assertIsNone(parts['valuation']['pbr_equity_quality'])
        future=copy.deepcopy(stub)
        future['components']={'valuation':{'earnings_yield_pct':
            {'available':5,'points':5,'asof':'2099-01-01'}}}
        safe,_=ops.score_issuer(None,future,day=catalog['date'],reported_eps=verified[code])
        self.assertAlmostEqual(safe['valuation']['per_eps_quality_growth']['available'],10/3,places=5)
        tampered=copy.deepcopy(source)
        tampered['source_sha256']['annual_book']='0'*64
        self.assertEqual(ops.verified_reported_eps(catalog,book,tampered),{})
        tampered=copy.deepcopy(source)
        tampered['records'][code]['metrics']['complete_three_years']=False
        self.assertEqual(ops.verified_reported_eps(catalog,book,tampered),{})

    def test_new_verified_eps_weight_not_lost_to_later_dated_partial_prior(self):
        older=json.loads((ROOT/'docs'/'v3-operational-research-scores.json').read_text())
        updated=ops.build(*self.inputs,previous=older)
        for code,r in self.report['rows'].items():
            fresh=r['parts']['valuation']['per_eps_quality_growth']
            saved=updated['rows'][code]['parts']['valuation']['per_eps_quality_growth']
            if fresh:
                self.assertIsNotNone(saved)
                self.assertGreaterEqual(saved['available']+1e-6,fresh['available'])

    def test_browser_csv_server_and_corruption_rejection(self):
        script="""
const fs=require('fs'),ops=require('./docs/operational-score.js');
const report=JSON.parse(fs.readFileSync('docs/v3-operational-research-scores.json'));

const scope={schema:'v3-operational-session-scope-1',
 price_target:'KRX_REGULAR_0900_1530_ASIA_SEOUL',
 volume_target:'KRX_REGULAR_0900_1530_ASIA_SEOUL',
 turnover_target:'KRX_REGULAR_0900_1530_ASIA_SEOUL',
 price_observation:'PER_COMPONENT_OFFICIAL_CLOSE_WHERE_AVAILABLE',
 volume_observation:'UNVERIFIED',turnover_observation:'UNVERIFIED',obv_observation:'UNVERIFIED',
 legacy_volume_target:'KRX_NXT_ALL_SESSION_VOLUME_TO_2000',
 legacy_volume_target_matches_operational:false,
 regular_only_market_history_verified:false,numeric_agreement_proves_session:false};
if(!ops.validSessionScope(scope))throw Error('valid source scope rejected');
for(const [key,value] of [['volume_observation','KRX_REGULAR_0900_1530_ASIA_SEOUL'],
 ['regular_only_market_history_verified',true],['numeric_agreement_proves_session',true],
 ['legacy_volume_target_matches_operational',true]]){
 const forged={...scope,[key]:value};
 if(ops.validSessionScope(forged))throw Error('forged source certification accepted');
 const broken={...report,session_scope:forged};
 const model={rows:Object.entries(report.rows).map(([code,v])=>({r:{code,name:v.name,market:v.market}})),date:report.asof};
 if(ops.attach(model,broken)!==0)throw Error('forged scope attached to current scores');
}
const unverified=ops.sessionScopeMarkup({v3_operational:{regular_close_recomputed_parts:[]}});
if(!unverified.includes('거래량·거래대금·OBV의 09:00~15:30 전용 집계 범위는 미확인')||
   unverified.includes('가격 지표·기간만 공식'))throw Error('unverified session scope hidden');
const priceOnly=ops.sessionScopeMarkup({v3_operational:{
 regular_close_recomputed_parts:['daily_rsi'],regular_close_continuous_sessions:200}});
if(!priceOnly.includes('가격 지표·기간만 공식')||
   !priceOnly.includes('거래량·거래대금·OBV의 09:00~15:30 전용 집계 범위는 미확인'))
 throw Error('price-only receipt promoted to market-wide session proof');

const rows=Object.entries(report.rows).map(([code,v])=>({r:{code,name:v.name,market:v.market}}));
if(ops.attach({rows,date:report.asof},report)!==rows.length)throw Error('attachment');
const sorted=rows.filter(x=>x.r.v3_operational.score!==null).sort(ops.compare);
for(let i=0;i<sorted.length;i++)if(sorted[i].r.v3_operational.rank!==i+1)throw Error('rank parity');
const corrupt=structuredClone(report);corrupt.rows[Object.keys(corrupt.rows)[0]].score=99;
if(ops.attach({rows,date:report.asof},corrupt)!==0)throw Error('corruption');
if(ops.markup(sorted[0].r).includes('undefined'))throw Error('markup');
for(const {r} of rows){
 const gaps=ops.missingComponents(r.v3_operational);
 const remainder=gaps.reduce((sum,item)=>sum+item.missing,0);
 if(Math.abs(remainder-(100-r.v3_operational.available))>0.00002)
  throw Error('missing component weight must reconcile with available');
 if(gaps.some(item=>item.missing<=0||!Number.isFinite(item.missing)))
  throw Error('invalid missing weight');
}
const incomplete=rows.find(x=>x.r.v3_operational.available>0&&x.r.v3_operational.available<100);
if(!incomplete||!ops.markup(incomplete.r).includes('미관측 항목')||
   !ops.markup(incomplete.r).includes('미확보 부분의 평가점수는 0점으로 반영합니다.'))
 throw Error('missing evidence explanation absent');
const complete=rows.find(x=>x.r.v3_operational.available===100);
if(!complete||!ops.markup(complete.r).includes('근거가 모두 관측되었습니다')||
   ops.markup(complete.r).includes('미관측 항목'))
 throw Error('fully observed row mislabeled missing');
const split=ops.missingComponents({parts:{valuation:{per_eps_quality_growth:[.5,5/3,report.asof]}}});
const epsGap=split.find(item=>item.key==='per_eps_quality_growth');
if(!epsGap||!epsGap.partiallyObserved||Math.abs(epsGap.missing-10/3)>.00002)
 throw Error('partial EPS receipt remaining weight hidden');
const ui=require('./docs/workspace.js'),core=require('./docs/v3-ranking.js');
const market=JSON.parse(fs.readFileSync('docs/data.json'));
const model=core.prepare(market,null,null,null,null,null);
const priced=model.rows.length;
const linked=ops.attachAllListed(model,report);
if(linked.linked!==report.listed_total||linked.unpriced!==report.listed_total-priced)
 throw Error('all-listed operational attachment');
if(model.rows.length!==report.listed_total)throw Error('all-listed count');
for(const x of model.rows.filter(x=>x.r.unpriced_operational_only)){
 if(x.r.price!==null||x.r.price_date!==null||x.r.score!==null||
    x.r.v3_operational!==report.rows[x.r.code])throw Error('fabricated unpriced observation');
}
const ranked=ui.rankItems(model,core,'all','all','','ops');
if(ranked.length!==report.listed_total)throw Error('all-listed search');
for(let i=1;i<ranked.length;i++)if((ranked[i-1].r.v3_operational?.score??-1)<(ranked[i].r.v3_operational?.score??-1))throw Error('actual screen order');
for(const x of ranked)if(x.r.v3_operational?.rank&&x.candidatePosition!==x.r.v3_operational.rank)throw Error('screen/csv rank identity');
const invalid=core.prepare(market,null,null,null,null,null);
const impostor=structuredClone(report);
impostor.rows[invalid.rows[0].r.code].name='changed issuer';
const mismatchedCode=invalid.rows[0].r.code;
const isolation=ops.attachAllListed(invalid,impostor);
if(isolation.linked!==report.listed_total-1||isolation.blocked!==1||
   isolation.unpriced!==report.listed_total-priced||invalid.rows.length!==report.listed_total)
 throw Error('identity mismatch must isolate only the disputed issuer');
const isolated=invalid.rows.find(x=>x.r.code===mismatchedCode);
if(!isolated.r.v3_operational_identity_blocked||isolated.r.v3_operational||
   !ops.markup(isolated.r).includes('불일치'))throw Error('unsafe score attributed to disputed identity');
if(invalid.rows.filter(x=>x.r.v3_operational).length!==report.listed_total-1)
 throw Error('other valid issuers lost their operational scores');
const mismatched=core.prepare(market,null,null,null,null,null);
mismatched.marketEligible++;
const rollover=ops.attachAllListed(mismatched,report);
if(rollover.linked!==priced||rollover.unpriced!==0||!rollover.stale||
   mismatched.rows.length!==priced)
 throw Error('changed roster must preserve only dated evidence for matching priced issuers');
const newer=core.prepare(market,null,null,null,null,null);
newer.date=new Date(Date.parse(report.asof+'T00:00:00Z')+86400000).toISOString().slice(0,10);
const older=ops.attachAllListed(newer,report);
if(older.linked!==priced||older.unpriced!==0||!older.stale||newer.rows.length!==priced)
 throw Error('previous-day report must not restore unknown delistings');
const changed=core.prepare(structuredClone(market),null,null,null,null,null);
changed.rows[0].r.code='999999';
const replaced=ops.attachAllListed(changed,report);
if(replaced.linked!==priced-1||replaced.missing!==1||replaced.unpriced!==0||
   !replaced.stale||changed.rows.length!==priced||
   !changed.rows[0].r.v3_operational_evidence_missing||changed.rows[0].r.v3_operational||
   !ops.markup(changed.rows[0].r).includes('저장본'))
 throw Error('new issuer must not be assigned a delisted issuer score');
"""
        subprocess.run(['node','-e',script],cwd=ROOT,check=True)

    def test_operational_score_source_triggers_keep_daily_and_hourly_recovery(self):
        workflow=(ROOT/'.github/workflows/v3-operational-research-score.yml').read_text()
        triggers=workflow.split('  workflow_run:',1)[1].split('  schedule:',1)[0]
        self.assertIn('- Full-Market 100-Stock Batches',triggers)
        self.assertNotIn('- V3 Actual Money Personal Participation Score',triggers)
        self.assertNotIn('- V3 Latest Annual EPS Share-Basis Audit',triggers)
        for source in ('v3-dart-revenue-2022.yml', 'v3-dart-revenue-2023-comparative.yml'):
            collector=(ROOT/'.github/workflows'/source).read_text()
            self.assertNotIn('- '+collector.splitlines()[0].removeprefix('name: '),triggers)
            handoff=collector.split('      - name: Refresh operating scores after publishing',1)[1]
            self.assertIn("if: steps.publish.outputs.changed == 'true'",handoff)
            self.assertIn('v3-operational-research-score.yml/dispatches',handoff)
            self.assertIn('-f ref=main',handoff)
            self.assertLess(collector.index('git push origin HEAD:main'),
                            collector.index("echo 'changed=true'"))
            self.assertLess(collector.index("echo 'changed=true'"),
                            collector.index('Refresh operating scores after publishing'))
        self.assertIn("cron: '23 * * * *'",workflow)
        self.assertIn("github.event.workflow_run.conclusion == 'success'",workflow)
        self.assertIn("github.event.workflow_run.head_branch == 'main'",workflow)
        self.assertIn('provider calls or collection locks',workflow)
