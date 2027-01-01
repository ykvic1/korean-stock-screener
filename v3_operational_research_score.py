"""Early operational R1a: saved evidence only, parallel to the legacy model.

Unimplemented/new observations remain unavailable. No missing-weight inflation,
provider calls, source-collection locks, or replacement of legacy score history.
"""
import argparse
import csv
from copy import deepcopy
from datetime import date
from hashlib import sha256
from io import StringIO
import json
import math
from pathlib import Path

from v3_actual_money_contract import usable_records, usable_component_records
from v3_actual_money_structure import COMPONENT_MAX, valid_components
from v3_volume_participation import observed as volume_observed
from v3_volume_participation import obv_price_divergence_points
from v3_pattern_composite_score import _observed as pattern_observed, _weekly_trend
from v3_path_provisional_factors import MOMENTUM_MAX, preview as path_preview, recovered_close_momentum
from v3_eps_valuation import valid as valid_eps
from v3_personal_score_adjustments import profile, rounded, build as legacy_build
from v3_ma_slope_transition import WEIGHTS as MA_SLOPE_WEIGHTS, valid_observation as valid_ma_slope
from v3_ma240_cross_research import valid_observation as valid_ma_cross
from v3_ma240_cross_research import MAX_POINTS as MA240_CROSS_MAX
from v3_actual_money_structure import valid as valid_money_structure
from v3_breakout_followthrough import valid as valid_breakout_followthrough
from v3_dart_reported_eps import plan as reported_eps_plan, EPSError
from v3_dart_bulk_history import _stable_digest
from v3_revenue_growth_evidence import derive as revenue_growth_evidence
from v3_dart_operating_income_comparative import margin_parts as comparative_margin_parts
from v3_eps_valuation import evaluate as evaluate_reported_eps
from v3_dart_original_revenue_recovery import OUTPUT as ORIGINAL_REVENUE_OUTPUT
from v3_dart_original_revenue_recovery import overlay as original_revenue_overlay, sales_parts
from v3_dart_reviewed_fcf_comparative import OUTPUT as REVIEWED_FCF_OUTPUT, comparative_fcf_parts
from v3_dart_reviewed_ordinary_eps import OUTPUT as REVIEWED_EPS_OUTPUT, reviewed_eps_parts
from v3_regular_close_contract import admitted_rows as regular_close_rows
from v3_reviewed_annual_flows import full_year_parts
from v3_noncalendar_annual_parts import admitted as noncalendar_parts, OUTPUT as NONCALENDAR_OUTPUT
from session_policy import REQUIRED_SESSION, required_volume_session

VERSION = 'v3-stable-r1e-operational-research'
COMPATIBLE_PREVIOUS = ('v3-stable-r1a-operational-research',
                       'v3-stable-r1b-operational-research',
                       'v3-stable-r1c-operational-research',
                       'v3-stable-r1d-operational-research', VERSION)
OUTPUT = 'v3-operational-research-scores.json'
SPECS = {
 'volume': {'long_horizon_growth':6,'persistence':5,'concentration_quality':2,
   'up_down_asymmetry':2,'post_spike_absorption':3,'correction_contraction':1,
   'weekly_structure_increment':2,'obv_price_divergence':4},
 'technical': {'daily_pattern':8.4,'weekly_pattern':9.6,'ma20_ma60_cross_near_ma240':6,
   'daily_rsi':1.2,'weekly_rsi':1.8,'long_ma_position':1.8,'independent_breakout_confirmation':1.2},
 'financial': {'revenue_growth':3.5,'operating_growth_margin':3,'cashflow_fcf_persistence':3,'balance_sheet_strength':3},
 'valuation': {'per_eps_quality_growth':5,'pbr_equity_quality':2.5,'fcf_yield':2.5,'sales_to_cap':2.5},
 'momentum': {'existing_momentum':15,'daily_ma_slope_turn':2,'weekly_ma_slope_turn':3}}
BUDGET = {k:round(sum(v.values()),6) for k,v in SPECS.items()}
assert BUDGET == {'volume':25,'technical':30,'financial':12.5,'valuation':12.5,'momentum':20}

# The annual form can contain a stub period when the fiscal year-end changes.
# Keep the reported facts for audit and withhold only the period-dependent factors.
REVIEWED_SHORT_PERIODS = {
    '154030': {
        'receipt_id': '20260320000001', 'source_filed_on': '2026-03-20',
        'period_start': '2025-10-01', 'period_end': '2025-12-31',
        'latest_annual_period': True,
        'source_url': 'https://kind.krx.co.kr/external/2026/03/20/000001/20260320000003/11011.htm',
    },
    '033250': {
        'receipt_id': '20240321001312', 'source_filed_on': '2026-03-23',
        'period_start': '2023-07-01', 'period_end': '2023-12-31',
        'latest_annual_period': False,
        'source_url': 'https://kind.krx.co.kr/external/2026/03/23/001192/20260323005324/11011.htm',
    },
    '024850': {
        'receipt_id': '20240320001706', 'source_filed_on': '2024-03-20',
        'period_start': '2023-04-01', 'period_end': '2023-12-31',
        'latest_annual_period': False,
        'source_url': 'https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20240320001706',
    },
}
MULTI_PERIOD_FINANCIAL_FACTORS = ('revenue_growth', 'operating_growth_margin',
                                  'cashflow_fcf_persistence')

def reviewed_short_periods(history, annual_book, day):
    book = {r['code']: r.get('annual') or {} for r in (annual_book or {}).get('records', [])}
    result = {}
    for code, review in REVIEWED_SHORT_PERIODS.items():
        if review['source_filed_on'] > day:
            continue
        fiscal_year = review['period_end'][:4]
        annual = history.get('records', {}).get(code, {}).get('years', {}).get(fiscal_year, {})
        if review['receipt_id'] in {
            book.get(code, {}).get('receipt_id'),
            annual.get('CFS', {}).get('receipt_id'),
            annual.get('OFS', {}).get('receipt_id'),
        }:
            result[code] = review
    return result


