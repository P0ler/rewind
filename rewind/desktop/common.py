"""Helpers shared by both backends."""
import sys
import zipfile
from pathlib import Path

# Resume must never run a program, so only these file types are reopened.
SAFE_SUFFIXES = {
    ".txt", ".md", ".pdf", ".docx", ".xlsx", ".pptx", ".odt", ".csv", ".json",
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp4", ".mkv", ".mp3",
    ".py", ".js", ".ts", ".c", ".cpp", ".h", ".java", ".rs", ".go", ".html", ".css",
}
# Never reopened: scripts and pages that can run code when opened.
RUNS_ON_WINDOWS = {".py", ".js", ".html"}
# Zip-based office formats; anything else under these names may be an old macro file.
OFFICE_SUFFIXES = {".docx", ".xlsx", ".pptx", ".odt"}


def _is_share(path) -> bool:
    return str(path).startswith(("//", "\\\\"))


def _has_macros(path) -> bool:
    with zipfile.ZipFile(path) as archive:
        return any(name.startswith(("basic/", "scripts/")) or name.endswith("vbaproject.bin")
                   for name in map(str.lower, archive.namelist()))


def safe_to_open(path: str) -> bool:
    """True for folders, and for documents that cannot run anything when opened.

    Names are not trusted: some Linux openers pick the program from the content.
    """
    if _is_share(path):
        return False  # even looking at a share talks to another machine
    try:
        p = Path(path)
        if not p.is_absolute():
            return False
        real = p.resolve()
        if _is_share(real):
            return False
        if p.is_dir():
            return True
        safe = SAFE_SUFFIXES - RUNS_ON_WINDOWS
        if not (p.is_file() and p.suffix.lower() in safe and real.suffix.lower() in safe):
            return False
        # "tool.exe:notes.txt" is a hidden stream inside another file.
        if sys.platform == "win32" and ":" in p.name:
            return False
        with real.open("rb") as file:
            head = file.read(64)
        if (head.startswith((b"\x7fELF", b"[Desktop Entry]"))
                or head.startswith(b"MZ") and b"\0" in head
                or head.startswith(b"#!") and not head.startswith(b"#![")):  # Rust attribute
            return False
        if {p.suffix.lower(), real.suffix.lower()} & OFFICE_SUFFIXES:
            return not _has_macros(real)
        return True
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile):
        return False


def process_info(pid: int):
    """Return (app name, documents passed on the command line)."""
    import psutil
    try:
        proc = psutil.Process(pid)
        app = Path(proc.name()).stem
    except (psutil.Error, OSError, ValueError):
        return "", []
    # Elevated or protected processes may hide these; the app name still counts.
    try:
        cwd = proc.cwd()
    except (psutil.Error, OSError):
        cwd = None
    try:
        args = proc.cmdline()[1:]
    except (psutil.Error, OSError):
        args = []
    files = []
    for arg in args:
        try:
            path = Path(arg)
            if not path.is_absolute():
                if not cwd:
                    continue
                path = Path(cwd) / path
            if _is_share(arg) or _is_share(path):  # POSIX reads \\host as a relative name
                continue
            if path.suffix.lower() in SAFE_SUFFIXES and path.is_file():
                files.append(str(path))
        except (OSError, ValueError):
            pass
    return app, files
