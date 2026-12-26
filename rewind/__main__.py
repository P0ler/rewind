"""Command line: python -m rewind [start|demo|token]"""
import argparse
import atexit
import base64
import json
import os
import shutil
import subprocess
import errno
import sys
import tempfile
import threading
import urllib.request
import webbrowser
from pathlib import Path

from . import config
from .recorder import Recorder
from .server import make_server, private_dir, token_for
from .store import Store


def hotkey(recorder):
    """Ctrl+Alt+P toggles recording (Windows only)."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    if not user32.RegisterHotKey(None, 1, 0x0001 | 0x0002, ord("P")):
        return
    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == 0x0312:
            state = "paused" if recorder.toggle() else "recording"
            print(f"Rewind {state}", flush=True)


def notify(message):
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "Rewind", message], check=False)


def control(command, folder, port):
    """Talk to an already running Rewind, for window manager keybinds."""
    base, token = f"http://127.0.0.1:{port}", token_for(folder)
    if command == "pause":
        request = urllib.request.Request(base + "/api/pause", data=b"{}",
                                         headers={"X-Token": token})
        with urllib.request.urlopen(request, timeout=3) as reply:
            state = "paused" if json.load(reply)["paused"] else "recording"
        notify(f"Rewind is {state}")
        print(state)
        return
    urllib.request.urlopen(base + "/", timeout=3).close()  # is it running?
    link = f"{base}/?token={token}"
    for name in ("chromium", "google-chrome-stable", "brave", "microsoft-edge-stable"):
        if shutil.which(name):
            subprocess.Popen([name, f"--app={link}"])  # no tabs or address bar
            return
    webbrowser.open(link)


def main():
    parser = argparse.ArgumentParser(prog="rewind")
    parser.add_argument("command", nargs="?", default="start",
                        choices=["start", "demo", "token", "pause", "open"])
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--no-visual", action="store_true")
    parser.add_argument("--port", type=int)
    args = parser.parse_args()

    folder = config.data_dir()
    if args.command == "demo":
        folder = Path(tempfile.mkdtemp(prefix="rewind-demo-"))
        # A throwaway key file keeps demo runs out of the OS keyring.
        (folder / "key").write_text(base64.b64encode(os.urandom(32)).decode())
        atexit.register(shutil.rmtree, folder, ignore_errors=True)
    private_dir(folder)
    cfg = config.load(folder)
    if args.command == "token":
        print(token_for(folder))
        return

    if args.command in ("pause", "open"):
        try:
            control(args.command, folder, args.port or cfg["port"])
        except OSError:
            notify("Rewind is not running")
            sys.exit("Rewind is not running")
        return

    store = Store(folder)
    recorder = Recorder(store, cfg, use_visual=not args.no_visual)
    if args.command == "demo":
        from .demo import fill
        fill(store, visual_on=not args.no_visual)
        recorder.paused = True

    try:
        server = make_server(store, recorder, cfg, args.port)
    except OSError as exc:
        # Windows reports a port held exclusively by someone else as access denied (10013).
        if exc.errno != errno.EADDRINUSE and getattr(exc, "winerror", None) not in (10013, 10048):
            raise
        port = cfg["port"] if args.port is None else args.port
        sys.exit(f"Port {port} is busy. Rewind may already be running; close it, "
                 "or start with --port and another number.")
    cfg["port"] = server.server_port  # so the recorder skips its own page
    link = f"http://127.0.0.1:{server.server_port}/?token={token_for(folder)}"
    if args.command == "start":
        recorder.start()
        if sys.platform == "win32":
            threading.Thread(target=hotkey, args=(recorder,), daemon=True).start()
    print(f"Timeline: {link}\nData: {folder}\nCtrl+C to stop.", flush=True)
    if not args.no_browser:
        webbrowser.open(link)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        recorder.stop()


if __name__ == "__main__":
    main()
