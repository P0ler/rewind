"""Command line: python -m rewind [start|demo|token]"""
import argparse
import sys
import tempfile
import threading
import webbrowser
from pathlib import Path

from . import config
from .recorder import Recorder
from .server import make_server, token_for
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


def main():
    parser = argparse.ArgumentParser(prog="rewind")
    parser.add_argument("command", nargs="?", default="start",
                        choices=["start", "demo", "token"])
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--no-visual", action="store_true")
    parser.add_argument("--port", type=int)
    args = parser.parse_args()

    folder = config.data_dir()
    if args.command == "demo":
        folder = Path(tempfile.mkdtemp(prefix="rewind-demo-"))
    cfg = config.load(folder)
    if args.command == "token":
        print(token_for(folder))
        return

    store = Store(folder)
    recorder = Recorder(store, cfg, use_visual=not args.no_visual)
    if args.command == "demo":
        from .demo import fill
        fill(store, visual_on=not args.no_visual)
        recorder.paused = True

    server = make_server(store, recorder, cfg, args.port)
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
