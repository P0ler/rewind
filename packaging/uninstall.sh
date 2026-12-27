#!/usr/bin/env bash
# Remove Rewind. Your history is kept unless you pass --purge.
# System packages are left installed.
set -euo pipefail

usage() {
    cat <<'USAGE'
Usage: bash packaging/uninstall.sh [--purge] [--yes]
  --purge  also delete recorded history, settings and the encryption key
  --yes    do not ask for confirmation before purging
USAGE
}

die() { printf 'uninstall: %s\n' "$*" >&2; exit 1; }

purge=0
yes=0
for arg in "$@"; do
    case $arg in
        --purge) purge=1 ;;
        --yes) yes=1 ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; die "unknown option: $arg" ;;
    esac
done

[ "$(id -u)" -ne 0 ] || die "run this as your normal user, not root"
[ -n "${HOME:-}" ] || die "HOME is not set"

data_home=${XDG_DATA_HOME:-$HOME/.local/share}
config_home=${XDG_CONFIG_HOME:-$HOME/.config}
prefix=$data_home/rewind
history=${REWIND_HOME:-$HOME/.rewind}

if [ "$purge" -eq 1 ] && [ "$yes" -eq 0 ]; then
    echo "This permanently deletes the Rewind history in $history."
    read -r -p "Type 'delete' to confirm: " answer || answer=
    [ "$answer" = delete ] || die "nothing was removed"
fi

systemctl --user disable --now rewind.service 2>/dev/null || true
rm -f -- "$config_home/systemd/user/rewind.service" \
    "$data_home/applications/rewind.desktop" "$HOME/.local/bin/rewind"
systemctl --user daemon-reload 2>/dev/null || true

user_lua=$config_home/hypr/user.lua
if [ -f "$user_lua" ]; then
    sed -i --follow-symlinks '/rewind-hypr\.lua.*-- added by the Rewind installer$/d' "$user_lua"
    if grep -qF 'rewind-hypr.lua' "$user_lua"; then
        echo "Remove the rewind-hypr.lua line from $user_lua yourself." >&2
    fi
fi

if [ "$purge" -eq 1 ] && [ -d "$history" ]; then
    # The key is filed in the keyring under the folder's full path.
    if [ -x "$prefix/venv/bin/python" ]; then
        "$prefix/venv/bin/python" -c '
import sys
from pathlib import Path
import keyring
keyring.delete_password("rewind", str(Path(sys.argv[1]).resolve()))
' "$history" 2>/dev/null || echo "No keyring entry removed."
    else
        echo "Warning: cannot reach the keyring; remove the 'rewind' entry yourself." >&2
    fi
    # Only Rewind's own files, in case REWIND_HOME points at a shared folder.
    rm -rf -- "$history/frames" "$history/models"
    rm -f -- "$history"/rewind.db* "$history/config.json" "$history/key" \
        "$history/token" "$history/portal_token" "$history/theme.css"
    rmdir -- "$history" 2>/dev/null || echo "Left other files in $history"
fi

rm -rf -- "$prefix/app" "$prefix/venv"
rm -f -- "$prefix/rewind-open" "$prefix/rewind-hypr.lua"
rmdir -- "$prefix" 2>/dev/null || true

echo "Rewind has been removed."
if [ "$purge" -eq 0 ]; then echo "Your history is still in $history"; fi
