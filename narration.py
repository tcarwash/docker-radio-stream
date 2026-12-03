"""Session-local, broadcast-only RX and microphone sources."""
import os
import subprocess
from contextlib import contextmanager

RX_SOURCE='broadcast_rx'
MIC_SINK='broadcast_mic'
MIC_SOURCE=MIC_SINK+'.monitor'

def pulse(*args):
    return subprocess.check_output(['pactl',*args],text=True,
        env=dict(os.environ,PULSE_SERVER='unix:/run/radio/pulse/native'),stderr=subprocess.DEVNULL,timeout=4).strip()

def mute(source, muted):
    if source not in (RX_SOURCE,MIC_SOURCE):raise ValueError('Not a broadcast source')
    pulse('set-source-mute',source,'1' if muted else '0')

def muted(source):
    try:return pulse('get-source-mute',source).split(':')[-1].strip()=='yes'
    except (OSError,subprocess.SubprocessError):return None

@contextmanager
def narration_sources():
    modules=[]
    try:
        modules.append(pulse('load-module','module-remap-source','master=rx_audio.monitor','source_name='+RX_SOURCE,'channels=1','source_properties=device.description=Broadcast_RX'))
        modules.append(pulse('load-module','module-null-sink','sink_name='+MIC_SINK,'rate=48000','channels=1','sink_properties=device.description=Broadcast_Narration'))
        mute(MIC_SOURCE,True)
        mute(RX_SOURCE,False)
        # The monitor must never become the application's default capture source.
        yield
    finally:
        for module in reversed(modules):
            try:pulse('unload-module',module)
            except (OSError,subprocess.SubprocessError):pass
