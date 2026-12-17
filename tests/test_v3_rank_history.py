import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from v3_rank_history import VERSION, SCHEMA, build, resolve, needs_history

class RankHistoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.archive=self.root/'score-history'/VERSION
        self.archive.mkdir(parents=True)
    def tearDown(self):
        self.tmp.cleanup()
    def fixture(self,day,digest,rows,current=False):
        snapshot={'version':VERSION,'asof':day,'source_digest':digest,'rows':rows}
        (self.archive/f'{day}-{digest[:12]}.json').write_text(json.dumps(snapshot))
        report={'version':VERSION,'asof':day,'operational_coverage':{
            'source_digest':digest,'listed_total':len(rows),
            'ranked_count':sum(row[2] is not None for row in rows.values())}}
        if current:
            (self.root/'v3-operational-research-comparison.json').write_text(json.dumps(report))
            ranks=resolve(self.root,report)['ranks']
            score={'version':VERSION,'asof':day,'source_digest':digest,
                   'rows':{code:{'rank':ranks.get(code)} for code in rows}}
            (self.root/'v3-operational-research-scores.json').write_text(json.dumps(score))
        return report
    def test_latest_digest_tie_unranked_and_same_date_update(self):
        rows={'000001':['A','KOSPI',20,100,0,0],
              '000002':['B','KOSDAQ',20,95,0,0],
              '000003':['C','KOSPI',None,0,0,0]}
        older=self.fixture('2026-11-30','a'*64,rows)
        newer=self.fixture('2026-11-30','b'*64,{**rows,'000002':['B','KOSDAQ',21,95,0,0]})
        self.fixture('2026-12-01','c'*64,rows,True)
        data=build(self.root,[newer,older])
        self.assertEqual(data['days'][0]['ranks'],{'000002':1,'000001':2})
        self.assertEqual(data['days'][1]['ranks'],{'000001':1,'000002':2})
        (self.root/'v3-rank-history.json').write_text(json.dumps(data))
        self.fixture('2026-12-01','d'*64,{**rows,'000002':['B','KOSDAQ',22,95,0,0]},True)
        updated=build(self.root)
        self.assertEqual(len(updated['days']),2)
        self.assertEqual(updated['days'][1]['ranks']['000002'],1)
    def test_gap_is_not_filled_and_rollover_requires_history(self):
        rows={'000001':['A','KOSPI',20,100,0,0]}
        self.fixture('2026-11-27','a'*64,rows)
        self.fixture('2026-11-30','b'*64,rows,True)
        data=build(self.root,[])
        self.assertEqual(data['days'][0]['ranks'],{})
        self.assertIsNone(data['days'][0]['source_digest'])
        self.assertTrue(needs_history(['2026-11-30','2026-12-01'],{'2026-11-30':{}}))
    def test_21_points_for_20_session_change(self):
        from datetime import date, timedelta
        rows={'000001':['A','KOSPI',20,100,0,0]}
        reports=[]
        for i in range(23):
            day=(date(2026,11,1)+timedelta(days=i)).isoformat()
            reports.append(self.fixture(day,format(i+1,'064x'),rows,i==22))
        data=build(self.root,reversed(reports[:-1]))
        self.assertEqual(len(data['days']),21)
        self.assertEqual(data['days'][0]['asof'],'2026-11-03')
        self.assertEqual(data['days'][-1]['asof'],'2026-11-23')
    def test_current_rank_mismatch_fails(self):
        rows={'000001':['A','KOSPI',20,100,0,0]}
        self.fixture('2026-12-01','a'*64,rows,True)
        p=self.root/'v3-operational-research-scores.json'
        d=json.loads(p.read_text());d['rows']['000001']['rank']=2;p.write_text(json.dumps(d))
        with self.assertRaisesRegex(ValueError,'current_rank_reconciliation_failed'):
            build(self.root)

    def test_provenance_only_repost_survives_next_session_and_replay(self):
        rows = {'000001': ['A', 'KOSPI', 23, 100, 0, 0],
                '000002': ['B', 'KOSDAQ', 21, 95, 0, 0]}
        older = self.fixture('2026-12-11', 'a'*64, rows)
        before_repost = self.fixture('2026-12-14', 'b'*64, rows, True)
        path = self.root / 'v3-rank-history.json'
        original = build(self.root, [older])
        path.write_text(json.dumps(original))
        after_repost = self.fixture('2026-12-14', 'c'*64, rows, True)
        updated = build(self.root)
        self.assertEqual(updated['days'][0], original['days'][0])
        self.assertEqual(updated['days'][1]['ranks'], original['days'][1]['ranks'])
        self.assertEqual(updated['days'][1]['source_digest'], 'c'*64)
        path.write_text(json.dumps(updated))
        self.assertEqual(build(self.root), updated)

        self.fixture('2026-12-15', 'd'*64, rows, True)
        rolled = build(self.root, [after_repost, before_repost, older])
        self.assertEqual(rolled['days'][:-1], updated['days'])
        self.assertEqual(rolled['days'][-1]['source_digest'], 'd'*64)
        path.write_text(json.dumps(rolled))
        self.assertEqual(build(self.root), rolled)

    def test_same_ranks_with_wrong_source_digest_fails(self):
        rows = {'000001': ['A', 'KOSPI', 20, 100, 0, 0]}
        self.fixture('2026-12-14', 'a'*64, rows, True)
        path = self.root / 'v3-operational-research-scores.json'
        scores = json.loads(path.read_text())
        scores['source_digest'] = 'b'*64
        path.write_text(json.dumps(scores))
        with self.assertRaisesRegex(ValueError, 'current_rank_reconciliation_failed'):
            build(self.root)

if __name__=='__main__': unittest.main()
