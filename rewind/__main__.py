"""Command line: python -m rewind [start|demo|token]"""
import argparse
import base64
import json
import os
import shutil
import subprocess
import errno
import http.client
import signal
import sys
import tempfile
import threading
import urllib.error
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
        print("Ctrl+Alt+P is taken by another program; pause from the timeline instead.",
              flush=True)
        return
    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == 0x0312:
            state = "paused" if recorder.toggle() else "recording"
            print(f"Rewind {state}", flush=True)


def notify(message):
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "Rewind", message], check=False)


def lock_folder(folder):
    """An open, locked file while this folder is ours; None if a Rewind holds it."""
    handle = open(folder / "lock", "a+b")
    try:
        if sys.platform == "win32":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle  # closing it, or the process ending, releases the lock


def running_port(folder):
    """The port of the Rewind running on this folder (it may have used --port)."""
    handle = lock_folder(folder)
    if handle:  # nothing is running, so any port file is left over
        handle.close()
        return None
    try:
        return int((folder / "port").read_text())
    except (OSError, ValueError):
        return None


def sweep_demos():
    """Remove demo folders left behind by a killed process or a closed window."""
    for old in Path(tempfile.gettempdir()).glob("rewind-demo-*"):
        try:
            if not (old / "lock").exists():
                continue
            handle = lock_folder(old)
        except OSError:
            continue
        if handle:  # its demo is no longer running
            handle.close()
            shutil.rmtree(old, ignore_errors=True)


def control(command, folder, port):
    """Talk to an already running Rewind, for window manager keybinds."""
    base, token = f"http://127.0.0.1:{port}", token_for(folder)
    # A proxy from the environment must never see the token.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    path, data = ("/api/pause", b"{}") if command == "pause" else ("/api/state", None)
    request = urllib.request.Request(base + path, data=data, headers={"X-Token": token})
    with opener.open(request, timeout=3) as reply:
        answer = json.load(reply)
    if command == "pause":
        state = "paused" if answer["paused"] else "recording"
        notify(f"Rewind is {state}")
        print(state)
        return
    link = f"{base}/?token={token}"
    for name in ("chromium", "google-chrome-stable", "brave", "microsoft-edge-stable"):
        if shutil.which(name):
            subprocess.Popen([name, f"--app={link}"])  # no tabs or address bar
            return
    webbrowser.open(link)


def port_number(text):
    value = int(text)
    if not 0 <= value <= 65535:
        raise argparse.ArgumentTypeError("must be between 0 and 65535")
    return value


def interrupt(*_):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(prog="rewind")
    parser.add_argument("command", nargs="?", default="start",
                        choices=["start", "demo", "token", "pause", "open"])
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--no-visual", action="store_true")
    parser.add_argument("--port", type=port_number)
    args = parser.parse_args()

    if args.command == "demo":
        sweep_demos()
        folder = Path(tempfile.mkdtemp(prefix="rewind-demo-"))
    else:
        folder = config.data_dir()

    # Closing by signal must clean up the same way as Ctrl+C.
    previous = {}
    if args.command in ("start", "demo") and threading.current_thread() is threading.main_thread():
        for name in ("SIGTERM", "SIGBREAK", "SIGHUP"):
            number = getattr(signal, name, None)
            # An ignored signal (nohup) stays ignored.
            if number is not None and signal.getsignal(number) != signal.SIG_IGN:
                previous[number] = signal.signal(number, interrupt)
    try:
        run(args, folder)
    except KeyboardInterrupt:
        pass
    finally:
        if args.command == "demo":
            shutil.rmtree(folder, ignore_errors=True)
        for number, handler in previous.items():
            signal.signal(number, handler)


def run(args, folder):
    private_dir(folder)
    if args.command == "token":  # works even if config.json is damaged
        print(token_for(folder))
        return
    try:
        cfg = config.load(folder)
    except (ValueError, TypeError) as exc:
        sys.exit(f"Could not read {folder / 'config.json'}: {exc}")

    if args.command in ("pause", "open"):
        port = args.port
        if port is None:
            port = running_port(folder)
        if port is None:  # anything could be listening; do not send it the token
            notify("Rewind is not running")
            sys.exit("Rewind is not running")
        try:
            control(args.command, folder, port)
            return
        except urllib.error.HTTPError as exc:
            message = (f"Port {port} is used by a Rewind with other data (a demo?)"
                       if exc.code == 403 else "Rewind is not running")
        except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
            message = "Rewind is not running"
        notify(message)
        sys.exit(message)

    lock = lock_folder(folder)
    if not lock:
        sys.exit("Rewind is already running. Use the 'open' command to see it.")
    store = recorder = server = None
    try:
        if args.command == "demo":
            # A throwaway key file keeps demo runs out of the OS keyring.
            (folder / "key").write_text(base64.b64encode(os.urandom(32)).decode())
        try:
            store = Store(folder)
        except RuntimeError as exc:  # keyring locked or key lost
            sys.exit(str(exc))
        recorder = Recorder(store, cfg, use_visual=not args.no_visual)

        # Bind before the slow demo fill, so a busy port is reported at once.
        try:
            # The demo must not collide with the recorder already running.
            port = 0 if args.command == "demo" and args.port is None else args.port
            server = make_server(store, recorder, cfg, port)
        except OSError as exc:
            # Windows reports a port held exclusively by someone else as access denied (10013).
            if (exc.errno != errno.EADDRINUSE
                    and getattr(exc, "winerror", None) not in (10013, 10048)):
                raise
            port = cfg["port"] if args.port is None else args.port
            sys.exit(f"Port {port} is busy. Rewind may already be running; close it, "
                     "or start with --port and another number.")
        cfg["port"] = server.server_port  # so the recorder skips its own page
        (folder / "port").write_text(str(server.server_port))
        link = f"http://127.0.0.1:{server.server_port}/?token={token_for(folder)}"
        if args.command == "demo":
            from .demo import fill
            fill(store, visual_on=not args.no_visual)
            recorder.paused = True
        else:
            recorder.start()
            if sys.platform == "win32":
                threading.Thread(target=hotkey, args=(recorder,), daemon=True).start()
        print(f"Timeline: {link}\nData: {folder}\nCtrl+C to stop.", flush=True)
        if not args.no_browser:
            webbrowser.open(link)
        server.serve_forever()
    finally:
        if recorder:
            recorder.stop()
        if server:
            server.server_close()
            (folder / "port").unlink(missing_ok=True)
        if store:
            with store.lock:  # let a save in progress finish
                store.db.close()  # Windows cannot delete an open database
        lock.close()


if __name__ == "__main__":
    main()
