"""Pick the backend for this operating system."""
import sys

from .common import safe_to_open

if sys.platform == "win32":
    from .windows import active_window, visible_windows, open_items, open_path as _launch, idle_seconds
else:
    from .linux import active_window, visible_windows, open_items, open_path as _launch, idle_seconds


def open_path(path: str) -> bool:
    """Reopen a folder or document, never anything that could run a program."""
    return safe_to_open(path) and _launch(path)