def session_scope(asof):
    """Describe operational targets separately from unverified source coverage."""
    legacy_volume_target = required_volume_session(asof)
    return {
        'schema': 'v3-operational-session-scope-1',
        'price_target': REQUIRED_SESSION,
        'volume_target': REQUIRED_SESSION,
        'turnover_target': REQUIRED_SESSION,
        # The indicator inputs and total-market liquidity observation have
        # distinct session targets. Do not feed combined volume into OBV.
        'obv_volume_target': REQUIRED_SESSION,
        'overall_volume_target': legacy_volume_target,
        'overall_turnover_target': legacy_volume_target,
        'overall_volume_observation': 'UNVERIFIED',
        'overall_turnover_observation': 'UNVERIFIED',
        'overall_data_used_for_indicator_scoring': False,
        'price_observation': 'PER_COMPONENT_OFFICIAL_CLOSE_WHERE_AVAILABLE',
        'volume_observation': 'UNVERIFIED',
        'turnover_observation': 'UNVERIFIED',
        'obv_observation': 'UNVERIFIED',
        'legacy_volume_target': legacy_volume_target,
        'legacy_volume_target_matches_operational': legacy_volume_target == REQUIRED_SESSION,
        'regular_only_market_history_verified': False,
        'numeric_agreement_proves_session': False,
    }


def finite(x):
    return type(x) in (int,float) and math.isfinite(x)


def smooth(x):
    u=max(0,min(1,x))
    return u*u*(3-2*u)


def fiscal(record):
    years=record.get('years',{})
    keys=sorted(y for y in years if y.isdigit())[-5:]
    scope=next((s for s in ('CFS','OFS') if len(keys)>=3 and all(
        isinstance(years[y].get(s,{}).get('values'),dict) for y in keys)),None)
    return [years[y][scope]['values'] for y in keys] if scope else []


def risk_assessment(record, financial_sector=False, *, annual_flows_comparable=True):
    annual=fiscal(record); severity=[]; warnings=[]
    if annual:
        last=annual[-1]; assets=last.get('assets'); equity=last.get('equity')
        if finite(assets) and assets>0 and finite(equity):
            # Financial firms normally operate with lower equity/assets.
            # Unknown industry also cannot justify this generic threshold.
            if equity<=0 or financial_sector is False:
                severity.append(smooth((.22-equity/assets)/.22))
            if equity<=0:warnings.append('자기자본 0 이하 · 고위험')
        if annual_flows_comparable:
            losses=[]; streak=0
            for v in annual:
                op,rev=v.get('operating_income'),v.get('revenue')
                if not finite(op) or not finite(rev) or rev<=0:break
                losses.append(max(0,-op/rev))
            if len(losses)==len(annual):
                for v in reversed(annual):
                    if v['operating_income']>=0:break
                    streak+=1
                severity.append(sum(v['operating_income']<0 for v in annual)/len(annual)
                    *smooth(streak/3)*smooth(sum(losses)/len(losses)/.2))
                if streak>=3:warnings.append('3개년 이상 연속 영업적자')
    # Debt maturity/interest service, capital impairment and repeated CFO are
    # not fully authenticated by this saved annual subset. Never label safe.
    return {'deduction':round(5*max(severity,default=0),4),
        'status':'partial' if severity else 'unknown','warnings':warnings,
        'unverified':['자본금 대비 잠식률','업종별 부채·상환능력','반복 현금흐름 악화']}


