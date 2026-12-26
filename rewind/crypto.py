"""AES-GCM encryption. The key lives in the OS keyring, or in a 0600 file."""
import base64
import os
import sqlite3
from contextlib import closing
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


def _key_file(key_file: Path) -> bytes:
    key = AESGCM.generate_key(256)
    fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as handle:
        handle.write(base64.b64encode(key).decode())
    return key


def load_key(data_dir: Path) -> bytes:
    """Return the key for this data folder, creating it on first use.

    A new key is never made when encrypted data already exists. A plain key
    file is used only when the system has no keyring at all.
    """
    key_file = data_dir / "key"
    if key_file.exists():
        return base64.b64decode(key_file.read_text())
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
        if stored:
            return base64.b64decode(stored)
        if _has_data(data_dir):
            raise RuntimeError(lost)
        key = AESGCM.generate_key(256)
        keyring.set_password(SERVICE, name, base64.b64encode(key).decode())
        return key
    except keyring.errors.NoKeyringError:  # headless Linux
        if _has_data(data_dir):
            raise RuntimeError(lost) from None
        return _key_file(key_file)
    except keyring.errors.KeyringError as exc:
        raise RuntimeError(f"Could not use the system keyring ({exc}). "
                           "Unlock it and start Rewind again.") from exc


class Box:
    def __init__(self, key: bytes):
        self._aes = AESGCM(key)

    def seal(self, data: bytes) -> bytes:
        nonce = os.urandom(12)
        return nonce + self._aes.encrypt(nonce, data, None)

    def open(self, blob: bytes) -> bytes:
        return self._aes.decrypt(blob[:12], blob[12:], None)
