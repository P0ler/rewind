"""Settings, stored as plain JSON in the data folder."""
import json
import math
import os
from pathlib import Path

DEFAULTS = {
    "interval": 4,
    "retention_days": 7,
    # Matched anywhere in a window title, app name or tab address.
    "exclude": [
        # password managers, key stores and sign-in prompts
        "keepass", "bitwarden", "1password", "lastpass", "dashlane", "nordpass",
        "proton pass", "enpass", "roboform", "kwallet", "seahorse", "password",
        "passphrase", "pinentry", "polkit", "authentication required", "authenticator", "authy",
        "windows security", "credentialuibroker",
        # private browsing
        "private browsing", "incognito", "inprivate", "(private)",
        "private window", "new private tab", "tor browser",
        # money
        "bank", "paypal", "metamask",
    ],
    "port": 8737,
}

# Allowed (lowest, highest) value of each numeric setting.
LIMITS = {"interval": (1, 3600), "retention_days": (0.01, 36500), "port": (1, 65535)}


class ConfigError(SystemExit):
    """config.json cannot be trusted, so Rewind stops with this message.

    Carrying on with defaults would drop the user's own exclusions and record
    what they asked not to be recorded.
    """


def data_dir() -> Path:
    return Path(os.environ.get("REWIND_HOME") or Path.home() / ".rewind")


def _unique_keys(pairs):
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        # json would keep only the last one, losing a first "exclude" list.
        raise ValueError("the same setting appears twice")
    return dict(pairs)


def _check(user) -> dict:
    """The user's settings, or ValueError saying what is wrong with them."""
    if not isinstance(user, dict):
        raise ValueError("it must be a JSON object, like {\"interval\": 4}")
    for key in user:
        if key != "exclude" and key.strip().lower().startswith("exclu"):
            raise ValueError(f'unknown setting "{key}", did you mean "exclude"?')
    if "exclude" in user:
        words = user["exclude"]
        if not isinstance(words, list) or not all(isinstance(w, str) for w in words):
            raise ValueError('"exclude" must be a list of text, like ["bank"]')
        # A blank entry would match nearly every window.
        user = {**user, "exclude": [w for w in words if w.strip()]}
    for key, (low, high) in LIMITS.items():
        if key not in user:
            continue
        value = user[key]
        kind = int if key == "port" else (int, float)
        if (isinstance(value, bool) or not isinstance(value, kind)
                or not low <= value <= high or not math.isfinite(value)):
            what = "a whole number" if key == "port" else "a number"
            raise ValueError(f'"{key}" must be {what} from {low} to {high}')
    return user


def load(folder: Path) -> dict:
    """Settings from folder/config.json, which is created if missing.

    Raises ConfigError if the file exists but cannot be read or understood.
    """
    path = folder / "config.json"
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        # Written aside first, so a crash cannot leave half a file behind.
        temp = folder / f"config.json.{os.getpid()}.tmp"
        temp.write_text(json.dumps(DEFAULTS, indent=2), encoding="utf-8")
        temp.replace(path)
    try:
        text = path.read_text(encoding="utf-8-sig")
        user = _check(json.loads(text, object_pairs_hook=_unique_keys))
    except (OSError, ValueError, RecursionError) as exc:
        raise ConfigError(
            f"Rewind did not start: {path} is not usable ({exc}).\n"
            "Fix the file, or delete it to go back to the default settings "
            "(your own exclusions would be lost).") from exc
    cfg = {**DEFAULTS, **user}
    cfg["exclude"] = list(cfg["exclude"])  # never hand out the list in DEFAULTS
    return cfg


def _plain(text: str) -> str:
    # Some titles hide characters: Edge puts a zero-width space in its own name.
    return text.replace("\u200b", "").replace("\u00a0", " ").casefold()


def excluded(cfg: dict, *fields: str) -> bool:
    hay = _plain(" ".join(f for f in fields if f))
    return any(_plain(word) in hay for word in cfg["exclude"])
