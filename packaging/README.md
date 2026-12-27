# Installing Rewind on Ryoku (Arch, Hyprland)

Not yet tested on a real Linux machine.

    bash packaging/install.sh

Run it as your normal user, then log out and in. It asks for `sudo` only for
`pacman` (`uv grim libnotify xdg-utils libglvnd glib2`). Run it again after
updating the source.

- `--no-packages` skips pacman.
- `--no-enable` stops Rewind starting at login.
- `--no-hypr` leaves your Hyprland config alone.

Python 3.12 is downloaded and managed by `uv`; the system Python is not used.

## What it installs

| Path | Content |
| --- | --- |
| `~/.local/share/rewind/` | app, browser extension, Python environment, `rewind-hypr.lua` |
| `~/.local/bin/rewind` | command: `rewind demo`, `rewind token` |
| `~/.config/systemd/user/rewind.service` | recorder |
| `~/.local/share/applications/rewind.desktop` | menu entry that opens the timeline |
| `~/.config/hypr/user.lua` | one added line that loads `rewind-hypr.lua` |

History stays in `~/.rewind`. Load the browser extension from
`~/.local/share/rewind/app/extension`. A Chromium-based browser gives the
timeline its own window.

## Keys

| Key | Action |
| --- | --- |
| Super+Shift+` | open the timeline |
| Super+Alt+` | pause or resume |

This replaces `hyprland/rewind.lua` and `rewind.conf`, which run Rewind from
`~/rewind` without the service. Do not load both.

## Service and environment

    systemctl --user start rewind
    systemctl --user stop rewind      # stop recording
    journalctl --user -u rewind       # errors

The service needs the compositor's `WAYLAND_DISPLAY` and
`HYPRLAND_INSTANCE_SIGNATURE`, and is skipped without them. At each login
`rewind-open --session` passes them to systemd and restarts it.

Old-style `hyprland.conf` (Hyprland 0.56 or older; the installer does not edit it):

    exec-once = ~/.local/share/rewind/rewind-open --session

niri: run the same command at startup (`spawn-at-startup`).

The service does not see a `REWIND_HOME` set in your shell. To move the data,
run `systemctl --user edit rewind` and add `Environment=REWIND_HOME=/path`
under `[Service]`.

## Limits

- GNOME and KDE are not supported by this installer: their capture needs the
  system's `gi` bindings, which the Python 3.12 environment cannot see.
- Do not install `xprintidle` on Wayland. It only sees X11 input, so recording
  would pause while you use native Wayland apps.

## Uninstall

    bash packaging/uninstall.sh           # keeps your history
    bash packaging/uninstall.sh --purge   # deletes it too, after asking

System packages are not removed.