def score_issuer(stock, saved, *, day, money=None, eps=None, reported_eps=None,
                 annual=None, financial_sector=None, money_components=None,
                 annual_flows_comparable=True):
    parts={a:{k:None for k in ks} for a,ks in SPECS.items()}
    def put(area,key,points,available,asof):
        if (finite(points) and finite(available) and 0<available<=SPECS[area][key]+1e-6
            and 0<=points<=available and isinstance(asof,str) and asof<=day
            and date.fromisoformat(asof).isoformat()==asof):
            parts[area][key]={'points':round(points,6),'available':round(available,6),'asof':asof}
    fresh=stock and stock.get('price_date')==day
    if fresh:
        v=volume_observed(stock,asof=day,market=stock['market'],money=money)
        if v:
            vp=v['subpoints'];vd=money['asof'] if money else day
            structure=money.get('r1c_structure') if money else None
            if structure is not None and valid_money_structure(structure):
                put('volume','long_horizon_growth',structure['growth6'],6,vd)
                for key,score in structure['components'].items():
                    if score is not None:
                        put('volume',key,score,SPECS['volume'][key],vd)
            else:
                put('volume','long_horizon_growth',vp['sustained_volume'],6,vd)
        obv_points=obv_price_divergence_points(stock)
        if obv_points is not None:
            put('volume','obv_price_divergence',obv_points,4,day)
        # The 260-session MA20/60 crossing receipt has its own source checks.
        # A different *volume* adapter can be unavailable (e.g. an extreme
        # but finite relative-volume ratio) without invalidating an already
        # validated MA crossing. Keep unavailable volume parts unavailable.
        cross=stock.get('v3_ma240_cross_research')
        if cross is not None and valid_ma_cross(cross,day):
            put('technical','ma20_ma60_cross_near_ma240',
                6 if cross['qualified'] else 0,6,day)
        p=path_preview(stock,asof=day)
        if p:put('volume','post_spike_absorption',p['research_volume_post_spike_absorption_points']*.75,3,day)
        slope=stock.get('v3_ma_slope_transition')
        if slope is not None and valid_ma_slope(slope,day):
            for frame in ('daily','weekly'):
                pieces=slope['parts'][frame]
                if pieces is not None:
                    measured={n:value for n,value in pieces.items() if value is not None}
                    if measured:
                        put('momentum',frame+'_ma_slope_turn',sum(measured.values()),
                            sum(MA_SLOPE_WEIGHTS[frame][n] for n in measured),
                            slope['weekly_asof'] if frame=='weekly' else day)
        breakout=stock.get('v3_breakout_followthrough')
        if breakout is not None and valid_breakout_followthrough(breakout,day):
            put('technical','independent_breakout_confirmation',breakout['points'],1.2,day)
        for frame,limit,rsi_max in [('daily',8.4,1.2),('weekly',9.6,1.8)]:
            evidence=pattern_observed(stock,frame)
            if not evidence:continue
            candidates=[1 if q['stage']=='breakout_observed' else .7 for q in evidence['patterns']]
            geometry=evidence['pattern_geometry']
            if any(geometry.get(k) for k in ('falling_wedge_candidate',
                    'inverse_head_shoulders_breakout_candidate','post_rise_consolidation_candidate')):
                candidates.append(.7)
            # No bearish/unknown-trend triangle preference. This is a dated
            # price-trend proxy, not a calibrated pattern win probability.
            if (geometry.get('triangle_candidate') and finite(stock.get('price60'))
                and finite(stock.get('price120')) and stock['price60']>0 and stock['price120']>0):
                candidates.append(.7)
            put('technical',frame+'_pattern',max(candidates,default=0)*limit,limit,evidence['asof'])
            put('technical',frame+'_rsi',rsi_max if evidence['rsi30_cross_recent'] or
                evidence['rsi_bullish_divergence_recent'] else 0,rsi_max,evidence['asof'])
            if frame=='weekly':
                ma=_weekly_trend(evidence)
                if ma is not None:put('technical','long_ma_position',ma*.6,1.8,evidence['asof'])
        for key, receipt_key in (('long_ma_position', 'v3_weekly_position_gap_recovery'),
                                 ('weekly_rsi', 'v3_weekly_rsi_gap_recovery')):
            receipt = stock.get(receipt_key)
            if parts['technical'][key] is not None or not isinstance(receipt, dict):
                continue
            try:
                completed_week = date.fromisoformat(receipt.get('asof'))
            except (TypeError, ValueError):
                continue
            if completed_week.weekday() != 4 or not 0 <= (date.fromisoformat(day) - completed_week).days <= 6:
                continue
            if key == 'long_ma_position':
                ma = _weekly_trend(receipt)
                if ma is not None:
                    put('technical', key, ma*.6, 1.8, receipt['asof'])
            else:
                rsi14 = receipt.get('rsi14')
                cross = receipt.get('rsi30_cross_recent')
                divergence = receipt.get('rsi_bullish_divergence_recent')
                if finite(rsi14) and 0 <= rsi14 <= 100 and type(cross) is type(divergence) is bool:
                    put('technical', key, 1.8 if cross or divergence else 0, 1.8, receipt['asof'])
    if money_components and valid_components(money_components.get('component_observations')):
        observation = money_components['component_observations']
        source_day = money_components['asof']
        if observation['growth6'] is not None:
            put('volume', 'long_horizon_growth', observation['growth6'], 6, source_day)
        for key, pair in observation['components'].items():
            existing = parts['volume'][key]
            if pair is not None and (existing is None or pair[1] >= existing['available']):
                put('volume', key, pair[0], pair[1], source_day)
    components=saved.get('components',{})
    for new,old,maximum in [('revenue_growth','revenue_cagr_3y_pct',3.5),
            ('operating_growth_margin','operating_margin_3y_pct',3),
            ('cashflow_fcf_persistence','fcf_assets_3y',3),('balance_sheet_strength','liabilities_to_assets_pct',3)]:
        c=components.get('financial',{}).get(old)
        if c and c.get('available')==4:put('financial',new,c['points']*maximum/4,maximum,c['asof'])
    for new,old,maximum in [('pbr_equity_quality','pbr',2.5),('fcf_yield','fcf_yield',2.5),('sales_to_cap','sales_to_market_cap',2.5)]:
        c=components.get('valuation',{}).get(old)
        if c and c.get('available')==5:put('valuation',new,c['points']*maximum/5,maximum,c['asof'])
    c=components.get('valuation',{}).get('earnings_yield_pct')
    if c and c.get('available')==5:
        put('valuation','per_eps_quality_growth',c['points']/3,5/3,c['asof'])
    # The official reported three-year EPS series is independent of FCF/PBR.
    # The personal 20pt bundle requires *all four* valuation baselines; that
    # must not suppress 2/3 of the R1d PER/EPS subfactor for an otherwise
    # verified EPS receipt. Missing earnings yield remains unavailable weight.
    if annual_flows_comparable and reported_eps is not None:
        try:
            series=reported_eps['reported_basic_eps_2023_2025']
            eps_parts,_=evaluate_reported_eps(series,{k:0 for k in
                ('pbr','earnings_yield_pct','fcf_yield','sales_to_market_cap')})
            earned=(eps_parts['eps_growth']+eps_parts['eps_stability'])*5/12
            available=10/3
            oldest=reported_eps['observed_on']
            baseline=parts['valuation']['per_eps_quality_growth']
            if baseline is not None:
                earned+=baseline['points']
                available+=baseline['available']
                oldest=min(oldest,baseline['asof'])
            put('valuation','per_eps_quality_growth',earned,available,oldest)
        except (ValueError,KeyError,TypeError,OverflowError):
            pass
    if eps and valid_eps(eps,code=saved['code'],name=saved['name'],market=saved['market'],day=day):
        q=eps['parts'];ed=eps['source_oldest_asof']
        if annual_flows_comparable:
            put('valuation','per_eps_quality_growth',sum(q[k] for k in ('earnings_yield_pct','eps_growth','eps_stability'))*5/12,5,ed)
        for new,old,m in [('pbr_equity_quality','pbr',4),('fcf_yield','fcf_yield',2),('sales_to_cap','sales_to_market_cap',2)]:
            put('valuation',new,q[old]*2.5/m,2.5,ed)
    mom=saved.get('factors',{}).get('momentum')
    if mom:
        put('momentum','existing_momentum',mom['points'],mom['available'],mom['asof'])
        if fresh and mom['available']==8 and mom['asof']==day:
            extra=recovered_close_momentum(stock.get('v3_krx_close_momentum_path'),day)
            if extra is not None:
                put('momentum','existing_momentum',mom['points']+extra,8+MOMENTUM_MAX,day)
    return parts,risk_assessment(annual or {},financial_sector=financial_sector,
                                 annual_flows_comparable=annual_flows_comparable)


def verified_reported_eps(catalog, annual_book, source, history=None, cash=None, reviewed=None):
    """Reuse only issuer/receipt-checked annual EPS; no provider or price calls."""
    if (not isinstance(annual_book,dict) or not isinstance(source,dict)
        or not isinstance(source.get('source_sha256'),dict)
        or source['source_sha256'].get('annual_book')!=_stable_digest(annual_book)):
        return {}
    try:
        _,_,_,retained,_=reported_eps_plan(catalog,annual_book,source)
    except (EPSError,ValueError,KeyError,TypeError):
        return {}
    verified = {code:entry for code,entry in retained.items()
                if entry.get('status')=='reported_basic_eps'
                and entry.get('metrics',{}).get('complete_three_years') is True}
    if history is not None:
        verified.update(reviewed_eps_parts(retained, history, cash, reviewed, catalog['date']))
    return verified


