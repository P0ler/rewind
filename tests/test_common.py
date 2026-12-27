"""What Resume may reopen. Nothing is ever launched."""
import sys
import types
import zipfile

import pytest

from rewind import desktop
from rewind.desktop import common


def make(tmp_path, name, data=b"hello"):
    path = tmp_path / name
    path.write_bytes(data)
    return str(path)


def make_zip(tmp_path, name, *entries):
    with zipfile.ZipFile(tmp_path / name, "w") as archive:
        for entry in ("content.xml",) + entries:
            archive.writestr(entry, "x")
    return str(tmp_path / name)


def test_plain_documents_and_folders_are_safe(tmp_path):
    assert common.safe_to_open(str(tmp_path))
    assert common.safe_to_open(make(tmp_path, "a.txt"))
    assert common.safe_to_open(make(tmp_path, "lib.rs", b"#![no_std]\n"))
    assert common.safe_to_open(make(tmp_path, "mz.csv", b"MZ,total\n"))
    assert common.safe_to_open(make_zip(tmp_path, "a.docx"))


@pytest.mark.parametrize("name", ["a.py", "a.js", "a.html", "a.sh", "a.desktop", "a.exe",
                                  "a.lnk", "a.docm", "a.xlsm", "a.doc", "a", "a.txt.bat"])
def test_programs_and_macro_types_are_refused(tmp_path, name):
    assert not common.safe_to_open(make(tmp_path, name))


@pytest.mark.parametrize("data", [b"#!/bin/sh\nrm x", b"[Desktop Entry]\nExec=x",
                                  b"\x7fELF\x02\x01", b"MZ\x90\x00\x03\x00"])
def test_disguised_programs_are_refused(tmp_path, data):
    assert not common.safe_to_open(make(tmp_path, "a.txt", data))


@pytest.mark.parametrize("name, entry", [("a.docx", "word/vbaProject.bin"),
                                         ("a.xlsx", "xl/vbaProject.bin"),
                                         ("a.pptx", "ppt/vbaProject.bin"),
                                         ("a.odt", "Basic/Standard/Module1.xml"),
                                         ("a.odt", "Scripts/python/x.py")])
def test_documents_with_macros_are_refused(tmp_path, name, entry):
    assert not common.safe_to_open(make_zip(tmp_path, name, entry))


def test_old_office_file_under_a_new_name_is_refused(tmp_path):
    assert not common.safe_to_open(make(tmp_path, "a.docx", b"\xd0\xcf\x11\xe0 old"))


@pytest.mark.parametrize("path", ["a.txt", "", "a\0.txt", "//host/share/a.txt",
                                  "\\\\host\\share\\a.txt"])
def test_relative_bad_and_share_paths_are_refused(tmp_path, monkeypatch, path):
    make(tmp_path, "a.txt")
    monkeypatch.chdir(tmp_path)
    assert not common.safe_to_open(path)


@pytest.mark.skipif(sys.platform != "win32", reason="NTFS streams")
def test_alternate_data_stream_is_refused(tmp_path):
    make(tmp_path, "tool.exe")
    assert not common.safe_to_open(make(tmp_path, "tool.exe:notes.txt"))


def test_open_path_only_launches_what_is_safe(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(desktop, "_launch", lambda path: calls.append(path) or True)
    good = make(tmp_path, "a.txt")
    assert desktop.open_path(make(tmp_path, "b.txt", b"#!/bin/sh")) is False
    assert desktop.open_path(good) is True
    assert calls == [good]


def test_process_info_never_touches_shares(tmp_path, monkeypatch):
    good = make(tmp_path, "a.txt")
    psutil = types.ModuleType("psutil")
    psutil.Error = type("Error", (Exception,), {})
    psutil.Process = lambda pid: types.SimpleNamespace(
        name=lambda: "editor.exe", cwd=lambda: str(tmp_path),
        cmdline=lambda: ["editor", "//host/share/a.txt", "\\\\host\\share\\b.txt", "a.txt"])
    monkeypatch.setitem(sys.modules, "psutil", psutil)
    looked = []
    real = common.Path.is_file
    monkeypatch.setattr(common.Path, "is_file",
                        lambda self: looked.append(str(self)) or real(self))
    assert common.process_info(1) == ("editor", [good])
    assert looked == [good]
