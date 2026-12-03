import json,unittest,tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import kiwi_director as d
from test_kiwi_director import row

class TuneTests(unittest.TestCase):
    def test_retune_same_connection_and_restore(self):
        clock=[2e9];start=clock[0];starts=[];statuses=[];sent=set();tunes=[]
        rows=[row('a','(52,5)','a.example')]
        rules={('a','a.example',8073):dict(country='Netherlands',timezone='UTC',max_session_minutes=5,cooldown_minutes=10)}
        class Fake:
            stdout=SimpleNamespace(close=lambda:None)
            def poll(self):return None
        def spawn(cmd,**kw):starts.append(cmd);return Fake()
        def control(session):
            t=clock[0]-start
            if t>=10 and 'freq' not in sent:sent.add('freq');return 'frequency','14070'
            if t>=25 and 'auto' not in sent:sent.add('auto');return 'auto',''
            return None
        def sleep(n):
            clock[0]+=5
        cfg=SimpleNamespace(frequency=7110,mode='usb',passband=(0,3000),stream_command=lambda:['encoder'])
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            real_path=Path
            def path(value):
                return root if str(value)=='/run/radio' else real_path(value)
            def write(p,data):
                p=real_path(p)
                p.write_text(json.dumps(data))
                if p.name.startswith('kiwi-tune-'):
                    tunes.append(data['frequency_khz'])
                    p.with_suffix('.ack').write_text(json.dumps({'frequency_khz':data['frequency_khz']}))
                    p.unlink()
            with patch.object(d,'Path',side_effect=path),patch.object(d,'atomic_json',side_effect=write),patch.object(d,'approved',return_value=rules),patch.object(d,'directory',return_value=rows),patch.object(d,'publish_grid'),patch.object(d,'consume_skip',return_value=None),patch.object(d,'consume_override',side_effect=control),patch.object(d,'audio_age',return_value=0),patch('radio.spawn',side_effect=spawn),patch('radio.terminate'),patch('tuning_status.write_status',side_effect=lambda s:statuses.append(dict(s))),patch.object(d.time,'monotonic',side_effect=lambda:clock[0]),patch.object(d.time,'time',side_effect=lambda:clock[0]),patch.object(d.time,'sleep',side_effect=sleep):
                self.assertTrue(d.run(cfg,1,1,'unused',str(root/'history.json'),regional_frequencies={'europe':7045}))
        rx=[c for c in starts if 'kiwi-once.py' in ' '.join(c)]
        self.assertEqual(len(rx),1);self.assertEqual(rx[0][rx[0].index('-f')+1],'7045')
        self.assertEqual(tunes,[14070,7045])
        self.assertTrue(any(s.get('frequency_khz')==14070 for s in statuses))
        self.assertEqual(sum(c==['encoder'] for c in starts),1)
if __name__=='__main__':unittest.main()
