"""Key handling and encryption. The real keyring is never touched."""
import base64
import os
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from rewind import crypto


class KeyringError(Exception):
    pass


class NoKeyringError(KeyringError, RuntimeError):
    pass


@pytest.fixture(autouse=True)
def ring(monkeypatch):
    errors = types.ModuleType("keyring.errors")
    errors.KeyringError, errors.NoKeyringError = KeyringError, NoKeyringError
    fake = types.ModuleType("keyring")
    fake.errors, fake.saved, fake.fail = errors, {}, None

    def get_password(service, name):
        if fake.fail:
            raise fake.fail
        return fake.saved.get((service, name))

    def set_password(service, name, value):
        fake.saved[(service, name)] = value

    fake.get_password, fake.set_password = get_password, set_password
    monkeypatch.setitem(sys.modules, "keyring", fake)
    monkeypatch.setitem(sys.modules, "keyring.errors", errors)
    return fake


BAD = ["", "   ", "not base64!", "\u00e9\u00e9\u00e9\u00e9",
       base64.b64encode(bytes(32)).decode()[:32],  # cut off: would be AES-192
       base64.b64encode(bytes(16)).decode()]


@pytest.mark.parametrize("text", BAD)
def test_damaged_key_file_is_refused_and_kept(tmp_path, text):
    (tmp_path / "key").write_text(text, encoding="utf-8")
    with pytest.raises(RuntimeError, match="damaged"):
        crypto.load_key(tmp_path)
    assert (tmp_path / "key").read_text(encoding="utf-8", errors="replace")[:3] == text[:3]


@pytest.mark.parametrize("text", [b for b in BAD if b])
def test_damaged_keyring_entry_is_refused_and_kept(tmp_path, ring, text):
    name = (crypto.SERVICE, str(tmp_path.resolve()))
    ring.saved[name] = text
    with pytest.raises(RuntimeError, match="damaged"):
        crypto.load_key(tmp_path)
    assert ring.saved[name] == text


def test_existing_key_file_with_newline_still_loads(tmp_path):
    key = os.urandom(32)
    (tmp_path / "key").write_text(base64.b64encode(key).decode() + "\n")
    assert crypto.load_key(tmp_path) == key


def test_data_sealed_in_the_old_format_still_opens():
    key, nonce = os.urandom(32), os.urandom(12)
    old = nonce + AESGCM(key).encrypt(nonce, b"frame", None)
    assert crypto.Box(key).open(old) == b"frame"


def test_seal_uses_fresh_nonces_and_detects_tampering():
    box = crypto.Box(os.urandom(32))
    first, second = box.seal(b"same"), box.seal(b"same")
    assert first != second
    with pytest.raises(InvalidTag):
        box.open(first[:-1] + bytes([first[-1] ^ 1]))


def test_keyring_that_drops_the_key_is_refused(tmp_path, ring):
    ring.set_password = lambda *args: None
    with pytest.raises(RuntimeError, match="did not keep"):
        crypto.load_key(tmp_path)
    assert not (tmp_path / "key").exists()


def test_backend_os_error_becomes_runtime_error(tmp_path, ring):
    ring.fail = OSError("bus is down")
    with pytest.raises(RuntimeError, match="Could not use"):
        crypto.load_key(tmp_path)


def test_failed_key_file_write_leaves_nothing(tmp_path, ring, monkeypatch):
    ring.fail = NoKeyringError()

    def full(fd):
        raise OSError("disk full")

    monkeypatch.setattr(os, "fsync", full)
    with pytest.raises(OSError):
        crypto.load_key(tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["key.lock"]
    monkeypatch.undo()


@pytest.mark.parametrize("no_keyring", [False, True])
def test_simultaneous_first_runs_agree_on_one_key(tmp_path, ring, no_keyring):
    real_get = ring.get_password

    def slow_get(service, name):
        time.sleep(0.02)
        if no_keyring:
            raise NoKeyringError()
        return real_get(service, name)

    ring.get_password = slow_get
    keys = []
    threads = [threading.Thread(target=lambda: keys.append(crypto.load_key(tmp_path)))
               for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(keys) == 4 and len(set(keys)) == 1


def test_lock_holds_across_processes(tmp_path):
    code = ("import sys; from pathlib import Path; from rewind import crypto\n"
            "with crypto._locked(Path(sys.argv[1])): print('in', flush=True)")
    with crypto._locked(tmp_path):
        child = subprocess.Popen([sys.executable, "-c", code, str(tmp_path)],
                                 cwd=Path(__file__).parents[1],
                                 stdout=subprocess.PIPE, text=True)
        time.sleep(1.5)
        assert child.poll() is None
    out, _ = child.communicate(timeout=20)
    assert child.returncode == 0 and out.strip() == "in"


def test_service_never_falls_back_to_a_key_file(tmp_path, monkeypatch):
    import keyring
    import keyring.errors

    def nothing(*args):
        raise keyring.errors.NoKeyringError

    monkeypatch.setattr(keyring, "get_password", nothing)
    monkeypatch.setenv("REWIND_REQUIRE_KEYRING", "1")
    with pytest.raises(RuntimeError, match="not available yet"):
        crypto.load_key(tmp_path)
    assert not (tmp_path / "key").exists()
