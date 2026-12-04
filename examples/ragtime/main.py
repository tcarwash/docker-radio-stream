import json
import time
from pathlib import Path
from ragtime_plugin import Plugin
from ragtime_plugin.globus import point, square

plugin=Plugin(app=61441,name="Receiver Location",version="1.1.0")
last=None
requested=None
pending=False
retry_at=0
def report_location():
    global requested,pending,retry_at
    desired=None
    try:
        grid,hz,mode,bw,ready,until=Path("/run/radio/kiwi-rig-state").read_text().split()
        if float(until)>time.time():desired=grid
    except (OSError,ValueError):pass
    if pending or time.monotonic()<retry_at:return
    if (desired or "")==plugin.report_locator:return
    # Null clears only our override. No fallback to home reports: the
    # streaming application's attribution guard also requires a valid lease.
    pending=True
    requested=desired
    def answered(ok,why):
        global pending,retry_at
        pending=False
        retry_at=time.monotonic()+(1 if ok else 10)
        if not ok:plugin.log("Reporting locator refused:",why)
    plugin.set_report_locator(desired,answered)

def refresh():
    global last
    try:
        data=json.loads(Path("/run/radio/tuning-status.json").read_text())
        active=data.get("state") in ("kiwi_requested","kiwi_connecting")
        current=(data.get("country"),data.get("grid"),data.get("lat"),data.get("lon"),data.get("next_country"),data.get("next_grid")) if active else None
        if current!=last:
            marks=[]
            if current:
                country,grid,lat,lon,next_country,next_grid=current
                marks.append(point((lat,lon),label=("RX: "+country)[:32],size=10,colour="#42d6a1",tip=("Active receiver: "+country+" "+grid)[:80]))
                marks.append(square(grid,colour="#42d6a1",fill="#42d6a1"))
                if next_grid:
                    marks.append(point(next_grid,label=("Next: "+next_country)[:32],size=7,colour="#e4bd68"))
            plugin.globus_layer("receivers","Global RX receiver",marks)
            last=current
    except (OSError,ValueError,KeyError,TypeError):
        pass
    report_location()
    plugin.after(1,refresh)
plugin.on_ready(refresh)
raise SystemExit(plugin.run())
