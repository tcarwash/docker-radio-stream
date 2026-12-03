"""Encoder lifecycle, independent of any individual receiver visit."""
import time

class EncoderLifecycle:
    def __init__(self, command, spawn, terminate, *, interval=None, offline=120,
                 recovery=False, refresh_title=None, clock=None, wall=None):
        self.command=command
        self.spawn=spawn
        self.terminate=terminate
        self.interval=interval
        self.offline=offline
        self.recovery=recovery
        self.refresh_title=refresh_title
        self.clock=clock or time.monotonic
        self.wall=wall or time.time
        self.process=None
        self.started=None
        self.ready_at=None
        self.retry_count=0
        self.error=None
        self.reason=None

    def stop(self):
        if self.process is not None:
            self.terminate(self.process)
        self.process=None
        self.started=None
        self.ready_at=None
        self.reason=None

    def pause(self, reason='waiting'):
        # No eligible receiver: don't keep broadcasting an empty desktop.
        if self.process is not None:
            self.stop()
            self.ready_at=self.clock()+self.offline
        self.reason=reason

    def tick(self, *, handoff=False, eligible=True):
        now=self.clock()
        if self.error:
            return False
        if self.process is not None:
            if self.process.poll() is not None:
                if self.started is not None and now-self.started>=60:
                    self.retry_count=0
                self.stop()
                if not self.recovery or self.retry_count>=3:
                    self.error='Encoder stopped; retry budget exhausted'
                    return False
                self.retry_count+=1
                self.ready_at=now+min(60,5*2**(self.retry_count-1))
                self.reason='reconnecting'
                print(f'Encoder exited; retry {self.retry_count}/3',flush=True)
            elif self.interval is not None:
                remaining=self.started+self.interval-now
                if remaining<=0 or (handoff and remaining<=min(300,self.interval*.1)):
                    self.stop()
                    self.retry_count=0
                    self.ready_at=now+self.offline
                    self.reason='rollover'
                    print('Broadcast rollover; receiver director remains running',flush=True)
                elif now-self.started>=60:
                    self.retry_count=0
            elif now-self.started>=60:
                self.retry_count=0
        if not eligible:
            self.pause('waiting')
            return True
        if self.process is None and (self.ready_at is None or now>=self.ready_at):
            if self.refresh_title:
                self.refresh_title()
            try:
                self.process=self.spawn(self.command())
            except OSError:
                if not self.recovery or self.retry_count>=3:
                    self.error='Encoder launch failed; retry budget exhausted'
                    return False
                self.retry_count+=1
                self.ready_at=self.clock()+min(60,5*2**(self.retry_count-1))
                self.reason='reconnecting'
                return True
            self.started=self.clock()
            self.ready_at=None
            self.reason=None
        return True

    def status(self):
        now=self.clock()
        wall=self.wall()
        if self.process is not None and self.started is not None:
            start=wall-max(0,now-self.started)
            return dict(broadcast_state='live',broadcast_started_at=start,
                        broadcast_rollover_at=start+self.interval if self.interval is not None else None)
        return dict(broadcast_state=self.reason or 'waiting',broadcast_started_at=None,
                    broadcast_rollover_at=None,
                    broadcast_resume_at=wall+max(0,self.ready_at-now) if self.ready_at is not None else None)
