ARG RADIO_STREAM_BASE=ghcr.io/tcarwash/radio-stream:base
FROM ${RADIO_STREAM_BASE} AS builder
USER root
RUN apt-get update && apt-get install -y --no-install-recommends build-essential cmake ninja-build pkg-config libwxgtk3.2-dev libhamlib-dev libpipewire-0.3-dev libopenjp2-7-dev libwebp-dev zlib1g-dev && rm -rf /var/lib/apt/lists/*
COPY sources/ragtime /ragtime
RUN cmake -S /ragtime -B /tmp/ragtime-build -G Ninja -DCMAKE_BUILD_TYPE=Release -DRAGTIME_TESTS=OFF -DRAGTIME_HAMLIB=ON -DRAGTIME_PIPEWIRE=ON -DRAGTIME_BUILD_SOTTO=OFF -DRAGTIME_RNNOISE=OFF -DRAGTIME_HEIF=OFF -DRAGTIME_WERROR=OFF && cmake --build /tmp/ragtime-build --target ragtime -j 6
COPY receiver-home.py /tmp/receiver-home.py
RUN python3 /tmp/receiver-home.py && cmake --build /tmp/ragtime-build --target ragtime -j 6
FROM ${RADIO_STREAM_BASE} AS modem-builder
USER root
RUN apt-get update && apt-get install -y --no-install-recommends build-essential cmake ninja-build qt6-base-dev qt6-multimedia-dev zlib1g-dev && rm -rf /var/lib/apt/lists/*
COPY sources/data2g/native /src/native
RUN cmake -S /src/native -B /tmp/d2g-build -G Ninja -DCMAKE_BUILD_TYPE=Release -DDATA2G_BUILD_PYMODULE=OFF -DDATA2G_BUILD_TESTS=OFF -DDATA2G_BUILD_RIG=OFF -DDATA2G_BUILD_GUI=ON -DDATA2G_BUILD_HOST=ON -DDATA2G_BUILD_QTAUDIO=ON && cmake --build /tmp/d2g-build --target data2g-gui data2g-host -j 6
FROM ${RADIO_STREAM_BASE}
USER root
RUN apt-get update && apt-get install -y --no-install-recommends libwxgtk3.2-1t64 libwxbase3.2-1t64 libopenjp2-7 libwebp7 libgtk-3-0t64 libqt6widgets6t64 libqt6multimedia6 libqt6network6t64 qt6-qpa-plugins pipewire pipewire-pulse wireplumber dbus libspa-0.2-modules && rm -rf /var/lib/apt/lists/*
COPY --from=builder /tmp/ragtime-build/app/ragtime /usr/local/bin/ragtime
COPY --from=modem-builder /tmp/d2g-build/data2g-gui /usr/local/bin/data2g-gui
COPY --from=modem-builder /tmp/d2g-build/data2g-host /usr/local/bin/data2g-host
COPY sources/arcade/integrations/ragtime /opt/plugins/radio-arcade
COPY sources/pixelqso/integrations/ragtime /opt/plugins/pixelqso
COPY sources/pixelqso /opt/pixelqso-latest
COPY sources/arcade/pyproject.toml /opt/arcade/pyproject.toml
COPY sources/arcade/radio_arcade /opt/arcade/radio_arcade
RUN apt-get update && apt-get install -y --no-install-recommends python3-venv libgl1 libegl1 libdbus-1-3 libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1 libxkbcommon-x11-0 && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv /opt/apps-venv && /opt/apps-venv/bin/pip install --no-cache-dir '/opt/arcade[desktop]' /opt/pixelqso-latest
COPY main.py plugin.json /opt/plugins/receiver-location/
COPY sources/ragtime/plugins/python/ragtime_plugin /opt/plugins/receiver-location/ragtime_plugin
COPY launch-stream.sh /opt/launch-stream.sh
RUN chmod +x /opt/launch-stream.sh && mkdir -p /state/arcade && chown radio:radio /state/arcade
RUN printf '#!/bin/sh\ncd /opt/pixelqso-latest\nexec /opt/apps-venv/bin/python /opt/pixelqso-latest/app.py "$@"\n' > /usr/local/bin/pixel-qso && chmod +x /usr/local/bin/pixel-qso && ln -sf /usr/local/bin/pixel-qso /usr/local/bin/pixelqso && ldd /usr/local/bin/ragtime | tee /tmp/ragtime-ldd && ! grep -q 'not found' /tmp/ragtime-ldd
ENV PATH=/opt/apps-venv/bin:$PATH
USER radio
USER root
RUN apt-get update && apt-get install -y --no-install-recommends wmctrl librsvg2-common shared-mime-info libhamlib-utils python3-tk && rm -rf /var/lib/apt/lists/*
USER radio

ENV DESKTOP_ONLY=1 RECEIVER_VFO=1 APP_COMMAND=/opt/launch-stream.sh STREAM_TITLE_PREFIX="Ragtime | Radio Arcade + PixelQSO" KIWI_HISTORY_FILE=/state/arcade/kiwi-history.json XDG_DATA_HOME=/state/arcade/data XDG_CONFIG_HOME=/state/arcade/config RADIO_ARCADE_HOME=/state/arcade

ENV KIWI_ACTIVITY_RECORDINGS=/state/arcade/modem-recordings
