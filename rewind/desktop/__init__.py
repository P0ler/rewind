"""Pick the backend for this operating system."""
import sys
from pathlib import Path

from .common import safe_to_open

if sys.platform == "win32":
    from .windows import active_window, visible_windows, open_items, open_path as _launch, idle_seconds
    from .windows import _remote
else:
    from .linux import active_window, visible_windows, open_items, open_path as _launch, idle_seconds


def open_path(path: str) -> bool:
    """Reopen a folder or document, never anything that could run a program."""
    if sys.platform == "win32" and _remote(Path(path)):
        return False  # safe_to_open reads the file, so rule out mapped drives first
    return safe_to_open(path) and _launch(path)
