#!/usr/bin/env bash
set -euo pipefail
# Separate PipeWire graph for Ragtime Ear and the native modem. Keep the
# existing streaming encoder and WebSDR bridge on their original Pulse server.
if [[ -z "${DBUS_SESSION_BUS_ADDRESS:-}" ]]; then
  exec dbus-run-session -- bash "$0" "$@"
fi
export XDG_RUNTIME_DIR=/run/radio/ear-runtime
mkdir -p "$XDG_RUNTIME_DIR"; chmod 700 "$XDG_RUNTIME_DIR"
export PULSE_RUNTIME_PATH="$XDG_RUNTIME_DIR/pulse"
export PULSE_SERVER="unix:$PULSE_RUNTIME_PATH/native"
export PATH=/opt/apps-venv/bin:$PATH
mkdir -p /state/arcade/modem-recordings
pids=()
cleanup(){ for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done; wait || true; }
trap cleanup EXIT
trap 'exit 0' TERM INT
pipewire >/state/arcade/pipewire.log 2>&1 & pids+=("$!")
wireplumber >/state/arcade/wireplumber.log 2>&1 & pids+=("$!")
pipewire-pulse >/state/arcade/pipewire-pulse.log 2>&1 & pids+=("$!")
for i in {1..100}; do pactl info >/dev/null 2>&1 && break; sleep .1; done
pactl info >/dev/null
pactl load-module module-null-sink sink_name=d2g_rx channels=1 rate=48000 sink_properties=device.description=WebSDR_RX >/dev/null
pactl load-module module-null-sink sink_name=d2g_tx_discard channels=2 rate=48000 sink_properties=device.description=TX_Discard >/dev/null
pactl load-module module-remap-source master=d2g_rx.monitor source_name=d2g_rx_input channels=1 source_properties=device.description=WebSDR_Input >/dev/null
pactl set-default-source d2g_rx_input
pactl set-default-sink d2g_tx_discard
export PULSE_SOURCE=d2g_rx_input PULSE_SINK=d2g_tx_discard
# One-way PCM feed, never a route back to the SDR.
( set -o pipefail
  parec --server=unix:/run/radio/pulse/native --device=rx_audio_input --raw --format=s16le --rate=48000 --channels=1 --latency-msec=40 |
    pacat --server="$PULSE_SERVER" --playback --device=d2g_rx --raw --format=s16le --rate=48000 --channels=1 --latency-msec=40
) >/state/arcade/ear-bridge.log 2>&1 & pids+=("$!")
config=/state/arcade/ragtime.conf
if [[ ! -f "$config" ]]; then
  printf '[Station]\nCallsign=%s\nLocator=%s\n[Connection]\nHost=127.0.0.1\nKissPort=8100\nCommandPort=8300\n[Radio]\nSource=rigctld\nRigctldHost=127.0.0.1\nRigctldPort=4532\n[Hamlib]\nKeyRig=0\nSwrTrip=0\n' "$ARCADE_CALLSIGN" "${STATION_LOCATOR:-}" > "$config"
fi
if [[ ! -f /state/arcade/data2g-gui.ini ]]; then
  printf '[gui]\nmonitoring=true\nwaterfall_fps=5\n' > /state/arcade/data2g-gui.ini
fi
/usr/local/bin/data2g-gui --config /state/arcade/data2g-gui.ini --listen 127.0.0.1 --command-port 8300 --no-rig --cw-id off --record-dir /state/arcade/modem-recordings >/state/arcade/modem.log 2>&1 &
modem=$!; pids+=("$modem")
for i in {1..100}; do
  if python3 -c 'import socket; socket.create_connection(("127.0.0.1",8300),.2).close()' 2>/dev/null; then break; fi
  kill -0 "$modem" || exit 1
  sleep .2
done
RAGTIME_RX_GRID_FILE=/run/radio/receiver-grid /usr/local/bin/ragtime --config "$config" --plugin /opt/plugins/radio-arcade --plugin /opt/plugins/pixelqso --plugin /opt/plugins/receiver-location >/state/arcade/ragtime.log 2>&1 &
viewer=$!; pids+=("$viewer")
# Default broadcast arrangement, freely rearrangeable through noVNC.
(
  for i in {1..30}; do
    if wmctrl -l | grep -q Ragtime && wmctrl -l | grep -q Data2G; then
      wmctrl -r Ragtime -b remove,maximized_vert,maximized_horz
      wmctrl -r Ragtime -e 0,0,0,1210,1020
      wmctrl -r Data2G -b remove,maximized_vert,maximized_horz
      wmctrl -r Data2G -e 0,1220,190,680,825
      break
    fi
    sleep 1
  done
) &
wait -n "${pids[@]}" || true