def unchanged_fiscal_identity(code, member, prior, day, previous, hashes, book, history):
    """A label change on the SAME close cannot erase unchanged filing facts.

    Require identical archived source bytes AND the same current annual
    receipt/scope. Never infer issuer continuity across a new market day,
    a changed market, a replacement filing or a changed financial archive.
    """
    if (previous.get('asof')!=day or prior.get('market')!=member.get('market')
        or not isinstance(hashes,dict) or not isinstance(book,dict)):
        return False
    old=previous.get('source_hashes',{})
    for name in ('v3-dart-bulk-history.json','v3-dart-book-reference.json'):
        value=hashes.get(name)
        if not isinstance(value,str) or len(value)!=64 or old.get(name)!=value:
            return False
    record=next((r for r in book.get('records',[]) if r.get('code')==code),{})
    annual=record.get('annual') or {}
    year=annual.get('year');scope=annual.get('fs_div');receipt=annual.get('receipt_id')
    archived=history.get('records',{}).get(code,{}).get('years',{}).get(str(year),{}).get(scope,{})
    return (record.get('status')=='observed' and year==int(day[:4])-1
        and scope in ('CFS','OFS') and isinstance(receipt,str)
        and len(receipt)==14 and receipt.isascii() and receipt.isdecimal()
        and archived.get('receipt_id')==receipt)


def expand_compact_previous(previous):
    """Expand retained factor records without re-encoding a full JSON report.

    Build reads the other former-report fields without mutating them. Factor
    dictionaries and the retained risk warnings (which may enter new output)
    must be independent of the caller's parsed compact report.
    """
    if 'rows' not in previous:
        return dict(previous)
    rows={}
    for code,row in previous['rows'].items():
        expanded=dict(row,parts={
            area:{key:{'points':part[0],'available':part[1],'asof':part[2]}
                  for key,part in parts.items()}
            for area,parts in row['parts'].items()})
        if 'risk_warnings' in expanded:
            expanded['risk_warnings']=deepcopy(expanded['risk_warnings'])
        rows[code]=expanded
    return dict(previous,rows=rows)


