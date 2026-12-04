"""Opt-in, bounded Kiwi receiver rotation. Directory is discovery, not permission."""
import argparse
import json
import math
import os
import re
import signal
import subprocess
import time
import uuid
import hashlib
from receiver_activity import cursor, detected_since, observe, rank_value
from rotation_control import consume_skip, consume_override
from broadcast_lifecycle import EncoderLifecycle
import kiwi_rig
from session_profile import frequency as validate_frequency
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen
from zoneinfo import ZoneInfo

DIRECTORY = 'http://rx.linkfanel.net/kiwisdr_com.js'
REGIONS = ('oceania','east-asia','south-asia','europe','africa-middle-east','south-america','north-america-east','north-america-west','other')

def region(lat, lon):
    if lat < 0 and lon >= 100 or lon < -170: return 'oceania'
    if -170 <= lon < -100 and lat > 15: return 'north-america-west'
    if -100 <= lon < -50 and lat > 15: return 'north-america-east'
    if -100 <= lon < -30 and lat <= 15: return 'south-america'
    if -25 <= lon < 45 and lat > 30: return 'europe'
    if -25 <= lon < 60: return 'africa-middle-east'
    if 60 <= lon < 100: return 'south-asia'
    if 100 <= lon <= 180: return 'east-asia'
    return 'other'

