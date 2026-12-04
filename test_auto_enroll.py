import json,tempfile,unittest
from pathlib import Path
import kiwi_director as d
from test_kiwi_director import row

class AutoEnroll(unittest.TestCase):
    def test_all_new_ids_but_no_explicit_denial_or_health_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'kiwi-approved.json'
            p.write_text(json.dumps([{'id':'denied','approved':False}]))
            rows=[row('denied','(45,-122)','denied.example'),row('new','(45,-122)','new.example'),row('failed','(45,-122)','failed.example')]
            self.assertFalse(d.auto_enroll_enabled(p))
            p.with_name('kiwi-auto-enroll.json').write_text('{"enabled":true}')
            self.assertTrue(d.auto_enroll_enabled(p))
            rules=d.auto_enroll_rules(p,rows,7110,{},lambda r:('United States','America/Los_Angeles'))
            self.assertEqual({k[0] for k in rules},{'new','failed'})
            self.assertEqual({k[0] for k in d.available_rules(rules,{'failed':{'disabled':True}})},{'new'})

    def test_refresh_admits_new_ids_without_resetting_exclusions(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'kiwi-approved.json'
            locate=lambda r:('United States','America/Los_Angeles')
            rows=[row('a','(45,-122)','a.example')]
            rules=d.auto_enroll_rules(p,rows,7110,d.approved(p),locate)
            self.assertEqual({k[0] for k in rules},{'a'})
            rows.append(row('b','(45,-122)','b.example'))
            rules=d.auto_enroll_rules(p,rows,7110,d.approved(p),locate)
            self.assertEqual({k[0] for k in d.available_rules(rules,{'a':{'excluded_by_user':True}})},{'b'})
