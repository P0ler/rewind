"""AES-GCM encryption. The key lives in the OS keyring, or in a 0600 file."""
import base64
import os
import sqlite3
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

SERVICE = "rewind"


def _has_data(data_dir: Path) -> bool:
    """True if something was already encrypted in this folder."""
    if any((data_dir / "frames").glob("*.bin")):
        return True
    db = data_dir / "rewind.db"
    if not db.exists() or db.stat().st_size == 0:
        return False
    try:
        with closing(sqlite3.connect(db)) as conn:
            return conn.execute("SELECT 1 FROM moments LIMIT 1").fetchone() is not None
    except sqlite3.Error:
        return True  # unreadable: assume there is something to protect


def _decode(text: str, source: str) -> bytes:
    """The stored key. Damaged or cut-off text is refused, never used."""
    try:
        key = base64.b64decode("".join(text.split()), validate=True)
    except ValueError:  # bad base64 or non-ASCII
        key = b""
    if len(key) != 32:
        raise RuntimeError(f"The encryption key in {source} is damaged. "
                           "Restore it from a backup, or move the data folder away.")
    return key


def _read_key_file(key_file: Path) -> bytes:
    if os.name == "posix":
        try:
            key_file.chmod(0o600)
        except OSError:  # read-only or foreign file system
            pass
    return _decode(key_file.read_text(errors="replace"), str(key_file))


def _write_key_file(key_file: Path) -> bytes:
    """Create the key file whole or not at all. Call with the lock held."""
    key = AESGCM.generate_key(256)
    # mkstemp makes the file 0600.
    fd, temp = tempfile.mkstemp(dir=key_file.parent, prefix="key-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(base64.b64encode(key).decode())
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, key_file)
    finally:
        Path(temp).unlink(missing_ok=True)
    return key


@contextmanager
def _locked(data_dir: Path):
    """One process at a time, so two first runs cannot make two keys."""
    data_dir.mkdir(parents=True, exist_ok=True)
    with open(data_dir / "key.lock", "a+b") as handle:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)  # waits ~10 s
            except OSError as exc:
                raise RuntimeError("Another Rewind process is still setting up "
                                   "the key. Try again.") from exc
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)  # released on close
            yield


def load_key(data_dir: Path) -> bytes:
    """Return the key for this data folder, creating it on first use.

    A new key is never made when encrypted data already exists. A plain key
    file is used only when the system has no keyring at all.
    """
    with _locked(data_dir):
        return _load_key(data_dir)


def _load_key(data_dir: Path) -> bytes:
    key_file = data_dir / "key"
    if key_file.exists():
        return _read_key_file(key_file)
    name = str(data_dir.resolve())
    try:
        import keyring
        import keyring.errors
    except ImportError as exc:
        raise RuntimeError("The 'keyring' package is missing. "
                           "Install the requirements and try again.") from exc
    lost = (f"No encryption key found for {name}, but it already holds recordings. "
            "Restore the keyring entry or key file, or move the folder away.")
    try:
        stored = keyring.get_password(SERVICE, name)
        if not stored:
            if _has_data(data_dir):
                raise RuntimeError(lost)
            key = AESGCM.generate_key(256)
            text = base64.b64encode(key).decode()
            keyring.set_password(SERVICE, name, text)
            # A disabled backend accepts the key and silently drops it.
            if keyring.get_password(SERVICE, name) != text:
                raise RuntimeError("The system keyring did not keep the key. "
                                   "Enable a working keyring and try again.")
            return key
    except keyring.errors.NoKeyringError:  # headless Linux
        if _has_data(data_dir):
            raise RuntimeError(lost) from None
        if os.environ.get("REWIND_REQUIRE_KEYRING"):
            raise RuntimeError("The system keyring is not available yet. Unlock or set up "
                               "a keyring, or run Rewind once by hand to use a key file.") from None
        print(f"Warning: no system keyring. The key is stored unprotected in {key_file}.")
        return _write_key_file(key_file)
    except RuntimeError:
        raise
    except Exception as exc:  # backends also raise their own OS errors
        raise RuntimeError(f"Could not use the system keyring ({exc}). "
                           "Unlock it and start Rewind again.") from exc
    return _decode(stored, "the system keyring")


class Box:
    def __init__(self, key: bytes):
        self._aes = AESGCM(key)

    def seal(self, data: bytes) -> bytes:
        nonce = os.urandom(12)
        return nonce + self._aes.encrypt(nonce, data, None)

    def open(self, blob: bytes) -> bytes:
        return self._aes.decrypt(blob[:12], blob[12:], None)
