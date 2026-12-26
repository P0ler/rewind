"""Pick the backend for this operating system."""
import sys

if sys.platform == "win32":
    from .windows import active_window, visible_windows, open_items, open_path, idle_seconds
else:
    from .linux import active_window, visible_windows, open_items, open_path, idle_seconds
