"""Run one duration-selected receiver/stream session from docker compose exec."""
import argparse
import fcntl
import os
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from radio import configure, spawn, terminate
from tuning_status import DEFAULT_STATUS_PATH, write_status
import youtube_live


@contextmanager
def session_lock(path='/run/radio/session.lock'):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'a+') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('A session is already running') from None
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def create_youtube_event(cfg, minutes, title, privacy, start_lead_seconds):
    if cfg.stream_provider != 'youtube':
        raise ValueError('YouTube API events require YouTube streaming output')
    stream_id = os.environ.get('YOUTUBE_STREAM_ID', '')
    if not stream_id:
        raise ValueError('YOUTUBE_STREAM_ID is required for YouTube API events')
    return youtube_live.create_event(
        youtube_live.YouTubeAPI(), stream_id, title, privacy, minutes, start_lead_seconds)


def wait_until(start_time, processes=(), interrupted=None):
    while True:
        if interrupted and interrupted():
            return False
        if any(process.poll() is not None for process in processes):
            return False
        remaining = (start_time - datetime.now(timezone.utc)).total_seconds()
        if remaining <= 0:
            return True
        time.sleep(min(remaining, 0.2))


def run(minutes, audio_source='websdr', youtube_event=False, youtube_title=None,
        youtube_privacy='unlisted', youtube_start_lead_seconds=60):
    if minutes < 1:
        raise ValueError('minutes must be at least 1')
    if audio_source not in ('websdr', 'kiwi', 'pulse'):
        raise ValueError('audio_source must be websdr, kiwi or pulse')
    cfg = configure(os.environ)
    command = cfg.websdr_command() if audio_source == 'websdr' else None
    youtube_event = youtube_event or bool(youtube_title)
    if youtube_event and cfg.stream_provider != 'youtube':
        raise ValueError('YouTube API events require YouTube streaming output')
    lock_path = os.environ.get('SESSION_LOCK_FILE', '/run/radio/session.lock')
    with session_lock(lock_path):
        scheduled_start = None
        if youtube_event:
            title = youtube_title or f'Radio {cfg.frequency:g} kHz {cfg.mode.upper()}'
            event = create_youtube_event(cfg, minutes, title, youtube_privacy,
                                         youtube_start_lead_seconds)
            scheduled_start = event['scheduled_start']
            print(f"Created YouTube event {event['id']} for {scheduled_start.isoformat()}", flush=True)
        return _run_locked(minutes, audio_source, cfg, command, scheduled_start)


def _run_locked(minutes, audio_source, cfg, command, scheduled_start=None):
    status_path = os.environ.get('TUNING_STATUS_FILE', DEFAULT_STATUS_PATH)
    if audio_source == 'pulse':
        write_status({'state': 'external'}, status_path)
        print(f"Streaming external PulseAudio input for up to {minutes} minutes", flush=True)
    else:
        write_status({
            'state': 'requested' if audio_source == 'websdr' else 'commanded',
            'frequency_khz': cfg.frequency,
            'mode': cfg.mode,
            'passband_hz': cfg.passband,
            'receiver': cfg.receiver['name'],
        }, status_path)
        print(f"Listening on {cfg.receiver['name']} {cfg.frequency:g} kHz for up to {minutes} minutes", flush=True)
    rx = playback = stream = None
    stop = False

    def on_signal(_signal, _frame):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    failed = False
    try:
        if audio_source != 'pulse':
            if audio_source == 'kiwi':
                command = cfg.receiver_command() + ['--connect-retries=1', '--busy-retries=1']
            receiver_env = os.environ.copy()
            receiver_env['TUNING_RECEIVER'] = cfg.receiver['name']
            receiver_env['TUNING_MIN_KHZ'] = str(cfg.receiver.get('min_khz', 0))
            receiver_env['TUNING_MAX_KHZ'] = str(cfg.receiver.get('max_khz', 30000))
            receiver_env['TUNING_MODE_INVERTED'] = str(int(
                audio_source == 'websdr' and cfg.receiver.get('mode_inverted', False)))
            rx = spawn(command, stdout=subprocess.PIPE, env=receiver_env)
            pcm = ['-f', 's16le', '-ar', '8000', '-ac', '1'] if audio_source == 'websdr' else []
            playback = spawn(['ffmpeg', '-hide_banner', '-nostdin', '-loglevel', 'warning',
                              *pcm, '-i', 'pipe:0', '-ar', '48000', '-ac', '1', '-f', 'pulse',
                              'rx_audio'], stdin=rx.stdout)
            rx.stdout.close()
        if scheduled_start:
            if not wait_until(scheduled_start, (rx, playback) if audio_source != 'pulse' else (),
                              interrupted=lambda: stop):
                if stop:
                    return False
                print('Receiver ended before scheduled broadcast start', flush=True)
                failed = True
                return False
            if stop:
                return False
            if audio_source != 'pulse' and (rx.poll() is not None or playback.poll() is not None):
                print('Receiver ended before scheduled broadcast start', flush=True)
                failed = True
                return False
        if cfg.stream_command():
            stream = spawn(cfg.stream_command())
        deadline = time.monotonic() + minutes * 60
        while not stop and time.monotonic() < deadline:
            if audio_source != 'pulse' and (rx.poll() is not None or playback.poll() is not None):
                print('Receiver ended; not reconnecting', flush=True)
                failed = True
                break
            if stream and stream.poll() is not None:
                print('Stream ended; stopping receiver', flush=True)
                failed = True
                break
            time.sleep(0.2)
        return not failed and not stop
    finally:
        for process in (stream, playback, rx):
            terminate(process)
        print('Session ended', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='One duration-selected audio receive-and-stream session')
    parser.add_argument('--minutes', type=int, default=20)
    parser.add_argument('--audio-source', choices=('websdr', 'kiwi', 'pulse'), default='websdr',
                        help='container WebSDR (default), legacy KiwiSDR, or external PulseAudio')
    parser.add_argument('--youtube-event', action='store_true',
                        help='create and bind a scheduled YouTube event before streaming')
    parser.add_argument('--youtube-title', help='YouTube event title (default uses frequency and mode)')
    parser.add_argument('--youtube-privacy', choices=('public', 'unlisted', 'private'), default='unlisted')
    parser.add_argument('--youtube-start-lead-seconds', type=int, default=60)
    args = parser.parse_args()
    try:
        if not run(args.minutes, audio_source=args.audio_source,
                   youtube_event=args.youtube_event, youtube_title=args.youtube_title,
                   youtube_privacy=args.youtube_privacy,
                   youtube_start_lead_seconds=args.youtube_start_lead_seconds):
            sys.exit(1)
    except (ValueError, RuntimeError, OSError) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        sys.exit(1)
