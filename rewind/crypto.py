"""AES-GCM encryption. The key lives in the OS keyring, or in a 0600 file."""
import base64
import os
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

SERVICE = "rewind"


def load_key(data_dir: Path) -> bytes:
    """Return the key for this data folder, creating it on first use."""
    key_file = data_dir / "key"
    if key_file.exists():
        return base64.b64decode(key_file.read_text())
    name = str(data_dir.resolve())
    try:
        import keyring
        stored = keyring.get_password(SERVICE, name)
        if stored:
            return base64.b64decode(stored)
        key = AESGCM.generate_key(256)
        keyring.set_password(SERVICE, name, base64.b64encode(key).decode())
        return key
    except Exception:  # no keyring backend (headless Linux)
        key = AESGCM.generate_key(256)
        fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as handle:
            handle.write(base64.b64encode(key).decode())
        return key


class Box:
    def __init__(self, key: bytes):
        self._aes = AESGCM(key)

    def seal(self, data: bytes) -> bytes:
        nonce = os.urandom(12)
        return nonce + self._aes.encrypt(nonce, data, None)

    def open(self, blob: bytes) -> bytes:
        return self._aes.decrypt(blob[:12], blob[12:], None)
