"""Use kiwiclient's PCM output but never reconnect/redirect a session."""
import sys
import os
import time
import json
from pathlib import Path
sys.path.insert(0,'/opt/kiwiclient')
import kiwirecorder
from kiwi import KiwiWorker

def once(self):
    if not self._reader:
        self._run_event.clear()
        return
    try:
        self._recorder.connect(self._options.server_host,self._options.server_port)
        self._recorder.open()
        while self._do_run():
            self._recorder.run()
            path=os.environ.get('KIWI_TUNE_FILE')
            if path and getattr(self._recorder,'_last_heartbeat',0):
                request=Path(path)
                try:data=json.loads(request.read_text())
                except (OSError,ValueError):continue
                request.unlink(missing_ok=True)
                self._recorder.set_mod(data['mode'],int(data['low']),int(data['high']),float(data['frequency_khz']))
                ack=request.with_suffix('.ack')
                tmp=ack.with_suffix('.ack.tmp')
                tmp.write_text(json.dumps({'frequency_khz':data['frequency_khz']}))
                os.replace(tmp,ack)
    except Exception as e:
        print('Kiwi session ended:',type(e).__name__,file=sys.stderr)
    finally:
        try: self._recorder.close()
        finally: self._run_event.clear()
# Heartbeat only after actual audio samples have been written, not a
# websocket connection or WAV header. Quiet RF still counts as audio.
original_write = kiwirecorder.KiwiNetcat._write_samples
def tracked_write(self, samples, *args):
    original_write(self,samples,*args)
    path=os.environ.get("KIWI_AUDIO_HEARTBEAT")
    now=time.monotonic()
    if path and len(samples) and now-getattr(self,"_last_heartbeat",0)>=1:
        Path(path).touch()
        self._last_heartbeat=now
kiwirecorder.KiwiNetcat._write_samples=tracked_write
KiwiWorker.run=once
kiwirecorder.main()