def build(market,catalog,ledger,history,money_source,personal,industry=None,
          annual_book=None,reported_eps_source=None,previous=None,
          revenue_2022_source=None,revenue_2023_comparative=None,
          revenue_2024_comparative=None,operating_comparative_source=None,
          eps_basis_source=None,eps_prior_research=None,cashflow_source=None,
          current_source_hashes=None,original_revenue_source=None,reviewed_margin_source=None,
          reviewed_revenue_source=None,reviewed_fcf_source=None,reviewed_eps_source=None,
          regular_close_source=None, noncalendar_source=None):
    day=catalog['date']
    if (market['date']!=day or ledger['market_asof']!=day or ledger.get('missing_is_not_zero') is not True
        or ledger.get('investment_score_certified') is not False or history.get('asof',day)>day):raise ValueError('unaligned_operational_sources')
    stocks={r['code']:r for r in market['stocks']}
    short_periods=reviewed_short_periods(history,annual_book,day)
    recovered_annual_flows=full_year_parts(catalog,history,annual_book,cashflow_source,short_periods)
    noncalendar=noncalendar_parts(catalog,history,annual_book,noncalendar_source,short_periods=short_periods,
        operating_source=operating_comparative_source,reviewed_margin=reviewed_margin_source)
    regular_closes=regular_close_rows(regular_close_source,catalog)
    money=usable_records(money_source,catalog)
    money_components=usable_component_records(money_source,catalog)
    raw_eps=verified_reported_eps(catalog,annual_book,reported_eps_source,history,
                                  cashflow_source,reviewed_eps_source)
    from v3_verified_eps_basis import admit
    audited_eps,eps_basis_summary=admit(catalog,annual_book,reported_eps_source,history,
        cashflow_source,eps_prior_research,eps_basis_source)
    for code,entry in audited_eps.items():raw_eps.setdefault(code,entry)
    revenue_parts,revenue_summary=revenue_growth_evidence(
        history,catalog,revenue_2022_source,revenue_2023_comparative,
        revenue_2024_comparative,short_period_codes=short_periods)
    operating_parts,operating_summary=(
        comparative_margin_parts(catalog,history,operating_comparative_source,
                                 reviewed=reviewed_margin_source)
        if operating_comparative_source is not None or reviewed_margin_source is not None
        else ({},{'provider_calls':0,'verified_2025_comparative_margin_issuers':0,
                  'investment_score_certified':False}))
    fcf_parts = comparative_fcf_parts(catalog, history, cashflow_source, reviewed_fcf_source)
    added_revenue, added_margin, added_sales, recovered_codes = {}, {}, {}, set()
    if (original_revenue_source is not None or reviewed_revenue_source is not None) and history.get('asof') == day:
        augmented, recovered_codes = original_revenue_overlay(
            catalog, history, original_revenue_source, reviewed=reviewed_revenue_source)
        if recovered_codes:
            # Resolve comparative receipts against the original archive above.
            # Exact original revenues can independently complete the same formulas.
            added_revenue,_ = revenue_growth_evidence(augmented,catalog,short_period_codes=short_periods)
            added_margin,_ = comparative_margin_parts(catalog,augmented)
            added_sales = sales_parts(catalog,augmented)
    old,_=legacy_build(market,catalog,ledger,valuation_overrides=personal.get('valuation_overrides'))
    legacy={r['code']:r for r in old};rows={}
    previous=previous if previous and previous.get('version') in COMPATIBLE_PREVIOUS and previous.get('asof','9999')<=day else {}
    prior_version=(previous.get('prior_operational_version') if previous.get('version')==VERSION
                   else previous.get('version'))
    if previous.get('format')=='compact-parts-v1':
        previous=expand_compact_previous(previous)
    for member in catalog['rows']:
        code=member['code'];saved=ledger['rows'].get(code);stock=stocks.get(code)
        if not saved or any(saved.get(k)!=member.get(k) for k in ('code','name','market')):
            raise ValueError('operational_issuer_identity_mismatch')
        sector=(industry or {}).get('records',{}).get(code,{})
        sector_code=sector.get('industry_code')
        sector_valid=(sector.get('status')=='observed' and sector.get('origin')=='OpenDART_company_json'
            and sector.get('market')==member['market'] and sector.get('checked_on','9999')<=day
            and isinstance(sector_code,str) and sector_code.isdigit() and len(sector_code)>=2)
        financial_sector=sector_code[:2] in ('64','65','66') if sector_valid else None
        short_period=short_periods.get(code)
        parts,risk=score_issuer(stock,saved,day=day,money=money.get(code),financial_sector=financial_sector,
            money_components=money_components.get(code),
            eps=personal.get('valuation_overrides',{}).get(code),reported_eps=raw_eps.get(code),
            annual=history.get('records',{}).get(code),annual_flows_comparable=short_period is None)
        independent_earnings_yield = parts['valuation']['per_eps_quality_growth']
        close_receipt=regular_closes.get(code)
        close_candidates={}
        if close_receipt:
            rsi=close_receipt['daily_rsi']
            if rsi is not None:
                close_candidates['technical','daily_rsi']={'points':1.2 if rsi['rsi30_cross_recent'] or
                    rsi['rsi_bullish_divergence_recent'] else 0,'available':1.2,'asof':day}
            turn=close_receipt['daily_ma_turn']
            if turn is not None:
                old_slope=stock.get('v3_ma_slope_transition') if stock else None
                old_parts=(old_slope['parts']['daily'] or {}) if old_slope and valid_ma_slope(old_slope,day) else {}
                combined={**old_parts,**{period:value for period,value in turn.items() if value is not None}}
                measured={period:value for period,value in combined.items() if value is not None}
                close_candidates['momentum','daily_ma_slope_turn']={
                    'points':round(sum(measured.values()),6),
                    'available':sum(MA_SLOPE_WEIGHTS['daily'][period] for period in measured),'asof':day}
            cross=close_receipt.get('daily_ma240_cross')
            if cross is not None:
                close_candidates['technical','ma20_ma60_cross_near_ma240']={
                    'points':MA240_CROSS_MAX if cross['qualified'] else 0,
                    'available':MA240_CROSS_MAX,'asof':day}
            weekly=close_receipt.get('weekly')
            if weekly is not None:
                old_slope=stock.get('v3_ma_slope_transition') if stock else None
                checked=old_slope and valid_ma_slope(old_slope,day) and old_slope['weekly_asof']==weekly['asof']
                old_parts=(old_slope['parts']['weekly'] or {}) if checked else {}
                official_weekly_periods={period:value for period,value in weekly['ma_turn'].items()
                                         if value is not None}
                measured={**{period:value for period,value in old_parts.items() if value is not None},
                          **official_weekly_periods}
                candidate={'points':round(sum(measured.values()),6),
                           'available':sum(MA_SLOPE_WEIGHTS['weekly'][period] for period in measured),
                           'asof':weekly['asof']}
                current=parts['momentum']['weekly_ma_slope_turn']
                if current is None or (candidate['asof']>=current['asof']
                                       and candidate['available']+1e-6>=current['available']):
                    close_candidates['momentum','weekly_ma_slope_turn']=candidate
                weekly_rsi=weekly['rsi']
                if weekly_rsi is not None:
                    rsi_weight=SPECS['technical']['weekly_rsi']
                    close_candidates['technical','weekly_rsi']={'points':rsi_weight if
                        weekly_rsi['rsi30_cross_recent'] or weekly_rsi['rsi_bullish_divergence_recent'] else 0,
                        'available':rsi_weight,'asof':weekly['asof']}
                position=_weekly_trend(weekly)
                if position is not None:
                    close_candidates['technical','long_ma_position']={
                        'points':position*.6,'available':SPECS['technical']['long_ma_position'],
                        'asof':weekly['asof']}
            for (area,key),part in close_candidates.items():
                parts[area][key]=part
        if code in revenue_parts:
            parts['financial']['revenue_growth']=revenue_parts[code]
        # Source-only enhancement. Never overwrite an already observed
        # operating-margin factor or interpolate a missing annual amount.
        if (code in operating_parts and
            parts['financial'].get('operating_growth_margin') is None):
            parts['financial']['operating_growth_margin']=operating_parts[code]
        if code in fcf_parts and parts['financial']['cashflow_fcf_persistence'] is None:
            parts['financial']['cashflow_fcf_persistence'] = fcf_parts[code]
        if code in recovered_codes:
            for area,key,recovered in (
                ('financial','revenue_growth',added_revenue),
                ('financial','operating_growth_margin',added_margin),
                ('valuation','sales_to_cap',added_sales)):
                if parts[area][key] is None and code in recovered:
                    parts[area][key]=recovered[code]
        prior=previous.get('rows',{}).get(code)
        if (prior and prior['market']==member['market'] and
            (prior['name']==member['name'] or unchanged_fiscal_identity(
                code,member,prior,day,previous,current_source_hashes,annual_book,history))):
            for area in parts:
                for key,p in parts[area].items():
                    # OBV is a dated price-volume signal. A missing current
                    # observation is unavailable (not zero and not a previous
                    # session's score). Preserve past observations in archived
                    # publications, not in this day's factor or denominator.
                    if area=='volume' and key=='obv_price_divergence':
                        continue
                    older=prior.get('parts',{}).get(area,{}).get(key)
                    if [area,key] in prior.get('noncalendar_annual_source',{}).get('parts',[]):
                        continue  # re-admit only against current receipt and fiscal proof
                    if (older and finite(older.get('points')) and finite(older.get('available'))
                        and 0<=older['points']<=older['available']<=SPECS[area][key]+1e-6
                        and older['asof']<=day and (p is None or older['asof']>p['asof']
                             or (((area=='volume' and key in COMPONENT_MAX)
                                  or (area=='valuation' and key=='per_eps_quality_growth')
                                  or (area=='momentum' and key in
                                      ('existing_momentum','daily_ma_slope_turn','weekly_ma_slope_turn')))
                                 and older['available']>p['available']+1e-6))
                        # A recent 1/3 earnings-yield receipt must not hide
                        # older but separately verified 2/3 reported EPS.
                        and (p is None or key!='per_eps_quality_growth'
                             or older['available']+1e-6>=p['available'])):
                        parts[area][key]=older
        # Retained score parts identify their observation day, not a filing.
        # Apply the receipt review after all fallback and retention paths.
        if short_period is not None:
            for key in MULTI_PERIOD_FINANCIAL_FACTORS:
                parts['financial'][key] = None
            if short_period['latest_annual_period']:
                for key in ('per_eps_quality_growth', 'fcf_yield', 'sales_to_cap'):
                    parts['valuation'][key] = None
            else:
                # Only the stand-alone earnings yield is independent of the
                # historical stub. An older blended EPS factor cannot replace it.
                parts['valuation']['per_eps_quality_growth'] = independent_earnings_yield
        full_year = recovered_annual_flows.get(code)
        if full_year is not None:
            for area, recovered in full_year[0].items():
                parts[area].update(recovered)
        if short_period is None and prior and risk['status']=='unknown' and prior.get('risk_status')=='partial':
            risk['deduction']=prior['risk_deduction'];risk['status']='partial'
            risk['warnings']=prior.get('risk_warnings',[])
        # Receipt-linked fiscal evidence must not survive a changed receipt
        # through generic score retention. Only missing parts are recovered.
        recovered_noncalendar=noncalendar.get(code)
        used_noncalendar=[]
        if recovered_noncalendar:
            extra,proof,leverage=recovered_noncalendar
            for area,ps in extra.items():
                for key,part in ps.items():
                    if parts[area][key] is None:
                        parts[area][key]=part
                        used_noncalendar.append([area,key])
            if ['financial','balance_sheet_strength'] in used_noncalendar and financial_sector is False and leverage is not None:
                # Preserve existing risk deductions; same original equity/assets guard.
                observed_risk=round(5*smooth((.22-(1-leverage/100))/.22),4)
                risk['deduction']=max(risk['deduction'],observed_risk)
                risk['status']='partial'
        areas={a:{'points':round(sum(p['points'] for p in ps.values() if p),6),
                  'available':round(sum(p['available'] for p in ps.values() if p),6)} for a,ps in parts.items()}
        available=round(sum(v['available'] for v in areas.values()),6)
        base=round(sum(v['points'] for v in areas.values()),6) if available else None
        adj=profile(stock,base)
        score=rounded(max(0,min(100,base-adj['capital_deduction']-risk['deduction']))) if base is not None else None
        previous_score=(prior.get('prior_operational_score') if previous.get('version')==VERSION
                        else prior.get('score')) if prior else None
        previous_rank=(prior.get('prior_operational_rank') if previous.get('version')==VERSION
                       else prior.get('rank')) if prior else None
        rows[code]={'name':member['name'],'market':member['market'],'score':score,'base':base,
            'available':available,'capital_deduction':adj['capital_deduction'],'stop_adjustment':adj['stop_adjustment'],
            'missing_adjustment_sources':adj['missing_adjustment_sources'],
            'risk_asof':history.get('asof') if history.get('records',{}).get(code) else (prior or {}).get('risk_asof'),
            'risk_deduction':risk['deduction'],'risk_status':risk['status'],'risk_warnings':risk['warnings'],
            'asof':max((p['asof'] for ps in parts.values() for p in ps.values() if p),default=day),
            'oldest_asof':min((p['asof'] for ps in parts.values() for p in ps.values() if p),default=None),
            'legacy_score':legacy[code]['adjusted_score'],'legacy_rank':legacy[code]['personal_rank'],
            'prior_operational_score':previous_score,'prior_operational_rank':previous_rank,
            'parts':parts,'areas':areas,'rank':None}
        if used_noncalendar:
            rows[code]['noncalendar_annual_source']=dict(recovered_noncalendar[1],parts=used_noncalendar)
        if short_period is not None:
            rows[code]['annual_period_review'] = short_period
        if full_year is not None:
            rows[code]['annual_flow_source'] = full_year[1]
        if close_candidates:
            used=[key for (area,key),candidate in close_candidates.items() if candidate==parts[area][key]]
            if used:
                rows[code]['regular_close_recomputed_parts']=used
                rows[code]['regular_close_continuous_sessions']=close_receipt['continuous_sessions']
                rows[code]['regular_close_ma_periods']=[period for period,value in
                    (close_receipt['daily_ma_turn'] or {}).items() if value is not None]
                if {'weekly_ma_slope_turn','weekly_rsi','long_ma_position'}.intersection(used):
                    rows[code]['regular_close_weekly_asof']=weekly['asof']
                    rows[code]['regular_close_continuous_weeks']=weekly['continuous_weeks']
                    if 'weekly_ma_slope_turn' in used:
                        rows[code]['regular_close_weekly_ma_periods']=list(official_weekly_periods)
    eligible=sorted((k for k,r in rows.items() if r['score'] is not None),
        key=lambda k:(-rows[k]['score'],-rows[k]['available'],k))
    for rank,k in enumerate(eligible,1):rows[k]['rank']=rank
    return {'version':VERSION,'asof':day,'budgets':BUDGET,'status':'provisional_operational',
        'prior_operational_version':prior_version,
        'session_scope':session_scope(day),
        'investment_score_certified':False,'performance_validated':False,'provider_calls':0,
        'missing_is_not_zero':True,'unobserved_weight_not_normalized':True,'listed_total':len(rows),
        'risk_scope':'observed_lower_bound_not_complete_solvency_review',
        'revenue_growth_source_summary':revenue_summary,
        'operating_margin_source_summary':operating_summary,
        'eps_basis_source_summary':eps_basis_summary,
        'noncalendar_source_summary':{'admitted_issuers':len(noncalendar), 'applied_issuers':sum(bool(r.get('noncalendar_annual_source')) for r in rows.values()),'applied_parts':sum(len(r.get('noncalendar_annual_source',{}).get('parts',[])) for r in rows.values())},
        'regular_close_source_summary':{
            'asof':day,'admitted_issuers':len(regular_closes),
            'daily_rsi_recomputed':sum('daily_rsi' in r.get('regular_close_recomputed_parts',[]) for r in rows.values()),
            'daily_ma_turn_recomputed':sum('daily_ma_slope_turn' in r.get('regular_close_recomputed_parts',[]) for r in rows.values()),
            'daily_ma240_cross_recomputed':sum('ma20_ma60_cross_near_ma240' in
                r.get('regular_close_recomputed_parts',[]) for r in rows.values()),
            **{f'weekly_ma{period}_turn_recomputed':sum(period in r.get('regular_close_weekly_ma_periods',[])
                for r in rows.values()) for period in MA_SLOPE_WEIGHTS['weekly']},
            'weekly_rsi_recomputed':sum('weekly_rsi' in r.get('regular_close_recomputed_parts',[])
                for r in rows.values()),
            'weekly_ma120_position_recomputed':sum('long_ma_position' in r.get('regular_close_recomputed_parts',[])
                for r in rows.values())},
        'pending':['거래 세부구조: 기간 미충족 또는 부호 근거 부족 시 종목별 미관측',
                   '독립 돌파확인: 가격 경로 부족 종목 미관측',
                   'MA 전환: 가격 이력 부족 종목 미관측',
                   '공식 보고 EPS: 주식수 변동·기업행위 독립 보정은 미검증',
                   '부채상환·현금흐름 위험 검증'],
        'rows':rows}


