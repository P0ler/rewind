"""Encrypted storage. SQLite holds only timestamps and ciphertext."""
import json
import sqlite3
import threading
import time
from pathlib import Path

from .crypto import Box, load_key


class Store:
    def __init__(self, data_dir: Path):
        self.dir = Path(data_dir)
        self.frames = self.dir / "frames"
        self.frames.mkdir(parents=True, exist_ok=True)
        self.box = Box(load_key(self.dir))
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.dir / "rewind.db", check_same_thread=False)
        self.db.execute("PRAGMA secure_delete = ON")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS moments ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, meta BLOB, vec BLOB)")
        self._cache = {}  # id -> decrypted metadata, in memory only
        self.generation = 0  # bumped by delete(), so callers can drop caches

    def add(self, jpeg: bytes, meta: dict, vec: bytes = None, ts: float = None) -> int:
        ts = ts or time.time()
        with self.lock:
            path = None
            try:
                cur = self.db.execute(
                    "INSERT INTO moments (ts, meta, vec) VALUES (?, ?, ?)",
                    (ts, self.box.seal(json.dumps(meta).encode()),
                     self.box.seal(vec) if vec else None))
                path = self.frames / f"{cur.lastrowid}.bin"
                path.write_bytes(self.box.seal(jpeg))
                self.db.commit()
            except Exception:
                self.db.rollback()
                if path:
                    path.unlink(missing_ok=True)
                raise
            return cur.lastrowid

    def meta(self, moment_id: int):
        """The metadata, or None if the moment is missing or unreadable."""
        with self.lock:
            if moment_id not in self._cache:
                row = self.db.execute(
                    "SELECT meta FROM moments WHERE id = ?", (moment_id,)).fetchone()
                if not row:
                    return None
                try:
                    meta = json.loads(self.box.open(row[0]))
                except Exception:  # corrupt row
                    return None
                if not isinstance(meta, dict):
                    return None
                self._cache[moment_id] = meta
            return self._cache[moment_id]

    def image(self, moment_id: int):
        """The JPEG, or None if the frame is missing or unreadable."""
        path = self.frames / f"{int(moment_id)}.bin"
        # Locked so delete() never meets a frame that is open (Windows).
        with self.lock:
            try:
                return self.box.open(path.read_bytes())
            except Exception:  # missing or corrupt frame
                return None

    def timeline(self):
        with self.lock:
            return self.db.execute(
                "SELECT id, ts FROM moments WHERE typeof(ts) IN ('real', 'integer') "
                "ORDER BY ts, id").fetchall()

    def search(self, query: str, limit: int = 60):
        """Newest first. Every word must appear in the text, title or app."""
        words = query.casefold().split()
        hits = []
        if not words or limit <= 0:
            return hits
        for moment_id, ts in reversed(self.timeline()):
            m = self.meta(moment_id)
            if m is None:
                continue
            hay = " ".join(str(m.get(k) or "") for k in ("text", "title", "app")).casefold()
            if all(w in hay for w in words):
                hits.append((moment_id, ts))
                if len(hits) >= limit:
                    break
        return hits

    def vectors(self):
        with self.lock:
            rows = self.db.execute(
                "SELECT id, ts, vec FROM moments WHERE vec IS NOT NULL "
                "AND typeof(ts) IN ('real', 'integer')").fetchall()
        out = []
        for moment_id, ts, blob in rows:
            try:
                out.append((moment_id, ts, self.box.open(blob)))
            except Exception:  # corrupt vector
                continue
        return out

    def delete(self, since: float = 0, until: float = float("inf")) -> int:
        """Remove moments in the time range, including their images.

        With no lower bound, rows with a damaged timestamp go too, so that
        retention cannot keep them for ever. A row is kept if its image cannot be removed, so it can be retried;
        OSError is raised after the others have been deleted.
        """
        everything = since <= 0 and until == float("inf")
        with self.lock:
            # First, so an add in progress is discarded even if the delete fails.
            self.generation += 1
            if everything:  # includes rows with a damaged timestamp
                rows = self.db.execute("SELECT id FROM moments")
            else:
                rows = self.db.execute(
                    "SELECT id FROM moments WHERE (ts >= ? AND ts <= ?) "
                    "OR (? AND typeof(ts) NOT IN ('real', 'integer'))",
                    (since, until, since <= 0))
            ids = [r[0] for r in rows.fetchall()]
            if everything:  # also frames left behind without a row
                orphans = {int(p.stem) for p in self.frames.glob("*.bin") if p.stem.isdigit()}
                orphans -= set(ids)
            else:
                orphans = set()
            gone, stuck = [], []
            for moment_id in ids + sorted(orphans):
                self._cache.pop(moment_id, None)
                try:
                    (self.frames / f"{moment_id}.bin").unlink(missing_ok=True)
                except OSError:
                    stuck.append(moment_id)
                    continue
                if moment_id not in orphans:
                    gone.append((moment_id,))
            with self.db:  # rolls back on failure, so no write lock is left behind
                self.db.executemany("DELETE FROM moments WHERE id = ?", gone)
            if stuck:
                raise OSError(f"Could not remove {len(stuck)} image(s); they are still on disk.")
            return len(gone)
