#!/usr/bin/env python3
"""Send an explicitly selected local audio capture to a remote broadcast mixer."""
import argparse
import re
import subprocess
import sys

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--ssh',required=True,help='SSH destination, e.g. user@stream-host')
    p.add_argument('--container',default='ragtime_stream-radio-1')
    p.add_argument('--format',required=True,choices=('dshow','pulse','alsa','avfoundation'))
    p.add_argument('--input',required=True,help='FFmpeg capture device; specify explicitly')
    a=p.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*',a.container):p.error('Invalid container name')
    if a.ssh.startswith('-') or any(c.isspace() for c in a.ssh):p.error('Invalid SSH destination')
    command=['ssh','-T',a.ssh,f'docker exec -i {a.container} env PULSE_SERVER=unix:/run/radio/pulse/native pacat --playback --device=broadcast_mic --raw --format=s16le --rate=48000 --channels=1 --latency-msec=60']
    # Authenticate before opening the local microphone.
    if subprocess.call(['ssh','-T',a.ssh,f'docker exec {a.container} env PULSE_SERVER=unix:/run/radio/pulse/native pactl get-source-mute broadcast_mic.monitor']):
        return 1
    capture=subprocess.Popen(['ffmpeg','-nostdin','-hide_banner','-loglevel','warning','-f',a.format,'-i',a.input,'-ac','1','-ar','48000','-f','s16le','pipe:1'],stdout=subprocess.PIPE)
    try:
        remote=subprocess.Popen(command,stdin=capture.stdout)
        capture.stdout.close()
        print('Narration feed connected. Unmute Microphone in the VFO Control menu; Ctrl+C stops capture.',file=sys.stderr)
        try:return remote.wait()
        except KeyboardInterrupt:return 0
        finally:
            if remote.poll() is None:remote.terminate()
    finally:
        if capture.poll() is None:capture.terminate()
        try:capture.wait(timeout=3)
        except subprocess.TimeoutExpired:capture.kill();capture.wait()
if __name__=='__main__':sys.exit(main())
