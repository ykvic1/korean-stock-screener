"""Receipt-bound annual parent-equity supplement, separate from the DART book.

Only exact IFRS consolidated BS parent equity or total equity less EXPLICIT
non-controlling interests is admitted. This derived annual reference is neither official KRX PBR nor PIT
certification; original OpenDART rows never enter the public repository.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import date
import json
import os
from pathlib import Path
import re

import v3_dart_cashflow_enrichment as cf
import v3_dart_parent_equity_pilot as pilot
from v3_dart_bulk_history import _mapping, _valid_receipt, verified_company_mapping_cache, write_json

SCHEMA='v3-same-receipt-reported-parent-equity-v1'
CONTRACT='2025_cfs_total_equity_less_explicit_nci_v1'
DIRECT_CONTRACT='2025_cfs_reported_parent_equity_v1'
ORIGINAL_CONTRACT='2025_cfs_original_parent_equity_cfo_anchor_v1'
BALANCE_SHEET_CONTRACT='2025_cfs_original_balance_sheet_explicit_nci_v1'
EQUITY_STATEMENT_CONTRACT='2025_cfs_original_reported_parent_equity_v1'
BALANCE_ANCHORED_CONTRACTS=(BALANCE_SHEET_CONTRACT,EQUITY_STATEMENT_CONTRACT)
MAX_CAPTURE=12
MAX_RECORDS=6000
REVIEW_FILE='v3-dart-parent-equity-reviews.json'
REVIEW_SCHEMA='v3-parent-equity-source-reviews-v1'
REVIEW_READER='standard_bs_owner_or_explicit_nci_v1'
REVIEW_REASONS=frozenset(('verified_reported_parent_equity','no_annual_statement',
    'total_equity_anchor_missing_or_conflicting','neither_owner_nor_explicit_nci','unusable_parent_equity',
    'official_corp_mapping_missing','source_identity_or_receipt_rejected','source_statement_value_rejected',
    'source_statement_conflict','original_unavailable','original_parent_equity_not_observed',
    'original_equity_conflict','original_not_usable'))


class ParentEquityRecoveryError(ValueError):pass


def priority_ready(report, comparison, catalog, book, cash):
    """Defer a bounded close rollover; never collect against old priorities."""
    from v3_dart_rolling_book_reference import SCHEMA as BOOK_SCHEMA
    if (pilot.r1d_public_reconciles(report, comparison, catalog) is None
        or book.get('schema') != BOOK_SCHEMA
        or book.get('historical_point_in_time_verified') is not False
        or book.get('official_exchange_pbr_verified') is not False
        or cash.get('schema') != cf.SCHEMA
        or cash.get('historical_PIT_certified') is not False
        or cash.get('raw_dart_rows_published') is not False):
        raise ParentEquityRecoveryError('untrusted_parent_equity_priority')
    try:
        today = date.fromisoformat(catalog['date'])
        days = [date.fromisoformat(x['asof']) for x in (report, book, cash)]
        if (today.isoformat() != catalog['date'] or any(
            d.isoformat() != x['asof'] or d.year != today.year or
            not 0 <= (today-d).days <= 10
            for d, x in zip(days, (report, book, cash)))):
            raise ValueError()
    except (KeyError, TypeError, ValueError):
        raise ParentEquityRecoveryError('invalid_parent_equity_priority_date') from None
    return all(day == today for day in days)


def _annuals(book):
    records=book.get('records')
    if type(records) is not list or len(records)>6000:
        raise ParentEquityRecoveryError('untrusted_parent_equity_book')
    found={}
    for row in records:
        if type(row) is not dict or row.get('code') in found:
            raise ParentEquityRecoveryError('duplicate_parent_equity_book_issuer')
        found[row['code']]=row.get('annual')
    return found


def _original_statement_url(url, receipt):
    return type(url) is str and re.fullmatch(
        rf'https://dart\.fss\.or\.kr/report/viewer\.do\?rcpNo={receipt}'
        r'&dcmNo=\d+&eleId=\d+&offset=\d+&length=[1-9]\d*&dtd=dart4\.xsd',url
    ) is not None


def active_proofs(saved,catalog,book,cash):
    """Validate saved proofs and return only those for the active annual filings."""
    if (type(saved) is not dict or saved.get('schema')!=SCHEMA
        or saved.get('investment_score_certified') is not False
        or saved.get('historical_PIT_certified') is not False
        or saved.get('raw_provider_rows_published') is not False
        or type(saved.get('records')) is not dict or len(saved['records'])>MAX_RECORDS):
        raise ParentEquityRecoveryError('untrusted_parent_equity_supplement')
    day=saved.get('observed_on')
    try:
        if not isinstance(day,str) or date.fromisoformat(day)>date.fromisoformat(catalog['date']):
            raise ValueError()
    except (ValueError,TypeError):
        raise ParentEquityRecoveryError('invalid_parent_equity_observed_day') from None
    book_rows=_annuals(book)
    members={r['code'] for r in catalog['rows']}
    verified={}
    for code,proof in saved['records'].items():
        if type(proof) is not dict:
            raise ParentEquityRecoveryError('invalid_parent_equity_proof')
        contract=proof.get('contract')
        fields={'contract','receipt_id','year','scope','equity_anchor_krw',
                'explicit_nci_krw','owners_equity_krw','provider_sha256','observed_on','digest'}
        if contract in BALANCE_ANCHORED_CONTRACTS:
            fields.update(('source_url','assets_reported_krw','liabilities_anchor_krw'))
            if contract==EQUITY_STATEMENT_CONTRACT:
                fields.update(('balance_sheet_url','balance_sheet_sha256'))
        else:
            fields.add('cfo_anchor_krw')
            if contract==ORIGINAL_CONTRACT:
                fields.add('original_xbrl')
        if (type(code) is not str or not pilot.CODE.fullmatch(code) or code not in members
            or set(proof)!=fields):
            raise ParentEquityRecoveryError('invalid_parent_equity_proof')
        try:
            proof_date=date.fromisoformat(proof['observed_on'])
            if not date.fromisoformat(day)<=proof_date<=date.fromisoformat(catalog['date']):
                raise ValueError()
        except (ValueError,TypeError):
            raise ParentEquityRecoveryError('invalid_parent_equity_proof_date') from None
        annual=book_rows.get(code)
        total=proof['equity_anchor_krw'];nci=proof['explicit_nci_krw'];owner=proof['owners_equity_krw']
        receipt=proof['receipt_id']
        if (type(annual) is not dict or annual.get('year')!=2025
            or annual.get('fs_div')!='CFS' or annual.get('currency')!='KRW'):
            raise ParentEquityRecoveryError('untrusted_parent_equity_recovery')
        current_receipt=annual.get('receipt_id')
        superseded=(_valid_receipt(receipt,2025,proof_date)
                    and _valid_receipt(current_receipt,2025,date.fromisoformat(catalog['date']))
                    and current_receipt[:8]>receipt[:8])
        values=annual.get('values',{})
        if (contract not in (CONTRACT,DIRECT_CONTRACT,ORIGINAL_CONTRACT,*BALANCE_ANCHORED_CONTRACTS)
            or proof['year']!=2025 or proof['scope']!='CFS'
            or type(total) is not int
            or (not superseded and
                (receipt!=current_receipt or values.get('owners_equity') is not None
                 or (total!=values.get('equity')
                     and not (contract==EQUITY_STATEMENT_CONTRACT and values.get('equity') is None))))
            or type(owner) is not int or not 0<owner<=10**18
            or (contract in (CONTRACT,BALANCE_SHEET_CONTRACT) and
                (type(nci) is not int or abs(nci)>10**18 or total-nci!=owner))
            or (contract==DIRECT_CONTRACT and nci is not None)
            or (contract==EQUITY_STATEMENT_CONTRACT and
                ((nci is None and owner!=total)
                 or (nci is not None and (type(nci) is not int or abs(nci)>10**18 or total-nci!=owner))))
            or type(proof['provider_sha256']) is not str
            or not re.fullmatch('[a-f0-9]{64}',proof['provider_sha256'])
            or proof['digest']!=cf.fingerprint({k:v for k,v in proof.items() if k!='digest'})):
            raise ParentEquityRecoveryError('untrusted_parent_equity_recovery')
        if contract in BALANCE_ANCHORED_CONTRACTS:
            liabilities=proof['liabilities_anchor_krw']
            assets=proof['assets_reported_krw']
            receipt=proof['receipt_id']
            url=proof['source_url']
            if (not _valid_receipt(receipt,2025,date.fromisoformat(proof['observed_on']))
                or not _original_statement_url(url,receipt)
                or type(liabilities) is not int
                or (not superseded and liabilities!=values.get('liabilities'))
                or type(assets) is not int or not 0<=liabilities<assets<=10**18
                or assets!=liabilities+total):
                raise ParentEquityRecoveryError('untrusted_original_balance_sheet_proof')
            if contract==EQUITY_STATEMENT_CONTRACT:
                balance_url=proof['balance_sheet_url']
                balance_digest=proof['balance_sheet_sha256']
                if (not _original_statement_url(balance_url,receipt)
                    or balance_url==url or type(balance_digest) is not str
                    or not re.fullmatch('[a-f0-9]{64}',balance_digest)
                    or balance_digest==proof['provider_sha256']):
                    raise ParentEquityRecoveryError('untrusted_original_equity_statement_proof')
        else:
            anchor=cash.get('records',{}).get(code,{}).get('years',{}).get('2025',{})
            if (type(proof['cfo_anchor_krw']) is not int or
                (not superseded and (anchor.get('major_annual_receipt_matched') is not True
                 or anchor.get('annual_receipt_id')!=receipt or anchor.get('scope')!='CFS'
                 or proof['cfo_anchor_krw']!=anchor.get('operating_cashflow_krw')))):
                raise ParentEquityRecoveryError('untrusted_parent_equity_recovery')
        if contract==ORIGINAL_CONTRACT:
            original=proof['original_xbrl']
            if (type(original) is not dict or set(original)!={'archive_sha256','profile_sha256','basis'}
                or original['basis'] not in ('direct_parent_equity','parent_equity_column','total_minus_explicit_nci')
                or original['archive_sha256']!=proof['provider_sha256']
                or not re.fullmatch('[a-f0-9]{64}',str(original['profile_sha256']))
                or (nci is not None and (type(nci) is not int or abs(nci)>10**18 or total-nci!=owner))
                or (original['basis']=='total_minus_explicit_nci' and nci is None)):
                raise ParentEquityRecoveryError('untrusted_original_parent_equity_proof')
        if not superseded:
            verified[code]=proof
    return verified


def verify(saved,catalog,book,cash):
    return len(active_proofs(saved,catalog,book,cash))


def blank(day):
    return {'schema':SCHEMA,'observed_on':day,'records':{},
            'investment_score_certified':False,'historical_PIT_certified':False,
            'raw_provider_rows_published':False}


def merge(saved,code,annual,cfo,payload,*,corp,day,catalog,book,cash):
    out=deepcopy(saved)
    if code in active_proofs(out,catalog,book,cash):
        raise ParentEquityRecoveryError('duplicate_parent_equity_recovery')
    value,basis=pilot.parse(payload,corp=corp,code=code,receipt=annual['receipt_id'],
                            year=2025,scope='CFS',expected_equity=annual['values']['equity'])
    if value is None:
        return out,basis
    total=int(annual['values']['equity'])
    direct=basis=='same_receipt_direct_parent_equity'
    proof={'contract':DIRECT_CONTRACT if direct else CONTRACT,'receipt_id':annual['receipt_id'],'year':2025,
           'scope':'CFS','equity_anchor_krw':total,
           'explicit_nci_krw':None if direct else total-value,'owners_equity_krw':value,
           'cfo_anchor_krw':cfo,'provider_sha256':cf.fingerprint(payload),
           'observed_on':day}
    proof['digest']=cf.fingerprint(proof)
    out['records'][code]=proof
    verify(out,catalog,book,cash)
    return out,'verified_reported_parent_equity'


def overlay(book,catalog,saved,cash):
    """Replay current receipts, retaining superseded proofs in the saved archive."""
    verified=active_proofs(saved,catalog,book,cash)
    patched=deepcopy(book)
    records={row['code']:row for row in patched['records']}
    observations={row['code']:row for row in patched['observations']}
    members={row['code']:row for row in catalog['rows']}
    for code,proof in verified.items():
        annual=records[code]['annual']
        annual['values']['owners_equity']=proof['owners_equity_krw']
        cap=members[code].get('reference_market_cap_eok')
        row=observations.get(code)
        if (row is None or row.get('receipt_id')!=proof['receipt_id']
            or row.get('year')!=2025 or row.get('fs_div')!='CFS'
            or row.get('market_cap_reference_day')!=catalog['date']
            or row.get('official_exchange_pbr_verified') is not False
            or row.get('pbr_simple_annual_reference') is not None):
            raise ParentEquityRecoveryError('unmatched_parent_equity_valuation_row')
        # Verified filing equity is usable even if today's quote file has
        # no market cap. Only the market-cap-dependent PBR stays missing.
        if cap is None:
            continue
        if type(cap) not in (int,float) or not 0<cap<1e12:
            raise ParentEquityRecoveryError('missing_parent_equity_market_cap')
        pbr=round(cap*1e8/proof['owners_equity_krw'],3)
        if not 0<pbr<1000:
            raise ParentEquityRecoveryError('out_of_bounds_parent_equity_pbr')
        row['pbr_simple_annual_reference']=pbr
    return patched


def input_digest(code,annual,cash):
    anchor=cash['records'][code]['years']['2025']
    return cf.fingerprint({'reader':REVIEW_READER,'code':code,
        'annual':{k:annual.get(k) for k in ('year','fs_div','currency','receipt_id')},
        'equity':annual['values']['equity'],
        'cash':{k:anchor.get(k) for k in ('year','scope','annual_receipt_id',
            'major_annual_receipt_matched','operating_cashflow_krw')}})


def verify_reviews(reviews,catalog):
    if (type(reviews) is not dict or set(reviews)!={'schema','records'} or reviews['schema']!=REVIEW_SCHEMA
        or type(reviews['records']) is not dict or len(reviews['records'])>MAX_RECORDS):
        raise ParentEquityRecoveryError('untrusted_parent_equity_reviews')
    members={r['code'] for r in catalog['rows']}
    for code,r in reviews['records'].items():
        if (code not in members or type(r) is not dict or set(r)!={'code','input_digest','reason','provider_sha256','observed_on','digest'}
            or r['code']!=code or r['reason'] not in REVIEW_REASONS
            or any(type(r[k]) is not str or not re.fullmatch('[a-f0-9]{64}',r[k]) for k in ('input_digest','provider_sha256'))
            or r['digest']!=cf.fingerprint({k:v for k,v in r.items() if k!='digest'})):
            raise ParentEquityRecoveryError('invalid_parent_equity_review')
        try:
            if date.fromisoformat(r['observed_on']).isoformat()!=r['observed_on'] or r['observed_on']>catalog['date']:raise ValueError()
        except (ValueError,TypeError):raise ParentEquityRecoveryError('invalid_parent_equity_review_date') from None
    return len(reviews['records'])


def pending(report,comparison,catalog,book,cash,saved,reviews):
    active=active_proofs(saved,catalog,book,cash)
    verify_reviews(reviews,catalog)
    eligible,needed=pilot.eligible_targets(report,comparison,catalog,book,cash,include_partial=True)
    if any(r['reason']=='verified_reported_parent_equity' and code not in saved['records']
        for code,r in reviews['records'].items()):
        raise ParentEquityRecoveryError('parent_equity_review_without_proof')
    queue=[]
    for code,annual in eligible:
        if code in active:continue
        prior=reviews['records'].get(code)
        if (prior and prior['input_digest']==input_digest(code,annual,cash)
            and not (prior['reason'] in ('official_corp_mapping_missing','source_identity_or_receipt_rejected',
                'source_statement_value_rejected','source_statement_conflict') and prior['observed_on']!=catalog['date'])):continue
        queue.append((code,annual))
    return queue,len(eligible),needed


def rejected_source_reason(payload,error):
    """Quarantine one successful-but-inconsistent issuer; outages still interrupt."""
    if type(payload) is not dict or payload.get('status')!='000':raise error
    label=str(error)
    if label in ('conflicting_parent_equity_facts','conflicting_parent_equity_identity'):
        return 'source_statement_conflict'
    if label in ('unverified_parent_equity_currency','unverified_parent_equity_amount'):
        return 'source_statement_value_rejected'
    if label in ('parent_equity_corporation_mismatch','parent_equity_fiscal_year_mismatch',
        'parent_equity_report_kind_mismatch','parent_equity_scope_mismatch',
        'parent_equity_stock_mismatch','parent_equity_fact_receipt_mismatch'):
        return 'source_identity_or_receipt_rejected'
    raise error


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode',choices=('dry-run','live','verify'),default='dry-run')
    a=p.parse_args();root=Path('docs');target=root/'v3-dart-parent-equity-supplement.json';review_target=root/REVIEW_FILE
    if target.is_symlink() or review_target.is_symlink():raise ParentEquityRecoveryError('unsafe_parent_equity_output')
    read=lambda name:json.loads((root/name).read_text(encoding='utf8'))
    catalog,book,cash,report,comparison=[read(n) for n in (
        'v22-market-catalog.json','v3-dart-book-reference.json','v3-dart-cashflow-reference.json',
        'v3-operational-research-scores.json','v3-operational-research-comparison.json')]
    saved=read(target.name) if target.is_file() else blank(catalog['date'])
    reviews=read(REVIEW_FILE) if review_target.is_file() else {'schema':REVIEW_SCHEMA,'records':{}}
    if a.mode=='verify':
        print(json.dumps({'verified_recoveries':verify(saved,catalog,book,cash),
            'source_reviews':verify_reviews(reviews,catalog),'provider_calls':0}));return
    active=active_proofs(saved,catalog,book,cash)
    verify_reviews(reviews,catalog)
    ready=priority_ready(report,comparison,catalog,book,cash)
    if os.getenv('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'],'a',encoding='utf8') as out:
            out.write('ready='+str(ready).lower()+'\n')
    if not ready:
        print(json.dumps({'status':'waiting_same_day_parent_equity_priority',
            'market_asof':catalog['date'],'score_asof':report['asof'],
            'book_asof':book['asof'],'cashflow_asof':cash['asof'],
            'provider_calls':0,'reviewed':0,'new_recoveries':0,'remaining':None,
            'queue_evaluated':False,'previous_evidence_preserved':True}));return
    queue,eligible,needed=pending(report,comparison,catalog,book,cash,saved,reviews)
    output={'selected':min(MAX_CAPTURE,len(queue)),'remaining':len(queue),'eligible':eligible,
        'pbr_missing_issuers':needed,'verified_recoveries':len(active),
        'reviewed':0,'new_recoveries':0,'provider_calls':0,'source_readers':4,'reasons':{},'investment_score_certified':False}
    if a.mode=='dry-run' or not queue:print(json.dumps(output,sort_keys=True));return
    key=os.getenv('DART_API_KEY','')
    if not re.fullmatch('[A-Za-z0-9]{40}',key):raise ParentEquityRecoveryError('missing_parent_equity_key')
    import requests,threading,time
    from collections import Counter
    from v3_eps_parallel_collection import collect
    local=threading.local();lock=threading.Lock();sessions=[]
    members={r['code']:r for r in catalog['rows']};cache=Path('.cache/v3-dart-company-codes.json')
    mapping=verified_company_mapping_cache(json.loads(cache.read_text()) if cache.is_file() else None,catalog['date'],members)
    def get(endpoint,params):
        try:
            if not hasattr(local,'client'):
                local.client=requests.Session()
                with lock:sessions.append(local.client)
            r=local.client.get('https://opendart.fss.or.kr/api/'+endpoint,
                params={'crtfc_key':key,**params},timeout=(20,60))
            with lock:output['provider_calls']+=1
            r.raise_for_status();return r
        except Exception:raise ParentEquityRecoveryError('parent_equity_provider_unavailable') from None
    if mapping is None:mapping=_mapping(get('corpCode.xml',{}).content,set(members))
    reasons=Counter()
    def make_review(code,annual,reason,provider_hash):
        review={'code':code,'input_digest':input_digest(code,annual,cash),'reason':reason,
            'provider_sha256':provider_hash,'observed_on':catalog['date']}
        review['digest']=cf.fingerprint(review)
        return review
    def fetch(choice):
        code,annual=choice
        if code not in mapping:
            return code,None,make_review(code,annual,'official_corp_mapping_missing',cf.fingerprint(mapping))
        payload=get('fnlttSinglAcntAll.json',{'corp_code':mapping[code],'bsns_year':'2025','reprt_code':'11011','fs_div':'CFS'}).json()
        cfo=cash['records'][code]['years']['2025']['operating_cashflow_krw']
        # A provider/auth/identity error interrupts; it is never a missing-fact marker.
        try:
            single,reason=merge(blank(catalog['date']),code,annual,cfo,payload,corp=mapping[code],
                day=catalog['date'],catalog=catalog,book=book,cash=cash)
        except pilot.ParentEquityError as error:
            reason=rejected_source_reason(payload,error)
            return code,None,make_review(code,annual,reason,cf.fingerprint(payload))
        if reason not in REVIEW_REASONS:raise ParentEquityRecoveryError('untrusted_parent_equity_review_reason')
        return code,single['records'].get(code),make_review(code,annual,reason,cf.fingerprint(payload))
    def checkpoint(result):
        code,proof,review=result
        if proof is not None:
            if code in active:raise ParentEquityRecoveryError('duplicate_parent_equity_recovery')
            saved['records'][code]=proof
            active[code]=active_proofs(saved,catalog,book,cash)[code]
            write_json(target,saved);output['new_recoveries']+=1
        reviews['records'][code]=review;verify_reviews(reviews,catalog);write_json(review_target,reviews)
        reasons[review['reason']]+=1;output['reviewed']+=1
    try:collect(queue[:MAX_CAPTURE],fetch,checkpoint,workers=4,deadline=time.monotonic()+360)
    finally:
        for client in sessions:client.close()
    output['verified_recoveries']=len(active);output['reasons']=dict(reasons)
    output['remaining']=len(pending(report,comparison,catalog,book,cash,saved,reviews)[0])
    print(json.dumps(output,sort_keys=True))


if __name__=='__main__':
    try:main()
    except Exception as error:
        reason=str(error) if isinstance(error,(ParentEquityRecoveryError,pilot.ParentEquityError)) and re.fullmatch('[a-z_]{1,90}',str(error)) else 'parent_equity_source_not_verified'
        print(json.dumps({'status':'blocked_parent_equity_recovery','reason':reason}));raise SystemExit(1)
