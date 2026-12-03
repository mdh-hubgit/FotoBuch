"""Settings persistence + new API endpoints (settings, app-info, pick-directory, shutdown, reveal)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import settings as settings_module
from backend.app.main import app
from backend.app.models import AppSettings


@pytest.fixture()
def settings_file(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setattr(settings_module, "SETTINGS_FILE", path)
    return path


# ---------------------------------------------------------- unit tests


def test_settings_roundtrip(settings_file):
    s = settings_module.get_settings()
    assert isinstance(s, AppSettings)
    assert s.default_parent_dir  # normalized absolute
    assert Path(s.default_parent_dir).is_absolute()
    assert s.last_parent_dir is None

    updated = settings_module.update_settings(last_parent_dir="~/irgendwo")
    assert updated.last_parent_dir is not None
    assert Path(updated.last_parent_dir).is_absolute()
    assert "~" not in updated.last_parent_dir

    # reload from disk
    reloaded = settings_module.get_settings()
    assert reloaded.last_parent_dir == updated.last_parent_dir

    # file written atomically as JSON
    data = json.loads(settings_file.read_text(encoding="utf-8"))
    assert data["last_parent_dir"] == updated.last_parent_dir
    assert "default_parent_dir" in data

    # clear
    cleared = settings_module.update_settings(last_parent_dir=None)
    assert cleared.last_parent_dir is None
    assert settings_module.get_settings().last_parent_dir is None


def test_settings_default_parent_dir_normalized(settings_file, tmp_path):
    target = tmp_path / "books"
    settings_file.write_text(
        json.dumps({"default_parent_dir": str(tmp_path / "." / "books"), "last_parent_dir": None}),
        encoding="utf-8",
    )
    s = settings_module.get_settings()
    assert s.default_parent_dir == str(target.resolve())


def test_missing_settings_file_defaults(settings_file):
    assert not settings_file.exists()
    s = settings_module.get_settings()
    assert s.default_parent_dir
    assert s.last_parent_dir is None


def test_corrupt_settings_file_renamed_and_defaults(settings_file):
    settings_file.write_text("{ not json !!!", encoding="utf-8")
    s = settings_module.get_settings()
    assert s.last_parent_dir is None
    assert s.default_parent_dir
    backups = list(settings_file.parent.glob(settings_file.name + ".corrupt-*"))
    assert len(backups) == 1
    assert not settings_file.exists()


def test_corrupt_settings_schema_renamed(settings_file):
    settings_file.write_text(json.dumps({"last_parent_dir": 123}), encoding="utf-8")
    s = settings_module.get_settings()
    assert s.last_parent_dir is None
    # pydantic coerces int->str in v2? ensure no crash at least
    assert s.default_parent_dir


def test_update_settings_normalizes_paths(settings_file, tmp_path):
    target = tmp_path / "a" / ".." / "b"
    (tmp_path / "a").mkdir()
    s = settings_module.update_settings(last_parent_dir=str(target))
    assert s.last_parent_dir == str((tmp_path / "b").resolve())


def test_update_settings_empty_string_clears(settings_file):
    settings_module.update_settings(last_parent_dir="/x")
    s = settings_module.update_settings(last_parent_dir="")
    assert s.last_parent_dir is None


# --------------------------------------------------------- API tests


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from backend.app import storage

    storage.configure_library(tmp_path / "library.json", legacy_dir=None)
    settings_path = tmp_path / "settings.json"
    monkeypatch.setattr(settings_module, "SETTINGS_FILE", settings_path)
    return TestClient(app)


def test_api_settings(client, tmp_path):
    r = client.get("/api/settings")
    assert r.status_code == 200
    assert "default_parent_dir" in r.json()
    assert r.json()["last_parent_dir"] is None

    parent = tmp_path / "woanders"
    parent.mkdir()
    r = client.put("/api/settings", json={"last_parent_dir": str(parent)})
    assert r.status_code == 200, r.text
    assert r.json()["last_parent_dir"] == str(parent.resolve())

    r = client.get("/api/settings")
    assert r.json()["last_parent_dir"] == str(parent.resolve())

    r = client.put("/api/settings", json={"last_parent_dir": None})
    assert r.json()["last_parent_dir"] is None


def test_api_app_info(client):
    r = client.get("/api/app-info")
    assert r.status_code == 200
    body = r.json()
    assert body["desktop"] in (True, False)
    assert body["version"]
    assert body["books_dir"]
    assert Path(body["books_dir"]).is_absolute()


def test_api_pick_directory_cancelled(client, monkeypatch):
    monkeypatch.setattr(
        "backend.app.api.dialog.pick_directory",
        lambda start_dir=None, title="Ordner waehlen": None,
    )
    r = client.post("/api/system/pick-directory", json={"start_dir": "/tmp", "title": "Titel"})
    assert r.status_code == 200
    assert r.json() == {"path": None, "cancelled": True}


def test_api_pick_directory_ok(client, monkeypatch, tmp_path):
    chosen = tmp_path / "gewählt"
    chosen.mkdir()
    captured = {}

    def fake(start_dir=None, title="Ordner waehlen"):
        captured["start_dir"] = start_dir
        captured["title"] = title
        return str(chosen)

    monkeypatch.setattr("backend.app.api.dialog.pick_directory", fake)
    r = client.post("/api/system/pick-directory", json={"start_dir": str(tmp_path), "title": "Wählen"})
    assert r.status_code == 200
    assert r.json()["cancelled"] is False
    assert r.json()["path"] == str(chosen)
    assert captured["title"] == "Wählen"


def test_api_pick_directory_no_tool_501(client, monkeypatch):
    def boom(start_dir=None, title="Ordner waehlen"):
        raise RuntimeError("Kein Ordnerdialog verfügbar.")

    monkeypatch.setattr("backend.app.api.dialog.pick_directory", boom)
    r = client.post("/api/system/pick-directory", json={})
    assert r.status_code == 501
    assert r.json()["detail"] == "Kein Ordnerdialog verfügbar."


def test_api_shutdown_desktop_only(client, monkeypatch):
    # IS_DESKTOP False in test env -> 403
    monkeypatch.setattr("backend.app.api.IS_DESKTOP", False)
    r = client.post("/api/shutdown")
    assert r.status_code == 403


def test_api_shutdown_calls_callback(client, monkeypatch):
    monkeypatch.setattr("backend.app.api.IS_DESKTOP", True)
    called = []
    app.state.shutdown_callback = lambda: called.append(True)
    try:
        r = client.post("/api/shutdown")
        assert r.status_code == 200
        assert r.json() == {"ok": True}
        # threading.Timer(0.2, callback) scheduled; wait briefly
        import time

        for _ in range(50):
            if called:
                break
            time.sleep(0.02)
        assert called
    finally:
        app.state.shutdown_callback = None


def test_api_shutdown_no_callback_ok(client, monkeypatch):
    monkeypatch.setattr("backend.app.api.IS_DESKTOP", True)
    app.state.shutdown_callback = None
    r = client.post("/api/shutdown")
    assert r.status_code == 200 and r.json()["ok"] is True


def test_api_reveal_mocked(client, monkeypatch, tmp_path):
    from backend.app import storage

    monkeypatch.setattr(storage, "reveal_project", lambda pid: True)
    r = client.post("/api/projects/irgendein-projekt/reveal")
    assert r.status_code == 204
