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

if __name__=='__main__':unittest.main()
