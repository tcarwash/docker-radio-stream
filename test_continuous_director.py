import signal
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import kiwi_director as d
from test_kiwi_director import row

class ContinuousDirectorTests(unittest.TestCase):
    def test_failed_receiver_recovers_after_backoff_but_manual_exclusion_persists(self):
        rules={("rx", "rx.example", 8073): {'cooldown_minutes': 120},
               ("excluded", "excluded.example", 8073): {'cooldown_minutes': 120}}
        health={'rx': {'disabled': True, 'last_failure': 1000, 'consecutive_failures': 2},
                'excluded': {'excluded_by_user': True, 'disabled': True, 'last_failure': 1000}}
        self.assertEqual(d.available_rules(rules,health,when=1000+1199),{})
        self.assertEqual(set(d.available_rules(rules,health,when=1000+1200)),{('rx','rx.example',8073)})
        self.assertEqual(d.available_rules(rules, {'rx': {'disabled': True}},when=10000),
                         {('excluded','excluded.example',8073): {'cooldown_minutes': 120}})

    def test_directory_refresh_keeps_cached_entries_on_transient_empty_or_error(self):
        cached=[{'id':'existing'}]
        with patch.object(d,'directory',side_effect=[[],OSError('temporary'),[{'id':'new'}]]):
            self.assertIs(d.refresh_directory(cached),cached)
            self.assertIs(d.refresh_directory(cached),cached)
            self.assertEqual(d.refresh_directory(cached),[{'id':'new'}])

    def test_rollover_preserves_receiver_and_reuses_after_cooldown(self):
        clock=[1800000000.0]; origin=clock[0]; starts=[]; ends=[]; handlers={}; statuses=[]
        rows=[row('a','(52,5)','a.example'),row('b','(45,-122)','b.example')]
        rules={('a','a.example',8073):dict(country='Netherlands',timezone='Europe/Amsterdam',max_session_minutes=1,cooldown_minutes=1),
               ('b','b.example',8073):dict(country='United States',timezone='America/Los_Angeles',max_session_minutes=1,cooldown_minutes=1)}
        class Fake:
            def __init__(self,cmd):self.cmd=cmd;self.stdout=SimpleNamespace(close=lambda:None)
            def poll(self):return None
        def spawn(cmd,**kw):
            p=Fake(cmd);starts.append((clock[0]-origin,p));return p
        def term(p):
            if p: ends.append((clock[0]-origin,p))
        def sleep(n):
            clock[0]+=min(1,n)
            if clock[0]-origin>=175:handlers[signal.SIGTERM](signal.SIGTERM,None)
        def sig(s,h):
            old=handlers.get(s,signal.SIG_DFL);handlers[s]=h;return old
        cfg=SimpleNamespace(frequency=7110,mode='usb',passband=(0,3000),stream_provider='twitch',stream_command=lambda:['encoder'])
        with tempfile.TemporaryDirectory() as tmp,patch.object(d,'approved',return_value=rules),patch.object(d,'directory',return_value=rows),patch.object(d,'publish_grid'),patch.object(d,'consume_skip',return_value=None),patch.object(d,'audio_age',return_value=0),patch('radio.spawn',side_effect=spawn),patch('radio.terminate',side_effect=term),patch('tuning_status.write_status',side_effect=lambda s:statuses.append(dict(s))),patch.object(d.signal,'signal',side_effect=sig),patch.object(d.time,'monotonic',side_effect=lambda:clock[0]),patch.object(d.time,'time',side_effect=lambda:clock[0]),patch.object(d.time,'sleep',side_effect=sleep):
            d.run(cfg,20,1,'unused',str(Path(tmp)/'history.json'),continuous=True,rollover_hours=90/3600,offline_seconds=10)
        enc=[(t,p) for t,p in starts if p.cmd==['encoder']]
        rx=[(t,p) for t,p in starts if 'kiwi-once.py' in ' '.join(p.cmd)]
        self.assertEqual(len(enc),2)
        self.assertEqual(len(rx),3)
        self.assertEqual(rx[0][1].cmd[rx[0][1].cmd.index('-s')+1],rx[2][1].cmd[rx[2][1].cmd.index('-s')+1])
        self.assertTrue(89<=enc[1][0]-10<=91)
        second_rx_end=next(t for t,p in ends if p is rx[1][1])
        self.assertGreater(second_rx_end,enc[1][0])
        self.assertTrue(any(s.get('broadcast_state')=='rollover' for s in statuses))
        self.assertEqual(statuses[-1],{'state':'idle'})
if __name__=='__main__':unittest.main()
