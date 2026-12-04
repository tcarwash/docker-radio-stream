# Radio application streaming base image

Ubuntu 24.04 base for a generic GUI radio application, VNC, duration-selected **container-native WebSDR** sessions, and optional YouTube Live output. No host browser, Node installation, or audio helper is required.

```
WebSDR URL selected by frequency map
  -> container Playwright Chromium (frequency/mode/filter + decoded audio hook)
  -> mono 8 kHz PCM -> FFmpeg -> PulseAudio rx_audio
  -> rx_audio_input (Radio-Loopback) -> GUI capture application
Xvfb desktop + rx_audio.monitor -> FFmpeg H.264/AAC -> YouTube RTMPS or local FLV
Xvfb desktop -> authenticated x11vnc -> host loopback :5900
                                   -> optional websockify/noVNC :6080 -> browser
Xvfb desktop -> always-on-top frequency/readback indicator
```

This is decoded audio, **not RF/IQ**. An audio spectrum can use it; a receiver's RF waterfall cannot. The virtual card is a PulseAudio null sink, not a hardware/ALSA `snd-aloop` device. GUI capture apps must select `rx_audio_input` (`Radio-Loopback`). VNC transports video, not audio.

## Setup and run

1. `docker compose build`
2. Review `config/receivers.json`. Entries are first-match inclusive ranges, not automatic discovery, capacity checks, antenna-direction selection or failover. The shipped map uses Northern Utah WebSDR 1 for 160/80/60/40m and WebSDR 2 for 30/20/17/15/12/10m. Frequencies in gaps fail closed. See [provider evidence](tools/websdr/PROVIDER.md).
3. Create an authenticated VNC password file:
   `docker run --rm -it --user "$(id -u):$(id -g)" -v "$PWD/config:/config" --entrypoint x11vnc ghcr.io/tcarwash/radio-stream:base -storepasswd /config/vnc.pass`
   Replace any local test credentials before deployment. Classic VNC uses only the first eight password characters; never expose port 5900 publicly. Use host loopback or `ssh -L 5900:127.0.0.1:5900 your-host`.
4. Configure `.env` from `.env.example`. Set `APP_COMMAND` to an executable and arguments (not shell syntax). Default `xterm` is a generic placeholder. Set `STREAM_PROVIDER=youtube` with `YT_STREAM_KEY`, or `STREAM_PROVIDER=twitch` with `TWITCH_STREAM_KEY`; alternatively set `STREAM_OUTPUT=/recordings/test.flv` for a local test, or leave streaming unset for audio-only operation. Never commit `.env`, print full encoder commands or share full `docker inspect` output: stream keys appear in environment/process arguments.
5. `mkdir -p recordings` (writable by UID 1000), then `docker compose up -d`. Boot starts the configured GUI, Xvfb, VNC and virtual sound device. It does **not** connect to a receiver or start a broadcast.
6. Start the default workflow:
   `docker compose exec -T radio python3 /opt/radio/session.py --minutes 5`

Override tuning for one session without recreating the app container:

```sh
docker compose exec -T -e RX_FREQ_KHZ=7074 -e RX_MODE=usb -e RX_BANDWIDTH_HZ=3000 radio python3 /opt/radio/session.py --minutes 5
```

`RX_FREQ_KHZ` is kHz; mode is `usb`, `lsb`, or `am`; bandwidth is total Hz (USB 0..BW, LSB -BW..0, AM symmetric). The shipped Northern Utah map sends the requested mode directly: USB selects a positive passband and LSB a negative passband. The previous inversion workaround has been removed from the map. The HUD now separates the requested mode from the page's local mode/filter state; the page state is not an RF/audio acknowledgement. A page must implement `setfreqb`, `setmf` and `hook_webaud`; unrelated OpenWebRX pages are not compatible. Listener identity can be passed with `docker compose exec -e WEBSDR_NAME=YOURCALL ...`.

### Cron scheduling

