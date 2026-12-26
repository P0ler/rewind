#!/usr/bin/env bash
# Install Rewind for the current user. Run as yourself, not with sudo:
# only the package manager is run as root.
set -euo pipefail

usage() {
    cat <<'USAGE'
Usage: bash packaging/install.sh [--no-packages] [--no-enable]
  --no-packages  skip the system package manager (packages already installed)
  --no-enable    do not start recording automatically at login
USAGE
}

die() { printf 'install: %s\n' "$*" >&2; exit 1; }

packages=1
enable=1
for arg in "$@"; do
    case $arg in
        --no-packages) packages=0 ;;
        --no-enable) enable=0 ;;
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
desktop=${XDG_CURRENT_DESKTOP:-}
desktop=${desktop,,}

install_packages() {
    local pm pkgs
    if command -v apt-get >/dev/null; then
        pm=apt
    elif command -v dnf >/dev/null; then
        pm=dnf
    elif command -v pacman >/dev/null; then
        pm=pacman
    else
        die "no apt-get, dnf or pacman found; see packaging/README.md, then use --no-packages"
    fi
    command -v sudo >/dev/null || die "sudo not found; install the packages yourself, then use --no-packages"

    case $pm in
        apt)
            sudo apt-get update
            pkgs=(python3 python3-venv python3-gi gir1.2-gstreamer-1.0
                  gir1.2-gst-plugins-base-1.0 gstreamer1.0-plugins-base
                  gstreamer1.0-pipewire libgl1 xdg-utils xdg-desktop-portal
                  grim xdotool xprintidle)
            # Renamed in Debian 13 and Ubuntu 24.04.
            if apt-cache show libglib2.0-0t64 >/dev/null 2>&1; then
                pkgs+=(libglib2.0-0t64)
            else
                pkgs+=(libglib2.0-0)
            fi
            ;;
        dnf)
            # Fedora has no xprintidle package.
            pkgs=(python3 python3-gobject gstreamer1 gstreamer1-plugins-base
                  pipewire-gstreamer libglvnd-glx glib2 xdg-utils xdg-desktop-portal
                  grim xdotool)
            if [[ $desktop == *kde* ]]; then pkgs+=(kdotool); fi
            ;;
        pacman)
            pkgs=(python python-gobject gstreamer gst-plugins-base
                  gst-plugin-pipewire libglvnd glib2 xdg-utils xdg-desktop-portal
                  grim xdotool xprintidle)
            ;;
    esac
    if [[ $desktop == *gnome* ]]; then pkgs+=(xdg-desktop-portal-gnome); fi
    if [[ $desktop == *kde* ]]; then pkgs+=(xdg-desktop-portal-kde); fi

    case $pm in
        apt) sudo apt-get install "${pkgs[@]}" ;;
        dnf) sudo dnf install "${pkgs[@]}" ;;
        # No -Sy: that would leave a partial upgrade.
        pacman) sudo pacman -S --needed "${pkgs[@]}" ;;
    esac
}

if [ "$packages" -eq 1 ]; then install_packages; fi

# The distro's Python, because python3-gi is built for it (not pyenv or conda).
python=/usr/bin/python3
[ -x "$python" ] || die "$python not found"
"$python" -c 'import sys; sys.exit(sys.version_info < (3, 10))' \
    || die "Python 3.10 or newer is required"

echo "Copying Rewind to $prefix/app"
mkdir -p "$prefix/app" "$bin_dir" "$unit_dir" "$data_home/applications"
rm -rf -- "$prefix/app/rewind" "$prefix/app/extension"
cp -R -- "$src/rewind" "$prefix/app/rewind"
if [ -d "$src/extension" ]; then cp -R -- "$src/extension" "$prefix/app/extension"; fi
cp -- "$src/requirements.txt" "$prefix/app/requirements.txt"
find "$prefix/app" -type d -name __pycache__ -prune -exec rm -rf -- {} +

venv=$prefix/venv
version='import sys; print("%d.%d" % sys.version_info[:2])'
# Rebuild after a distro upgrade changes the Python version.
if [ -d "$venv" ] && [ "$("$venv/bin/python" -c "$version" 2>/dev/null || true)" != "$("$python" -c "$version")" ]; then
    rm -rf -- "$venv"
fi
[ -x "$venv/bin/python" ] || "$python" -m venv --system-site-packages "$venv"

echo "Installing Python libraries into $venv"
reqs=$(mktemp)
trap 'rm -f -- "$reqs"' EXIT
# rapidocr is installed separately below; pytest is only for development.
grep -Ev '^(rapidocr-onnxruntime|pytest)' "$prefix/app/requirements.txt" > "$reqs"
"$venv/bin/python" -m pip install -r "$reqs"
if "$python" -c 'import sys; sys.exit(sys.version_info >= (3, 13))'; then
    "$venv/bin/python" -m pip install rapidocr-onnxruntime
else
    # rapidocr-onnxruntime 1.4.4 declares Python < 3.13. It is pure Python, so
    # install its dependencies normally and then the package without the check.
    "$venv/bin/python" -m pip install pyclipper opencv-python numpy six \
        'Shapely!=2.0.4' PyYAML Pillow onnxruntime tqdm
    "$venv/bin/python" -m pip install --no-deps --ignore-requires-python \
        rapidocr-onnxruntime==1.4.4
fi
"$venv/bin/python" -c 'import fastembed, rapidocr_onnxruntime' \
    || die "the Python libraries do not import; see the error above"
"$venv/bin/python" -c 'import gi; gi.require_version("Gst", "1.0"); from gi.repository import Gst' \
    || echo "Warning: GStreamer is not usable; GNOME and KDE Wayland capture will not work." >&2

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

if systemctl --user daemon-reload 2>/dev/null; then
    if [ "$enable" -eq 1 ]; then
        systemctl --user enable rewind.service
        echo "Recording will start at your next graphical login."
        echo "Start it now with: systemctl --user start rewind"
    fi
else
    echo "Warning: no systemd user session; start Rewind by running $bin_dir/rewind" >&2
fi

echo "Installed. Open Rewind from your application menu."
if [[ $desktop == *hyprland* || $desktop == *sway* ]]; then
    echo "Hyprland and Sway need one extra line of config: see packaging/README.md."
fi
if [[ $desktop == *kde* ]] && ! command -v kdotool >/dev/null; then
    echo "Install kdotool to record window titles on KDE (see packaging/README.md)."
fi
