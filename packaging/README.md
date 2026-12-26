# Installing Rewind on Linux

Not yet tested on a real Linux machine. Works with apt, dnf and pacman systems.

    bash packaging/install.sh

Run it as your normal user. It asks for `sudo` only for the package manager.
`--no-packages` skips that step, `--no-enable` stops Rewind starting at login.
Run it again after updating the source.

## What it installs

| Path | Content |
| --- | --- |
| `~/.local/share/rewind/` | app, browser extension, virtual environment |
| `~/.local/bin/rewind` | command: `rewind demo`, `rewind token` |
| `~/.config/systemd/user/rewind.service` | recorder, tied to the graphical session |
| `~/.local/share/applications/rewind.desktop` | menu entry that opens the timeline |

History stays in `~/.rewind`. Load the browser extension from
`~/.local/share/rewind/app/extension`.

## Service

    systemctl --user start rewind
    systemctl --user stop rewind      # stop recording
    journalctl --user -u rewind       # errors

The service does not see a `REWIND_HOME` set in your shell. To move the data,
run `systemctl --user edit rewind` and add `Environment=REWIND_HOME=/path`
under `[Service]`.

### Hyprland and Sway

These do not start `graphical-session.target` or tell systemd about the display
unless a session manager (such as uwsm) does it. Without one, add this.

Hyprland (`hyprland.conf`):

    exec-once = systemctl --user import-environment WAYLAND_DISPLAY DISPLAY XDG_CURRENT_DESKTOP HYPRLAND_INSTANCE_SIGNATURE && systemctl --user restart rewind

Sway (`config`):

    exec systemctl --user import-environment WAYLAND_DISPLAY DISPLAY XDG_CURRENT_DESKTOP SWAYSOCK && systemctl --user restart rewind

## Python

The distro's `/usr/bin/python3` (3.10 or newer) is used, so that the system
`gi` bindings are visible. `rapidocr-onnxruntime` declares support only below
Python 3.13; on newer versions the installer overrides that check, which is
untested.

## System packages

| Purpose | apt | dnf | pacman |
| --- | --- | --- | --- |
| Python | `python3 python3-venv python3-gi` | `python3 python3-gobject` | `python python-gobject` |
| PipeWire capture | `gir1.2-gstreamer-1.0 gir1.2-gst-plugins-base-1.0 gstreamer1.0-plugins-base gstreamer1.0-pipewire` | `gstreamer1 gstreamer1-plugins-base pipewire-gstreamer` | `gstreamer gst-plugins-base gst-plugin-pipewire` |
| Libraries for OCR | `libgl1 libglib2.0-0t64` (older: `libglib2.0-0`) | `libglvnd-glx glib2` | `libglvnd glib2` |
| Desktop | `xdg-utils xdg-desktop-portal grim xdotool xprintidle` | `xdg-utils xdg-desktop-portal grim xdotool` | `xdg-utils xdg-desktop-portal grim xdotool xprintidle` |

GNOME also gets `xdg-desktop-portal-gnome`, KDE `xdg-desktop-portal-kde`.

- `kdotool` (KDE window titles) is installed on Fedora. Arch has it in the AUR
  only; Debian and Ubuntu do not package it.
- Fedora has no `xprintidle`, so recording does not pause when idle there.
- On Ubuntu, several of these are in the `universe` repository.

## Uninstall

    bash packaging/uninstall.sh           # keeps your history
    bash packaging/uninstall.sh --purge   # deletes it too, after asking

System packages are not removed.
