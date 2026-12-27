"""Screen grabbing: mss, grim (wlroots Wayland) or the portal (GNOME/KDE Wayland)."""
import io
import os
import shutil
import subprocess

from PIL import Image


def grab() -> Image.Image:
    if os.environ.get("WAYLAND_DISPLAY"):
        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
        if "gnome" in desktop or "kde" in desktop or not shutil.which("grim"):
            return _portal()
        # Every output goes in: the recorder checks the windows on all of them.
        done = subprocess.run(["grim", "-t", "png", "-"], capture_output=True, timeout=10)
        if done.returncode:
            error = done.stderr.decode(errors="replace").strip()
            # A compositor without grim's protocol (or an unset desktop name).
            if "compositor doesn't support" in error:
                return _portal()
            raise RuntimeError(f"grim failed: {error or done.returncode}")
        return Image.open(io.BytesIO(done.stdout)).convert("RGB")
    import mss
    with (getattr(mss, "MSS", None) or mss.mss)() as screen:
        # monitors[1] is only the first one listed, which need not be the primary.
        monitor = next((m for m in screen.monitors[1:] if m.get("is_primary")),
                       screen.monitors[1])
        shot = screen.grab(monitor)
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


def _portal() -> Image.Image:
    from . import portal
    return portal.grab()


def changed(previous, current, threshold: float = 0.004) -> bool:
    """True when enough of the screen differs from the last saved frame."""
    if previous is None:
        return True
    a = previous.convert("L").resize((160, 90)).tobytes()
    b = current.convert("L").resize((160, 90)).tobytes()
    diff = sum(1 for x, y in zip(a, b) if abs(x - y) > 24)
    return diff / len(a) > threshold


def to_jpeg(image: Image.Image, width: int = 1600) -> bytes:
    if image.width > width:
        image = image.resize((width, image.height * width // image.width))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=70)
    return out.getvalue()
