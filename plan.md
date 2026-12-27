# Plan

## Verified (2026-12-27)
- Unit and end-to-end tests pass on Windows
- Demo: timeline, text search and description search
- One real capture saved with its text (about 7 s including first load)
- Browser extension in a real Chromium (`tests/e2e/extension_check.py`, 26 checks)
- Resume end to end, with the actual opening intercepted
- Linux CI: headless Sway capture and window list

## Not yet tried
- Any real Linux desktop: installer, keybinds, colours, portal capture, idle
- Resume on a real recording
- Longer real recording to confirm the benchmark
- Cut OCR cost: it is nearly all of the CPU use (changed-region OCR next)

## Later
- Test on Ryoku