def can_hold_previous_during_temporal_lag(market,catalog,ledger,history,previous):
    """Keep an already published dated ranking while upstream files catch up.

    This must never authorize mixing different trading days in a new score,
    or bypass tampered/malformed source flags. No report is rewritten on hold.
    """
    if (ledger.get('missing_is_not_zero') is not True or
        ledger.get('investment_score_certified') is not False):
        return False
    day=catalog['date']
    mismatch=(market['date']!=day or ledger['market_asof']!=day or
              history.get('asof',day)>day)
    if not mismatch and history.get('asof', day) < day:
        from v3_dart_source_day_preflight import check
        mismatch = not check(market, catalog, history, kind='major')['ready']
    return (mismatch and isinstance(previous,dict) and
        previous.get('version') in COMPATIBLE_PREVIOUS and
        previous.get('format')=='compact-parts-v1' and
        previous.get('investment_score_certified') is False and
        previous.get('missing_is_not_zero') is True and
        previous.get('status')=='provisional_operational' and
        isinstance(previous.get('rows'),dict) and
        len(previous['rows'])==previous.get('listed_total') and
        previous.get('asof','9999')<=max(day,market['date']))


def to_csv(report):
    out=StringIO(newline='');w=csv.writer(out,lineterminator='\n')
    liquidity=report.get('liquidity_adjustment')
    w.writerow(['운영순위','종목코드','종목명','시장','모델버전','잠정운영점수','관측합계','확보배점','기준일','가장오래된기준일',
        '시총감점','손절보정_미적용','재무위험감점','재무위험상태','기존점수','기존순위','직전운영모델점수','직전운영모델순위']+
        [a+'_'+k for a in BUDGET for k in ('점수','확보배점')]+
        (['거래대금가감점','거래대금상태','가감점전운영점수','가감점전운영순위','거래대금원천'] if liquidity else []))
    for code,r in sorted(report['rows'].items(),key=lambda x:x[1]['rank'] or 100000):
        w.writerow([r['rank'],code,r['name'],r['market'],VERSION,r['score'],r['base'],r['available'],r['asof'],r['oldest_asof'],
            r['capital_deduction'],r['stop_adjustment'],r['risk_deduction'],r['risk_status'],r['legacy_score'],r['legacy_rank'],
            r['prior_operational_score'],r['prior_operational_rank']]+
            [r['areas'][a][k] for a in BUDGET for k in ('points','available')]+
            ([r['liquidity_points'],r['liquidity_status'],r['baseline_operational_score'],r['baseline_operational_rank'],liquidity['source']] if liquidity else []))
    return out.getvalue()


