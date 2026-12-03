import unittest
from broadcast_lifecycle import EncoderLifecycle
class Fake:
    code=None
    def poll(self):return self.code
class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.now=0;self.started=[];self.stopped=[];self.titles=0
    def spawn(self,cmd):
        p=Fake();self.started.append(p);return p
    def title(self):self.titles+=1
    def lifecycle(self,**kw):
        return EncoderLifecycle(lambda:['encoder'],self.spawn,self.stopped.append,
            clock=lambda:self.now,wall=lambda:100000+self.now,refresh_title=self.title,**kw)
    def test_exact_rollover(self):
        l=self.lifecycle(interval=86400,offline=120,recovery=True)
        self.assertTrue(l.tick());self.assertEqual(len(self.started),1)
        self.now=86399;self.assertTrue(l.tick());self.assertEqual(len(self.stopped),0)
        self.now=86400;self.assertTrue(l.tick());self.assertEqual(len(self.stopped),1)
        self.assertEqual(l.status()['broadcast_state'],'rollover')
        self.now=86519;l.tick();self.assertEqual(len(self.started),1)
        self.now=86520;l.tick();self.assertEqual(len(self.started),2)
        self.assertEqual(self.titles,2)
        self.assertEqual(l.status()['broadcast_rollover_at'],100000+86520+86400)
    def test_handoff_rollover(self):
        l=self.lifecycle(interval=86400,recovery=True);l.tick()
        self.now=86000;l.tick(handoff=True);self.assertEqual(len(self.stopped),0)
        self.now=86200;l.tick(handoff=True);self.assertEqual(len(self.stopped),1)
    def test_bounded_crash_retries(self):
        l=self.lifecycle(interval=86400,recovery=True);l.tick()
        for delay in (5,10,20):
            l.process.code=1;self.assertTrue(l.tick())
            self.now+=delay-1;l.tick();self.assertIsNone(l.process)
            self.now+=1;l.tick();self.assertIsNotNone(l.process)
        l.process.code=1;self.assertFalse(l.tick());self.assertIn('exhausted',l.error)
    def test_stable_encoder_resets_budget(self):
        l=self.lifecycle(interval=86400,recovery=True);l.tick()
        l.process.code=1;l.tick();self.now=5;l.tick()
        self.now=70;l.tick();self.assertEqual(l.retry_count,0)
    def test_idle_pool_pauses(self):
        l=self.lifecycle(interval=86400,recovery=True);l.tick()
        self.now=100;l.pause();self.assertEqual(l.status()['broadcast_state'],'waiting')
        self.now=220;l.tick(eligible=False);self.assertEqual(len(self.started),1)
        l.tick(eligible=True);self.assertEqual(len(self.started),2)
    def test_bounded_legacy_encoder_failure(self):
        l=self.lifecycle();l.tick();l.process.code=1
        self.assertFalse(l.tick())
if __name__=='__main__':unittest.main()
