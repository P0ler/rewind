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

    def add(self, jpeg: bytes, meta: dict, vec: bytes = None, ts: float = None) -> int:
        ts = ts or time.time()
        with self.lock:
            cur = self.db.execute(
                "INSERT INTO moments (ts, meta, vec) VALUES (?, ?, ?)",
                (ts, self.box.seal(json.dumps(meta).encode()),
                 self.box.seal(vec) if vec else None))
            (self.frames / f"{cur.lastrowid}.bin").write_bytes(self.box.seal(jpeg))
            self.db.commit()
            return cur.lastrowid

    def meta(self, moment_id: int):
        with self.lock:
            if moment_id not in self._cache:
                row = self.db.execute(
                    "SELECT meta FROM moments WHERE id = ?", (moment_id,)).fetchone()
                if not row:
                    return None
                self._cache[moment_id] = json.loads(self.box.open(row[0]))
            return self._cache[moment_id]

    def image(self, moment_id: int):
        path = self.frames / f"{int(moment_id)}.bin"
        return self.box.open(path.read_bytes()) if path.exists() else None

    def timeline(self):
        with self.lock:
            return self.db.execute("SELECT id, ts FROM moments ORDER BY ts").fetchall()

    def search(self, query: str, limit: int = 60):
        """Newest first. Every word must appear in the text, title or app."""
        words = query.lower().split()
        hits = []
        if not words:
            return hits
        for moment_id, ts in reversed(self.timeline()):
            m = self.meta(moment_id)
            hay = " ".join((m.get("text", ""), m.get("title", ""), m.get("app", ""))).lower()
            if all(w in hay for w in words):
                hits.append((moment_id, ts))
                if len(hits) >= limit:
                    break
        return hits

    def vectors(self):
        with self.lock:
            rows = self.db.execute(
                "SELECT id, ts, vec FROM moments WHERE vec IS NOT NULL").fetchall()
        return [(i, ts, self.box.open(v)) for i, ts, v in rows]

    def delete(self, since: float = 0, until: float = float("inf")) -> int:
        """Remove moments in the time range, including their images."""
        with self.lock:
            ids = [r[0] for r in self.db.execute(
                "SELECT id FROM moments WHERE ts >= ? AND ts <= ?", (since, until))]
            for moment_id in ids:
                (self.frames / f"{moment_id}.bin").unlink(missing_ok=True)
                self._cache.pop(moment_id, None)
            self.db.execute("DELETE FROM moments WHERE ts >= ? AND ts <= ?", (since, until))
            self.db.commit()
            return len(ids)
