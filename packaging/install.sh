#!/usr/bin/env bash
# Install Rewind for the current user on Arch-based systems (Ryoku, Hyprland).
# Run as yourself, not with sudo: only pacman is run as root.
set -euo pipefail

usage() {
    cat <<'USAGE'
Usage: bash packaging/install.sh [--no-packages] [--no-enable] [--no-hypr]
  --no-packages  skip pacman (packages already installed)
  --no-enable    do not start recording automatically at login
  --no-hypr      do not add a line to ~/.config/hypr/user.lua
USAGE
}

die() { printf 'install: %s\n' "$*" >&2; exit 1; }

packages=1
enable=1
hypr=1
for arg in "$@"; do
    case $arg in
        --no-packages) packages=0 ;;
        --no-enable) enable=0 ;;
        --no-hypr) hypr=0 ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; die "unknown option: $arg" ;;
    esac
done

[ "$(id -u)" -ne 0 ] || die "run this as your normal user, not root"
[ -n "${HOME:-}" ] || die "HOME is not set"

here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
src=$(dirname -- "$here")
[ -f "$src/rewind/__main__.py" ] && [ -f "$src/requirements.txt" ] \
    || die "cannot find the Rewind sources next to $here"

data_home=${XDG_DATA_HOME:-$HOME/.local/share}
config_home=${XDG_CONFIG_HOME:-$HOME/.config}
prefix=$data_home/rewind
bin_dir=$HOME/.local/bin
unit_dir=$config_home/systemd/user

if [ "$packages" -eq 1 ]; then
    command -v pacman >/dev/null || die "pacman not found: this installer is for Arch-based systems"
    command -v sudo >/dev/null || die "sudo not found; install the packages yourself, then use --no-packages"
    # libglvnd and glib2 are for OCR. No -Sy: that would leave a partial upgrade.
    sudo pacman -S --needed uv grim libnotify xdg-utils libglvnd glib2
fi
command -v uv >/dev/null || die "uv not found (sudo pacman -S uv)"

echo "Copying Rewind to $prefix/app"
mkdir -p "$prefix/app" "$bin_dir" "$unit_dir" "$data_home/applications"
rm -rf -- "$prefix/app/rewind" "$prefix/app/extension"
cp -R -- "$src/rewind" "$prefix/app/rewind"
if [ -d "$src/extension" ]; then cp -R -- "$src/extension" "$prefix/app/extension"; fi
cp -- "$src/requirements.txt" "$prefix/app/requirements.txt"
cp -- "$src/hyprland/matugen-theme.css" "$prefix/matugen-theme.css"
find "$prefix/app" -type d -name __pycache__ -prune -exec rm -rf -- {} +

# Python 3.12 from uv: Arch's own Python is too new for the libraries.
venv=$prefix/venv
version='import sys; print("%d.%d" % sys.version_info[:2])'
if [ "$("$venv/bin/python" -c "$version" 2>/dev/null || true)" != 3.12 ]; then
    rm -rf -- "$venv"
    uv venv --python 3.12 --python-preference only-managed "$venv"
fi

echo "Installing Python libraries into $venv"
reqs=$(mktemp)
trap 'rm -f -- "$reqs"' EXIT
# pytest is only for development.
grep -v '^pytest' "$prefix/app/requirements.txt" > "$reqs"
uv pip install --python "$venv/bin/python" -r "$reqs"
"$venv/bin/python" -c 'import fastembed, rapidocr_onnxruntime' \
    || die "the Python libraries do not import; see the error above"

# A small command so that "rewind", "rewind demo" and "rewind token" work.
{
    echo '#!/usr/bin/env bash'
    printf 'cd -- %q || exit 1\n' "$prefix/app"
    printf 'exec %q -m rewind "$@"\n' "$venv/bin/python"
} > "$bin_dir/rewind"
chmod 755 "$bin_dir/rewind"
install -m 755 -- "$here/rewind-open.sh" "$prefix/rewind-open"

# Fill in the paths. The quoted replacement keeps "&" in a path literal.
render() {
    local text
    text=$(<"$1")
    text=${text//@BIN@/"$bin_dir/rewind"}
    text=${text//@OPEN@/"$prefix/rewind-open"}
    printf '%s\n' "$text" > "$2"
}
render "$here/rewind.service" "$unit_dir/rewind.service"
render "$here/rewind.desktop" "$data_home/applications/rewind.desktop"
render "$here/rewind-hypr.lua" "$prefix/rewind-hypr.lua"

if systemctl --user daemon-reload 2>/dev/null; then
    if [ "$enable" -eq 1 ]; then
        systemctl --user enable rewind.service
    fi
else
    echo "Warning: no systemd user session; start Rewind by running $bin_dir/rewind" >&2
fi

# Hyprland does not give systemd its environment, so its config has to.
user_lua=$config_home/hypr/user.lua
load="dofile([==[$prefix/rewind-hypr.lua]==]) -- added by the Rewind installer"
manual() {
    echo "To finish, add this line to your Hyprland Lua config ($user_lua):"
    echo "    $load"
    echo "For an old-style hyprland.conf, see packaging/README.md."
}
if [ "$hypr" -eq 0 ]; then
    manual
elif [ -f "$user_lua" ] && grep -qF "$prefix/rewind-hypr.lua" "$user_lua"; then
    echo "$user_lua already loads Rewind."
elif [ -f "$user_lua" ] && grep -qE 'hyprland/rewind\.lua' "$user_lua"; then
    echo "Warning: $user_lua loads hyprland/rewind.lua, which starts a second Rewind." >&2
    echo "Remove that line, then run this installer again." >&2
elif { [ -f "$user_lua" ] && ! grep -qE '^return([^[:alnum:]_]|$)' "$user_lua"; } \
    || { [ ! -e "$user_lua" ] && [ -d "$config_home/ryoku" ]; }; then
    mkdir -p "$config_home/hypr"
    printf '\n%s\n' "$load" >> "$user_lua"
    echo "Added Rewind to $user_lua (autostart and keys)."
else
    manual
fi

case ":$PATH:" in
    *":$bin_dir:"*) ;;
    *) echo "Note: add $bin_dir to your PATH to use the rewind command." ;;
esac
echo "Installed. Log out and in, then open Rewind from your application menu."
