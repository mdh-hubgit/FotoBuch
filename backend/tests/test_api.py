"""HTTP API tests for Fotobuch Studio."""
from __future__ import annotations

import io
import shutil
import time
import zipfile
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.app.main import app
from backend.app import settings as settings_module
from backend.app import storage

PRESET_ID = "cewe-fotobuch-21x21-hardcover"


def _jpeg_bytes(width: int = 320, height: int = 240) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (200, 80, 40)).save(buffer, "JPEG", quality=90)
    return buffer.getvalue()


def _unique_title() -> str:
    return f"Test API {uuid4().hex[:8]}"


@pytest.fixture()
def tmp_env(tmp_path, monkeypatch):
    """Isolated library + settings + tmp book dirs (never real ~/Fotobuecher)."""
    library_file = tmp_path / "library.json"
    storage.configure_library(library_file, legacy_dir=None)

    settings_file = tmp_path / "settings.json"
    books_dir = tmp_path / "books"
    settings_file.write_text(
        '{"default_parent_dir": ' + _json_str(str(books_dir)) + ', "last_parent_dir": null}',
        encoding="utf-8",
    )
    monkeypatch.setattr(settings_module, "SETTINGS_FILE", settings_file)

    parents = tmp_path / "parents"
    parents.mkdir()
    return {"tmp_path": tmp_path, "books_dir": books_dir, "parents": parents}


def _json_str(value: str) -> str:
    import json

    return json.dumps(value)


@pytest.fixture()
def client(tmp_env) -> TestClient:
    return TestClient(app)


@pytest.fixture()
def created_projects() -> list[str]:
    project_ids: list[str] = []
    yield project_ids


def _create_project(
    client: TestClient,
    created_projects: list[str],
    title: str | None = None,
    page_count: int = 26,
) -> dict:
    response = client.post(
        "/api/projects",
        json={"title": title or _unique_title(), "preset_id": PRESET_ID, "page_count": page_count},
    )
    assert response.status_code == 201, response.text
    project = response.json()
    created_projects.append(project["id"])
    return project


