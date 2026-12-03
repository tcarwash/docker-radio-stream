import unittest
from datetime import datetime,timezone
from unittest.mock import patch
from pathlib import Path
import tempfile
from types import SimpleNamespace
import kiwi_director as d
from test_kiwi_director import row

class FixedGridTests(unittest.TestCase):
    def test_centers(self):
        self.assertEqual(d.grid_center('CN85'),(45.5,-123.0))
        self.assertEqual(d.grid_center('AA00'),(-89.5,-179.0))
        self.assertEqual(d.grid_center('RR99'),(89.5,179.0))
        a=d.grid_center('cn85aa'); self.assertAlmostEqual(a[0],45+1/48)
        self.assertAlmostEqual(a[1],-124+1/24)
        self.assertEqual(d.grid_center('CN'),(45,-130))
        self.assertAlmostEqual(d.grid_center('CN85AA00')[0],45+1/480)
        for x in ('CN8','ZZ00','CN85YY','CN85AA0','CN85AA001'):
            with self.assertRaises(ValueError): d.grid_center(x)
    def test_distance(self):
        self.assertAlmostEqual(d.distance_km(0,179,(0,-179)),222.39,places=1)
        self.assertEqual(d.distance_km(45,-123,(45,-123)),0)
    def test_nearest_and_constraints(self):
        rows=[row('near','(45.5,-123)','near.example'),row('far','(52,5)','far.example')]
        rows[0]['snr']='1,1';rows[1]['snr']='60,60'
        rules={(r['id'],r['id']+'.example',8073):dict(country=r['id'],timezone='UTC',max_session_minutes=60,cooldown_minutes=60) for r in rows}
        now=2e9
        target=d.grid_center('CN85')
        def rank(**kwargs):return d.ranked(rows,rules,7110,now,set(),kwargs.pop('history',{}),target=target,**kwargs)
        self.assertEqual([r['id'] for r in rank()],['near','far'])
        self.assertEqual([r['id'] for r in rank(history={'near':now})],['far'])
        self.assertEqual([r['id'] for r in rank(max_distance=500)],['near'])
        rows[0]['users']='3'
        self.assertEqual(rank(max_distance=500),[])
    def test_dwell_is_ignored_and_limit_respected(self):
        rows=[row('near','(45.5,-123)','near.example'),row('far','(46,-123)','far.example')]
        rules={(r['id'],r['id']+'.example',8073):dict(country=r['id'],timezone='UTC',max_session_minutes=3,cooldown_minutes=60) for r in rows}
        clock=[2e9]; starts=[]
        class Fake:
            stdout=SimpleNamespace(close=lambda:None)
            def poll(self):return None
        def spawn(cmd,**kw):starts.append(cmd);return Fake()
        def sleep(n):clock[0]+=5
        cfg=SimpleNamespace(frequency=7110,mode='usb',passband=(0,3000),stream_command=lambda:['encoder'])
        with tempfile.TemporaryDirectory() as tmp,patch.object(d,'approved',return_value=rules),patch.object(d,'directory',return_value=rows),patch.object(d,'publish_grid'),patch.object(d,'consume_skip',return_value=None),patch.object(d,'audio_age',return_value=0),patch('radio.spawn',side_effect=spawn),patch('radio.terminate'),patch('tuning_status.write_status'),patch.object(d.time,'monotonic',side_effect=lambda:clock[0]),patch.object(d.time,'time',side_effect=lambda:clock[0]),patch.object(d.time,'sleep',side_effect=sleep):
            self.assertTrue(d.run(cfg,4,1,'unused',str(Path(tmp)/'history.json'),target_grid='CN85'))
        rx=[c for c in starts if 'kiwi-once.py' in ' '.join(c)]
        self.assertEqual(len(rx),2)
        self.assertIn('near.example',rx[0])
        self.assertIn('--tlimit=180',rx[0])
        self.assertIn('far.example',rx[1])
        self.assertIn('--tlimit=60',rx[1])
if __name__=='__main__':unittest.main()
