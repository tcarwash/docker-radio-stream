"""Loopback-only receive rig metadata, backed by an expiring director lease."""
import math
import os
import socketserver
import threading
import time
from pathlib import Path
from contextlib import contextmanager

LEASE=Path('/run/radio/kiwi-rig-state')
SETTLE_SECONDS=30
_enabled=False

def invalidate():
    if _enabled:LEASE.unlink(missing_ok=True)

def publish(grid,frequency,mode,bandwidth,stable_since,expiry):
    # One atomic snapshot used by rigctld, the locator plugin and the spot guard.
    if not _enabled or not grid or mode not in ('usb','lsb','am'):return
    now=time.time()
    until=min(expiry,now+3)
    if until<=now:return
    tmp=LEASE.with_suffix('.tmp')
    tmp.write_text(f'{grid} {round(frequency*1000)} {mode.upper()} {bandwidth} {math.ceil(stable_since+SETTLE_SECONDS)} {until:.3f}\n')
    os.replace(tmp,LEASE)

def snapshot(path=LEASE,now=None):
    try:
        grid,hz,mode,bw,ready,until=path.read_text().split()
        if float(until)<=(time.time() if now is None else now):return None
        return grid,int(hz),mode,int(bw),int(ready)
    except (OSError,ValueError):return None

def response(line,state):
    sep=None
    if line and line[0] in '+;,|':
        sep='\n' if line[0]=='+' else line[0]
        line=line[1:].strip()
    args=line.split()
    if not args:return ''
    cmd=args[0].lstrip('\\')
    names={'f':'get_freq','m':'get_mode','v':'get_vfo','t':'get_ptt','F':'set_freq','M':'set_mode','T':'set_ptt'}
    name=names.get(cmd,cmd)
    vals=[];code=0
    if name=='chk_vfo':vals=[('','0')]
    elif name=='get_vfo':vals=[('VFO','VFOA')]
    elif name=='get_ptt':vals=[('PTT','0')]
    elif name=='get_info':vals=[('Info','Kiwi RX only')]
    elif name=='get_freq' and state:vals=[('Frequency',str(state[1]))]
    elif name=='get_mode' and state:vals=[('Mode',state[2]),('Passband',str(state[3]))]
    else:code=-11
    if sep:
        return sep.join([name+':'+(' '+' '.join(args[1:]) if len(args)>1 else '')]+[f'{k}: {v}' if k else v for k,v in vals]+[f'RPRT {code}'])+'\n'
    return '\n'.join(v for k,v in vals)+'\n' if vals else f'RPRT {code}\n'

class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(10)
        try:
            while True:
                raw=self.rfile.readline(4097)
                if not raw or len(raw)>4096:return
                line=raw.decode('ascii',errors='replace').strip()
                if line in ('q','\\quit'):return
                state=snapshot()
                # Disconnect on missing dial, so Ragtime immediately invalidates its cache.
                if state is None and line.lstrip('+;,|').strip().split(' ')[0] in ('f','\\get_freq','m','\\get_mode'):return
                self.wfile.write(response(line,state).encode())
        except OSError:pass
class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address=True
    daemon_threads=True

@contextmanager
def bridge():
    global _enabled
    server=Server(('127.0.0.1',4532),Handler)
    _enabled=True
    invalidate()
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    try:yield
    finally:
        invalidate()
        server.shutdown()
        server.server_close()
        thread.join()
        _enabled=False
