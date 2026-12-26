"""Background thread that saves a moment whenever the screen changes."""
import re
import threading
import time
from contextlib import nullcontext
from urllib.parse import unquote_plus, urlsplit, urlunsplit

from . import capture, config, desktop, ocr, visual

NO_WINDOW = "Recording skipped: the focused window cannot be identified."
NO_LIST = "Recording skipped: the visible windows cannot be listed."
BROWSERS = ("chrome", "chromium", "msedge", "firefox", "brave", "opera", "vivaldi",
            "safari", "arc")
# The timeline's page title, alone or followed by a browser's suffix.
OWN_TITLE = re.compile(r"Rewind($| [-\u2013\u2014] | and \d+ more )")
SECRET_NAME = re.compile(r"token|secret|passw|passwd|signature|credential|session|auth|apikey"
                         r"|(^|[_-])(key|sig|sid|pwd|pass|code|jwt|otp)$", re.I)


def secret_param(part: str) -> bool:
    name, _, value = unquote_plus(part).partition("=")
    if SECRET_NAME.search(name) or value.startswith("eyJ"):
        return True
    # Long unbroken mixes of letters and digits are almost always credentials.
    return bool(re.fullmatch(r"(?=.*[A-Za-z])(?=.*\d)[A-Za-z0-9_+/=.-]{32,}", value))


def clean_url(url: str) -> str:
    """Drop the fragment, any user:password and token-like query parameters."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    query = "&".join(p for p in parts.query.split("&") if p and not secret_param(p))
    return urlunsplit((parts.scheme, parts.netloc.rpartition("@")[2], parts.path, query, ""))


class Recorder:
    def __init__(self, store, cfg, use_visual=True):
        self.store, self.cfg, self.use_visual = store, cfg, use_visual
        self.paused = False
        self.error = ""
        self.tabs = {"ts": 0, "urls": []}  # sent by the browser extension
        self.private_tab = False
        self._last = None
        self._stop = threading.Event()

    def toggle(self):
        self.paused = not self.paused
        return self.paused

    def _own_url(self, url) -> bool:
        try:
            parts = urlsplit(url)
            return (parts.hostname in ("127.0.0.1", "localhost")
                    and parts.port == self.cfg["port"])
        except ValueError:
            return False

    def _shows_excluded(self) -> bool:
        """The whole monitor is grabbed, so every window on it has to be allowed."""
        try:
            windows = desktop.visible_windows()
        except Exception:
            self.error = NO_LIST
            return True
        if self.error == NO_LIST:
            self.error = ""
        # None: this desktop can only report the focused window.
        return any(OWN_TITLE.match(w["title"])
                   or config.excluded(self.cfg, w["title"], w["app"])
                   for w in windows or [])

    def _blocked(self, window) -> bool:
        if self.paused or self.private_tab or window.get("empty"):
            return True
        title, app = window["title"], window["app"]
        if not title and not app:
            self.error = NO_WINDOW  # exclusions cannot be checked, so do not record
            return True
        if OWN_TITLE.match(title) or config.excluded(self.cfg, title, app):
            return True
        if self._shows_excluded():
            return True
        # A tab stays "active" after leaving the browser, so only look for the
        # timeline there while a browser (or an unnamed app) has focus.
        browser = not app or app.lower().removesuffix(".exe").startswith(BROWSERS)
        for tab in self.tabs["urls"]:
            if not tab.get("active"):
                continue
            name, url = tab.get("title", ""), tab.get("url", "")
            if config.excluded(self.cfg, name, url):
                return True
            if browser and (name == "Rewind" or self._own_url(url)):
                return True
        return False

    def _allowed(self, *fields) -> bool:
        return not config.excluded(self.cfg, *fields)

    def _saved_tabs(self) -> list:
        if time.time() - self.tabs["ts"] >= 120:
            return []
        return [{**t, "url": clean_url(t.get("url", ""))} for t in self.tabs["urls"]
                if self._allowed(t.get("title", ""), t.get("url", ""))
                and t.get("title") != "Rewind" and not self._own_url(t.get("url", ""))]

    def step(self):
        """Capture once. Returns the new moment id, or None if skipped."""
        if self.paused or desktop.idle_seconds() > 120:
            return None
        window = desktop.active_window()
        if self._blocked(window):
            return None
        if self.error == NO_WINDOW:
            self.error = ""
        # Read before grabbing, so a delete made while we work discards this frame.
        generation = getattr(self.store, "generation", 0)
        ts = time.time()
        image = capture.grab()
        if not capture.changed(self._last, image):
            return None
        # Focus may have moved to a private window while grabbing.
        if self._blocked(desktop.active_window()):
            return None
        meta = {"title": window["title"], "app": window["app"],
                "files": [f for f in window["files"] if self._allowed(f)],
                "folders": [f for f in desktop.open_items()["folders"] if self._allowed(f)],
                "tabs": self._saved_tabs(),
                "text": ocr.read_text(image)}
        vec = None
        if self.use_visual:
            try:
                vec = visual.embed_image(image, self.store.dir / "models")
            except Exception as exc:
                self.use_visual = False
                self.error = f"Visual search is off: {exc}"
        jpeg = capture.to_jpeg(image)
        # OCR is slow: the user may have paused, gone private or deleted since.
        if self._blocked(desktop.active_window()):
            return None
        with getattr(self.store, "lock", None) or nullcontext():
            if getattr(self.store, "generation", 0) != generation:
                return None
            moment = self.store.add(jpeg, meta, vec, ts=ts)
        self._last = image  # only now, so a failed save is retried
        return moment

    def run(self):
        last_prune = 0
        fault = ""
        while not self._stop.is_set():
            if time.time() - last_prune > 600:
                last_prune = time.time()  # first, so a failure is not retried at once
                try:
                    self.store.delete(until=last_prune - self.cfg["retention_days"] * 86400)
                except Exception as exc:  # recording must go on
                    self.error = f"Old moments were not deleted: {exc}"
            try:
                self.step()
                if self.error and self.error == fault:
                    self.error = ""  # the last failure did not repeat
            except Exception as exc:
                fault = self.error = f"{type(exc).__name__}: {exc}"
            self._stop.wait(self.cfg["interval"])

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()

    def stop(self):
        self._stop.set()
