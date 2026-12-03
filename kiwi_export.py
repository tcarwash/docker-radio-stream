"""Generate pending KiwiSDR approval entries from directory discovery, offline geo lookup."""
import argparse
import fcntl
import json
import os
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo
from kiwi_director import candidates, directory, endpoint, REGIONS, score

def geo_lookup():
    from timezonefinder import TimezoneFinder
    tf=TimezoneFinder()
    names={}
    for line in Path('/usr/share/zoneinfo/iso3166.tab').read_text().splitlines():
        if line and not line.startswith('#'):
            k,v=line.split('\t',1); names[k]=v
    zones={}
    for line in Path('/usr/share/zoneinfo/zone.tab').read_text().splitlines():
        if line and not line.startswith('#'):
            code,_,zone,*_=line.split('\t')
            zones[zone]=names.get(code,code)
    def locate(r):
        tz=tf.timezone_at(lat=r['lat'],lng=r['lon'])
        if tz and tz in zones:
            try: ZoneInfo(tz)
            except Exception: return '', ''
            return zones[tz],tz
        return '', ''
    return locate

def key(x):
    return (x['id'],*endpoint(x['url']))

def make_entries(rows, existing, frequency, locate, limit=48, region=None, dwell=20, cooldown=120):
    known={key(x) for x in existing}
    groups=defaultdict(list)
    now=time.time()
    for r in candidates(rows,frequency):
        k=(r['id'],r['host'],r['port'])
        if k in known or (region and r['region']!=region):continue
        known.add(k)
        country,tz=locate(r)
        groups[r['region']].append((r,country,tz))
    # Prefer geolocated, no-advertised-limit candidates, then signal/capacity.
    # Rotate across regions, with distinct countries first inside each region.
    for group in groups.values():
        group.sort(key=lambda x:(not bool(x[1] and x[2]),x[0]['limits'],-score(x[0],now),x[0]['id']))
    seen=defaultdict(set); result=[]
    while groups and len(result)<limit:
        for reg in REGIONS:
            group=groups.get(reg)
            if not group: continue
            i=next((i for i,x in enumerate(group) if x[1] and x[1] not in seen[reg]),0)
            r,country,tz=group.pop(i)
            seen[reg].add(country)
            result.append(dict(approved=False,id=r['id'],url=f"http://{r['host']}:{r['port']}",
                country=country,timezone=tz,permission="",max_session_minutes=dwell,cooldown_minutes=cooldown,
                name=r['name'],region=reg,grid=r['grid'],directory_snr_db=r['snr'],directory_free_slots=r['free'],
                advertised_limits=r['limits'],location_source="inferred from directory coordinates; verify with operator",
                policy_review="pending; confirm unattended listening, rebroadcast and time limits"))
            if not group:del groups[reg]
            if len(result)>=limit:break
    return result

def merge_file(path, rows, args, locate):
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    with open(str(p)+'.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        old=json.loads(p.read_text()) if p.exists() else []
        if not isinstance(old,list):raise ValueError('Existing approval file must be a JSON array')
        added=make_entries(rows,old,args.rx_freq_khz,locate,args.limit,args.region,args.dwell_minutes,args.cooldown_minutes)
        if added:
            fd,tmp=tempfile.mkstemp(dir=p.parent,prefix='.kiwi-approved-')
            try:
                with os.fdopen(fd,'w') as out:
                    json.dump(old+added,out,indent=2,ensure_ascii=False);out.write('\n');out.flush();os.fsync(out.fileno())
                os.replace(tmp,p)
            finally:
                if os.path.exists(tmp):os.unlink(tmp)
        return old,added

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--rx-freq-khz',type=float,required=True)
    p.add_argument('--limit',type=int,default=48)
    p.add_argument('--region',choices=REGIONS)
    p.add_argument('--dwell-minutes',type=int,default=20)
    p.add_argument('--cooldown-minutes',type=int,default=120)
    p.add_argument('--file',required=True)
    a=p.parse_args()
    if not 0<a.rx_freq_khz<=30000 or not 1<=a.limit<=1000 or not 1<=a.dwell_minutes<=120 or a.cooldown_minutes<1:
        p.error('Invalid frequency, limit, dwell or cooldown')
    try:
        old,new=merge_file(a.file,directory(),a,geo_lookup())
        for x in new: print(f"{x['id']}  {x['country'] or 'LOCATION REVIEW'}  {x['region']}  {x['grid']}  {x['name']}")
        print(f"Added {len(new)} pending entries; preserved {len(old)} existing entries ({sum(x.get('approved') is True for x in old)} approved).")
        print("Review operator permission and time limits before enabling. No receiver connections made.")
    except (OSError,ValueError,KeyError,TypeError,ImportError) as e:
        print('Export error:',e,file=sys.stderr);return 1
    return 0
if __name__=='__main__':raise SystemExit(main())
