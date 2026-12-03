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

DIRECTOR_PATH='/run/radio/kiwi-override.json'
def request_override(session, action, value='', path=DIRECTOR_PATH):
    if not session or action not in ('auto','receiver','grid','country','frequency','auto-frequency'):
        raise ValueError('Invalid director control')
    p=Path(path)
    fd,tmp=tempfile.mkstemp(prefix='.kiwi-override-',dir=p.parent)
    try:
        with os.fdopen(fd,'w') as f:
            json.dump(dict(session=session,action=action,value=str(value)[:200]),f)
        os.replace(tmp,p)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def consume_override(session,path=DIRECTOR_PATH):
    p=Path(path); claimed=p.with_name(p.name+'.claimed')
    try:os.replace(p,claimed)
    except FileNotFoundError:return None
    try:
        data=json.loads(claimed.read_text())
        if data.get('session')==session and data.get('action') in ('auto','receiver','grid','country','frequency','auto-frequency') and isinstance(data.get('value'),str):
            return data['action'],data['value']
    except (ValueError,OSError,AttributeError):pass
    finally:claimed.unlink(missing_ok=True)
    return None
