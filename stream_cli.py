#!/usr/bin/env python3
"""Run a bounded manual receiver/encoder session in the persistent desktop."""
import argparse
import os
import sys
import subprocess
import json
import tempfile
from pathlib import Path
from radio import configure
from session import session_lock, _run_locked
from tuning_status import write_status
from broadcast_audio import filtered_command
from narration import narration_sources
from kiwi_rig import bridge
from contextlib import nullcontext

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config",help="YAML session profile inside container")
    p.add_argument("--rx-freq-khz", type=float, default=os.environ.get("RX_FREQ_KHZ", "7110"))
    p.add_argument("--minutes", type=int, default=None)
    p.add_argument("--continuous", action="store_true", help="Run Twitch Kiwi reception until stopped")
    p.add_argument("--rollover-hours", type=float, default=24, help="Twitch encoder rollover interval (1–46 hours)")
    p.add_argument("--offline-seconds", type=int, default=120, help="Offline gap between planned broadcasts (30–600 seconds)")
    destination=p.add_mutually_exclusive_group()
    destination.add_argument("--stream-provider", choices=("twitch","youtube"), help="Use existing provider credentials from environment")
    destination.add_argument("--output", help="Local file or streaming URL; overrides provider")
    p.add_argument("--audio-source", choices=("auto", "pulse"), default="auto",
                   help="pulse uses an existing local feed, without connecting an SDR")
    p.add_argument("--stream-gain-db", type=float, default=float(os.environ.get("STREAM_GAIN_DB","8")), help="Broadcast-only audio gain in dB (default 8); peak limiter always enabled")
    p.add_argument("--mode", choices=("usb","lsb","am"), default=os.environ.get("RX_MODE","usb"))
    p.add_argument("--bandwidth-hz",type=int, default=int(os.environ.get("RX_BANDWIDTH_HZ","3000")))
    p.add_argument("--no-narration", action="store_true", help="Disable broadcast-only microphone mixer")
    p.add_argument("--title", help="Override automatic Twitch title")
    p.add_argument("--no-title-update", action="store_true")
    p.add_argument("--receiver", choices=("configured","kiwi"), default="configured")
    from kiwi_director import STRATEGIES, REGIONS
    selection=p.add_mutually_exclusive_group()
    selection.add_argument("--rotate", choices=STRATEGIES)
    selection.add_argument("--target-grid",help="Fixed Maidenhead target; nearest eligible Kiwi, no scheduled dwell hops")
    p.add_argument("--max-distance-km",type=float,help="Optional maximum distance from target grid center")
    p.add_argument("--dwell-minutes", type=int, default=20)
    p.add_argument("--region", choices=REGIONS, action="append", help="Restrict to region; repeat to select several")
    p.add_argument("--activity-recordings",default=os.environ.get("KIWI_ACTIVITY_RECORDINGS"),help="Data2G native recorder root (detected burst statistics)")
    p.add_argument("--discover", action="store_true", help="List Kiwi directory candidates without connecting")
    from session_profile import load_profile,merge_tokens
    pre=argparse.ArgumentParser(add_help=False)
    pre.add_argument("--config")
    initial,rest=pre.parse_known_args()
    regional={}
    if initial.config:
        try:defaults,regional=load_profile(initial.config,REGIONS)
        except (ValueError,ImportError) as exc:p.error(str(exc))
        args=p.parse_args(merge_tokens(defaults,rest))
    else:args=p.parse_args()
    if regional and not (args.rotate or args.receiver=="kiwi" or args.target_grid):
        p.error("Regional frequencies require Kiwi director mode")
    if not -20 <= args.stream_gain_db <= 18:
        p.error("--stream-gain-db must be -20 to 18")
    if args.target_grid:
        from kiwi_director import grid_center
        try:grid_center(args.target_grid)
        except ValueError as exc:p.error(str(exc))
        args.target_grid=args.target_grid.strip().upper()
    if args.max_distance_km is not None and (not args.target_grid or not 0<args.max_distance_km<=20016):
        p.error("--max-distance-km requires --target-grid and must be positive, at most 20016")
    if args.discover:
        from kiwi_director import discover
        discover(args.rx_freq_khz,args.region,target_grid=args.target_grid,max_distance=args.max_distance_km,regional=regional)
        return 0
    rotating = args.rotate is not None or args.receiver == "kiwi" or args.target_grid is not None
    if args.rotate=="regional" and not args.region:p.error("--rotate regional requires --region")
    if not 1 <= args.dwell_minutes <= 120:
        p.error("--dwell-minutes must be 1–120")
    if rotating and args.audio_source != "auto":
        p.error("Kiwi rotation requires --audio-source auto")
    if args.continuous and (not rotating or args.minutes is not None):
        p.error("--continuous requires Kiwi rotation and cannot be combined with --minutes")
    if not 1 <= args.rollover_hours <= 46:
        p.error("--rollover-hours must be 1–46")
    if not 30 <= args.offline_seconds <= 600:
        p.error("--offline-seconds must be 30–600")
    args.minutes = 20 if args.minutes is None else args.minutes
    if args.minutes < 1:
        p.error("--minutes must be positive")
    env = os.environ
    env.update(RX_FREQ_KHZ=str(args.rx_freq_khz), RX_MODE=args.mode, RX_BANDWIDTH_HZ=str(args.bandwidth_hz),
               RECEIVERS_FILE=env.get("RECEIVERS_FILE","/config/receivers.json"), DISPLAY=":99",
               PULSE_SERVER="unix:/run/radio/pulse/native")
    try:
        from session_profile import select_output
        select_output(env,args.stream_provider,args.output)
        if rotating:
            # configure() validates the common output settings. The director
            # chooses approved endpoints itself, never this placeholder.
            from kiwi_director import approved, auto_enroll_enabled
            rules = approved(env.get("KIWI_APPROVED_FILE","/config/kiwi-approved.json"))
            if not rules and not auto_enroll_enabled(env.get("KIWI_APPROVED_FILE","/config/kiwi-approved.json")):
                raise ValueError("No enabled KiwiSDRs configured. Use --discover.")
            with tempfile.TemporaryDirectory() as tmp:
                path=Path(tmp)/"map.json"
                path.write_text(json.dumps([dict(type="kiwi",host="127.0.0.1",port=8073,min_khz=0,max_khz=30000,name="Global Kiwi director")]))
                cfg=configure(dict(env,RECEIVERS_FILE=str(path)))
        else:
            cfg = configure(env)
        if args.continuous and cfg.stream_provider != "twitch":
            raise ValueError("--continuous currently requires Twitch streaming (not a local output file)")
        if not cfg.stream_output:
            raise ValueError("Configure a streaming key or specify --output")
        original_stream_command=cfg.stream_command
        cfg.stream_command=lambda: filtered_command(original_stream_command(), args.stream_gain_db, narration=not args.no_narration)
        source = args.audio_source
        if source == "auto":
            source = "websdr" if cfg.receiver.get("type") == "websdr" else "kiwi"
        command = cfg.websdr_command() if source == "websdr" else None
        with session_lock(env.get("SESSION_LOCK_FILE","/run/radio/session.lock")), (nullcontext() if args.no_narration else narration_sources()), (bridge() if rotating else nullcontext()):
            def refresh_title():
                if cfg.stream_provider != "twitch" or args.no_title_update: return
                from twitch_live import default_title, set_title, TwitchError
                title = args.title or default_title(env.get("STREAM_TITLE_PREFIX","Radio"), cfg.frequency, cfg.mode)
                token_file = Path(env.get("TWITCH_TOKEN_FILE", "/state/twitch-oauth.json"))
                if token_file.is_file():
                    try:
                        set_title(token_file, title)
                        print("Twitch title:", title, flush=True)
                    except (TwitchError, ValueError, OSError, KeyError):
                        print("Warning: Twitch title update failed; continuing with existing title", file=sys.stderr)
                else:
                    print("Warning: Twitch title authorization not configured; continuing with existing title", file=sys.stderr)
            if rotating:
                from kiwi_director import run
                return 0 if run(cfg,args.minutes,args.dwell_minutes,env.get("KIWI_APPROVED_FILE","/config/kiwi-approved.json"),
                                env.get("KIWI_HISTORY_FILE","/state/kiwi-history.json"),args.region,
                                continuous=args.continuous,rollover_hours=args.rollover_hours,
                                offline_seconds=args.offline_seconds,refresh_title=refresh_title,
                                strategy=args.rotate or "global",activity_root=args.activity_recordings,
                                target_grid=args.target_grid,max_distance=args.max_distance_km,regional_frequencies=regional) else 1
            refresh_title()
            write_status({"state": "starting", "frequency_khz": cfg.frequency, "mode": cfg.mode, "passband_hz": cfg.passband,
                          "receiver": cfg.receiver["name"]})
            try:
                return 0 if _run_locked(args.minutes, source, cfg, command) else 1
            finally:
                write_status({"state": "idle"})
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(f"Session error: {exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
