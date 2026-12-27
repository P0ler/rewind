import base64
import sqlite3
import sys
import threading
import types
from pathlib import Path

import pytest

from rewind import crypto
from rewind.store import Store


class KeyringError(Exception):
    pass


class NoKeyringError(KeyringError, RuntimeError):
    pass


@pytest.fixture(autouse=True)
def ring(monkeypatch):
    """A fake keyring module, so the real one is never touched."""
    errors = types.ModuleType("keyring.errors")
    errors.KeyringError, errors.NoKeyringError = KeyringError, NoKeyringError
    fake = types.ModuleType("keyring")
    fake.errors, fake.saved, fake.fail = errors, {}, None

    def get_password(service, name):
        if fake.fail:
            raise fake.fail
        return fake.saved.get((service, name))

    def set_password(service, name, value):
        if fake.fail:
            raise fake.fail
        fake.saved[(service, name)] = value

    fake.get_password, fake.set_password = get_password, set_password
    monkeypatch.setitem(sys.modules, "keyring", fake)
    monkeypatch.setitem(sys.modules, "keyring.errors", errors)
    return fake


@pytest.fixture
def store(tmp_path):
    store = Store(tmp_path)
    yield store
    store.db.close()


def add(store, text, ts):
    return store.add(b"jpeg-" + text.encode(), {"text": text}, b"vec!", ts=ts)


def test_key_is_kept_in_the_keyring(store, ring):
    assert not (store.dir / "key").exists()
    stored = base64.b64decode(next(iter(ring.saved.values())))
    assert crypto.load_key(store.dir) == stored


@pytest.mark.parametrize("error", [KeyringError("locked"), OSError("bus is down")])
def test_transient_error_creates_no_key(tmp_path, ring, error):
    ring.fail = error
    with pytest.raises((RuntimeError, OSError)):
        crypto.load_key(tmp_path)
    assert not (tmp_path / "key").exists() and not ring.saved


def test_no_keyring_falls_back_to_a_file(tmp_path, ring):
    ring.fail = NoKeyringError()
    key = crypto.load_key(tmp_path)
    assert (tmp_path / "key").exists()
    assert crypto.load_key(tmp_path) == key


@pytest.mark.parametrize("error", [None, NoKeyringError()])
def test_no_new_key_over_existing_data(store, ring, error):
    add(store, "old", 100)
    ring.saved.clear()
    ring.fail = error
    with pytest.raises(RuntimeError, match="already holds recordings"):
        crypto.load_key(store.dir)
    assert not (store.dir / "key").exists() and not ring.saved


def test_delete_bumps_generation_and_removes_everything(store):
    old, new = add(store, "old", 100), add(store, "new", 200)
    assert store.generation == 0
    assert store.delete(until=150) == 1
    assert store.generation == 1
    assert [p.name for p in store.frames.iterdir()] == [f"{new}.bin"]
    assert store.meta(old) is None and store.timeline() == [(new, 200)]
    (store.frames / "999.bin").write_bytes(b"orphan")
    assert store.delete() == 1
    assert not list(store.frames.iterdir()) and not store.vectors()


def test_stuck_frame_keeps_its_row(store, monkeypatch):
    moment = add(store, "busy", 100)

    def locked(self, missing_ok=False):
        raise PermissionError("in use")

    monkeypatch.setattr(Path, "unlink", locked)
    with pytest.raises(OSError):
        store.delete()
    assert store.timeline() == [(moment, 100)]


def test_corrupt_rows_and_frames_are_skipped(store):
    good, bad = add(store, "word good", 100), add(store, "word bad", 200)
    store.db.execute("UPDATE moments SET meta = ?, vec = ? WHERE id = ?",
                     (b"garbage" * 8, "not a blob", bad))
    store.db.execute("INSERT INTO moments (ts, meta) VALUES ('junk', NULL)")
    store.db.commit()
    (store.frames / f"{bad}.bin").write_bytes(b"broken" * 8)
    assert store.meta(bad) is None and store.image(bad) is None
    assert store.timeline() == [(good, 100), (bad, 200)]
    assert store.search("word") == [(good, 100)]
    assert store.vectors() == [(good, 100, b"vec!")]
    assert store.delete() == 3


def test_reads_while_writing(store):
    errors = []

    def work():
        try:
            for n in range(30):
                moment = add(store, "word", n + 1)
                store.search("word"), store.vectors(), store.image(moment)
                store.delete(until=n)
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=work) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors


@pytest.mark.parametrize("until", [30, float("inf")])
def test_deleted_data_leaves_the_database_file(store, until):
    for n in range(60):
        store.add(b"jpeg", {"text": str(n) * (100 + n * 97 % 5000)}, b"v" * 2048, ts=n + 1)
    query = "SELECT meta, vec FROM moments WHERE ts <= ?"
    blobs = [b for row in store.db.execute(query, (until,)) for b in row]
    store.delete(until=until)
    raw = b"".join(p.read_bytes() for p in store.dir.glob("rewind.db*"))
    # Pieces, because long blobs are split over several pages.
    assert not [1 for blob in blobs for i in range(0, len(blob) - 32, 200)
                if blob[i:i + 32] in raw]


def test_retention_removes_rows_with_a_damaged_timestamp(store):
    old, new, bad = add(store, "old", 100), add(store, "new", 200), add(store, "bad", 300)
    store.db.execute("UPDATE moments SET ts = 'junk' WHERE id = ?", (bad,))
    store.db.commit()
    assert store.delete(since=250) == 0
    assert store.delete(until=150) == 2
    assert [p.name for p in store.frames.iterdir()] == [f"{new}.bin"]
    assert store.timeline() == [(new, 200)] and store.meta(old) is None


def test_failed_delete_rolls_back_and_can_be_retried(store):
    moment = add(store, "word", 100)
    store.db.execute("CREATE TRIGGER no BEFORE DELETE ON moments "
                     "BEGIN SELECT RAISE(ABORT, 'disk trouble'); END")
    with pytest.raises(sqlite3.DatabaseError):
        store.delete()
    assert not store.db.in_transaction and store.generation == 1
    assert store.timeline() == [(moment, 100)]
    store.db.execute("DROP TRIGGER no")
    assert store.delete() == 1


def test_search_order_limit_and_case(store):
    first = add(store, "Stra\u00dfe map", 100)
    second = store.add(b"jpeg", {"title": "STRASSE", "app": "Maps"}, ts=200)
    assert store.search("strasse map") == [(second, 200), (first, 100)]
    assert store.search("strasse", limit=1) == [(second, 200)]
    assert store.search("strasse", limit=0) == [] and store.search("  ") == []
    assert store.search("strasse missing") == []
