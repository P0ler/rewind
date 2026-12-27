# How it works

1. `recorder.py` wakes every few seconds; skips if paused, idle or excluded.
2. `capture.py` grabs the screen (`portal.py` on GNOME and KDE); unchanged frames are dropped.
3. `ocr.py` reads the text, `visual.py` makes a CLIP vector.
4. `store.py` encrypts the image and details (`crypto.py`) into SQLite and files.
5. `server.py` serves `web/index.html` on 127.0.0.1 with a token.
6. Search matches text, or a description (CLIP).
7. Resume reopens recorded tabs, files and folders.

A lock file in the data folder allows one instance per folder, and `port`
records where it listens. `.github/workflows/ci.yml` runs the tests and a
headless Sway capture check on Linux.

`desktop/` holds the Windows and Linux backends. `extension/` sends open tabs to
`/api/tabs`.

`hyprland/` holds Lua (Ryoku) and hyprlang keybinds and a matugen colour template.
