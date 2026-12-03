import json
import tempfile
import unittest
from datetime import datetime,timezone
from pathlib import Path
import kiwi_director as d
import receiver_activity as a
from test_kiwi_director import row

class StrategyTests(unittest.TestCase):
    def setUp(self):
        self.when=datetime(2026,12,3,19,0,tzinfo=timezone.utc).timestamp()
        self.rows=[row('eu','(52,5)','eu.example'),row('us','(45,-122)','us.example'),row('in','(20,77)','in.example')]
        self.rows[0]['snr']='15,15';self.rows[1]['snr']='20,20';self.rows[2]['snr']='50,50'
        self.rules={(r['id'],r['url'].split('//')[1].split(':')[0],8073):dict(country=r['id'],timezone=tz,max_session_minutes=1,cooldown_minutes=1)
                    for r,tz in zip(self.rows,['Europe/Amsterdam','America/Los_Angeles','Asia/Kolkata'])}
    def rank(self,strategy,history=None,**kw):
        return [r['id'] for r in d.ranked(self.rows,self.rules,7110,self.when,set(),history or {},strategy=strategy,**kw)]
    def test_global_snr(self):
        self.assertEqual(self.rank('global')[0],'eu')
        self.assertEqual(self.rank('snr')[0],'in')
    def test_regional(self):
        self.assertEqual(set(self.rank('regional',restrict=['europe','north-america-west'])),{'eu','us'})
    def test_round_robin(self):
        self.assertEqual(self.rank('round-robin',{'eu':self.when-120,'us':self.when-300}),['in','us','eu'])
        self.assertNotIn('in',self.rank('round-robin',{'in':self.when-10}))
    def test_random_stable(self):
        order=self.rank('random',seed='visit')
        self.assertEqual(order,self.rank('random',seed='visit'))
        self.assertEqual(set(order),{'eu','us','in'})
    def test_activity(self):
        self.assertEqual(self.rank('activity')[0],'eu')
        data={}
        a.observe(data,'us',7110,11,1200,12)
        self.assertEqual(self.rank('activity',activity=data)[0],'us')
        self.assertEqual(self.rank('activity',activity={a.key('us',7110,12):{'seconds':1200,'bursts':50}})[0],'eu')
    def test_recorder_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'session'/'events.jsonl';p.parent.mkdir()
            p.write_text('{"kind":"start"}\n')
            mark=a.cursor(tmp)
            with p.open('a') as f:
                for event in [dict(kind='rx',lost=False,n_cw=2),dict(kind='rx',lost=True,n_cw=2),dict(kind='tx'),dict(kind='rx',lost=False,n_cw=0)]:
                    f.write(json.dumps(event)+'\n')
            self.assertEqual(a.detected_since(mark,tmp),1)
            q=Path(tmp)/'session2'/'events.jsonl';q.parent.mkdir();q.touch()
            self.assertIsNone(a.detected_since(mark,tmp))
if __name__=='__main__':unittest.main()
