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
# Serialized Hamlib NET handshake, based on the existing WebSDR bridge.
HAMLIB_STATE = """1
1
0
0.000000 30000000.000000 0xe -1 -1 0x77e00007 0xf
0 0 0 0 0 0 0
0 0 0 0 0 0 0
0x1ff 1
0x1ff 0
0 0
0xc 2400
0xc 1800
0xc 3000
0xc 0
0x2 500
0x2 2400
0x2 50
0x2 0
0x10 300
0x10 2400
0x10 50
0x10 0
0x1 8000
0x1 2400
0x1 10000
0x20 15000
0x20 8000
0x40 230000
0 0
9990
9990
10000
0
10
10 20 30
0xffffffffffffffff
0xffffffffffffffff
0xfffffffff7ffffff
0xffffff7083ffffff
0xffffffffffffffff
0xffffffffffffffbf
vfo_ops=0x7ffffff
ptt_type=0x0
targetable_vfo=0x10c3
has_set_vfo=0
has_get_vfo=1
has_set_freq=0
has_get_freq=1
has_set_conf=0
has_get_conf=1
has_power2mW=0
has_mW2power=0
timeout=0
rig_model=1
rigctld_version=Hamlib NET Kiwi RX bridge
agc_levels=0=OFF 1=SUPERFAST 2=FAST 5=MEDIUM 3=SLOW 6=AUTO 4=USER
ctcss_list= 67.0 69.3 71.9 74.4 77.0 79.7 82.5 85.4 88.5 91.5 94.8 97.4 100.0 103.5 107.2 110.9 114.8 118.8 123.0 127.3 131.8 136.5 141.3 146.2 151.4 156.7 159.8 162.2 165.5 167.9 171.3 173.8 177.3 179.9 183.5 186.2 189.9 192.8 196.6 199.5 203.5 206.5 210.7 218.1 225.7 229.1 233.6 241.8 250.3 254.1
dcs_list= 17 23 25 26 31 32 36 43 47 50 51 53 54 65 71 72 73 74 114 115 116 122 125 131 132 134 143 145 152 155 156 162 165 172 174 205 212 223 225 226 243 244 245 246 251 252 255 261 263 265 266 271 274 306 311 315 325 331 332 343 346 351 356 364 365 371 411 412 413 423 431 432 445 446 452 454 455 462 464 465 466 503 506 516 523 526 532 546 565 606 612 624 627 631 632 654 662 664 703 712 723 731 732 734 743 754
done
"""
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
    if name=='dump_state':return HAMLIB_STATE
    if name=='get_powerstat':vals=[('Power status','1')]
    elif name=='chk_vfo':vals=[('','0')]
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
