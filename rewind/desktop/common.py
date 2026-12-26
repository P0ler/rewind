"""Helpers shared by both backends."""
from pathlib import Path

# Resume must never run a program, so only these file types are reopened.
SAFE_SUFFIXES = {
    ".txt", ".md", ".pdf", ".docx", ".xlsx", ".pptx", ".odt", ".csv", ".json",
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp4", ".mkv", ".mp3",
    ".py", ".js", ".ts", ".c", ".cpp", ".h", ".java", ".rs", ".go", ".html", ".css",
}
# Never reopened: scripts and pages that can run code when opened.
RUNS_ON_WINDOWS = {".py", ".js", ".html"}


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
            if path.suffix.lower() in SAFE_SUFFIXES and path.is_file():
                files.append(str(path))
        except (OSError, ValueError):
            pass
    return app, files
