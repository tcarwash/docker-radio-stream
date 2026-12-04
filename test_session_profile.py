import tempfile,unittest
from pathlib import Path
from session_profile import load_profile,merge_tokens,frequency
import kiwi_director as d
from test_kiwi_director import row

class ProfileTests(unittest.TestCase):
    def test_yaml_and_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'p.yaml';p.write_text('rotate: global\ncontinuous: true\nrx_freq_khz: 7110\nregional_frequencies_khz:\n  europe: 7045\nregion: [europe, north-america-west]\n')
            tokens,regional=load_profile(p,d.REGIONS)
            self.assertEqual(regional,{'europe':7045})
            merged=merge_tokens(tokens,['--minutes','20','--target-grid','CN85','--region','europe'])
            self.assertNotIn('--continuous',merged);self.assertNotIn('--rotate',merged)
            self.assertEqual(merged.count('--region'),1)
            for bad in ('foo: 1','continuous: "false"','regional_frequencies_khz: {unknown: 7}','regional_frequencies_khz: {europe: .nan}'):
                p.write_text(bad)
                with self.assertRaises(ValueError):load_profile(p,d.REGIONS)
    def test_per_region_frequency_coverage(self):
        rows=[row('eu','(52,5)','eu.example'),row('us','(45,-122)','us.example')]
        rows[0]['bands']='7000000-7100000'
        rules={(r['id'],r['id']+'.example',8073):dict(country=r['id'],timezone='UTC',max_session_minutes=10,cooldown_minutes=10) for r in rows}
        candidates=d.ranked(rows,rules,7110,2e9,set(),{},regional={'europe':7045})
        self.assertEqual({r['id']:r['frequency_khz'] for r in candidates},{'eu':7045,'us':7110})
        self.assertEqual([r['id'] for r in d.ranked(rows,rules,7110,2e9,set(),{})],['us'])
    def test_frequency(self):
        for bad in ('nan','inf',0,-1,30001,True):
            with self.assertRaises(ValueError):frequency(bad)
        self.assertEqual(frequency('14070.125'),14070.125)
    def test_provider_selection(self):
        from session_profile import select_output
        env={"TWITCH_STREAM_KEY":"test-twitch","YT_STREAM_KEY":"test-youtube","STREAM_OUTPUT":"test.flv"}
        select_output(env,"twitch")
        self.assertEqual(env,{"TWITCH_STREAM_KEY":"test-twitch","STREAM_PROVIDER":"twitch"})
        select_output(env,output="test.flv")
        self.assertEqual(env,{"STREAM_OUTPUT":"test.flv"})
        self.assertEqual(merge_tokens(["--stream-provider","twitch"],["--output","test.flv"]),["--output","test.flv"])
        self.assertEqual(merge_tokens(["--output","test.flv"],["--stream-provider","twitch"]),["--stream-provider","twitch"])
        with self.assertRaises(ValueError):select_output(env,"twitch","test.flv")
    def test_provider_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"p.yaml";p.write_text("stream_provider: twitch\n")
            self.assertEqual(load_profile(p,d.REGIONS)[0],["--stream-provider","twitch"])
if __name__=='__main__':unittest.main()
