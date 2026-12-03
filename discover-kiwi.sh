#!/usr/bin/env bash
set -euo pipefail
root="$(dirname "$(readlink -f "$0")")"
if [[ ! -x "$root/.kiwi-geo-venv/bin/python" ]]; then
    uv venv --python 3.12 "$root/.kiwi-geo-venv"
    uv pip install --python "$root/.kiwi-geo-venv/bin/python" 'timezonefinder==6.5.9'
fi
exec "$root/.kiwi-geo-venv/bin/python" "$root/kiwi_export.py" --file "$root/config/kiwi-approved.json" "$@"
