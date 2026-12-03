import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from broadcast_audio import filtered_command
from rotation_control import request_override,consume_override
import kiwi_director as d
from test_kiwi_director import row

class DirectorControlTests(unittest.TestCase):
    def test_session_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'control'
            request_override('old','grid','CN85',p)
            self.assertIsNone(consume_override('new',p))
            request_override('new','country','Canada',p)
            self.assertEqual(consume_override('new',p),('country','Canada'))
            self.assertIsNone(consume_override('new',p))
    def test_mixer(self):
        cmd=['ffmpeg','-f','x11grab','-i',':99','-f','pulse','-i','rx_audio.monitor','-map','0:v:0','-map','1:a:0','-c:a','aac','out']
        out=filtered_command(cmd,8,narration=True)
        self.assertIn('broadcast_rx',out)
        self.assertIn('broadcast_mic.monitor',out)
        self.assertIn('[broadcast]',out)
        self.assertNotIn('rx_audio.monitor',out)
        self.assertIn('rx_audio.monitor',cmd)
    def test_override_and_return(self):
        clock=[2e9];start=clock[0];starts=[];statuses=[];sent=set()
        rows=[row('a','(52,5)','a.example'),row('b','(45,-122)','b.example'),row('c','(45,-121)','c.example')]
        rules={(r['id'],r['id']+'.example',8073):dict(country=r['id'],timezone='UTC',max_session_minutes=2,cooldown_minutes=10) for r in rows}
        class Fake:
            stdout=SimpleNamespace(close=lambda:None)
            def poll(self):return None
        def spawn(cmd,**kw):starts.append(cmd);return Fake()
        def control(session):
            t=clock[0]-start
            if t>=10 and 'b' not in sent:sent.add('b');return 'receiver','b'
            if t>=20 and 'auto' not in sent:sent.add('auto');return 'auto',''
            return None
        def sleep(n):clock[0]+=5
        cfg=SimpleNamespace(frequency=7110,mode='usb',passband=(0,3000),stream_command=lambda:['encoder'])
        with tempfile.TemporaryDirectory() as tmp,patch.object(d,'approved',return_value=rules),patch.object(d,'directory',return_value=rows),patch.object(d,'publish_grid'),patch.object(d,'consume_skip',return_value=None),patch.object(d,'consume_override',side_effect=control),patch.object(d,'audio_age',return_value=0),patch('radio.spawn',side_effect=spawn),patch('radio.terminate'),patch('tuning_status.write_status',side_effect=lambda s:statuses.append(dict(s))),patch.object(d.time,'monotonic',side_effect=lambda:clock[0]),patch.object(d.time,'time',side_effect=lambda:clock[0]),patch.object(d.time,'sleep',side_effect=sleep):
            self.assertTrue(d.run(cfg,1,1,'unused',str(Path(tmp)/'history.json'),strategy='round-robin'))
        rx=[c for c in starts if 'kiwi-once.py' in ' '.join(c)]
        self.assertEqual([c[c.index('-s')+1] for c in rx],['a.example','b.example','c.example'])
        self.assertEqual(sum(c==['encoder'] for c in starts),1)
        self.assertTrue(any(s.get('manual_override')==['receiver','b'] for s in statuses))
        self.assertTrue(any(s.get('receiver_id')=='c' and s.get('manual_override') is None for s in statuses))
if __name__=='__main__':unittest.main()
