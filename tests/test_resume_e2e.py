"""Resume end to end: a real server and store, with every way of opening intercepted."""
import json
import os
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import webbrowser
import zipfile

import pytest

from rewind import config
from rewind.server import make_server, token_for
from rewind.store import Store

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows opening rules")

# Listed in the plan but never handed to Windows.
REFUSED = ["app.exe", "run.bat", "run.cmd", "run.ps1", "app.lnk", "site.url", "run.vbs",
           "setup.msi", "saver.scr", "page.hta", "tool.py", "tool.js", "page.html",
           "page.htm", "macro.docm", "noextension", "notes.txt.exe"]


@pytest.fixture(autouse=True)
def launched(monkeypatch):
    """What would have been opened. Nothing really is."""
    calls = {"startfile": [], "other": []}
    monkeypatch.setattr(os, "startfile", lambda path, *a, **k: calls["startfile"].append(path))

    def other(*args, **kwargs):
        calls["other"].append(args)
        raise AssertionError(f"unexpected launch: {args}")

    for owner, name in ((subprocess, "Popen"), (os, "system"), (webbrowser, "open"),
                        (webbrowser, "open_new"), (webbrowser, "open_new_tab")):
        monkeypatch.setattr(owner, name, other)
    yield calls
    assert calls["other"] == []  # Resume only ever uses os.startfile


class Recorder:
    paused, error, tabs, private_tab = False, "", None, False


