"""Learn receiver-local hourly Data2G burst rates from native recorder events.

RX recorder events describe detected bursts, not CRC-verified payloads.
Only complete audio visits with an observable recorder are sampled.
"""
import json
import math
from pathlib import Path

def cursor(root):
    if not root: return None
    try:
        p=max(Path(root).glob('*/events.jsonl'),key=lambda f:f.parent.name)
        st=p.stat()
        return p,st.st_ino,st.st_size
    except (OSError,ValueError):return None

def detected_since(mark,root):
    if mark is None:return None
    p,inode,offset=mark
    end=cursor(root)
    if end is None or end[:2]!=(p,inode) or end[2]<offset or end[2]-offset>4_000_000:return None
    try:
        with p.open('rb') as f:
            f.seek(offset)
            raw=f.read(end[2]-offset)
        if raw and not raw.endswith(b'\n'):return None
        events=[json.loads(line) for line in raw.splitlines()]
        return sum(e.get('kind')=='rx' and not e.get('lost',True) and e.get('n_cw',0)>0 for e in events)
    except (OSError,ValueError,TypeError,AttributeError):return None

def key(receiver,frequency,hour):
    return f"{receiver}|{round(frequency,3):g}|{int(hour)%24:02d}"

def observe(data,receiver,frequency,hour,seconds,count):
    if count is None or seconds<60:return
    k=key(receiver,frequency,hour)
    old=data.get(k,{})
    # Bound the effective historical sample to about 20 hours per slot.
    scale=min(1,72000/max(1,old.get('seconds',0)))
    data[k]=dict(seconds=old.get('seconds',0)*scale+seconds,
                 bursts=old.get('bursts',0)*scale+count,
                 visits=old.get('visits',0)+1)

def rank_value(data,receiver,frequency,hour):
    k=key(receiver,frequency,hour)
    obs=data.get(k,{})
    seconds=obs.get('seconds',0)
    bursts=obs.get('bursts',0)
    # Optimistic prior with exploration bonus; repeated silent visits
    # lower the estimate, unobserved receivers remain worth sampling.
    return (bursts+1)/(seconds/3600+1)+1/math.sqrt(1+seconds/1200)
