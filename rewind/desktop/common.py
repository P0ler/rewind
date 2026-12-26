"""Helpers shared by both backends."""
from pathlib import Path

# Resume must never run a program, so only these file types are reopened.
SAFE_SUFFIXES = {
    ".txt", ".md", ".pdf", ".docx", ".xlsx", ".pptx", ".odt", ".csv", ".json",
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".mp4", ".mkv", ".mp3",
    ".py", ".js", ".ts", ".c", ".cpp", ".h", ".java", ".rs", ".go", ".html", ".css",
}
# Scripts would execute on Windows' default "open" action.
RUNS_ON_WINDOWS = {".py", ".js", ".html"}


def process_info(pid: int):
    """Return (app name, documents passed on the command line)."""
    import psutil
    try:
        proc = psutil.Process(pid)
        app = Path(proc.name()).stem
        cwd = proc.cwd()
        files = []
        for arg in proc.cmdline()[1:]:
            path = Path(arg) if Path(arg).is_absolute() else Path(cwd) / arg
            if path.suffix.lower() in SAFE_SUFFIXES and path.is_file():
                files.append(str(path))
        return app, files
    except (psutil.Error, OSError, ValueError):
        return "", []