@pytest.fixture
def app(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "key").write_text("A" * 43 + "=")  # never touch the real keyring
    store = Store(data)
    server = make_server(store, Recorder(), dict(config.DEFAULTS), port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def call(path, body=None, token=None):
        request = urllib.request.Request(
            f"http://127.0.0.1:{server.server_port}{path}",
            None if body is None else json.dumps(body).encode(),
            {"X-Token": token_for(data) if token is None else token})
        try:
            with urllib.request.urlopen(request, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read())

    def resume(**meta):
        ident = store.add(b"jpeg", meta)
        return call("/api/resume", {"id": ident})

    call.resume, call.store = resume, store
    yield call
    server.shutdown()
    server.server_close()
    store.db.close()


@pytest.fixture
def work(tmp_path):
    folder = tmp_path / "work"
    folder.mkdir()
    return folder


def make(folder, name, content="made up"):
    path = folder / name
    path.write_text(content)
    return str(path)


def office(folder, name, *members):
    path = folder / name
    with zipfile.ZipFile(path, "w") as archive:
        for member in ("content.xml", *members):
            archive.writestr(member, "made up")
    return str(path)


def test_recorded_moment_opens_files_and_folders_and_returns_tabs(app, work, launched):
    files = [make(work, n) for n in ("notes.txt", "Paper.PDF", "main.c")]
    files.append(office(work, "my report.docx"))
    (work / "project").mkdir()
    folder = str(work / "project")
    make(work, "project.exe")  # must not be what "project" launches
    urls = ["https://example.com/a?x=1&y=2", "http://example.org"]
    tabs = [{"url": u, "title": "t"} for u in urls]
    ident = app.store.add(b"jpeg", {"tabs": tabs, "files": files, "folders": [folder]})

    status, moment = app(f"/api/moment?id={ident}")
    assert status == 200
    assert moment["resume"] == {"urls": urls, "files": files, "folders": [folder]}
    assert launched["startfile"] == []  # looking opens nothing

    status, result = app("/api/resume", {"id": ident})
    assert status == 200
    assert result == {"opened": files + [folder], "urls": urls}
    assert launched["startfile"] == files + [folder + os.sep]


def test_programs_scripts_and_missing_paths_are_refused(app, work, launched):
    refused = [make(work, n) for n in REFUSED]
    refused += [str(work / "gone.txt"), str(work / "gone"), "calc", "cmd.exe",
                "https://example.com/x.txt", "file:///C:/Windows/win.ini",
                "ms-settings:display"]
    status, result = app.resume(files=refused, folders=refused)
    assert status == 200
    assert result["opened"] == []
    assert launched["startfile"] == []


def test_macro_and_disguised_documents_are_refused(app, work, launched):
    files = [office(work, "macro.docx", "word/vbaProject.bin"),
             office(work, "macro.odt", "Basic/script.xml"),
             make(work, "old.docx"),  # not a zip, so it may be an old macro file
             make(work, "script.txt", "#!/bin/sh\n")]
    assert app.resume(files=files)[1]["opened"] == []
    assert launched["startfile"] == []


@pytest.mark.parametrize("path", [
    r"\\server\share\notes.txt", "//server/share/notes.txt", r"\\server\share",
    r"\\?\UNC\server\share\notes.txt", r"\\.\C:\Windows\win.ini"])
def test_network_and_device_paths_are_refused(app, launched, path):
    assert app.resume(files=[path], folders=[path])[1]["opened"] == []
    assert launched["startfile"] == []


def test_only_web_tabs_are_returned(app, launched):
    bad = ["javascript:alert(1)", "file:///C:/x.txt", "data:text/html,x", "ms-settings:",
           "vbscript:x", "chrome://settings", r"\\server\share", "", None, 5, "http://["]
    tabs = [{"url": u} for u in bad] + [{}, {"url": "HTTPS://example.com"}]
    status, result = app.resume(tabs=tabs)
    assert (status, result["urls"]) == (200, ["HTTPS://example.com"])
    assert launched["startfile"] == []


def test_client_cannot_choose_what_opens(app, work, launched):
    recorded, injected = make(work, "mine.txt"), make(work, "theirs.txt")
    ident = app.store.add(b"jpeg", {"files": [recorded]})
    status, result = app("/api/resume", {
        "id": ident, "files": [injected], "folders": [str(work)],
        "urls": ["https://evil.example"], "path": injected})
    assert (status, result) == (200, {"opened": [recorded], "urls": []})
    assert launched["startfile"] == [recorded]


def test_refused_requests_open_nothing(app, work, launched):
    ident = app.store.add(b"jpeg", {"files": [make(work, "a.txt")]})
    assert app("/api/resume", {"id": ident}, token="wrong")[0] == 403
    assert app("/api/resume", {"id": ident}, token="")[0] == 403
    assert app("/api/resume", {"id": ident + 1})[0] == 404
    assert app("/api/resume", {"id": [ident]})[0] == 400
    assert app("/api/resume")[0] == 404  # GET cannot trigger it
    app.store.delete()
    assert app("/api/resume", {"id": ident})[0] == 404
    assert launched["startfile"] == []


def test_one_failing_file_does_not_stop_the_rest(app, work, launched, monkeypatch):
    first, second = make(work, "a.txt"), make(work, "b.txt")

    def startfile(path):
        if path == first:
            raise OSError("no application is associated")
        launched["startfile"].append(path)

    monkeypatch.setattr(os, "startfile", startfile)
    assert app.resume(files=[first, second])[1]["opened"] == [second]
    assert launched["startfile"] == [second]


# The recorder does not normally store values like these, so they need a damaged
# or unusual moment.

@pytest.mark.parametrize("path", ["", "."])
def test_blank_path_opens_nothing(app, launched, path):
    app.resume(folders=[path])
    assert launched["startfile"] == []


def test_relative_path_opens_nothing(app, work, launched, monkeypatch):
    make(work, "a.txt")
    monkeypatch.chdir(work)
    app.resume(files=["a.txt"])
    assert launched["startfile"] == []


def test_same_path_opens_once(app, work, launched):
    path = make(work, "a.txt")
    app.resume(files=[path, path])
    assert launched["startfile"] == [path]


@pytest.mark.parametrize("meta", [{"files": [None]}, {"files": None}, {"tabs": ["x"]}])
def test_malformed_entry_does_not_stop_the_rest(app, work, meta):
    good = make(work, "a.txt")
    meta = {"folders": [good], **meta}
    status, result = app.resume(**meta)
    assert (status, result.get("opened")) == (200, [good])
