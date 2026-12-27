"""Smoke test: rewind.capture and the sway backend in a headless sway session.

Needs sway, grim and foot. It starts its own compositor in a temporary
XDG_RUNTIME_DIR, so only the made-up window below can ever be captured.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

TITLE = "Made-up smoke window"
APP_ID = "rewind-smoke"
RED = (255, 0, 0)
CONFIG = """\
xwayland disable
output * resolution 1280x720
default_border none
"""


def wait_for(what, check, seconds=20):
    """Poll until check() returns something true, then return it."""
    deadline = time.monotonic() + seconds
    while True:
        value = check()
        if value:
            return value
        if time.monotonic() > deadline:
            raise SystemExit(f"smoke: timed out waiting for {what}")
        time.sleep(0.2)


def check(condition, message):
    if not condition:
        raise SystemExit(f"smoke: {message}")
    print(f"ok: {message}")


def socket_in(folder: Path, pattern: str):
    return next((p for p in folder.glob(pattern) if p.is_socket()), None)


def run(runtime: Path, processes: list, log):
    for name in ("HYPRLAND_INSTANCE_SIGNATURE", "NIRI_SOCKET", "SWAYSOCK",
                 "WAYLAND_DISPLAY", "DISPLAY"):
        os.environ.pop(name, None)
    os.environ.update(XDG_RUNTIME_DIR=str(runtime), XDG_CURRENT_DESKTOP="sway",
                      REWIND_HOME=str(runtime / "rewind"), LANG="C.UTF-8")
    config = runtime / "sway.conf"
    config.write_text(CONFIG)

    def start(command, **env):
        processes.append(subprocess.Popen(command, env={**os.environ, **env},
                                          stdout=log, stderr=log))

    start(["sway", "-c", str(config)], WLR_BACKENDS="headless",
          WLR_LIBINPUT_NO_DEVICES="1", WLR_RENDERER="pixman")
    ipc = wait_for("the sway IPC socket", lambda: socket_in(runtime, "sway-ipc.*.sock"))
    wayland = wait_for("the Wayland socket", lambda: socket_in(runtime, "wayland-*"))
    os.environ.update(SWAYSOCK=str(ipc), WAYLAND_DISPLAY=wayland.name)

    start(["foot", f"--app-id={APP_ID}", f"--title={TITLE}",
           "-o", "colors.background=ff0000",
           "sh", "-c", "echo made-up words only; exec sleep 120"])

    from rewind import capture, desktop

    check(shutil.which("grim"), "grim is installed, so capture does not use the portal")
    wait_for("the window to take focus",
             lambda: desktop.active_window()["title"] == TITLE)
    window = desktop.active_window()
    check(window["app"] == "foot", f"focused window is {json.dumps(window)}")
    windows = desktop.visible_windows()
    check(windows == [{"title": TITLE, "app": f"{APP_ID} foot"}],
          f"visible windows are {json.dumps(windows)}")

    def red_frame():
        image = capture.grab()
        middle = image.getpixel((image.width // 2, image.height // 2))
        return image if all(abs(a - b) <= 8 for a, b in zip(middle, RED)) else None

    image = wait_for("grim to show the red window", red_frame)
    check(image.size == (1280, 720) and image.mode == "RGB",
          f"captured a {image.width}x{image.height} {image.mode} frame")
    check(capture.to_jpeg(image)[:2] == b"\xff\xd8", "the frame encodes as JPEG")

    # A window on a workspace that is not shown must not be listed.
    subprocess.run(["swaymsg", "workspace", "2"], check=True, timeout=10,
                   stdout=log, stderr=log)
    windows = desktop.visible_windows()
    check(windows == [], f"hidden workspace is not listed: {json.dumps(windows)}")


def main():
    with tempfile.TemporaryDirectory(prefix="rewind-smoke-") as folder:
        processes = []
        log_path = Path(folder) / "session.log"
        with log_path.open("w") as log:
            try:
                run(Path(folder), processes, log)
            except BaseException:
                log.flush()
                print(log_path.read_text(errors="replace")[-8000:], file=sys.stderr)
                raise
            finally:
                for process in reversed(processes):
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()


if __name__ == "__main__":
    main()