def grid(lat, lon):
    x=min(359.999999,max(0,lon+180)); y=min(179.999999,max(0,lat+90))
    return chr(65+int(x//20))+chr(65+int(y//10))+str(int(x%20//2))+str(int(y%10))

def grid_center(locator):
    """Center of a 2/4/6/8-character Maidenhead cell, in degrees."""
    g=locator.strip().upper()
    if not re.fullmatch(r'[A-R]{2}(?:[0-9]{2}(?:[A-X]{2}(?:[0-9]{2})?)?)?',g):
        raise ValueError('Target grid must be a 2, 4, 6 or 8 character Maidenhead locator')
    lon=(ord(g[0])-65)*20-180; lat=(ord(g[1])-65)*10-90
    dx,dy=20,10
    if len(g)>=4:
        dx/=10; dy/=10
        lon+=int(g[2])*dx; lat+=int(g[3])*dy
    if len(g)>=6:
        dx/=24; dy/=24
        lon+=(ord(g[4])-65)*dx; lat+=(ord(g[5])-65)*dy
    if len(g)>=8:
        dx/=10; dy/=10
        lon+=int(g[6])*dx; lat+=int(g[7])*dy
    return lat+dy/2,lon+dx/2

def distance_km(lat,lon,target):
    a,b=map(math.radians,(lat,target[0]))
    x=math.sin((b-a)/2)**2+math.cos(a)*math.cos(b)*math.sin(math.radians(target[1]-lon)/2)**2
    return 12742*math.asin(math.sqrt(max(0,min(1,x))))

def directory():
    with urlopen(DIRECTORY,timeout=12) as r:
        if r.geturl()!=DIRECTORY: raise ValueError('unexpected directory redirect')
        raw=r.read(4_000_001).decode('utf-8')
    if len(raw)>4_000_000: raise ValueError('directory too large')
    data=raw[raw.index('['):raw.rindex(']')+1]
    return json.loads(re.sub(r',\s*\]$',']',data))

def endpoint(url):
    u=urlsplit(url)
    if u.scheme!='http' or not u.hostname or u.username or u.password or u.path not in ('','/') or u.query or u.fragment:
        raise ValueError('expected direct HTTP Kiwi address')
    return u.hostname,u.port or 80

def candidates(rows, frequency, regional=None):
    for r in rows:
        try:
            lat,lon=map(float,re.findall(r'-?\d+(?:\.\d+)?',r['gps']))
            if not -90<=lat<=90 or not -180<=lon<=180: continue
            lo,hi=map(float,r['bands'].split('-'))
            tuned=(regional or {}).get(region(lat,lon),frequency)
            users,max_users,api=map(int,(r['users'],r['users_max'],r['ext_api']))
            if not (lo<=tuned*1000<=hi and r['status']=='active' and r['offline']=='no'
                    and r['ant_connected']=='1' and api>0 and max_users-users>=2
                    and int(r.get('preempt','0'))==0): continue
            host,port=endpoint(r['url'])
            snr=float(r['snr'].split(',')[-1])
            if not math.isfinite(snr): continue
            yield dict(id=r['id'],host=host,port=port,name=r['name'][:120],lat=lat,lon=lon,
                       grid=grid(lat,lon),region=region(lat,lon),snr=snr,free=max_users-users,
                       limits='Limits' in r.get('sdr_hw',''),min_khz=lo/1000,max_khz=hi/1000,frequency_khz=tuned)
        except (KeyError,ValueError,TypeError,AttributeError): continue

def approved(path):
    entries=json.loads(Path(path).read_text()) if Path(path).exists() else []
    result={}
    for x in entries:
        if x.get('approved') is not True or x.get('operator_policy') == 'denied': continue
        host,port=endpoint(x['url'])
        if not x['country'].strip(): raise ValueError('enabled receiver requires country')
        if not x.get('permission','').strip() and x.get('approval_source')!='user':
            raise ValueError('receiver requires explicit user selection or permission reference')
        ZoneInfo(x['timezone'])
        dwell=int(x['max_session_minutes']); cooldown=int(x['cooldown_minutes'])
        if not 1<=dwell<=120 or cooldown<1: raise ValueError('invalid approved receiver time limits')
        key=(x['id'],host,port)
        if key in result: raise ValueError('duplicate approved receiver')
        result[key]=dict(country=x['country'],timezone=x['timezone'],max_session_minutes=dwell,cooldown_minutes=cooldown)
    return result

def auto_enroll_enabled(path):
    """Explicit deployment opt-in; directory access is not operator consent."""
    policy=Path(path).with_name('kiwi-auto-enroll.json')
    if not policy.exists(): return False
    return json.loads(policy.read_text()).get('enabled') is True


def auto_enroll_rules(path, rows, frequency, rules, locate, regional=None):
    """All newly eligible IDs; existing explicit choices always take precedence."""
    known={x['id'] for x in json.loads(Path(path).read_text())} if Path(path).exists() else set()
    out=dict(rules)
    for r in candidates(rows,frequency,regional):
        if r['id'] in known: continue
        country,tz=locate(r)
        if not country or not tz: continue
        out[(r['id'],r['host'],r['port'])]=dict(country=country,timezone=tz,max_session_minutes=20,cooldown_minutes=120)
    return out


def geo_lookup():
    """Resolve country and timezone offline; cache repeated coordinate lookups."""
    import sys
    from functools import lru_cache
    dependency_dir=os.environ.get('KIWI_GEO_PACKAGES','/state/arcade/kiwi-geo')
    if Path(dependency_dir).is_dir(): sys.path.insert(0,dependency_dir)
    try:
        from timezonefinder import TimezoneFinder
    except ImportError as exc:
        raise ValueError("Auto-enrollment requires timezonefinder; rebuild the base image or install the geographic dependencies") from exc
    tf=TimezoneFinder()
    names={}
    for line in Path('/usr/share/zoneinfo/iso3166.tab').read_text().splitlines():
        if line and not line.startswith('#'):
            k,v=line.split('\t',1); names[k]=v
    zones={}
    for line in Path('/usr/share/zoneinfo/zone.tab').read_text().splitlines():
        if line and not line.startswith('#'):
            code,_,zone,*_=line.split('\t');zones[zone]=names.get(code,code)
    @lru_cache(maxsize=8192)
    def locate_coords(lat,lon):
        tz=tf.timezone_at(lat=lat,lng=lon)
        if tz and tz in zones:
            try: ZoneInfo(tz)
            except Exception: return '', ''
            return zones[tz],tz
        return '', ''
    return lambda r:locate_coords(r['lat'],r['lon'])

def local_hour(r,when):
    if 'timezone' in r:
        d=datetime.fromtimestamp(when,ZoneInfo(r['timezone']))
        return d.hour+d.minute/60
    return (when/3600+r['lon']/15)%24

def activity_window(hour):
    # Civil-time proxy for operator activity, NOT observed on-air traffic.
    # Approaching evening is preferred over the tail of yesterday's activity.
    if 17 <= hour < 23: return 6, 'evening'
    if 15 <= hour < 17: return 5, 'late afternoon'
    if 23 <= hour < 24: return 4, 'late evening'
    if 12 <= hour < 15: return 3, 'afternoon'
    if 0 <= hour < 2: return 2, 'after midnight'
    if 6 <= hour < 12: return 1, 'morning'
    return 0, 'overnight'

def score(r,when,previous=None):
    hour=local_hour(r,when)
    tier,_=activity_window(hour)
    distance=abs((hour-20.5+12)%24-12)
    time_fit=8*max(0,1-distance/12)
    quality=8*max(0,min(45,r['snr']))/45+min(r['free'],6)/3
    continuity=0
    if previous is not None:
        offset=abs((hour-local_hour(previous,when)+12)%24-12)
        continuity=3*max(0,1-offset/3)
    # A 30-point tier gap exceeds all within-tier terms combined.
    return tier*30+time_fit+quality+continuity

STRATEGIES=('global','regional','round-robin','snr','activity','random')

def region_match(r,restrict):
    return not restrict or r['region'] in ([restrict] if isinstance(restrict,str) else restrict)

def ranked(rows, rules, frequency, when, used, history, restrict=None, previous=None, *, strategy="global", activity=None, seed="", target=None, max_distance=None, regional=None):
    out=[]
    for r in candidates(rows,frequency,regional):
        key=(r['id'],r['host'],r['port'])
        if key not in rules or r['id'] in used or not region_match(r,restrict): continue
        r.update(rules[key])
        if when-history.get(r['id'],0)<60*r['cooldown_minutes']: continue
        if target is not None:
            r['distance_km']=distance_km(r['lat'],r['lon'],target)
            if max_distance is not None and r['distance_km']>max_distance: continue
        out.append(r)
    if target is not None:
        return sorted(out,key=lambda r:(r['distance_km'],-r['snr'],-r['free'],r['id']))
    if strategy not in STRATEGIES:raise ValueError('Unknown rotation strategy')
    if strategy=='snr':
        order=lambda r:(-r['snr'],-r['free'],-score(r,when,previous),r['id'])
    elif strategy=='round-robin':
        # Least recently visited, stable ID breaks ties. Persisted cooldown history.
        order=lambda r:(history.get(r['id'],0),r['id'])
    elif strategy=='random':
        # Stable per handoff seed, so preview and actual ranking agree if pool unchanged.
        order=lambda r:hashlib.sha256(f"{seed}|{r['id']}".encode()).digest()
    elif strategy=='activity':
        if activity:
            order=lambda r:(-rank_value(activity,r['id'],r['frequency_khz'],local_hour(r,when)),-score(r,when,previous),r['id'])
        else:
            order=lambda r:(-score(r,when,previous),r['id'])
    else:
        order=lambda r:(-score(r,when,previous),r['id'])
    return sorted(out,key=order)

def atomic_json(path,data):
    p=Path(path); p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_suffix('.tmp')
    tmp.write_text(json.dumps(data)); os.replace(tmp,p)

def publish_grid(value=None, until=0):
    p=Path('/run/radio/receiver-grid')
    if value is None:
        p.unlink(missing_ok=True)
    else:
        tmp=p.with_suffix('.tmp')
        tmp.write_text(f'{value} {math.ceil(until)}\n')
        os.replace(tmp,p)

FAILURE_LIMIT=2
STARTUP_TIMEOUT=15
STALL_TIMEOUT=12

def update_health(health, receiver_id, outcome):
    entry=health.setdefault(receiver_id, {})
    if outcome=='ok':
        entry.update(consecutive_failures=0,last_success=time.time(),disabled=False)
    elif outcome=='failed':
        n=entry.get('consecutive_failures',0)+1
        entry.update(consecutive_failures=n,last_failure=time.time(),disabled=n>=FAILURE_LIMIT)
    return entry

# A receiver failure is temporary, not a permanent ban. The independent
# per-receiver cooldown in ranked() still limits when it may be visited again.
HEALTH_RETRY_SECONDS = 20 * 60

def available_rules(rules, health, when=None):
    when = time.time() if when is None else when
    result = {}
    for key, rule in rules.items():
        entry = health.get(key[0], {})
        if entry.get('excluded_by_user'):
            continue
        if entry.get('disabled'):
            failed_at = entry.get('last_failure')
            if not isinstance(failed_at, (int, float)) or when - failed_at < HEALTH_RETRY_SECONDS:
                continue
        result[key] = rule
    return result

def refresh_directory(previous):
    """Retain last known usable directory through transient fetch failures."""
    try:
        fresh = directory()
    except (OSError, ValueError, KeyError) as exc:
        print(f'Directory refresh failed ({type(exc).__name__}); using cached entries', flush=True)
        return previous
    if not fresh:
        print('Directory refresh returned no receivers; using cached entries', flush=True)
        return previous
    return fresh

def audio_age(path):
    try: return max(0,time.time()-path.stat().st_mtime)
    except FileNotFoundError:return None

def run(cfg, minutes, dwell, rules_path, history_path, restrict=None, *, continuous=False, rollover_hours=24, offline_seconds=120, refresh_title=None, strategy="global", activity_root=None, target_grid=None, max_distance=None, regional_frequencies=None):
    from radio import spawn, terminate
    from tuning_status import write_status
    rules=approved(rules_path)
    auto_enroll=auto_enroll_enabled(rules_path)
    if not rules and not auto_enroll: raise ValueError('No enabled KiwiSDRs configured. Use --discover to find candidates.')
    locate=geo_lookup() if auto_enroll else None
    try: history=json.loads(Path(history_path).read_text())
    except FileNotFoundError: history={}
    health_path=Path(history_path).with_name('kiwi-health.json')
    try: health=json.loads(health_path.read_text())
    except FileNotFoundError: health={}
    target=grid_center(target_grid) if target_grid else None
    override=None
    manual_frequency=None
    regional_frequencies=regional_frequencies or {}
    control_session=uuid.uuid4().hex
    control_error=''
    if strategy=='regional' and not restrict:raise ValueError('Regional rotation requires at least one --region')
    activity_path=Path(history_path).with_name('kiwi-activity.json')
    try: activity=json.loads(activity_path.read_text())
    except FileNotFoundError: activity={}
    seed=uuid.uuid4().hex
    heartbeat=Path('/run/radio/kiwi-audio-heartbeat')
    used=set()
    try: rows=directory()
    except (OSError,ValueError):
        if not continuous: raise
        rows=[]
    def current_rules():
        explicit=approved(rules_path)
        if locate is None: return explicit
        return auto_enroll_rules(rules_path,rows,cfg.frequency,explicit,locate,regional_frequencies)
    if auto_enroll: rules=current_rules()
    deadline=float('inf') if continuous else time.monotonic()+minutes*60
    rolling=continuous or getattr(cfg,'stream_provider',None)=='twitch'
    lifecycle=EncoderLifecycle(cfg.stream_command,spawn,terminate,interval=rollover_hours*3600 if rolling else None,offline=offline_seconds,recovery=rolling,refresh_title=refresh_title)
    def tuned_frequency(r):
        return manual_frequency if manual_frequency is not None else regional_frequencies.get(r['region'],cfg.frequency)
    def selection(when, used_ids, prior, seed_value, rules_now):
        ids=used_ids
        active_target=target
        active_restrict=restrict
        radius=max_distance
        if override:
            action,value=override
            active_target=grid_center(value) if action=='grid' else None
            active_restrict=None
            radius=None
            ids=set()
            if action=='receiver':rules_now={k:v for k,v in rules_now.items() if k[0]==value}
            if action=='country':rules_now={k:v for k,v in rules_now.items() if v['country'].casefold()==value.casefold()}
        return ranked(rows,rules_now,manual_frequency if manual_frequency is not None else cfg.frequency,when,ids,history,active_restrict,prior,strategy=strategy,activity=activity,seed=seed_value,target=active_target,max_distance=radius,regional=regional_frequencies if manual_frequency is None else None)
    def publish(status):
        selected=override[1] if override else None
        grid_label=selected if override and override[0]=='grid' else target_grid if not override else None
        # Include all eligible approved choices, regardless of the automatic region restriction.
        choices=ranked(rows,available_rules(rules,health),manual_frequency if manual_frequency is not None else cfg.frequency,time.time(),set(),history,regional=regional_frequencies if manual_frequency is None else None)
        choices=[{k:r[k] for k in ('id','name','country','grid','snr')} for r in choices]
        data=dict(status,rotation_strategy='manual' if override else 'fixed-grid' if target else strategy,control_session=control_session,control_choices=choices,control_error=control_error,manual_override=list(override) if override else None,manual_frequency_khz=manual_frequency,**({'target_grid':grid_label} if grid_label else {}),**(lifecycle.status() if rolling else {}))
        write_status(data)
    def apply_control(current=None):
        nonlocal override,control_error,manual_frequency
        request=consume_override(control_session)
        if request is None:return False
        action,value=request
        old=override
        if action in ('frequency','auto-frequency'):
            try:new=validate_frequency(value) if action=='frequency' else None
            except ValueError as exc:control_error=str(exc);return False
            desired=new if new is not None else regional_frequencies.get(current['region'],cfg.frequency) if current else cfg.frequency
            if current and not current['min_khz']<=desired<=current['max_khz']:
                control_error='Frequency outside current receiver coverage';return False
            manual_frequency=new;control_error=''
            return False
        if action=='auto':
            override=None;manual_frequency=None;control_error=''
            return old is not None
        if action=='grid':
            try:grid_center(value)
            except ValueError:
                control_error='Invalid Maidenhead locator';return False
            value=value.strip().upper()
        override=(action,value)
        # Do not disconnect a working receiver for a currently unavailable target.
        matches_current=current is not None and ((action=='receiver' and current['id']==value) or (action=='country' and current['country'].casefold()==value.casefold()))
        if matches_current:
            control_error=''
            return False
        if not selection(time.time(),set(),None,seed,available_rules(rules,health)):
            override=old;control_error='No eligible receiver for requested target';return False
        control_error=''
        return True
    any_audio=False
    previous=None
    stop=False; rx=playback=None
    def halt(*_):
        nonlocal stop
        stop=True
    old={s:signal.signal(s,halt) for s in (signal.SIGINT,signal.SIGTERM)}
    try:
        pool=selection(time.time(),used,None,seed,available_rules(rules,health))
        if not pool and not continuous: raise ValueError('No approved available KiwiSDR matches frequency/region/cooldown')
        while not stop and time.monotonic()<deadline:
            # In continuous mode, the persisted cooldown is the reuse gate.
            # Bounded sessions retain the original one-visit-per-ID rule.
            if continuous or auto_enroll: rules=current_rules()
            eligible_rules=available_rules(rules,health)
            apply_control()
            pool=selection(time.time(),used,previous,seed,eligible_rules)
            if not pool:
                if not continuous and not override:
                    print('Approved receiver pool exhausted; ending stream',flush=True); break
                if not lifecycle.tick(eligible=False):
                    print(lifecycle.error,flush=True); return False
                publish(dict(state='kiwi_waiting',frequency_khz=cfg.frequency,mode=cfg.mode,passband_hz=cfg.passband))
                print('No eligible receiver; waiting 60 seconds before directory refresh',flush=True)
                wake=time.monotonic()+60
                while not stop and time.monotonic()<min(wake,deadline):
                    if apply_control():break
                    time.sleep(min(1,max(0,wake-time.monotonic())))
                if stop: break
                rows=refresh_directory(rows)
                continue
            if not lifecycle.tick(handoff=True):
                print(lifecycle.error,flush=True); return False
            r=pool[0]
            visit_frequency=r['frequency_khz']
            if not continuous: used.add(r['id'])
            seconds=min(float('inf') if target or override else dwell*60,r['max_session_minutes']*60,deadline-time.monotonic())
            end=time.monotonic()+seconds; jump=time.time()+seconds
            next_seed=uuid.uuid4().hex
            nxt=selection(jump,used|{r['id']},r,next_seed,available_rules(rules,health))
            nxt=[x for x in nxt if x['id']!=r['id']]
            next_r=nxt[0] if nxt and end<deadline-1 else None
            visit=uuid.uuid4().hex
            status=dict(state='kiwi_connecting',visit=visit,receiver_id=r['id'],frequency_khz=visit_frequency,mode=cfg.mode,passband_hz=cfg.passband,
                        receiver=r['name'],country=r['country'],region=r['region'],grid=r['grid'],lat=r['lat'],lon=r['lon'],
                        timezone=r['timezone'],jump_at=jump,started_at=time.time(),next_receiver=next_r['name'] if next_r else None,
                        next_country=next_r['country'] if next_r else None,next_region=next_r['region'] if next_r else None,
                        next_grid=next_r['grid'] if next_r else None,next_frequency_khz=next_r['frequency_khz'] if next_r else None)
            if "distance_km" in r:
                status.update(distance_km=round(r["distance_km"],1),next_distance_km=round(next_r["distance_km"],1) if next_r and "distance_km" in next_r else None)
            publish(status)
            # Mark conservatively before opening: an interrupted/failed attempt also consumes cooldown.
            history[r['id']]=jump; atomic_json(history_path,history)
            low,high=cfg.passband
            cmd=['python3',os.environ.get('KIWI_CLIENT_WRAPPER',str(Path(__file__).with_name('kiwi-once.py'))),'-s',r['host'],'-p',str(r['port']),'-u',os.environ.get('KIWI_LISTENER_NAME','radio-stream RX'),
                 '-f',str(visit_frequency),'-m',cfg.mode,'-L',str(low),'-H',str(high),'--nc','--nc-wav',
                 '--connect-retries=1','--busy-retries=1','--socket-timeout=10','--tlimit='+str(max(1,math.ceil(seconds)))]
            hour=local_hour(r,time.time())
            _,window=activity_window(hour)
            if "distance_km" in r: print(f'Target distance: {r["distance_km"]:.1f} km from cell center',flush=True)
            print('Listening:',r['name'],r['country'],f'local {int(hour):02d}:{int(hour*60)%60:02d} ({window});',round(seconds),'seconds',flush=True)
            kiwi_rig.invalidate()
            heartbeat.unlink(missing_ok=True)
            tune_path=Path('/run/radio')/f'kiwi-tune-{visit}.json'
            tune_ack=tune_path.with_suffix('.ack')
            pending_tune=None
            rx=spawn(cmd,stdout=subprocess.PIPE,env=dict(os.environ,KIWI_AUDIO_HEARTBEAT=str(heartbeat),KIWI_TUNE_FILE=str(tune_path)))
            playback=spawn(['ffmpeg','-hide_banner','-nostdin','-loglevel','warning','-i','pipe:0','-ar','48000','-ac','1','-f','pulse','rx_audio'],stdin=rx.stdout)
            rx.stdout.close()
            failed=False; got_audio=False; encoder_failed=False; skipped=None
            startup=time.monotonic()
            mark=None; audio_start=None; sample_hour=None
            stable_since=None; last_lease=0
            while not stop and time.monotonic()<end:
                before=(lifecycle.process,lifecycle.reason)
                if not lifecycle.tick():
                    print(lifecycle.error,flush=True)
                    encoder_failed=True; break
                if before!=(lifecycle.process,lifecycle.reason):
                    publish(status)
                old_control=(override,control_error,manual_frequency)
                if apply_control(r):
                    skipped='override'
                    break
                desired=tuned_frequency(r)
                if desired!=visit_frequency and pending_tune is None:
                    if r['min_khz']<=desired<=r['max_khz']:
                        kiwi_rig.invalidate(); stable_since=None
                        atomic_json(tune_path,dict(frequency_khz=desired,mode=cfg.mode,low=low,high=high))
                        pending_tune=(desired,time.monotonic())
                    else:
                        # Automatic frequency cannot be restored on this receiver.
                        skipped='override';break
                if pending_tune:
                    try:ack=json.loads(tune_ack.read_text())
                    except (OSError,ValueError):ack={}
                    if ack.get('frequency_khz')==pending_tune[0]:
                        visit_frequency=pending_tune[0];pending_tune=None
                        tune_ack.unlink(missing_ok=True)
                        status['frequency_khz']=visit_frequency
                        stable_since=time.time()
                        mark=None # mixed-frequency sample must not enter learning
                        publish(status)
                    elif time.monotonic()-pending_tune[1]>10:
                        control_error='Retune not acknowledged'
                        pending_tune=None
                        tune_path.unlink(missing_ok=True)
                        publish(status)
                        skipped='override';break
                if old_control!=(override,control_error,manual_frequency):
                    follow=selection(jump,used|{r['id']},r,next_seed,available_rules(rules,health))
                    next_choice=next((x for x in follow if x['id']!=r['id']),None) if end<deadline-1 else None
                    for field in ('country','region','grid','name','frequency_khz'):
                        status['next_'+('receiver' if field=='name' else field)]=next_choice[field] if next_choice else None
                    publish(status)
                skipped=consume_skip(visit,r['id'])
                if skipped:
                    if skipped=='exclude':
                        entry=health.setdefault(r['id'],{})
                        entry.update(excluded_by_user=True,excluded_at=time.time())
                        atomic_json(health_path,health)
                    print(f"Manual {skipped}: {r['name']}; trying another receiver",flush=True)
                    break
                age=audio_age(heartbeat)
                if age is not None and age<=STALL_TIMEOUT and not got_audio:
                    got_audio=True; any_audio=True
                    stable_since=time.time()
                    audio_start=time.monotonic(); sample_hour=local_hour(r,time.time())
                    mark=cursor(activity_root)
                    status['state']='kiwi_requested'; publish(status)
                    publish_grid(r['grid'],jump)
                if rx.poll() is not None or playback.poll() is not None:
                    if not got_audio or end-time.monotonic()>1: failed=True
                    break
                if (not got_audio and time.monotonic()-startup>=STARTUP_TIMEOUT) or (got_audio and (age is None or age>STALL_TIMEOUT)):
                    failed=True; break
                if got_audio and pending_tune is None and stable_since is not None and age is not None and age<=3 and time.monotonic()-last_lease>=1:
                    kiwi_rig.publish(r['grid'],visit_frequency,cfg.mode,abs(high-low),stable_since,jump)
                    last_lease=time.monotonic()
                elif pending_tune is not None or age is None or age>3:
                    kiwi_rig.invalidate()
                time.sleep(.2)
            kiwi_rig.invalidate()
            terminate(playback); terminate(rx); playback=rx=None
            tune_path.unlink(missing_ok=True);tune_ack.unlink(missing_ok=True)
            heartbeat.unlink(missing_ok=True)
            publish_grid()
            history[r['id']]=max(time.time(),history[r['id']]); atomic_json(history_path,history)
            if got_audio: previous=r
            if got_audio and not (failed or skipped or stop or encoder_failed) and audio_start is not None:
                count=detected_since(mark,activity_root)
                if count is not None:
                    observe(activity,r['id'],visit_frequency,sample_hour,time.monotonic()-audio_start,count)
                    atomic_json(activity_path,activity)
                    print(f"Activity sample: {count} detected bursts",flush=True)
            seed=next_seed
            if encoder_failed: return False
            if not stop and not skipped and (failed or got_audio):
                entry=update_health(health,r['id'],'failed' if failed else 'ok')
                atomic_json(health_path,health)
                if failed:
                    print(f"Receiver failed: {r['name']} ({entry['consecutive_failures']}/{FAILURE_LIMIT}); "+("auto-disabled" if entry['disabled'] else "cooldown")+"; trying another receiver",flush=True)
            if stop or time.monotonic()>=deadline: break
            publish(dict(state='kiwi_handoff',frequency_khz=visit_frequency,mode=cfg.mode,next_country=status['next_country'],next_receiver=status['next_receiver'],next_frequency_khz=status.get('next_frequency_khz')))
            if continuous:
                rows=refresh_directory(rows)
            else:
                rows=directory()
        return any_audio and not stop
    finally:
        kiwi_rig.invalidate()
        for p in (playback,rx): terminate(p)
        lifecycle.stop()
        heartbeat.unlink(missing_ok=True)
        publish_grid()
        write_status({'state':'idle'})
        for s,h in old.items(): signal.signal(s,h)

def discover(frequency,restrict=None,limit=25,target_grid=None,max_distance=None,regional=None):
    target=grid_center(target_grid) if target_grid else None
    rows=list(r for r in candidates(directory(),frequency,regional) if region_match(r,restrict))
    if target is not None:
        for r in rows:r['distance_km']=distance_km(r['lat'],r['lon'],target)
        rows=[r for r in rows if max_distance is None or r['distance_km']<=max_distance]
        rows.sort(key=lambda r:(r['distance_km'],-r['snr'],r['id']))
    else:rows.sort(key=lambda r:-score(r,time.time()))
    for r in rows[:limit]:
        distance=f"{r['distance_km']:.1f} km  " if target is not None else ''
        print(f"{distance}{r['id']} http://{r['host']}:{r['port']}  {r['region']} {r['grid']}  {r['frequency_khz']:g} kHz  SNR {r['snr']:g}  free {r['free']}  limits={r['limits']}  {r['name']}")
    print(f'{len(rows)} candidates; not permission to stream.')

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--rx-freq-khz',type=float,required=True);p.add_argument('--region',choices=REGIONS);p.add_argument('--limit',type=int,default=25)
    a=p.parse_args(); discover(a.rx_freq_khz,a.region,a.limit)
