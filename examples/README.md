# Derived radio desktops
These recipes use the parent base image, shared /opt/stream.sh, optional
receiver VFO, virtual RX card and streaming encoder. They are starting
points, not prebuilt published application images. The Ragtime recipe
retains the native Data2G GUI, separate PipeWire Ear graph, receive-home
patch and Globus location plugin. Its patch is pinned to the source
revision in ragtime/SOURCE-REVISIONS.

Build the parent locally first:

```sh
docker build -t ghcr.io/tcarwash/radio-stream:base .
./examples/ragtime/prepare-sources.sh
```

Ragtime is the complete integrated example. For standalone recipes, reuse
the pinned source snapshots:

```sh
mkdir -p examples/radio-arcade/sources examples/pixelqso/sources
cp -a examples/ragtime/sources/arcade examples/radio-arcade/sources/
cp -a examples/ragtime/sources/pixelqso examples/pixelqso/sources/
```

Prepare the parent config/vnc.pass and local .env as described in the
top-level README; ensure ./state and ./recordings are writable by UID 1000.
Choose STREAM_APP and APP_COMMAND in .env:

| STREAM_APP | APP_COMMAND |
| --- | --- |
| ragtime | /opt/launch-stream.sh |
| radio-arcade | /opt/arcade-venv/bin/radio-arcade --callsign N0TEST --transport practice |
| pixelqso | /opt/pixelqso-venv/bin/pixel-qso |

For Ragtime set ARCADE_CALLSIGN and STATION_LOCATOR to your own station
identity; the local receive-home override does not change the transmitted
identity. The standalone examples start the desktop app only; configure
its receive-only transport/modem in the app before using received audio.
For independent deployments, use separate project directories or state
mounts, unique Compose project names, VNC/noVNC ports and receiver lists.

```sh
docker compose -f compose.yaml -f compose.example-app.yaml up -d --build
docker compose -f compose.yaml -f compose.example-app.yaml exec radio /opt/stream.sh --rx-freq-khz 7110 --minutes 20
```

No application transmits via the Kiwi or WebSDR receiver path. Ragtime's
modem output is discarded. Do not mount physical TX devices for monitor
deployments. All private configs, tokens, recordings, app data and source
snapshots are excluded from the parent repository. A new receiver must
be reviewed against its operator's rules before unattended/rebroadcast use.
