import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from kiwi_export import make_entries, merge_file
from test_kiwi_director import row
from kiwi_director import approved

class ExportTests(unittest.TestCase):
    def setUp(self):
        self.rows=[row('nl','(52,5)','nl.example'),row('us','(45,-122)','us.example'),row('jp','(35,139)','jp.example')]
        self.locate=lambda r: {'nl':('Netherlands','Europe/Amsterdam'),'us':('United States','America/Los_Angeles'),'jp':('Japan','Asia/Tokyo')}[r['id']]
    def test_diverse_pending(self):
        a=make_entries(self.rows,[],7110,self.locate,limit=3)
        self.assertEqual(len({x['region'] for x in a}),3)
        self.assertTrue(all(x['approved'] is False and x['permission']=='' for x in a))
    def test_merge_preserves_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'approved.json'
            existing=make_entries(self.rows,[],7110,self.locate,limit=1)
            existing[0].update(approved=True,permission='Operator approval test fixture')
            p.write_text(json.dumps(existing))
            args=SimpleNamespace(rx_freq_khz=7110,limit=3,region=None,dwell_minutes=20,cooldown_minutes=120)
            old,new=merge_file(p,self.rows,args,self.locate)
            self.assertEqual(old,existing);self.assertEqual(len(new),2)
            self.assertEqual(json.loads(p.read_text())[0],existing[0])
            self.assertEqual(len(approved(p)),1)
            self.assertEqual(merge_file(p,self.rows,args,self.locate)[1],[])
    def test_auto_enroll_export_preserves_denials(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'kiwi-approved.json'
            old=make_entries(self.rows,[],7110,self.locate,region='europe')
            old[0]['operator_policy']='denied'
            p.write_text(json.dumps(old))
            p.with_name('kiwi-auto-enroll.json').write_text('{"enabled":true}')
            args=SimpleNamespace(rx_freq_khz=7110,limit=None,region=None,dwell_minutes=20,cooldown_minutes=120)
            _,new=merge_file(p,self.rows,args,self.locate)
            self.assertEqual(len(new),2)
            self.assertTrue(all(x['approved'] and x['approval_source']=='user' for x in new))
            self.assertEqual(json.loads(p.read_text())[0],old[0])
            self.assertEqual(len(approved(p)),2)

    def test_region(self):
        a=make_entries(self.rows,[],7110,self.locate,region='europe')
        self.assertEqual([x['id'] for x in a],['nl'])

if __name__=='__main__':unittest.main()
