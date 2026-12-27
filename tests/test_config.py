import json

import pytest

from rewind import config


def write(folder, content):
    text = content if isinstance(content, str) else json.dumps(content)
    (folder / "config.json").write_text(text, encoding="utf-8")


def test_data_dir_follows_rewind_home(tmp_path, monkeypatch):
    monkeypatch.setenv("REWIND_HOME", str(tmp_path))
    assert config.data_dir() == tmp_path


def test_first_run_writes_defaults(tmp_path):
    folder = tmp_path / "new"
    assert config.load(folder) == config.DEFAULTS
    assert json.loads((folder / "config.json").read_text()) == config.DEFAULTS
    assert [p.name for p in folder.iterdir()] == ["config.json"]


def test_partial_file_keeps_default_exclusions(tmp_path):
    write(tmp_path, {"interval": 2.5})
    cfg = config.load(tmp_path)
    assert cfg["interval"] == 2.5
    assert cfg["exclude"] == config.DEFAULTS["exclude"]
    cfg["exclude"].append("changed")
    assert "changed" not in config.DEFAULTS["exclude"]


def test_user_exclusions_and_bom(tmp_path):
    (tmp_path / "config.json").write_text('{"exclude": ["diary"]}', encoding="utf-8-sig")
    assert config.load(tmp_path)["exclude"] == ["diary"]


def test_blank_entries_are_dropped(tmp_path):
    write(tmp_path, {"exclude": ["", "  ", "diary"]})
    assert config.load(tmp_path)["exclude"] == ["diary"]


@pytest.mark.parametrize("content", [
    "",
    '{"exclude": ["diary"],}',
    "[]",
    "null",
    "[" * 100000,
    {"exclude": "diary"},
    {"exclude": None},
    {"exclude": {"diary": True}},
    {"exclude": ["diary", 5]},
    {"Exclude": ["diary"]},
    {"excluded": ["diary"]},
    '{"exclude": ["diary"], "exclude": []}',
    {"interval": "4"},
    {"interval": 0},
    {"interval": True},
    '{"interval": NaN}',
    '{"interval": Infinity}',
    {"retention_days": 0},
    {"retention_days": -1},
    {"retention_days": None},
    {"port": 80.5},
    {"port": "8737"},
    {"port": 70000},
])
def test_bad_file_stops_and_is_left_alone(tmp_path, content):
    write(tmp_path, content)
    before = (tmp_path / "config.json").read_bytes()
    with pytest.raises(config.ConfigError, match="config.json"):
        config.load(tmp_path)
    assert (tmp_path / "config.json").read_bytes() == before


def test_wrong_encoding_stops(tmp_path):
    (tmp_path / "config.json").write_text('{"exclude": ["diary"]}', encoding="utf-16")
    with pytest.raises(config.ConfigError):
        config.load(tmp_path)


def test_unreadable_file_stops(tmp_path):
    (tmp_path / "config.json").mkdir()
    with pytest.raises(config.ConfigError):
        config.load(tmp_path)


@pytest.mark.parametrize("title", [
    "Bitwarden", "LastPass - Vault", "Windows Security", "Google Authenticator",
    "New Private Tab - Brave", "Page - [InPrivate] - Microsoft\u200b Edge",
    "Mozilla Firefox Private Browsing", "Tor Browser", "My BANK", "PayPal: Summary",
])
def test_default_exclusions(title):
    assert config.excluded(config.DEFAULTS, title)


@pytest.mark.parametrize("title", [
    "main.py - Editor", "Private repository - GitHub", "Bookkeeper notes",
])
def test_ordinary_windows_are_allowed(title):
    assert not config.excluded(config.DEFAULTS, title)


def test_matching_ignores_case_and_hidden_characters():
    cfg = {"exclude": ["Microsoft Edge"]}
    assert config.excluded(cfg, "page - MICROSOFT\u200b\u00a0EDGE")
    assert not config.excluded(cfg, None, "")
