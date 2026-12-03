import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import kiwi_director as d

def row(id,gps,host,**kw):
    return dict(id=id,gps=gps,url=f"http://{host}:8073",bands="0-30000000",users="0",users_max="4",ext_api="4",status="active",offline="no",ant_connected="1",preempt="0",snr="40,35",name=id,**kw)

class DirectorTests(unittest.TestCase):
    def setUp(self):
        self.rows=[row("nl","(52,5)","nl.example"),row("us","(45,-122)","us.example")]
        self.rules={("nl","nl.example",8073):dict(country="Netherlands",timezone="Europe/Amsterdam",max_session_minutes=1,cooldown_minutes=60),
                    ("us","us.example",8073):dict(country="United States",timezone="America/Los_Angeles",max_session_minutes=1,cooldown_minutes=60)}
    def test_primetime(self):
        from datetime import datetime,timezone
        t=datetime(2026,12,3,19,30,tzinfo=timezone.utc).timestamp()
        self.assertEqual(d.ranked(self.rows,self.rules,7110,t,set(),{})[0]["id"],"nl")
        self.assertEqual(d.ranked(self.rows,self.rules,7110,t,{"nl"},{})[0]["id"],"us")
        self.assertEqual(d.ranked(self.rows,{},7110,t,set(),{}),[])
        self.assertEqual(d.ranked(self.rows,self.rules,7110,t,set(),{"nl":t,"us":t}),[])
    def test_evening_wins_over_signal_strength(self):
        from datetime import datetime,timezone
        when=datetime(2026,12,3,19,39,tzinfo=timezone.utc).timestamp()
        chile=dict(timezone='America/Santiago',snr=5,free=2)
        india=dict(timezone='Asia/Kolkata',snr=60,free=30)
        europe=dict(timezone='Europe/Berlin',snr=0,free=2)
        self.assertGreater(d.score(chile,when,india),d.score(india,when,india))
        self.assertGreater(d.score(europe,when,chile),d.score(chile,when,chile))
    def test_continuity_is_small(self):
        from datetime import datetime,timezone
        when=datetime(2026,12,3,19,39,tzinfo=timezone.utc).timestamp()
        a=dict(timezone='America/Santiago',snr=10,free=3)
        b=dict(timezone='America/Argentina/Buenos_Aires',snr=10,free=3)
        self.assertEqual(d.score(a,when,b),d.score(a,when,a))
        self.assertGreater(d.score(a,when,a),d.score(a,when,dict(timezone='Asia/Kolkata')))
    def test_capacity_and_endpoint_pinning(self):
        self.rows[0]["users"]="3"
        self.rows[1]["url"]="http://different.example:8073"
        self.assertEqual(d.ranked(self.rows,self.rules,7110,2e9,set(),{}),[])
    def test_grid(self):
        self.assertEqual(d.grid(52,5),"JO22")
        self.assertEqual(d.grid(45,-122),"CN95")
    def test_handoff_single_encoder(self):
        self.simulate(False)
    def test_unexpected_disconnect_fails_over(self):
        self.simulate(True)
    def test_health_disable_and_reset(self):
        health={}
        d.update_health(health,"nl","failed")
        self.assertEqual(len(d.available_rules(self.rules,health)),2)
        d.update_health(health,"nl","failed")
        self.assertTrue(health["nl"]["disabled"])
        self.assertEqual(len(d.available_rules(self.rules,health)),1)
        d.update_health(health,"us","failed")
        d.update_health(health,"us","ok")
        self.assertEqual(health["us"]["consecutive_failures"],0)
    def simulate(self, fail):
        clock=[1800000000.0]; started=[]; ended=[]; statuses=[]
        class Fake:
            def __init__(self,cmd):
                self.cmd=cmd
                self.stdout=SimpleNamespace(close=lambda:None)
            def poll(self):
                return 1 if fail and "kiwi-once.py" in " ".join(self.cmd) and self is next((p for p in started if "kiwi-once.py" in " ".join(p.cmd)),None) else None
        def spawn(cmd,**kw):
            p=Fake(cmd); started.append(p); return p
        def term(p):
            if p: ended.append(p)
        def sleep(n):clock[0]+=10
        cfg=SimpleNamespace(frequency=7110,mode="usb",passband=(0,3000),stream_command=lambda:["encoder"])
        with tempfile.TemporaryDirectory() as tmp, patch.object(d,"approved",return_value=self.rules),patch.object(d,"directory",return_value=self.rows),patch.object(d,"publish_grid"),patch.object(d,"consume_skip",return_value=None),patch.object(d,"audio_age",side_effect=lambda p: None if fail and sum("kiwi-once.py" in " ".join(x.cmd) for x in started)==1 else 0),patch("radio.spawn",side_effect=spawn),patch("radio.terminate",side_effect=term),patch("tuning_status.write_status",side_effect=lambda s:statuses.append(dict(s))),patch.object(d.time,"monotonic",side_effect=lambda:clock[0]),patch.object(d.time,"time",side_effect=lambda:clock[0]),patch.object(d.time,"sleep",side_effect=sleep):
            ok=d.run(cfg,2,1,"unused",str(Path(tmp)/"history.json"))
        self.assertTrue(ok)
        self.assertEqual(sum(p.cmd==["encoder"] for p in started),1)
        self.assertEqual(sum("kiwi-once.py" in " ".join(p.cmd) for p in started),2)
        self.assertEqual(statuses[-1],{"state":"idle"})
        self.assertEqual(len(started),len(ended))
if __name__=="__main__": unittest.main()
