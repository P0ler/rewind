#!/usr/bin/env bash
# Menu entry: start the service if needed, then open the timeline.
# With --session (run by the compositor at login): pass its environment to
# systemd and restart the recorder.
set -euo pipefail

prefix=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

fail() {
    notify-send Rewind "$1" 2>/dev/null || true
    printf 'rewind: %s\n' "$1" >&2
    exit 1
}

present=()
absent=()
for name in DISPLAY WAYLAND_DISPLAY XAUTHORITY XDG_CURRENT_DESKTOP \
    HYPRLAND_INSTANCE_SIGNATURE NIRI_SOCKET SWAYSOCK; do
    if [ -n "${!name:-}" ]; then present+=("$name"); else absent+=("$name"); fi
done

if [ "${1:-}" = --session ]; then
    # Drop what an earlier session left behind.
    if [ "${#absent[@]}" -gt 0 ]; then systemctl --user unset-environment "${absent[@]}"; fi
fi
if [ "${#present[@]}" -gt 0 ]; then systemctl --user import-environment "${present[@]}"; fi

if [ "${1:-}" = --session ]; then
    # Respect "install.sh --no-enable" and "systemctl --user disable".
    if systemctl --user is-enabled --quiet rewind.service; then
        systemctl --user restart rewind.service
    fi
    exit 0
fi

systemctl --user start rewind.service || fail "Rewind did not start: journalctl --user -u rewind"

cd -- "$prefix/app"
"$prefix/venv/bin/python" - <<'PY' || fail "Rewind did not start: journalctl --user -u rewind"
import socket, sys, time
from rewind import config

port = config.load(config.data_dir())["port"]
for _ in range(120):
    try:
        socket.create_connection(("127.0.0.1", port), 1).close()
        break
    except OSError:
        time.sleep(0.25)
else:
    sys.exit(1)
PY
exec "$prefix/venv/bin/python" -m rewind open
