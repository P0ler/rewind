#!/usr/bin/env bash
# Menu entry: start the service if needed, then open the timeline in a browser.
set -euo pipefail

prefix=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

# Some compositors do not pass the display on to systemd by themselves.
for name in DISPLAY WAYLAND_DISPLAY XAUTHORITY XDG_CURRENT_DESKTOP HYPRLAND_INSTANCE_SIGNATURE SWAYSOCK; do
    if [ -n "${!name:-}" ]; then
        systemctl --user import-environment "$name" || true
    fi
done
systemctl --user start rewind.service

cd -- "$prefix/app"
exec "$prefix/venv/bin/python" - <<'PY'
import socket, sys, time, webbrowser
from rewind import config
from rewind.server import token_for

folder = config.data_dir()
port = config.load(folder)["port"]
for _ in range(120):
    try:
        socket.create_connection(("127.0.0.1", port), 1).close()
        break
    except OSError:
        time.sleep(0.25)
else:
    sys.exit("Rewind did not start: journalctl --user -u rewind")
webbrowser.open(f"http://127.0.0.1:{port}/?token={token_for(folder)}")
PY
