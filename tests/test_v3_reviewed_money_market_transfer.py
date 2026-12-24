import copy
import unittest
from datetime import date, timedelta
from v3_actual_money_structure import derive_components
from v3_reviewed_money_market_transfer import REVIEWED, recovered_components as _recover

def recovered_components(*args, asof='2026-12-23', fixed_cutoff=False):
    return _recover(*args, asof=asof, fixed_cutoff=fixed_cutoff)

def fixture(code='022100'):
    name,isin,boundary=REVIEWED[code]
    member={'code':code,'name':name,'market':'KOSPI','isin':isin}
    weekly=[]; current=[]
    for i in range(240):
        sunday=date(2026,12,20)-timedelta(weeks=i)
        days=[sunday-timedelta(days=j) for j in range(6,1,-1)]
        # The 2024 New Year and actual transfer week starts on Tuesday.
        if date.fromisoformat(boundary) in days:
            days=[d for d in days if d>=date.fromisoformat(boundary)]
        market='KOSDAQ' if days[-1]<date.fromisoformat(boundary) else 'KOSPI'
        value=25 if i<120 else 10
        row={'amount_100k_krw':value*len(days),'observed_sessions':len(days)}
        weekly.append({'week_end':sunday.isoformat(),'session_dates':[d.isoformat() for d in days],
                       'issuer_week_factors':{market+':'+code:row}})
        current.append(value if market=='KOSPI' else None)
    daily=[10.]*96
    rows=[{'total_actual_amount_100k_krw':50,'money_pressure_intrabucket_bp':0,
           'intrabucket_price_change_bp':1 if i%2 else -1} for i in range(96)]
    baseline=derive_components(daily,current,rows)
    return member,weekly,daily,rows,baseline

class ReviewedMarketTransferTests(unittest.TestCase):
    def test_all_three_only_missing_components(self):
        for code in REVIEWED:
            args=fixture(code)
            before=copy.deepcopy(args[-1])
            result=recovered_components(*args)
            self.assertEqual(args[-1],before)
            self.assertEqual(result['growth6'],before['growth6'])
            self.assertEqual(result['components']['persistence'][1],5)
            self.assertEqual(result['components']['weekly_structure_increment'][1],2)
            self.assertEqual({k for k,v in result['components'].items()
                              if v!=before['components'][k]},
                             {'persistence','weekly_structure_increment'})
            self.assertEqual(recovered_components(*args[:-1],result),result)
    def test_unapproved_and_identity_mismatch(self):
        item,w,d,rows,base=fixture()
        for other in ({**item,'code':'030190'},{**item,'name':'other'},
                      {**item,'market':'KOSDAQ'},{**item,'isin':'wrong'}):
            self.assertIs(recovered_components(other,w,d,rows,base),base)
    def test_duplicate_market_or_calendar_or_gap_is_not_reconstructed(self):
        item,w,d,rows,base=fixture()
        for change in ('double','missing','calendar','wrong_market','short_week','boundary'):
            weeks=copy.deepcopy(w)
            index=next(i for i,r in enumerate(weeks) if 'KOSDAQ:'+item['code'] in r['issuer_week_factors'])
            fact=weeks[index]['issuer_week_factors']['KOSDAQ:'+item['code']]
            if change=='double':weeks[index]['issuer_week_factors']['KOSPI:'+item['code']]=fact
            if change=='missing':weeks[index]['issuer_week_factors'].clear()
            if change=='calendar':weeks[index]['week_end']=weeks[index-1]['week_end']
            if change=='wrong_market':weeks[index]['issuer_week_factors']={'KOSPI:'+item['code']:fact}
            if change=='short_week':fact['observed_sessions']-=1
            if change=='boundary':
                i=index-1
                weeks[i]['session_dates'].insert(0,'2024-01-01')
                weeks[i]['issuer_week_factors']['KOSPI:'+item['code']]['observed_sessions']+=1
            self.assertIs(recovered_components(item,weeks,d,rows,base),base,change)
    def test_frozen_or_preapproval_snapshot_untouched(self):
        args=fixture()
        self.assertIs(recovered_components(*args,asof='2026-11-20'),args[-1])
        self.assertIs(recovered_components(*args,fixed_cutoff=True),args[-1])

    def test_full_weight_observation_is_not_overwritten(self):
        item,w,d,rows,base=fixture()
        full=derive_components(d,[1.]*240,rows)
        self.assertIs(recovered_components(item,w,d,rows,full),full)

if __name__=='__main__': unittest.main()
