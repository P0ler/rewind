# Rewind

**A private, searchable timeline of your desktop, with a way back.**

Scroll back to what you saw, search it by its text or by describing it, then
press **Resume** to reopen the tabs, files and folders from that moment.
Everything stays on your computer.

![The timeline showing made-up demo data](docs/timeline-wide.png)

Built for Linux (Ryoku and other Arch + Hyprland setups first). It also runs on
Windows. It is a prototype: see [what has been tested](#what-has-been-tested).

## What it does

- **Timeline:** saves a moment when the screen changes; scrub or play it back.
- **Search:** finds words that were on screen (OCR), or pictures from a
  description such as "a cat" or "pie chart".
- **Resume:** reopens a moment's web pages, documents and folders. It never
  starts programs or scripts.
- **Privacy controls:** pause, forget recent history, excluded windows,
  encrypted storage.

## Try the demo

The demo uses made-up moments and records nothing. The first run downloads
about 600 MB of search models.

**Windows** (PowerShell, after [installing](#install-on-windows)):

```powershell
.\rewind.cmd demo
```

**Linux** (after installing):

```sh
rewind demo
```

## Install on Arch / Ryoku (Hyprland)

```sh
git clone https://github.com/P0ler/rewind
cd rewind
bash packaging/install.sh
```

Then log out and in. If `rewind` is not found, add `~/.local/bin` to your
PATH. The installer uses `pacman` for system packages, lets `uv`
manage Python 3.12, and adds a `rewind` command, a background service, a menu
entry and, for Hyprland, one line in `~/.config/hypr/user.lua` (or prints it for
you to add).

| Key | Action |
| --- | --- |
| Super + Shift + ` | open the timeline |
| Super + Alt + ` | pause or resume recording |

- Options, service logs and uninstall: [packaging/README.md](packaging/README.md)
- Wallpaper colours, running from source, old-style config, niri:
  [hyprland/README.md](hyprland/README.md)

## Install on Windows

Needs [uv](https://docs.astral.sh/uv/).

```powershell
git clone https://github.com/P0ler/rewind
cd rewind
uv venv -p 3.12 .venv
uv pip install -p .venv -r requirements.txt
```

| Command | What it does |
| --- | --- |
| `.\rewind.cmd` | record your real screen and open the timeline |
| `.\rewind.cmd demo` | made-up data |
| `.\rewind.cmd open` | open the timeline of the running recorder |
| `.\rewind.cmd pause` | pause or resume (also Ctrl+Alt+P) |
| `.\rewind.cmd token` | print the token for the browser extension |

## Browser tabs

The extension lets Resume reopen your tabs, and pauses recording in private
windows. It is for Chrome, Edge, Chromium and similar browsers.

1. Open `chrome://extensions` and turn on **Developer mode**.
2. Choose **Load unpacked** and select the `extension` folder (after the Linux
   installer: `~/.local/share/rewind/app/extension`).
3. Open the extension's options, paste the token from `rewind token` (and the
   port, if you changed it), and save.
4. In the extension's details, turn on **Allow in Incognito**. Without it,
   recording stays paused while that browser is open.

## Timeline keys

| Key | Action |
| --- | --- |
| `h` `l` or arrows | step one moment (with Shift: ten) |
| `g` `G` | oldest or latest |
| `[` `]` | previous or next break in time |
| Space, `+` `-` | play, faster, slower |
| `/` | search; `v` switches to "Describe it" |
| `n` `N` | next or previous result |
| `R` | Resume from here |
| `p` | pause or resume recording |
| `?` | all keys |

## Settings

Settings live in `~/.rewind/config.json`. A broken file stops Rewind from
starting, so your exclusions are never silently dropped.

| Setting | Default | Meaning |
| --- | --- | --- |
| `interval` | 4 | seconds between checks |
| `retention_days` | 7 | older moments are deleted |
| `exclude` | password managers, private windows, banking and more | skip the screen when a window title, app name or tab address contains one of these |
| `port` | 8737 | local port for the timeline |

Command options: `--port N`, `--no-browser`, and `--no-visual` (no description
search).

Set `REWIND_HOME` to keep the data somewhere else.

## Privacy

- Screenshots, text and titles are encrypted with AES-256-GCM. Timestamps are not.
- The key is kept in the OS keyring, or in a file only you can read if there is
  no keyring.
- The timeline is served to this computer only (127.0.0.1) and needs a secret
  token. Nothing is uploaded; the only download is the search models.

**Know the limits.** Exclusions match names and titles, so they are not a
guarantee. Pause before viewing anything sensitive.

- On KDE, X11 and compositors other than Hyprland, niri and Sway, only the
  focused window is checked.
- Notifications, launchers and password popups on Wayland can be captured.
- Without the browser extension, private windows are only detected when the
  window title says so. With it, recording pauses while any private window is
  open and not minimized.
- Recording pauses after 2 minutes idle and on hyprlock, swaylock and gtklock.
  Other lock screens are not detected.
- Windows and X11 capture one monitor.
- Ryoku's default keyring has no password, so it does little to protect the key.
- A service started without the compositor's environment variables checks only
  the focused window.

## What has been tested

| Area | Status |
| --- | --- |
| Unit and end-to-end tests | pass on Windows |
| Demo, text search, description search | checked on Windows |
| Browser extension | checked in Chromium, not branded Chrome or Edge |
| Screen capture and Sway window list | checked on a headless Sway in CI |
| A real Linux desktop (Hyprland, niri, Ryoku, GNOME, KDE) | **not tested** |
| Installer, keybinds, wallpaper colours | **not tested** |
| Speed and disk use | synthetic benchmark only (`scripts/benchmark.py`): about 90 KB a moment; text recognition is CPU heavy |
| Days of real recording | **not tested** |

## For contributors

```powershell
uv pip install -p .venv -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q
```

How it works: [flow.md](flow.md). Plan: [plan.md](plan.md). Rules for coding
agents: [agents.md](agents.md).

## License

[MIT](LICENSE): use, change and share it, keeping the copyright notice.
