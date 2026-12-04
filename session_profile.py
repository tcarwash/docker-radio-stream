"""Validated YAML profiles; CLI flags take precedence over profile defaults."""
import math
from pathlib import Path

def frequency(value):
    if isinstance(value,bool):raise ValueError('Frequency must be numeric kHz')
    try:v=float(value)
    except (TypeError,ValueError):raise ValueError('Frequency must be numeric kHz') from None
    if not math.isfinite(v) or not 0<v<=30000:raise ValueError('Frequency must be within 0–30000 kHz')
    v=round(v,3)
    if v<=0:raise ValueError("Frequency must be at least 0.001 kHz")
    return v

def load_profile(path,regions):
    import yaml
    try:
        data=yaml.safe_load(Path(path).read_text()) or {}
    except (OSError,yaml.YAMLError) as exc:raise ValueError(f'Invalid profile: {exc}') from exc
    if not isinstance(data,dict):raise ValueError('Profile must be a mapping')
    fields={'rx_freq_khz','minutes','continuous','rollover_hours','offline_seconds','stream_provider','output','audio_source','stream_gain_db','mode','bandwidth_hz','no_narration','title','no_title_update','receiver','rotate','target_grid','max_distance_km','dwell_minutes','region','activity_recordings'}
    extra=set(data)-fields-{'regional_frequencies_khz'}
    if extra:raise ValueError(f'Unknown profile keys: {", ".join(map(str,extra))}')
    regional=data.pop('regional_frequencies_khz',{})
    if not isinstance(regional,dict) or any(k not in regions for k in regional):raise ValueError('regional_frequencies_khz must map known region names to kHz')
    regional={k:frequency(v) for k,v in regional.items()}
    tokens=[]
    for k,v in data.items():
        flag='--'+k.replace('_','-')
        if k in ('continuous','no_narration','no_title_update'):
            if not isinstance(v,bool):raise ValueError(f'{k} must be true or false')
            if v:tokens.append(flag)
        elif k=='region':
            if isinstance(v,str):v=[v]
            if not isinstance(v,list) or any(x not in regions for x in v):raise ValueError('region must be a region or list')
            for x in v:tokens.extend([flag,x])
        elif v is not None:
            if isinstance(v,(dict,list,bool)):raise ValueError(f'Invalid value for {k}')
            tokens.extend([flag,str(v)])
    return tokens,regional

def merge_tokens(defaults,cli):
    # Each value here was generated from a known profile field.
    explicit={x.split('=',1)[0] for x in cli if x.startswith('--')}
    if explicit & {'--rotate','--target-grid'}:explicit.update({'--rotate','--target-grid'})
    if explicit & {'--stream-provider','--output'}:explicit.update({'--stream-provider','--output'})
    if explicit & {'--continuous','--minutes'}:explicit.update({'--continuous','--minutes'})
    out=[];i=0
    while i<len(defaults):
        flag=defaults[i];size=1 if flag in ('--continuous','--no-narration','--no-title-update') else 2
        if flag not in explicit:out.extend(defaults[i:i+size])
        i+=size
    return out+cli


def select_output(env,provider=None,output=None):
    """Select a session destination without changing saved credentials."""
    if provider and output:raise ValueError("Select stream_provider or output, not both")
    if output:
        env["STREAM_OUTPUT"]=output
        for key in ("YT_STREAM_KEY","TWITCH_STREAM_KEY","STREAM_PROVIDER"):
            env.pop(key,None)
    elif provider:
        if provider not in ("twitch","youtube"):raise ValueError("Unknown stream provider")
        env["STREAM_PROVIDER"]=provider
        env.pop("STREAM_OUTPUT",None)
        env.pop("YT_STREAM_KEY" if provider=="twitch" else "TWITCH_STREAM_KEY",None)
