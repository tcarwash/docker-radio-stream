import tempfile
import unittest
from pathlib import Path
import kiwi_rig as r

class RigTests(unittest.TestCase):
    def test_protocol(self):
        s=('JO21',7110000,'USB',3000,100)
        self.assertEqual(r.response('f',s),'7110000\n')
        self.assertEqual(r.response('\\chk_vfo',s),'0\n')
        self.assertEqual(r.response('+m',s),'get_mode:\nMode: USB\nPassband: 3000\nRPRT 0\n')
        self.assertEqual(r.response('t',s),'0\n')
        self.assertEqual(r.response('T 1',s),'RPRT -11\n')
        self.assertEqual(r.response('F 14074000',s),'RPRT -11\n')
        self.assertEqual(r.response('f',None),'RPRT -11\n')
    def test_expiring_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'lease'
            p.write_text('JO21 7110000 USB 3000 100 103.0\n')
            self.assertEqual(r.snapshot(p,101),('JO21',7110000,'USB',3000,100))
            self.assertIsNone(r.snapshot(p,103))
            p.write_text('garbage')
            self.assertIsNone(r.snapshot(p,101))
if __name__=='__main__':unittest.main()