def test_health(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_presets(client: TestClient) -> None:
    response = client.get("/api/presets")
    assert response.status_code == 200
    presets = response.json()
    assert any(p["id"] == PRESET_ID for p in presets)
    assert any(
        p["id"] == "cewe-fotobuch-xl-30x30-hardcover" and p["legacy"] is True
        for p in presets
    )

    single = client.get(f"/api/presets/{PRESET_ID}")
    assert single.status_code == 200
    assert single.json()["id"] == PRESET_ID
    assert single.json()["min_pages"] == 26
    assert single.json()["trim_mm"] == [210.0, 210.0]

    missing = client.get("/api/presets/does-not-exist")
    assert missing.status_code == 404


def test_layouts(client: TestClient) -> None:
    response = client.get(f"/api/layouts?preset_id={PRESET_ID}")
    assert response.status_code == 200
    payload = response.json()
    page_ids = {layout["id"] for layout in payload["page"]}
    spread_ids = {layout["id"] for layout in payload["spread"]}
    assert {
        "blank", "single", "duo", "quad", "duo_square", "duo_43", "duo_169"
    } <= page_ids
    assert {"hero", "background"} <= spread_ids

    single = next(layout for layout in payload["page"] if layout["id"] == "single")
    assert single["slots"] == [[10.0, 10.0, 200.0, 200.0]]
    hero = next(layout for layout in payload["spread"] if layout["id"] == "hero")
    assert hero["slots"] == [[-3.0, -3.0, 423.0, 213.0]]

    legacy = client.get("/api/layouts?preset_id=cewe-fotobuch-xl-30x30-hardcover")
    assert legacy.status_code == 200
    legacy_single = next(
        layout for layout in legacy.json()["page"] if layout["id"] == "single"
    )
    assert legacy_single["slots"] == [[10.0, 10.0, 290.0, 290.0]]


def test_project_crud(client: TestClient, created_projects: list[str]) -> None:
    title = _unique_title()
    project = _create_project(client, created_projects, title=title)
    project_id = project["id"]
    assert project["title"] == title
    assert project["page_count"] == 26

    listed = client.get("/api/projects")
    assert listed.status_code == 200
    summaries = listed.json()
    assert any(item["id"] == project_id and item["title"] == title for item in summaries)

    loaded = client.get(f"/api/projects/{project_id}")
    assert loaded.status_code == 200
    assert loaded.json()["id"] == project_id

    body = loaded.json()
    body["title"] = f"{title} geändert"
    body["cover"]["title"] = "Neuer Cover-Titel"
    updated = client.put(f"/api/projects/{project_id}", json=body)
    assert updated.status_code == 200, updated.text
    assert updated.json()["title"] == f"{title} geändert"
    assert updated.json()["cover"]["title"] == "Neuer Cover-Titel"
    assert updated.json()["created_at"] == project["created_at"]

    deleted = client.delete(f"/api/projects/{project_id}")
    assert deleted.status_code == 204

    gone = client.get(f"/api/projects/{project_id}")
    assert gone.status_code == 404

    created_projects.remove(project_id)


def test_project_not_found(client: TestClient) -> None:
    assert client.get("/api/projects/gibt-es-nicht").status_code == 404
    assert client.delete("/api/projects/gibt-es-nicht").status_code == 404


def test_invalid_page_count(client: TestClient, created_projects: list[str]) -> None:
    response = client.post(
        "/api/projects",
        json={"title": _unique_title(), "preset_id": PRESET_ID, "page_count": 27},
    )
    assert response.status_code == 400

    unknown_preset = client.post(
        "/api/projects",
        json={"title": _unique_title(), "preset_id": "unbekannt", "page_count": 26},
    )
    assert unknown_preset.status_code == 400


def test_photo_upload_and_thumbnail(
    client: TestClient, created_projects: list[str]
) -> None:
    project = _create_project(client, created_projects)
    project_id = project["id"]
    data = _jpeg_bytes()

    upload = client.post(
        f"/api/projects/{project_id}/photos",
        files={"file": ("urlaub.jpg", data, "image/jpeg")},
    )
    assert upload.status_code == 201, upload.text
    photo = upload.json()
    assert photo["width"] == 320
    assert photo["height"] == 240
    assert photo["original_name"] == "urlaub.jpg"

    duplicate = client.post(
        f"/api/projects/{project_id}/photos",
        files={"file": ("urlaub-kopie.jpg", data, "image/jpeg")},
    )
    assert duplicate.status_code == 201
    assert duplicate.json()["id"] == photo["id"]

    photos = client.get(f"/api/projects/{project_id}/photos")
    assert photos.status_code == 200
    assert [p["id"] for p in photos.json()] == [photo["id"]]

    thumbnail = client.get(f"/api/projects/{project_id}/photos/{photo['id']}/thumbnail")
    assert thumbnail.status_code == 200
    assert thumbnail.headers["content-type"].startswith("image/jpeg")
    assert len(thumbnail.content) > 0

    original = client.get(f"/api/projects/{project_id}/photos/{photo['id']}/file")
    assert original.status_code == 200
    assert original.content == data

    missing = client.get(f"/api/projects/{project_id}/photos/doesnotexist/thumbnail")
    assert missing.status_code == 404


def test_add_pages(client: TestClient, created_projects: list[str]) -> None:
    project = _create_project(client, created_projects)
    project_id = project["id"]
    spread_count = len(project["spreads"])

    response = client.post(f"/api/projects/{project_id}/pages", json={"count": 4})
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["page_count"] == 30
    assert len(updated["spreads"]) == spread_count + 2

    invalid = client.post(f"/api/projects/{project_id}/pages", json={"count": 3})
    assert invalid.status_code == 400


def test_insert_and_delete_pages(
    client: TestClient, created_projects: list[str]
) -> None:
    project = _create_project(client, created_projects)
    project_id = project["id"]
    spread_count = len(project["spreads"])

    response = client.post(
        f"/api/projects/{project_id}/pages/insert",
        json={"count": 4, "after_spread": 2},
    )
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["page_count"] == 30
    assert len(updated["spreads"]) == spread_count + 2
    assert [s["id"] for s in updated["spreads"]] == [
        f"s{index:03d}" for index in range(len(updated["spreads"]))
    ]

    invalid = client.post(
        f"/api/projects/{project_id}/pages/insert",
        json={"count": 4, "after_spread": 99},
    )
    assert invalid.status_code == 400

    deleted = client.post(
        f"/api/projects/{project_id}/pages/delete",
        json={"count": 4, "start_spread": 3},
    )
    assert deleted.status_code == 200, deleted.text
    restored = deleted.json()
    assert restored["page_count"] == 26
    assert len(restored["spreads"]) == spread_count

    too_small = client.post(
        f"/api/projects/{project_id}/pages/delete",
        json={"count": 4, "start_spread": 1},
    )
    assert too_small.status_code == 400

    bad_step = client.post(
        f"/api/projects/{project_id}/pages/delete",
        json={"count": 2, "start_spread": 1},
    )
    assert bad_step.status_code == 400


def test_preview_renders_png(
    client: TestClient, created_projects: list[str]
) -> None:
    project = _create_project(client, created_projects)
    response = client.get(f"/api/projects/{project['id']}/preview/0?width=800")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content[:8] == b"\x89PNG\r\n\x1a\n"

    out_of_range = client.get(f"/api/projects/{project['id']}/preview/999")
    assert out_of_range.status_code == 404


def test_export_endpoints_work(
    client: TestClient, created_projects: list[str]
) -> None:
    project = _create_project(client, created_projects)
    project_id = project["id"]

    assert client.post(f"/api/projects/{project_id}/preflight").status_code == 200

    started = client.post(f"/api/projects/{project_id}/export")
    assert started.status_code == 200
    job_id = started.json()["job_id"]
    assert job_id

    fake_job = "job-does-not-exist"
    assert client.get(f"/api/projects/{project_id}/export/{fake_job}").status_code == 404
    assert (
        client.get(f"/api/projects/{project_id}/export/{fake_job}/download").status_code
        == 404
    )

    job = {}
    deadline = time.time() + 60
    while time.time() < deadline:
        job = client.get(f"/api/projects/{project_id}/export/{job_id}").json()
        if job["status"] in ("done", "error"):
            break
        time.sleep(0.1)
    assert job["status"] == "done", job

    download = client.get(f"/api/projects/{project_id}/export/{job_id}/download")
    assert download.status_code == 200
    assert download.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
        assert set(archive.namelist()) == {"inside.pdf", "cover.pdf", "preflight.json"}
        assert archive.read("inside.pdf").startswith(b"%PDF-1.3")
        assert archive.read("cover.pdf").startswith(b"%PDF-1.3")


def test_flipbook_export_endpoint(
    client: TestClient, created_projects: list[str], monkeypatch
) -> None:
    from backend.app import flipbook

    monkeypatch.setattr(flipbook, "PAGE_WIDTH_PX", 600)
    project = _create_project(client, created_projects)
    project_id = project["id"]

    started = client.post(f"/api/projects/{project_id}/export?kind=flipbook")
    assert started.status_code == 200, started.text
    job_id = started.json()["job_id"]

    job = {}
    deadline = time.time() + 60
    while time.time() < deadline:
        job = client.get(f"/api/projects/{project_id}/export/{job_id}").json()
        if job["status"] in ("done", "error"):
            break
        time.sleep(0.1)
    assert job["status"] == "done", job

    download = client.get(f"/api/projects/{project_id}/export/{job_id}/download")
    assert download.status_code == 200
    assert download.headers["content-type"] == "application/zip"
    assert download.headers["content-disposition"].endswith('-flipbook.zip"')
    with zipfile.ZipFile(io.BytesIO(download.content)) as archive:
        names = set(archive.namelist())
        assert {"index.html", "book.js", "pages/cover-front.webp"} <= names


def test_export_is_blocked_by_preflight_errors(
    client: TestClient, created_projects: list[str]
) -> None:
    project = _create_project(client, created_projects)
    project_id = project["id"]
    project["spreads"][0]["slots"][0]["photo_id"] = "missing-photo"
    saved = client.put(f"/api/projects/{project_id}", json=project)
    assert saved.status_code == 200, saved.text

    report = client.post(f"/api/projects/{project_id}/preflight")
    assert report.status_code == 200
    assert report.json()["ok"] is False

    blocked = client.post(f"/api/projects/{project_id}/export")
    assert blocked.status_code == 400
    assert "Preflight" in blocked.json()["detail"]


def test_save_rejects_more_than_five_free_slots_per_page(client, created_projects) -> None:
    project = _create_project(client, created_projects)
    body = dict(project)
    spread = dict(body["spreads"][1])  # pages 2 (left) / 3 (right), page width 210 mm
    free = [
        {
            "id": f"free{i}",
            "rect": [220.0, 10.0 + i * 20, 280.0, 25.0 + i * 20],
            "photo_id": None,
            "zoom": 1.0,
            "focus_x": 0.5,
            "focus_y": 0.5,
            "role": "free",
            "fit": "cover",
        }
        for i in range(5)
    ]
    spread["slots"] = list(spread["slots"]) + free
    body["spreads"] = list(body["spreads"])
    body["spreads"][1] = spread

    ok = client.put(f"/api/projects/{project['id']}", json=body)
    assert ok.status_code == 200, ok.text

    spread["slots"] = list(spread["slots"]) + [{**free[0], "id": "free6", "rect": [220.0, 150.0, 280.0, 165.0]}]
    body["spreads"][1] = spread
    rejected = client.put(f"/api/projects/{project['id']}", json=body)
    assert rejected.status_code == 400
    assert "freie Bildfelder" in rejected.text
