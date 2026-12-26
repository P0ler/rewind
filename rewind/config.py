"""Settings, stored as plain JSON in the data folder."""
import json
import os
from pathlib import Path

DEFAULTS = {
    "interval": 4,
    "retention_days": 7,
    "exclude": ["keepass", "bitwarden", "1password", "password",
                "private browsing", "incognito", "inprivate", "(private)", "bank"],
    "port": 8737,
}


def data_dir() -> Path:
    return Path(os.environ.get("REWIND_HOME") or Path.home() / ".rewind")


def load(folder: Path) -> dict:
    path = folder / "config.json"
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(DEFAULTS, indent=2))
    return {**DEFAULTS, **json.loads(path.read_text(encoding="utf-8-sig"))}


def excluded(cfg: dict, *fields: str) -> bool:
    hay = " ".join(f for f in fields if f).lower()
    return any(word.lower() in hay for word in cfg["exclude"])
