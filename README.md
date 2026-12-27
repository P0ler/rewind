# Rewind

A private, searchable timeline of your desktop. Scroll back to what you saw,
search it, then reopen the tabs, files and folders from that moment.

## Run (Windows)

    .\rewind.cmd demo     # made-up data, records nothing
    .\rewind.cmd          # record your real screen
    .\rewind.cmd token    # token for the browser extension

Ctrl+Alt+P pauses and resumes recording on Windows. Hyprland keys are in `hyprland/`.

Hyprland and Ryoku users: see `hyprland/README.md`.

## Run (Linux, not yet tested on a real Linux machine)

    python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
    .venv/bin/python -m rewind

Needs `grim` on Hyprland/Sway, `kdotool` for window titles on KDE, and
`xdotool`/`xprintidle` on X11. GNOME and KDE Wayland capture uses the screen
sharing portal and needs `gi` and GStreamer (see `packaging/README.md`).

## Browser tabs

Open `chrome://extensions`, turn on Developer mode, choose "Load unpacked",
select the `extension` folder, then paste the token into its options page.

## Privacy

- Screenshots, text and titles are AES-256-GCM encrypted. Timestamps are not.
- The key is kept in the OS keyring (a 0600 file if there is none).
- Password managers, private windows and banking titles are skipped. Edit
  `exclude` in `~/.rewind/config.json`. This matches window titles, so it is not
  a guarantee: pause before viewing anything sensitive. A broken config file
  stops Rewind from starting, so your exclusions are never silently dropped.
- Moments are deleted after `retention_days` (7).
- The web page is served to 127.0.0.1 only and needs a secret token.

## Known privacy limits

- KDE, X11 and compositors other than Hyprland, niri and Sway check only the
  focused window against `exclude`.
- Notifications and launchers on Wayland are not checked and can be captured.
- The all-windows check needs the compositor's environment variables; a service
  started without them checks only the focused window.
