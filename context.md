# Context

Rewind is a private timeline of your desktop. The difference from other screen
history tools is **Resume**: reopen the tabs, files and folders from a past moment.

- Target: Linux, first Ryoku (Arch with Hyprland or niri). Development and testing happen on Windows 11 (no WSL).
- Python 3.12 in `.venv`; the system Python 3.15 is too new for the libraries.
- Data lives in `~/.rewind` (override with `REWIND_HOME`).
- Linux code has not been run on a real Linux desktop. CI runs it headless.
- No `Co-Authored-By` lines in commit messages.