def coverage_summary(report, source_digest):
    """Small public R1d observation meter; not a performance or source audit."""
    rows=list(report['rows'].values())
    return {'status':'provisional_operational',
        'source_digest':source_digest,'listed_total':report['listed_total'],
        'ranked_count':sum(r['rank'] is not None for r in rows),
        'available_100_count':sum(r['available']>=100 for r in rows),
        'available_95_count':sum(r['available']>=95 for r in rows),
        'available_90_count':sum(r['available']>=90 for r in rows),
        'budgets':BUDGET,'provider_calls':0,
        'missing_is_not_zero':True,'investment_score_certified':False,
        'performance_validated':False}


def read_hashed_json(path):
    """Parse and fingerprint the same source bytes; do not reopen the file."""
    raw = path.read_bytes()
    return json.loads(raw.decode('utf-8')), sha256(raw).hexdigest()


def compact_report(report):
    """Build the publish-only representation without a whole-report JSON roundtrip."""
    compact = dict(report)
    compact['format'] = 'compact-parts-v1'
    compact['rows'] = {
        code: dict(row, parts={
            area: {key: [part['points'], part['available'], part['asof']]
                   for key, part in parts.items() if part}
            for area, parts in row['parts'].items()
        })
        for code, row in report['rows'].items()
    }
    return compact


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--docs',type=Path,default=Path('docs'));args=parser.parse_args()
    root=args.docs
    def read(name):return json.loads((root/name).read_text())
    captured_hashes={}
    def read_source(name):
        value, captured_hashes[name] = read_hashed_json(root/name)
        return value
    names=['data.json','v22-market-catalog.json','v3-issuer-last-observed-factors.json','v3-dart-bulk-history.json',
        'v3-actual-money-participation.json','v3-personal-adjusted-score-summary.json','v3-dart-industry-classification.json',
        'v3-dart-book-reference.json','v3-dart-reported-eps.json']
    inputs=[read_source(n) for n in names]
    revenue_2022_file='v3-dart-revenue-2022-supplement.json'
    revenue_2022_source=read_source(revenue_2022_file) if (root/revenue_2022_file).exists() else None
    comparative_file='v3-dart-revenue-2023-comparative.json'
    comparative_source=read_source(comparative_file) if (root/comparative_file).exists() else None
    comparative_2024_file='v3-dart-revenue-2024-comparative.json'
    comparative_2024_source=(read_source(comparative_2024_file)
        if (root/comparative_2024_file).exists() else None)
    operating_file='v3-dart-operating-income-2025-comparative.json'
    operating_source=read_source(operating_file) if (root/operating_file).exists() else None
    original_source=read_source(ORIGINAL_REVENUE_OUTPUT) if (root/ORIGINAL_REVENUE_OUTPUT).exists() else None
    basis_files={'eps_basis_source':'v3-eps-basis-audit.json',
        'eps_prior_research':'v3-eps-prior-original-receipt-research.json',
        'cashflow_source':'v3-dart-cashflow-reference.json',
        'reviewed_margin_source':'v3-dart-reviewed-operating-margin.json',
        'reviewed_revenue_source':'v3-dart-reviewed-original-revenue.json',
        'reviewed_fcf_source':REVIEWED_FCF_OUTPUT,
        'reviewed_eps_source':REVIEWED_EPS_OUTPUT,
        'regular_close_source':'v3-regular-close-indicators.json',
        'noncalendar_source':NONCALENDAR_OUTPUT}
    basis_inputs={key:read_source(name) if (root/name).exists() else None for key,name in basis_files.items()}
    previous=read(OUTPUT) if (root/OUTPUT).exists() else None
    if can_hold_previous_during_temporal_lag(inputs[0],inputs[1],inputs[2],inputs[3],previous):
        print(json.dumps({'status':'waiting_for_aligned_daily_sources',
            'previous_operational_score_preserved':True,
            'previous_score_asof':previous['asof'],'provider_calls':0}))
        return
    source_hashes={n:captured_hashes[n] for n in names}
    report=build(*inputs,previous=previous,revenue_2022_source=revenue_2022_source,
                 revenue_2023_comparative=comparative_source,
                 revenue_2024_comparative=comparative_2024_source,
                 operating_comparative_source=operating_source,
                 original_revenue_source=original_source,
                 current_source_hashes=source_hashes,**basis_inputs)
    from v3_liquidity_operational import FILE as LIQUIDITY_FILE, apply_points
    liquidity_ledger=read_source(LIQUIDITY_FILE) if (root/LIQUIDITY_FILE).exists() else None
    if apply_points(report,liquidity_ledger):
        source_hashes[LIQUIDITY_FILE]=captured_hashes[LIQUIDITY_FILE]
    report['source_hashes']=source_hashes
    if revenue_2022_source is not None:
        report['source_hashes'][revenue_2022_file]=captured_hashes[revenue_2022_file]
    if comparative_source is not None:
        report['source_hashes'][comparative_file]=captured_hashes[comparative_file]
    if comparative_2024_source is not None:
        report['source_hashes'][comparative_2024_file]=captured_hashes[comparative_2024_file]
    if operating_source is not None:
        report['source_hashes'][operating_file]=captured_hashes[operating_file]
    if original_source is not None:
        report['source_hashes'][ORIGINAL_REVENUE_OUTPUT]=captured_hashes[ORIGINAL_REVENUE_OUTPUT]
    for key,name in basis_files.items():
        if basis_inputs[key] is not None:report['source_hashes'][name]=captured_hashes[name]
    report['implementation_sha256']=sha256(Path(__file__).read_bytes()).hexdigest()
    report['implementation_dependency_sha256']={name:sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
        for name in ('v3_revenue_growth_evidence.py','v3_dart_bulk_history.py',
                     'v3_dart_revenue_2022.py','v3_dart_revenue_2023_comparative.py',
                     'v3_dart_revenue_2024_comparative.py',
                     'v3_dart_operating_income_comparative.py',
                     'v3_verified_eps_basis.py','v3_eps_basis_audit.py','v3_dart_reported_eps.py',
                     'v3_volume_participation.py','v3_regular_close_indicators.py','v3_regular_close_contract.py',
                     'v3_dart_eps_prior_receipt_probe.py','v3_ma_slope_transition.py',
                     'v3_path_provisional_factors.py','v3_unscored_path_observations.py',
                     'v3_dart_original_revenue_recovery.py',
                     'v3_dart_reviewed_fcf_comparative.py','v3_dart_cashflow_factor_preview.py',
                     'v3_reviewed_annual_flows.py','v3_noncalendar_annual_parts.py',
                     'v3_dart_reviewed_ordinary_eps.py','session_policy.py','v3_aftermarket_cutoff.py',
                     'v3_liquidity_operational.py','v3_liquidity_saved_reference.py','v3_liquidity_overlay.py')}
    report['factor_state_sha256']=sha256(json.dumps(
        {code:row['parts'] for code,row in report['rows'].items()},
        sort_keys=True,separators=(',',':')).encode()).hexdigest()
    digest=sha256(json.dumps([VERSION,report['implementation_sha256'],report['source_hashes'],
        report['implementation_dependency_sha256'],report['factor_state_sha256']],sort_keys=True).encode()).hexdigest()
    report['source_digest']=digest
    compact=compact_report(report)
    payload=json.dumps(compact,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n'
    (root/OUTPUT).write_text(payload)
    (root/'v3-operational-research-scores.csv').write_text(to_csv(report),encoding='utf-8-sig')
    common=[(k,r) for k,r in report['rows'].items() if r['rank'] is not None and r['legacy_rank'] is not None]
    new=sorted(common,key=lambda x:x[1]['rank']);old=sorted(common,key=lambda x:x[1]['legacy_rank'])
    comparison={'asof':report['asof'],'version':VERSION,'same_input_common_issuers':len(common),
        'session_scope':report['session_scope'],
        'performance_validated':False,'top':{str(n):{'overlap':len({k for k,_ in new[:n]} & {k for k,_ in old[:n]}),
        'new_kospi':sum(r['market']=='KOSPI' for _,r in new[:n]),'old_kospi':sum(r['market']=='KOSPI' for _,r in old[:n])}
        for n in (50,100,200)},
        'operational_coverage':coverage_summary(report,digest)}
    prior=[(k,r) for k,r in report['rows'].items() if r['rank'] and r['prior_operational_rank']]
    if prior:
        comparison['prior_operational_version']=report['prior_operational_version']
        comparison['same_input_prior_ranked_issuers']=len(prior)
        prior_new=sorted(prior,key=lambda x:x[1]['rank'])
        prior_old=sorted(prior,key=lambda x:x[1]['prior_operational_rank'])
        comparison['prior_top_overlap']={str(n):len(
            {k for k,_ in prior_new[:n]} & {k for k,_ in prior_old[:n]})
            for n in (50,100,200)}
    (root/'v3-operational-research-comparison.json').write_text(json.dumps(comparison,ensure_ascii=False,indent=2)+'\n')
    archive=root/'score-history'/VERSION;archive.mkdir(parents=True,exist_ok=True)
    snapshot={'version':VERSION,'asof':report['asof'],'source_digest':digest,'rows':{
        k:[r['name'],r['market'],r['score'],r['available'],r['legacy_score'],r['risk_deduction']] for k,r in report['rows'].items()}}
    (archive/(report['asof']+'-'+digest[:12]+'.json')).write_text(json.dumps(snapshot,ensure_ascii=False,separators=(',',':'))+'\n')
    print(json.dumps({'version':VERSION,'listed':report['listed_total'],'ranked':sum(r['rank'] is not None for r in report['rows'].values()),'provider_calls':0}))


if __name__=='__main__':main()
