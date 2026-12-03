"""Single-use, visit-scoped control requests from the local VFO."""
import json
import os
import tempfile
from pathlib import Path

CONTROL_PATH = '/run/radio/kiwi-control.json'
def request_skip(visit, receiver, exclude=False, path=CONTROL_PATH):
    p=Path(path)
    if not visit or not receiver: raise ValueError("No active rotation visit")
    fd,tmp=tempfile.mkstemp(prefix='.kiwi-control-',dir=p.parent)
    try:
        with os.fdopen(fd,'w') as f:
            json.dump(dict(visit=visit,receiver=receiver,action='exclude' if exclude else 'skip'),f)
        os.replace(tmp,p)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def consume_skip(visit, receiver, path=CONTROL_PATH):
    p=Path(path)
    try:
        # Rename before reading so a later UI write cannot be removed by this read.
        claimed=p.with_name(p.name+'.claimed')
        os.replace(p,claimed)
    except FileNotFoundError:
        return None
    try:
        data=json.loads(claimed.read_text())
        if data.get('visit')==visit and data.get('receiver')==receiver and data.get('action') in ('skip','exclude'):
            return data['action']
    except (ValueError,OSError,AttributeError):
        pass
    finally:
        claimed.unlink(missing_ok=True)
    return None
