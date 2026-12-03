"""API-level tests for the library-refactor endpoints (tmp paths only)."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import settings as settings_module
from backend.app import storage
from backend.app.main import app

PRESET_ID = "cewe-fotobuch-xl-30x30-hardcover"


@pytest.fixture()
def env(tmp_path, monkeypatch):
    storage.configure_library(tmp_path / "library.json", legacy_dir=None)
    settings_file = tmp_path / "settings.json"
    books_dir = tmp_path / "books"
    settings_file.write_text(
        json.dumps({"default_parent_dir": str(books_dir), "last_parent_dir": None}),
        encoding="utf-8",
    )
    monkeypatch.setattr(settings_module, "SETTINGS_FILE", settings_file)
    return tmp_path


@pytest.fixture()
def client(env) -> TestClient:
    return TestClient(app)


def _create(client, tmp_path, title="Test", **extra):
    parent = tmp_path / "bilder"
    parent.mkdir(exist_ok=True)
    r = client.post(
        "/api/projects",
        json={"title": title, "preset_id": PRESET_ID, "page_count": 26,
              "parent_dir": str(parent), **extra},
    )
    assert r.status_code in (200, 201), r.text
    return r.json()


def test_create_with_parent_dir_and_folder_name(client, env):
    parent = env / "bilder"
    parent.mkdir()
    r = client.post(
        "/api/projects",
        json={"title": "X", "preset_id": PRESET_ID, "page_count": 26,
              "parent_dir": str(parent), "folder_name": "Mein Ordner"},
    )
    assert r.status_code in (200, 201), r.text
    pid = r.json()["id"]
    folder = storage.project_dir(pid)
    assert folder == (parent / "Mein Ordner").resolve()
    assert (folder / "photos").is_dir()
    assert (folder / "thumbnails").is_dir()
    assert (folder / "exports").is_dir()


def test_create_unknown_parent_400(client, env):
    r = client.post(
        "/api/projects",
        json={"title": "X", "preset_id": PRESET_ID, "page_count": 26,
              "parent_dir": str(env / "nope")},
    )
    assert r.status_code == 400


def test_delete_unregister_only_default(client, env):
    project = _create(client, env)
    pid = project["id"]
    folder = storage.project_dir(pid)
    r = client.delete(f"/api/projects/{pid}")
    assert r.status_code == 204
    assert folder.is_dir()  # files stay
    assert client.get(f"/api/projects/{pid}").status_code == 404
    # listed no more
    assert all(s["id"] != pid for s in client.get("/api/projects").json())
    # hmm: project not registered -> 404 on get


def test_delete_files_true_uses_trash(client, env, monkeypatch):
    project = _create(client, env)
    pid = project["id"]
    folder = storage.project_dir(pid)

    class FakeResult:
        returncode = 0
        stderr = ""
        stdout = ""

    monkeypatch.setattr(storage.shutil, "which", lambda name: "/usr/bin/gio" if name == "gio" else None)
    monkeypatch.setattr(storage.subprocess, "run", lambda cmd, **k: (shutil.rmtree(cmd[-1]) or FakeResult()))
    r = client.delete(f"/api/projects/{pid}?files=true")
    assert r.status_code == 204
    assert not folder.exists()


def test_delete_files_true_gio_failure_400(client, env, monkeypatch):
    project = _create(client, env)
    pid = project["id"]

    class FakeResult:
        returncode = 1
        stderr = "no"
        stdout = ""

    monkeypatch.setattr(storage.shutil, "which", lambda name: "/usr/bin/gio")
    monkeypatch.setattr(storage.subprocess, "run", lambda *a, **k: FakeResult())
    r = client.delete(f"/api/projects/{pid}?files=true")
    assert r.status_code == 400


def test_delete_unknown_404(client):
    assert client.delete("/api/projects/gibt-es-nicht-xxxxxx").status_code == 404


def test_reveal_204(client, env, monkeypatch):
    project = _create(client, env)
    pid = project["id"]
    calls = []
    popen_kwargs = {}
    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/.mount_Fotobu123/usr/lib")
    monkeypatch.setattr(storage.shutil, "which", lambda name: "/usr/bin/xdg-open" if name == "xdg-open" else None)

    def fake_popen(cmd, **kwargs):
        calls.append(cmd)
        popen_kwargs.update(kwargs)
        return _Popen()

    monkeypatch.setattr(storage.subprocess, "Popen", fake_popen)
    r = client.post(f"/api/projects/{pid}/reveal")
    assert r.status_code == 204
    assert calls and calls[0][0] == "/usr/bin/xdg-open"
    assert calls[0][1] == str(storage.project_dir(pid))
    assert "LD_LIBRARY_PATH" not in popen_kwargs["env"]


def test_reveal_missing_folder_opens_parent(client, env, monkeypatch):
    project = _create(client, env)
    pid = project["id"]
    folder = storage.project_dir(pid)
    parent = folder.parent
    shutil.rmtree(folder)
    calls = []
    monkeypatch.setattr(storage.shutil, "which", lambda name: "/usr/bin/xdg-open" if name == "xdg-open" else None)
    monkeypatch.setattr(storage.subprocess, "Popen", lambda cmd, **k: calls.append(cmd) or _Popen())
    r = client.post(f"/api/projects/{pid}/reveal")
    assert r.status_code == 204
    assert calls[0][1] == str(parent)


def test_reveal_unknown_404(client):
    assert client.post("/api/projects/gibt-es-nicht-xxxxxx/reveal").status_code == 404


class _Popen:
    pass


def test_list_projects_missing_entry(client, env):
    project = _create(client, env)
    pid = project["id"]
    shutil.rmtree(storage.project_dir(pid))
    summaries = client.get("/api/projects").json()
    entry = next(s for s in summaries if s["id"] == pid)
    assert entry["missing"] is True
    assert entry["cover_thumb_url"] is None
    assert entry["path"]
    assert entry["location"]