Cron can call the same `session.py` command; no scheduler process needs to run in the container. Each invocation starts receiver/audio/FFmpeg and stops them together after `--minutes`. Set the frequency, mode and bandwidth per cron job with `docker compose exec -e` overrides. For example, this runs a 20-minute USB session at 7.074 MHz every weekday at 18:00:

```cron
0 18 * * 1-5 cd /path/to/docker_stream && docker compose exec -T -e RX_FREQ_KHZ=7074 -e RX_MODE=usb -e RX_BANDWIDTH_HZ=3000 radio python3 /opt/radio/session.py --minutes 20 >> /var/log/radio-stream.log 2>&1
```

Use another cron entry for each scheduled frequency/mode block, leaving enough time between entries for the previous session to end. The in-container lock rejects overlaps rather than replacing a running session. Cron uses the stream key configured in Compose; it does not need the key in the crontab.

Example map entry:

```json
{"name":"Northern Utah 40m","type":"websdr","min_khz":7000,"max_khz":7300,"url":"http://websdr1.sdrutah.org:8901/index1a.html"}
```

The command blocks for the requested session duration; `--minutes` has a 20-minute default and no local maximum. Receiver, playback and configured video output stop together on completion/failure; the desktop/app remain running. The bridge fails on startup/tuning errors, WebSocket close, or 15 seconds without PCM; it **never reloads/reconnects**. Terminating the container-side session sends cleanup signals; merely killing a detached Docker CLI is not a reliable remote cancellation mechanism.

## Operator limits

