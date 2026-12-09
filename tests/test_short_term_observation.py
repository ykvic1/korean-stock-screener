import unittest
import numpy as np
import pandas as pd
from short_term_observation import observe

class ShortTermTest(unittest.TestCase):
    def frame(self):
        c=np.linspace(130,100,80);c[-1]=108
        o=c.copy();o[-1]=100
        v=np.ones(80)*100;v[-1]=250
        return pd.DataFrame({'Open':o,'High':np.maximum(o,c)+1,'Low':np.minimum(o,c)-1,
          'Close':c,'Volume':v},index=pd.bdate_range('2025-01-01',periods=80))
    def test_body_cross(self):
        df=self.frame();x=observe(df,df.index[-1].date().isoformat())
        self.assertEqual(x['kind'],'body_cross')
        self.assertEqual(x['cross_age'],0)
        self.assertTrue(0<x['body_ratio']<1)
        self.assertIsNone(x['money'])
        self.assertFalse(x['performance_validated'])
    def test_stale(self):
        self.assertIsNone(observe(self.frame(),'2025-01-01'))
    def test_wick_only(self):
        df=self.frame();df.iloc[-1,df.columns.get_loc('Close')]=101
        self.assertIsNone(observe(df,df.index[-1].date().isoformat())['kind'])
    def test_invalid(self):
        df=self.frame();df.iloc[-1,df.columns.get_loc('Volume')]=0
        self.assertIsNone(observe(df,df.index[-1].date().isoformat()))

    def wick_frame(self, days=5, up=False):
        c=np.linspace(70,100,80) if up else np.linspace(130,100,80)
        o=c.copy()
        h=c+1
        l=c-1
        v=np.ones(80)*100
        i=79-days
        o[i]=c[i-1]; c[i]=o[i]+1; h[i]=o[i]+10; l[i]=o[i]-1; v[i]=300
        for j in range(i+1,80):
            c[j]=c[i]+(j-i)*.2; o[j]=c[j]; h[j]=c[j]+1; l[j]=c[j]-.5; v[j]=100
        return pd.DataFrame({'Open':o,'High':h,'Low':l,'Close':c,'Volume':v},
            index=pd.bdate_range('2025-01-01',periods=80))
    def test_candle_and_spike_followup(self):
        df=self.wick_frame()
        ctx=observe(df,df.index[-1].date().isoformat())['candle_context']
        event=ctx['latest_long_upper_wick_spike']
        self.assertEqual(event['date'],df.index[-6].date().isoformat())
        self.assertEqual(event['age_sessions'],5)
        self.assertEqual(event['location'],'bottom')
        self.assertAlmostEqual(event['upper_wick_pct'],100*9/11,places=3)
        self.assertAlmostEqual(event['close_position_pct'],100*2/11,places=3)
        self.assertAlmostEqual(event['body_pct'],100/11,places=3)
        self.assertEqual(event['volume_ratio20'],3)
        self.assertAlmostEqual(event['followup']['5']['volume_vs_event_pct'],100/3,places=3)
        self.assertEqual(event['followup']['5']['higher_low_days'],5)
        self.assertEqual(event['followup']['5']['lower_high_days'],1)
        self.assertAlmostEqual(event['followup']['5']['close_gain_retention_pct'],200,places=3)
        self.assertAlmostEqual(event['followup']['5']['intraday_gain_retention_pct'],20,places=3)
        self.assertEqual(ctx['latest_spike'],event)
    def test_incomplete_followup_and_top(self):
        df=self.wick_frame(days=1,up=True)
        event=observe(df,df.index[-1].date().isoformat())['candle_context']['latest_long_upper_wick_spike']
        self.assertEqual(event['location'],'top')
        self.assertIsNotNone(event['followup']['1'])
        self.assertIsNone(event['followup']['3'])
        self.assertIsNone(event['followup']['5'])
    def test_same_day_and_flat_candle(self):
        df=self.wick_frame(days=0)
        event=observe(df,df.index[-1].date().isoformat())['candle_context']['latest_long_upper_wick_spike']
        self.assertEqual(event['age_sessions'],0)
        self.assertTrue(all(v is None for v in event['followup'].values()))
        df.loc[df.index[-1],['Open','High','Low']]=df['Close'].iloc[-1]
        ctx=observe(df,df.index[-1].date().isoformat())['candle_context']
        self.assertIsNone(ctx['latest']['upper_wick_pct'])
        self.assertIsNone(ctx['latest']['close_position_pct'])
        self.assertIsNone(ctx['latest_long_upper_wick_spike'])
    def test_latest_spike_separate_from_wick(self):
        df=self.wick_frame(days=5)
        df.loc[df.index[-1],'Volume']=500
        df.loc[df.index[-1],'High']=df['Close'].iloc[-1]+.1  # second spike is not a long upper wick
        ctx=observe(df,df.index[-1].date().isoformat())['candle_context']
        self.assertEqual(ctx['latest_spike']['age_sessions'],0)
        self.assertEqual(ctx['latest_long_upper_wick_spike']['age_sessions'],5)
    def test_no_positive_gain_retention(self):
        df=self.wick_frame(days=1)
        i=df.index[-2]
        df.loc[i,'Close']=df.loc[i,'Open']-.1
        event=observe(df,df.index[-1].date().isoformat())['candle_context']['latest_long_upper_wick_spike']
        self.assertIsNone(event['followup']['1']['close_gain_retention_pct'])
        self.assertIsNotNone(event['followup']['1']['intraday_gain_retention_pct'])

if __name__=='__main__':unittest.main()
