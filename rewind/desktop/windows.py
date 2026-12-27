"""Windows backend (used for development and testing)."""
import ctypes
import os
from ctypes import wintypes
from pathlib import Path

from .common import RUNS_ON_WINDOWS, SAFE_SUFFIXES, process_info

ENUM_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
DWMWA_CLOAKED = 14
DRIVE_REMOTE = 4


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


def _function(dll, name, restype, *argtypes):
    function = getattr(dll, name)
    function.restype, function.argtypes = restype, argtypes


# Private instances: other libraries share ctypes.windll and set their own signatures.
user32 = ctypes.WinDLL("user32")
kernel32 = ctypes.WinDLL("kernel32")
dwmapi = ctypes.WinDLL("dwmapi")
_function(user32, "GetForegroundWindow", wintypes.HWND)
_function(user32, "GetWindowTextLengthW", ctypes.c_int, wintypes.HWND)
_function(user32, "GetWindowTextW", ctypes.c_int, wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
_function(user32, "GetWindowThreadProcessId", wintypes.DWORD,
          wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
_function(user32, "IsWindowVisible", wintypes.BOOL, wintypes.HWND)
_function(user32, "IsIconic", wintypes.BOOL, wintypes.HWND)
_function(user32, "EnumWindows", wintypes.BOOL, ENUM_PROC, wintypes.LPARAM)
_function(user32, "GetLastInputInfo", wintypes.BOOL, ctypes.POINTER(LASTINPUTINFO))
_function(kernel32, "GetTickCount", wintypes.DWORD)
_function(kernel32, "GetDriveTypeW", wintypes.UINT, wintypes.LPCWSTR)
# A plain long, not HRESULT: a window that just closed must not raise.
_function(dwmapi, "DwmGetWindowAttribute", ctypes.c_long,
          wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)


def _describe(hwnd):
    """Return (title, process id) of a window."""
    # The whole title: an excluded word may come at the very end.
    size = max(user32.GetWindowTextLengthW(hwnd) + 1, 512)
    buf = ctypes.create_unicode_buffer(size)
    user32.GetWindowTextW(hwnd, buf, size)
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return buf.value, pid.value


def active_window():
    """Return {'title', 'app', 'files'} for the focused window."""
    hwnd = user32.GetForegroundWindow()
    title, pid = _describe(hwnd) if hwnd else ("", 0)
    if not pid:  # process 0 is "System Idle Process", which would pass as an app
        return {"title": title, "app": "", "files": []}
    app, files = process_info(pid)
    return {"title": title, "app": app, "files": files}


def _on_screen(hwnd) -> bool:
    if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return False
    # Cloaked: on another virtual desktop, or a suspended store app.
    cloaked = wintypes.DWORD()
    dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), DWMWA_CLOAKED,
                                 ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return not cloaked.value


def visible_windows():
    """Return [{'title', 'app'}] for every window that is shown.

    Windows covered by other windows are included: better to skip too much.
    """
    handles = []

    def collect(hwnd, _):
        handles.append(hwnd)
        return True

    if not user32.EnumWindows(ENUM_PROC(collect), 0):
        raise OSError("EnumWindows failed")
    apps, windows = {}, []
    for hwnd in filter(_on_screen, handles):
        title, pid = _describe(hwnd)
        if pid not in apps:
            apps[pid] = process_info(pid)[0] if pid else ""
        windows.append({"title": title, "app": apps[pid]})
    return windows


def open_items():
    """Folders currently open in File Explorer."""
    try:
        import win32com.client
        import pythoncom
        pythoncom.CoInitialize()
        folders = []
        for window in win32com.client.Dispatch("Shell.Application").Windows():
            try:
                path = window.Document.Folder.Self.Path
            except Exception:
                continue
            if os.path.isdir(path):
                folders.append(path)
        return {"folders": sorted(set(folders))}
    except Exception:
        return {"folders": []}


def _remote(path: Path) -> bool:
    """UNC and device paths, and drive letters mapped to a network share."""
    if str(path).startswith("\\\\"):
        return True
    return kernel32.GetDriveTypeW(path.drive + "\\") == DRIVE_REMOTE


def open_path(path: str) -> bool:
    p = Path(path)
    # Nothing relative to our own folder, and check the drive before touching the disk.
    if not p.is_absolute() or _remote(p):
        return False
    if ":" in str(p)[len(p.drive):]:
        return False  # alternate data stream, e.g. tool.exe:notes.txt
    try:
        target = p.resolve()  # a link may lead to a program or a share
        if _remote(target):
            return False
        safe = SAFE_SUFFIXES - RUNS_ON_WINDOWS
        if p.is_dir():
            # A trailing separator stops "foo" from launching a sibling foo.exe or foo.bat.
            os.startfile(os.path.join(str(p), ""))
        elif p.is_file() and p.suffix.lower() in safe and target.suffix.lower() in safe:
            os.startfile(str(p))
        else:
            return False
    except (OSError, ValueError):
        return False
    return True


def idle_seconds() -> float:
    """Seconds since the last key press or mouse move; 0 if Windows will not say."""
    info = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        return 0
    elapsed = (kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF  # survives wrap-around
    # The input time can be slightly ahead of the tick count; that is not 49 days.
    return 0 if elapsed > 0xFFFF0000 else elapsed / 1000