There is no local per-session maximum or rolling daily quota. A process lock still prevents overlapping sessions inside this container. Set the desired duration explicitly and follow the selected receiver operator's limits. Northern Utah's [terms](https://www.sdrutah.org/info/about.html) prohibit permanent connections defeating timeouts without permission; the [Kiwi FAQ](https://www.sdrutah.org/info/kiwifaq.html) asks amateurs to prefer conventional WebSDRs on covered bands. These are separate services with separate operator rules; check operator and content permissions before unattended use or rebroadcasting. No scheduler is installed.

Legacy Kiwi maps (`host`, `port`, optional `type: kiwi`) remain available explicitly with `--audio-source kiwi`; kiwiclient is pinned to `4eb733e6b6147f7fbeb97ced64cdac029b202d18`. `--audio-source pulse` streams an already-supplied external Pulse feed. Neither is the default, and neither supplies RF/IQ. The old host-browser shell helper is retired; use the session command directly.

## Derived applications

Use `FROM ghcr.io/tcarwash/radio-stream:base`, switch to root only to install packages/copy the app, then back to `USER radio`. Package AppImages in the derived image; `APPIMAGE_EXTRACT_AND_RUN=1` runs Type 2 AppImages without privileged mode or `/dev/fuse`. Invoke the ELF directly, not through Bash. The base includes glibc 2.39, common OpenGL and Qt xcb helper libraries; a newer ABI requirement needs a compatible base. Consumer `APP_COMMAND` remains overridable.

The GUI inherits `DISPLAY=:99`, the shared `PULSE_SERVER`, `PULSE_SINK=rx_audio`, and `PULSE_SOURCE=rx_audio_input`. Inspect with `docker compose exec radio pactl list short sinks` and `docker compose exec radio pactl list short sources`. A listed device does not prove the GUI selected it; validate actual capture/visible response with the app.

## Browser desktop access (noVNC)

noVNC is installed in the base image but is **disabled by default**. It provides
keyboard/mouse interaction with the same X11 desktop as native VNC; both can
connect concurrently. It requires the existing VNC password file. Neither
desktop protocol transports audio; the virtual audio devices remain available
inside the container.

Enable it with the optional Compose overlay (all host IPv4 interfaces by default):

```sh
docker compose -f compose.yaml -f compose.novnc.yaml up -d --build
```

Open `http://localhost:6080/vnc.html?autoconnect=1&resize=scale` on the host, or use the host LAN/VPN IP from another machine, and enter your
VNC password. Close the browser to disconnect; the application keeps running.
Use the same Compose files when stopping or recreating the service.

To restrict access to NetBird only, set `NOVNC_BIND` to the host's actual NetBird IPv4
address (see `ip -4 addr show wt0`) and optionally `NOVNC_PORT` in `.env`.
Then recreate the service with the overlay. Connect to
`http://<vpn-ip>:<port>/vnc.html?autoconnect=1&resize=scale` from an authorized
VPN peer. The original native VNC port stays on host loopback.

**Security:** websockify serves HTTP/WebSocket, not HTTPS, by default. The VNC
password authenticates the session but has the classic eight-character limit;
use the encrypted VPN or an SSH tunnel, with access restricted to trusted
peers. The default 0.0.0.0 bind requires you to enforce access using host/network
firewall rules or VPN policy. Do not forward either port from your router or
publish 5900 to the network. For browser access outside the VPN, use an
authenticated TLS reverse proxy instead. Set NOVNC_BIND=127.0.0.1 to restrict access to loopback; the
container-side service listens on port 6080 only when enabled.

### Generic GUI test containers

Set `DESKTOP_ONLY=1` to skip receiver-map validation and the legacy tuning HUD; set `RECEIVER_VFO=0` to hide the new VFO as well.
The Xvfb display, Openbox, PulseAudio, native VNC and optional noVNC remain
available. No receiver session or stream is started by boot. This mode needs
only an app command and a VNC password file, so it works for non-radio apps too.

For a disposable test desktop (choose a unique name and unused host port):

```sh
docker run --rm -d --init --name gui-test --shm-size=256m \
  -e DESKTOP_ONLY=1 -e NOVNC_ENABLED=1 \
  -e WIDTH=1366 -e HEIGHT=768 \
  -e APP_COMMAND='xterm -title GUI-test' \
  -v "$PWD/config/vnc.pass:/config/vnc.pass:ro" \
  -p 0.0.0.0:6081:6080 \
  ghcr.io/tcarwash/radio-stream:base
```

Open `http://localhost:6081/vnc.html`, then stop with
`docker stop gui-test`. To restrict access, replace 0.0.0.0 with the host VPN or loopback address. Substitute your derived application image for the base
and override `APP_COMMAND` as needed; no native VNC port needs to be published.
The default image command must run `/opt/radio/radio.py` for this facility.

For agent-driven tests, keep the container isolated from host radio devices,
credentials and unrelated application state. Use a disposable state directory
or volume, and do not mount the Docker socket. Desktop tests may use
`docker exec gui-test ...` for logs, application test commands, or X11 captures
while an operator uses the browser.

## Screen annotation

The image includes two X11 annotation tools:

- `gromit-mpx` draws over the desktop. Start it with `docker compose exec radio gromit-mpx`, then use its default hotkeys to toggle drawing and clear marks.
- `flameshot gui` opens a screen capture selection with drawing, arrows, text, and blur tools. Start it with `docker compose exec radio flameshot gui`; it uses the container's `DISPLAY` and lets you save the annotated capture.

## Hamlib

During an active WebSDR session, the browser bridge serves a Hamlib NET rigctl endpoint at `127.0.0.1:4532`. It reports the requested logical mode and page-local frequency state; it does not independently verify RF demodulation. With `mode_inverted: true`, Hamlib USB/LSB are mapped to the opposite WebSDR page mode and signed passband. No serial device or `rigctld` process is needed for this endpoint. Configure an application running in the container to use Hamlib model **NET rigctl (2)** at `127.0.0.1:4532`. Test from the container with `docker compose exec radio rigctl -m 2 -r 127.0.0.1:4532 f` (read Hz), `docker compose exec radio rigctl -m 2 -r 127.0.0.1:4532 F 14075000` (set 14.075 MHz in the default 20 m map), and `docker compose exec radio rigctl -m 2 -r 127.0.0.1:4532 M LSB 2400` (set mode/bandwidth). Control is available only while the WebSDR session is active, accepts USB/LSB/AM, and rejects frequencies outside the selected receiver's configured range. The endpoint is loopback-only and receive-only; it does not transmit.

The installed Hamlib utilities can also control a physical radio separately. Pass through its device in `compose.yaml` (for example `devices: - /dev/ttyUSB0:/dev/ttyUSB0`) and add the host device's group ID under Compose `group_add` if needed; check with `stat -c '%g' /dev/ttyUSB0`. List model IDs with `docker compose exec radio rigctl -l`; direct access is `docker compose exec -it radio rigctl -m MODEL_ID -r /dev/ttyUSB0`. A separate physical-radio server can be started with `rigctld -m MODEL_ID -r /dev/ttyUSB0 -T 127.0.0.1 -t 4533`. No physical radio is assumed or started by default; keep the container unprivileged and do not publish Hamlib ports publicly.

## YouTube and Twitch

For YouTube, enable Live and set `STREAM_PROVIDER=youtube` and `YT_STREAM_KEY` in `.env`. For cron-created events, also configure a Google OAuth client and refresh token with the `https://www.googleapis.com/auth/youtube.force-ssl` scope and offline access, plus `YOUTUBE_STREAM_ID`. Enable the YouTube Data API v3 in the Google Cloud project. The OAuth account must own the channel. See Google's [OAuth offline-access flow](https://developers.google.com/identity/protocols/oauth2/web-server). These credentials are secrets; keep them in `.env` and recreate the container after changes.

Create or select a reusable live stream in YouTube Studio, then get its ID with `docker compose exec radio python3 /opt/radio/youtube_live.py list-streams` and set `YOUTUBE_STREAM_ID`. Each `session.py --youtube-event` run creates a new unlisted event, binds it to that stream, starts the receiver early, and begins the encoder at the event's scheduled start (60-second lead by default). `--youtube-title` overrides the default frequency/mode title; use `--youtube-privacy public` if you want the event discoverable. Example:

```sh
docker compose exec -T -e RX_FREQ_KHZ=7074 -e RX_MODE=usb -e RX_BANDWIDTH_HZ=3000 radio python3 /opt/radio/session.py --minutes 20 --youtube-event --youtube-privacy unlisted
```

You can add `--youtube-event --youtube-privacy unlisted` to the cron command above to create one YouTube event for each run. `--youtube-start-lead-seconds` adjusts event lead time if receiver startup needs more preparation. Without `--youtube-event`, cron only sends the encoder feed and YouTube events must be created in Studio; auto-start/auto-stop should be enabled for encoder-controlled lifecycle. See [YouTube Live API broadcast lifecycle](https://developers.google.com/youtube/v3/live/life-of-a-broadcast) and [YouTube stream settings](https://support.google.com/youtube/answer/9854503?hl=en).

For Twitch, set `STREAM_PROVIDER=twitch` and `TWITCH_STREAM_KEY` in `.env`. Twitch marks the channel live when the encoder connects and ends the broadcast when the encoder disconnects. The app uses Twitch's RTMPS ingest; the same cron command can start/stop it without Studio event setup. Keep stream keys private and recreate the container after changing `.env`.

## Verification

```sh
/usr/bin/python3 -m unittest -v test_radio test_session test_tuning_status test_youtube_live
docker build -t radio-stream:websdr-test .
/usr/bin/python3 tools/websdr/test_container.py radio-stream:websdr-test
/usr/bin/python3 tools/test_novnc.py radio-stream:websdr-test
```

The WebSDR smoke command creates/removes a separate `--network none` container; it never recreates a consumer. Its loopback HTTP fixture checks Hamlib `rigctl` set/get frequency and mode mapping, generates PCM through the actual Chromium bridge, boots the generic app and PulseAudio, verifies local FLV audio/video and decoded volume, checks page-local tuning status, receiver/encoder cleanup and the surviving desktop. This proves the local pipeline and Hamlib-to-page control path, not public receiver availability, real RF sideband correctness, app-specific decoder success, physical-radio control, or YouTube ingest. `tools/websdr/test_bridge.js` is a shorter standalone browser/protocol/audio fixture test.

The noVNC smoke test uses isolated, disposable desktop containers. It checks that the browser service is off by default, loads the noVNC client, rejects an incorrect password, authenticates, and sends keyboard input through the real WebSocket/VNC path to an X11 application. No RF or public receiver is involved.

## Shared streaming controls and global KiwiSDR rotation

The base image now includes `/opt/stream.sh`, the common manual session CLI
for derived desktop applications. The original `session.py` command remains
available for existing workflows including scheduled YouTube events.

```sh
mkdir -p state recordings
docker compose up -d --build
docker compose exec radio /opt/stream.sh --rx-freq-khz 7110 --minutes 20
docker compose exec radio /opt/stream.sh --rx-freq-khz 7110 --discover
```

Use `--mode usb|lsb|am`, `--bandwidth-hz 3000`, `--output /recordings/test.flv`,
or `--audio-source pulse` for a local audio feed. `RECEIVER_VFO=1` enables
the compact dark frequency/country/next-hop/countdown overlay even in
desktop-only mode. `--stream-gain-db 8` (or STREAM_GAIN_DB) adjusts the
encoder only, with a -2 dBFS peak limiter. The modem input is unchanged.

The receiver directory is discovery metadata, not authorization. Generate a
geographically diverse candidate configuration on the host (requires uv;
the private venv uses timezonefinder 6.5.9):

```sh
./discover-kiwi.sh --rx-freq-khz 7110
./discover-kiwi.sh --rx-freq-khz 7110 --region europe --limit 12
```

Review config/kiwi-approved.json against the operators' policies, verify
country/timezone and permitted dwell/cooldown, then set approved=true and
record permission. Explicit user selection is distinct from operator approval;
operator_policy=denied always excludes the receiver. No receiver list with
live approvals is distributed. The export preserves existing entries and
defaults new entries to pending. Do not infer permission from an open API.

**Opt-in automatic enrollment:** for deployments where you have reviewed
applicable operator policies, create `config/kiwi-auto-enroll.json` with
`{"enabled": true}` (the shipped example is disabled). Rebuild the base
image to include the offline timezone database. With this policy enabled,
the director admits all new directory candidates that pass the existing
frequency, availability, capacity, and geographic checks, at startup and
after every directory refresh, without requiring an export. The host
exporter also enrolls newly discovered candidates when this policy is on;
its default is now all eligible entries, with `--limit` optional. Existing
explicit approvals, pending or denied entries, and ID-based health/manual
exclusions take precedence. New receivers use a maximum 20-minute visit
and 120-minute cooldown, subject to operator-enforced limits. Unknown
locations are skipped. Runtime auto-enrollment does not rewrite the
read-only config; failures and exclusions still persist in the state
volume. Disable the policy to return to explicit approvals only. An open
API or successful connection does not establish rebroadcast permission.
`--discover` remains a read-only preview, not a receiver connection.


```sh
docker compose exec radio /opt/stream.sh --rx-freq-khz 7110 \
  --minutes 240 --receiver kiwi --rotate global --dwell-minutes 20
```

Local activity windows rank the pool first: 17:00–23:00 evening, 15:00–17:00 late afternoon, 23:00–00:00 late evening, 12:00–15:00 afternoon, 00:00–02:00 after midnight, 06:00–12:00 morning, then overnight. SNR, spare slots and proximity to the previous receiver time zone only rank receivers within the same window. The director logs the selected local time and window. This is a heuristic, not measured activity.
The encoder remains running across handoffs; one receiver at a time,
at least two spare slots at discovery, no preemption, no reconnect or
redirect, and no reuse within a session. Startup audio timeout is 15 s,
stall timeout 12 s, and two consecutive failures quarantine the receiver
in state/kiwi-health.json. A 307 redirect currently counts as failure;
legitimate proxy redirects are not yet supported. Cooldowns persist in
state/kiwi-history.json. Remove a receiver's health entry while idle to
clear quarantine, retaining its cooldown. Quiet RF audio counts as audio;
the ranking does not yet learn from Data2G decode activity.

For Twitch automatic titles, authorize the shared helper with its device
flow (use a public Twitch client ID and keep token storage private):
`docker compose exec radio python3 /opt/radio/twitch_live.py --help`.
Set STREAM_TITLE_PREFIX to the application name. The token path defaults
to /state/twitch-oauth.json; use TWITCH_TOKEN_FILE to share one token file
and lock across deployments. Never commit the token.

See [derived desktop recipes](examples/README.md) for Ragtime, Radio Arcade
and PixelQSO. The base contains the reusable runtime; application-specific
source and build prerequisites stay in examples. The current live
deployment need not be recreated to publish changes to this repository.

During a rotation, the VFO's Skip button offers **Skip once**, **Skip &
exclude**, or Cancel. Skip once advances immediately and retains cooldown;
Skip & exclude also writes a persistent user exclusion in kiwi-health.json.
Neither action increments failure counters. The request is tied to the
displayed receiver visit so a late click cannot skip the next SDR.
To restore an excluded receiver, remove its health entry while idle.

### Continuous Twitch rotation and broadcast rollover

```sh
docker compose exec radio /opt/stream.sh --rx-freq-khz 7110 \
  --receiver kiwi --rotate global --dwell-minutes 20 \
  --continuous --rollover-hours 24 --offline-seconds 120
```

Continuous rotation reuses a receiver only after its configured cooldown;
bounded sessions still use each receiver at most once. The director
refreshes the directory and waits with the encoder offline if there are
no eligible receivers. Existing persistent failure counters and explicit
exclusions still apply. Check operator permission and limits before
continuous operation; a cooldown alone does not establish permission.
Continuous mode currently requires Twitch, and is mutually exclusive
with --minutes and local output recording.

The Twitch encoder rolls over at 24 hours by default (configurable 1–46
hours). A handoff within five minutes before the deadline may trigger
an early rollover; otherwise the receiver can continue during the
encoder's independent stop/start. The offline gap defaults to 120 s
(configurable 30–600 s). The title is refreshed before each encoder launch.
Encoder crashes get up to three retries with 5/10/20-second backoff;
60 seconds of stable operation resets the retry budget. Receiver
failures, skips, exclusions, and encoder failures remain distinct.
The VFO shows encoder uptime and rollover countdown or offline status.
Encoder-running status is local, not independent Twitch API verification.

This mode is opt-in and stays attached to the manually launched director.
Container or host restarts do not automatically launch a new continuous
session. Normal desktop launch remains idle.

### Rotation strategies

Use --rotate with one of:
- global (default): local evening activity windows first, then SNR and capacity.
- regional: same ranking, restricted to one or more --region arguments.
- round-robin: least recently visited eligible receiver first, stable ID breaks ties.
- snr: highest directory-reported SNR first (not measured signal strength on the tuned frequency).
- activity: learned Data2G detected-burst rate by receiver, tuned frequency and local hour; optimistic exploration bonus. Falls back to global ranking before observations exist.
- random: uniformly shuffled eligible receiver IDs at each handoff, with a stable preview seed.

All strategies honor frequency coverage, enabled receiver selection, spare slots,
exclusions, cooldowns and operator limits. Repeat --region to select several
regions with any strategy.

Example:
```sh
docker compose exec radio /opt/stream.sh --rx-freq-khz 7110 \
  --rotate regional --region north-america-east --region north-america-west \
  --continuous
```

Activity learning is independent of selection strategy. Set
KIWI_ACTIVITY_RECORDINGS or --activity-recordings to the native Data2G
recording root (Ragtime example: /state/arcade/modem-recordings).
The director counts newly recorded non-lost RX burst detections during
completed audio visits, excluding failed and manually skipped visits.
These are not CRC-verified decoded messages. Observations are stored in
kiwi-activity.json alongside kiwi-history.json, grouped by receiver,
frequency and local hour at visit start. A recorder restart during a
visit invalidates the sample. No payload or callsign is saved in the
activity statistics. The strategy has no historical observations until
new visits are completed. Directory SNR is a receiver-wide metric and
the actual next receiver can differ from the preview if availability
changes.

### Fixed-location Kiwi reception

Specify a Maidenhead locator instead of a rotation strategy:

```sh
docker compose exec radio /opt/stream.sh --rx-freq-khz 7110 \
  --target-grid CN85 --minutes 20
```

Accepts 2-, 4-, 6- and 8-character locators, case-insensitively.
Selects the closest eligible enabled Kiwi by great-circle distance to
the target cell center, using its advertised GPS location. No scheduled
dwell hops: it stays until session end, receiver limit, manual skip or
connection failure. If time remains, it tries the next closest eligible
receiver. Continuous Twitch mode also works with a fixed target,
subject to permitted cooldowns, and waits if no receiver is eligible.
The VFO displays the target grid, receiver distance and fallback.
Optionally set --max-distance-km 300 to prevent far-away fallback.
The target is a selection coordinate, not the actual Ragtime receive-home
locator, which remains the actual receiver location.

Preview the live directory sorted by distance without connecting:

```sh
docker compose exec radio /opt/stream.sh --rx-freq-khz 7110 \
  --target-grid CN85 --max-distance-km 300 --discover
```

Discovery includes unapproved candidates; sessions use the explicitly enabled
pool plus eligible new directory candidates when auto-enrollment is enabled,
and respect health, capacity, frequency coverage, exclusion and
cooldown restrictions. Geographic proximity is not a guarantee of
propagation or reception quality.

### Live director takeover and narration

The VFO Control menu (also available by right-clicking the VFO) includes
Skip, Choose receiver, Target grid, Target country and Return to auto.
A manual receiver selection uses the current eligible enabled pool and
pins the receiver ID; a grid or country selection is a temporary geographic
target. Manual overrides suspend scheduled dwell hops, but never bypass
operator limits, cooldowns, capacity, or exclusions. A current visit already
started with a shorter dwell retains its original connection deadline.
Unavailable targets are rejected before disconnecting the current receiver.
If a pinned receiver later becomes unavailable, the director waits for it
rather than silently moving elsewhere. Return to auto restores the exact
original strategy, regional restrictions and fixed-grid selection.
Overrides are session-local and do not change saved approvals. A stale
request from a previous session is ignored.

The shared stream CLI now creates two independent PulseAudio inputs:
broadcast_rx (receiver audio) and broadcast_mic.monitor (narration). FFmpeg
mixes them with the existing peak limiter. The modem still uses
rx_audio_input, and narration is never connected to it or to a radio.
Receiver audio and microphone can be muted/unmuted separately in the VFO
menu. The microphone starts muted for every session and no physical
microphone is opened automatically. MIC OPEN means unmuted, not that
a capture device is connected. Set --no-narration to use the legacy
single-input encoder.

noVNC does not forward a browser microphone. For remote narration,
run narrate.py on your own computer with Python 3, FFmpeg and an
authenticated SSH connection to the Docker host. Select your microphone
explicitly. Windows example (list devices with
ffmpeg -list_devices true -f dshow -i dummy):

```sh
python narrate.py --ssh user@stream-host --container ragtime_stream-radio-1 --format dshow --input "audio=Your Microphone Name"
```

On Linux use --format pulse --input YOUR_SOURCE_NAME; macOS uses
--format avfoundation --input ":DEVICE_INDEX". No public audio port
is exposed. SSH access must already authorize docker exec. The helper
sends raw 48 kHz mono PCM only while running. Unmute Microphone in the
Control menu when ready, mute it before ending narration, and Ctrl+C
to stop the local capture. A disconnected feed is silent; mute remains
under the director's control until the next session. Do not expose
VNC or Docker access to untrusted clients.

### Session profiles and frequency control

Pass a YAML file with --config (a path visible inside the container):

```sh
docker compose exec radio /opt/stream.sh --config /config/session.example.yaml
```

Copy and edit config/session.example.yaml for your own preferences.
All frequencies are in kHz. Regional overrides in
regional_frequencies_khz replace rx_freq_khz when selecting a receiver
in that region; unspecified regions use the default. The example
frequencies are illustrative, not confirmed on-air activity. Mode and
bandwidth remain session-wide. Receiver eligibility is checked against
the actual selected frequency, and the VFO includes the next frequency.
Ordinary command-line options override matching YAML fields; regional
frequency overrides remain in effect unless removed from the profile.
Profiles are read at session start. The profile does not replace the
receiver approval configuration or store credentials.

During a Kiwi session, Control > Change frequency retunes the existing
receiver without reopening its connection or resetting its time limit.
The manual frequency persists across handoffs until Restore automatic
frequency or Return to auto. The first restores regional frequency
rules while retaining geographic overrides; the second clears both.
Frequency changes are constrained by advertised receiver coverage.
The VFO changes its displayed frequency after the client has sent
the retune command; this is a command acknowledgement, not RF readback.
If no acknowledgement arrives within 10 seconds the current visit ends
rather than continuing with an unknown frequency. The current Twitch
title is not refreshed on each retune; it is updated at the normal
broadcast start/rollover. The Control popup can be dismissed by Escape,
outside click, or Close menu.

### Ragtime PSKReporter reception reports

The Kiwi director exposes a receive-only rigctld endpoint on 127.0.0.1:4532
during director sessions. It supplies dial frequency in Hz, mode, bandwidth,
VFO A and PTT-off state; writes (including TX and rigctl retuning) are refused.
Use the VFO Control menu for frequency changes. The WebSDR bridge retains
its own rigctld endpoint during configured WebSDR sessions.

The Ragtime example requires upstream PR #257 (pinned merge f34c02a).
The receiver-location plugin requests station.report_locator using the
actual SDR's grid, never the desired target or next receiver. The plugin
manifest declares locator permission; --plugin development launch grants
it for that run. For an ordinary installed plugin, enable **May set the
reporting locator** in Settings > Plugins. Enable **Report the stations
I hear to PSKReporter** in Settings > Spotting when ready. Station identity,
Hello/roll-call locators, and persistent settings are not changed.

The streaming-only receiver-home patch adds an attribution guard at
spotHeard: no new reports without a live Kiwi metadata lease, matching
plugin locator and dial, and 30 seconds of stable receiver/tuning state.
The lease expires after three seconds without refresh and is invalidated
on retunes and handoffs. Ragtime's native spotter applies the audio-center
frequency offset, band checks, SNR, batching, and repeat suppression.
Previously queued valid spots retain their original receiver locator.
This guard intentionally suppresses spotting for other receiver sources
in the Ragtime streaming example until they have equivalent verified
location metadata. The settle interval is conservative, not a proof
against arbitrarily delayed modem decodes. Only enable public reporting
after verifying receiver metadata and the operator's applicable rules.

A session profile may explicitly select `stream_provider: twitch` or
`stream_provider: youtube` (CLI: `--stream-provider`). Credentials still
come from the environment; do not put stream keys in YAML. Explicit
provider selection overrides the environment destination for this session
only. `--output` overrides a profile provider, and vice versa. Continuous
mode currently requires Twitch.
