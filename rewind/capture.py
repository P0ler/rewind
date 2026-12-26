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
            from . import portal
            return portal.grab()
        png = subprocess.run(["grim", "-t", "png", "-"], capture_output=True,
                             check=True, timeout=10).stdout
        return Image.open(io.BytesIO(png)).convert("RGB")
    import mss
    with mss.mss() as screen:
        shot = screen.grab(screen.monitors[1])  # primary monitor
        return Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")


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
