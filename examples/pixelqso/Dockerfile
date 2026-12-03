ARG RADIO_STREAM_BASE=ghcr.io/tcarwash/radio-stream:base
FROM ${RADIO_STREAM_BASE}
USER root
RUN apt-get update && apt-get install -y --no-install-recommends python3-venv libgl1 libegl1 libdbus-1-3 libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1 libxkbcommon-x11-0 && rm -rf /var/lib/apt/lists/*
COPY sources/pixelqso /opt/pixelqso
RUN python3 -m venv /opt/pixelqso-venv && /opt/pixelqso-venv/bin/pip install --no-cache-dir /opt/pixelqso
ENV DESKTOP_ONLY=1 RECEIVER_VFO=1 STREAM_TITLE_PREFIX=PixelQSO XDG_DATA_HOME=/state/data XDG_CONFIG_HOME=/state/config APP_COMMAND=/opt/pixelqso-venv/bin/pixel-qso
USER radio
