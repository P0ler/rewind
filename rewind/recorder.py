"""Background thread that saves a moment whenever the screen changes."""
import threading
import time

from . import capture, config, desktop, ocr, visual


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

    def _blocked(self, window) -> bool:
        if self.private_tab or config.excluded(self.cfg, window["title"], window["app"]):
            return True
        return config.excluded(self.cfg, *(t.get("title", "") for t in self.tabs["urls"]
                                           if t.get("active")))

    def step(self):
        """Capture once. Returns the new moment id, or None if skipped."""
        if self.paused or desktop.idle_seconds() > 120:
            return None
        window = desktop.active_window()
        if self._blocked(window):
            return None
        image = capture.grab()
        if not capture.changed(self._last, image):
            return None
        # Focus may have moved to a private window while grabbing.
        if self._blocked(desktop.active_window()):
            return None
        fresh = time.time() - self.tabs["ts"] < 120
        meta = {"title": window["title"], "app": window["app"], "files": window["files"],
                "folders": desktop.open_items()["folders"],
                "tabs": [t for t in self.tabs["urls"] if fresh and not config.excluded(
                    self.cfg, t.get("title", ""), t.get("url", ""))],
                "text": ocr.read_text(image)}
        vec = None
        if self.use_visual:
            try:
                vec = visual.embed_image(image, self.store.dir / "models")
            except Exception as exc:
                self.use_visual = False
                self.error = f"Visual search is off: {exc}"
        moment = self.store.add(capture.to_jpeg(image), meta, vec)
        self._last = image  # only now, so a failed save is retried
        return moment

    def run(self):
        last_prune = 0
        while not self._stop.is_set():
            try:
                if time.time() - last_prune > 600:
                    self.store.delete(until=time.time() - self.cfg["retention_days"] * 86400)
                    last_prune = time.time()
                self.step()
            except Exception as exc:
                self.error = f"{type(exc).__name__}: {exc}"
            self._stop.wait(self.cfg["interval"])

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()

    def stop(self):
        self._stop.set()
