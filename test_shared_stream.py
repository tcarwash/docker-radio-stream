import unittest
from broadcast_audio import filtered_command
from receiver_display import display_model

class SharedStreamTests(unittest.TestCase):
    def test_audio_filter(self):
        original=['ffmpeg','-f','pulse','-i','rx_audio.monitor','-c:a','aac','out']
        result=filtered_command(original,8)
        self.assertIn('volume=8dB,alimiter=limit=0.794:attack=5:release=80:level=false',result)
        self.assertNotIn('-af',original)
        self.assertIn('radio-stream-broadcast',result)
        self.assertIsNone(filtered_command(None))
        for invalid in (19,-21,float('nan')):
            with self.assertRaises(ValueError):filtered_command(original,invalid)
    def test_vfo(self):
        m=display_model(dict(state='kiwi_requested',frequency_khz=7110,mode='usb',
            passband_hz=[0,3000],country='Spain',grid='IL38',next_country='Switzerland',
            next_grid='JN36',started_at=100,jump_at=1300),now=778)
        self.assertEqual(m['frequency'],'7.110.000')
        self.assertEqual(m['countdown'],'08:42')
        self.assertEqual(m['phase'],'LISTENING')
        self.assertAlmostEqual(m['fraction'],.435)
        self.assertEqual(display_model({})['phase'],'STANDBY')
if __name__=='__main__':unittest.main()

class RotationControlTests(unittest.TestCase):
    def test_scoped_skip(self):
        from rotation_control import request_skip,consume_skip
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/'control.json'
            request_skip('old','receiver',True,p)
            self.assertIsNone(consume_skip('new','receiver',p))
            request_skip('new','receiver',False,p)
            self.assertEqual(consume_skip('new','receiver',p),'skip')
            self.assertIsNone(consume_skip('new','receiver',p))
            request_skip('new','receiver',True,p)
            self.assertEqual(consume_skip('new','receiver',p),'exclude')
    def test_exclusion_persists(self):
        from kiwi_director import available_rules,update_health
        rules={('a','host',80):{}}
        health={'a':{'excluded_by_user':True}}
        update_health(health,'a','ok')
        self.assertFalse(available_rules(rules,health))
