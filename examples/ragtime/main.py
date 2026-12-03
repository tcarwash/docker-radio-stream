import json
from pathlib import Path
from ragtime_plugin import Plugin
from ragtime_plugin.globus import point, square

plugin=Plugin(app=61441,name="Receiver Location",version="1.0.0")
last=None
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
    plugin.after(1,refresh)
plugin.on_ready(refresh)
raise SystemExit(plugin.run())
