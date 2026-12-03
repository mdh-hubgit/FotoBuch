"""Tests for the central library index + storage refactor."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from backend.app import storage
from backend.app.library import Library
from backend.app.models import Project

PRESET_ID = "cewe-fotobuch-xl-30x30-hardcover"


@pytest.fixture()
def env(tmp_path, monkeypatch):
    library_file = tmp_path / "library.json"
    storage.configure_library(library_file, legacy_dir=None)

    from backend.app import settings as settings_module

    settings_file = tmp_path / "settings.json"
    books_dir = tmp_path / "books"
    settings_file.write_text(
        json.dumps({"default_parent_dir": str(books_dir), "last_parent_dir": None}),
        encoding="utf-8",
    )
    monkeypatch.setattr(settings_module, "SETTINGS_FILE", settings_file)
    return {"tmp_path": tmp_path, "library_file": library_file, "books_dir": books_dir}


# ------------------------------------------------------- safe folder name


@pytest.mark.parametrize(
    "title,expected",
    [
        ("Sommerurlaub", "Sommerurlaub"),
        ("Sommer 2026", "Sommer 2026"),
        ("Über den Wolken", "Ueber den Wolken"),
        ("Äpfel und Öl", "Aepfel und Oel"),
        ("Straße", "Strasse"),
        ("Grüße aus Köln", "Gruesse aus Koeln"),
        ("schöner/Ort", "schoenerOrt"),
        ("a\\b", "ab"),
        ("..Fotobuch..", "Fotobuch"),
        ("  . punkte.  ", "punkte"),
        ("Mehrere   Leerzeichen", "Mehrere   Leerzeichen"),
        ("", "Fotobuch"),
        ("   ", "Fotobuch"),
        ("...", "Fotobuch"),
        ("/", "Fotobuch"),
        ("\\", "Fotobuch"),
    ],
)
def test_safe_folder_name(title, expected):
    assert storage.safe_folder_name(title) == expected


def test_safe_folder_name_no_umlauts():
    name = storage.safe_folder_name("Fotobuch mit äöüÄÖÜß im Namen")
    assert name == "Fotobuch mit aeoeueAeOeUess im Namen"
    for bad in ("ä", "ö", "ü", "Ä", "Ö", "Ü", "ß"):
        assert bad not in name


def test_safe_folder_name_max_80_chars():
    name = storage.safe_folder_name("x" * 200)
    assert len(name) == 80
    name2 = storage.safe_folder_name("a" * 79 + " " + "b" * 50)
    assert len(name2) <= 80


def test_safe_folder_name_removes_control_chars_and_nul():
    name = storage.safe_folder_name("a\x00b\x1fcd\x07e")
    assert name == "abcde"
    assert "\x00" not in name


def test_safe_folder_name_custom_fallback():
    assert storage.safe_folder_name("   ", fallback="X") == "X"
    assert storage.safe_folder_name(None, fallback="X") == "X"


def test_folder_name_from_title_transliteration_on_disk(env):
    parent = env["tmp_path"] / "bilder"
    parent.mkdir()
    project = storage.create_project(
        "Über das Meer ÄÖÜß", PRESET_ID, 26, parent_dir=str(parent)
    )
    folder = storage.project_dir(project.id)
    assert folder.parent == parent.resolve()
    assert folder.name == "Ueber das Meer AeOeUess"
    for bad in ("ä", "ö", "ü", "Ä", "Ö", "Ü", "ß"):
        assert bad not in folder.name


def test_explicit_folder_name(env):
    parent = env["tmp_path"] / "bilder"
    parent.mkdir()
    project = storage.create_project(
        "Egal", PRESET_ID, 26, parent_dir=str(parent), folder_name="Mein Ordner"
    )
    assert storage.project_dir(project.id).name == "Mein Ordner"


# ------------------------------------------------------- custom parent


def test_create_in_custom_parent(env):
    parent = env["tmp_path"] / "next-to-photos"
    parent.mkdir()
    project = storage.create_project(
        "Urlaub", PRESET_ID, 26, parent_dir=str(parent)
    )
    folder = storage.project_dir(project.id)
    assert folder.parent == parent.resolve()
    assert (folder / "project.json").is_file()
    assert (folder / "photos.json").is_file()
    assert (folder / "photos").is_dir()
    assert (folder / "thumbnails").is_dir()
    assert (folder / "exports").is_dir()
    # registered
    entry = storage.library().get(project.id)
    assert entry is not None
    assert Path(entry.path) == folder
    assert entry.title == "Urlaub"


def test_create_requires_explicit_parent_to_exist(env):
    missing = env["tmp_path"] / "nope"
    with pytest.raises(ValueError):
        storage.create_project("X", PRESET_ID, 26, parent_dir=str(missing))


def test_default_books_dir_created_if_missing(env):
    books = env["books_dir"]
    assert not books.exists()
    project = storage.create_project("Standard", PRESET_ID, 26)  # no parent_dir
    assert books.is_dir()
    assert storage.project_dir(project.id).parent == books.resolve()


def test_last_parent_dir_used(env, monkeypatch):
    from backend.app import settings as settings_module

    parent = env["tmp_path"] / "letzter"
    parent.mkdir()
    settings_module.update_settings(last_parent_dir=str(parent))
    project = storage.create_project("X", PRESET_ID, 26)
    assert storage.project_dir(project.id).parent == parent.resolve()


def test_reject_final_inside_resource_root(env):
    from backend.app.config import RESOURCE_ROOT

    with pytest.raises(ValueError):
        storage.create_project(
            "Böse", PRESET_ID, 26, parent_dir=str(RESOURCE_ROOT), folder_name="boese"
        )


# ----------------------------------------------------------- collisions


def test_collision_with_existing_book_raises_project_exists(env):
    parent = env["tmp_path"] / "bilder"
    parent.mkdir()
    first = storage.create_project("Sommer", PRESET_ID, 26, parent_dir=str(parent))
    with pytest.raises(storage.ProjectExistsError) as excinfo:
        storage.create_project("Sommer", PRESET_ID, 26, parent_dir=str(parent))
    assert excinfo.value.existing_project_id == first.id


def test_collision_with_existing_book_api_409(env, monkeypatch):
    from fastapi.testclient import TestClient

    from backend.app.main import app

    from backend.app import settings as settings_module

    parent = env["tmp_path"] / "bilder"
    parent.mkdir()
    client = TestClient(app)
    r1 = client.post(
        "/api/projects",
        json={"title": "Sommer", "preset_id": PRESET_ID, "page_count": 26,
              "parent_dir": str(parent)},
    )
    assert r1.status_code == 201, r1.text
    r2 = client.post(
        "/api/projects",
        json={"title": "Sommer", "preset_id": PRESET_ID, "page_count": 26,
              "parent_dir": str(parent)},
    )
    assert r2.status_code == 409, r2.text
    detail = r2.json()["detail"]
    assert detail["existing_project_id"] == r1.json()["id"]
    assert detail["message"]


def test_non_empty_collision(env):
    parent = env["tmp_path"] / "bilder"
    target = parent / "Sommer"
    target.mkdir(parents=True)
    (target / "notiz.txt").write_text("hallo", encoding="utf-8")
    with pytest.raises(ValueError, match="nicht leer"):
        storage.create_project("Sommer", PRESET_ID, 26, parent_dir=str(parent))


def test_empty_existing_dir_allowed(env):
    parent = env["tmp_path"] / "bilder"
    target = parent / "Sommer"
    target.mkdir(parents=True)
    project = storage.create_project("Sommer", PRESET_ID, 26, parent_dir=str(parent))
    assert (target / "project.json").is_file()


def test_non_empty_with_invalid_project_json_is_collision(env):
    parent = env["tmp_path"] / "bilder"
    target = parent / "Sommer"
    target.mkdir(parents=True)
    (target / "project.json").write_text("{kaputt", encoding="utf-8")
    with pytest.raises(ValueError, match="nicht leer"):
        storage.create_project("Sommer", PRESET_ID, 26, parent_dir=str(parent))


def test_failed_creation_cleans_up_new_folder(env, monkeypatch):
    parent = env["tmp_path"] / "bilder"
    parent.mkdir()

    def boom(*args, **kwargs):
        raise RuntimeError("kaputt")

    monkeypatch.setattr(storage._library, "register", boom)
    with pytest.raises(RuntimeError):
        storage.create_project("Aufräumen", PRESET_ID, 26, parent_dir=str(parent))
    assert not (parent / "Aufräumen").exists()


def test_not_writable_parent_rejected(env, tmp_path, monkeypatch):
    parent = tmp_path / "readonly"
    parent.mkdir()
    (parent / "x").write_text("x", encoding="utf-8")
    parent.chmod(0o500)
    try:
        with pytest.raises(ValueError):
            storage.create_project("X", PRESET_ID, 26, parent_dir=str(parent))
    finally:
        parent.chmod(0o700)


# ------------------------------------------------------- list / missing


def test_missing_project_listed_with_cached_summary(env):
    parent = env["tmp_path"] / "bilder"
    parent.mkdir()
    project = storage.create_project("Weg", PRESET_ID, 26, parent_dir=str(parent))
    folder = storage.project_dir(project.id)
    title_before = project.title

    # remove folder
    shutil.rmtree(folder)

    summaries = storage.list_projects()
    assert len(summaries) == 1
    summary = summaries[0]
    assert summary.id == project.id
    assert summary.missing is True
    assert summary.cover_thumb_url is None
    assert summary.title == title_before
    assert summary.path == str(folder)
    assert summary.location == str(folder.parent)


def test_existing_project_fresh_summary_missing_false(env):
    parent = env["tmp_path"] / "bilder"
    parent.mkdir()
    project = storage.create_project("Da", PRESET_ID, 26, parent_dir=str(parent))
    summaries = storage.list_projects()
    assert summaries[0].missing is False
    assert summaries[0].path == str(storage.project_dir(project.id))
    assert summaries[0].location == str(storage.project_dir(project.id).parent)


def test_resolve_raises_if_entry_or_project_json_missing(env):
    parent = env["tmp_path"] / "bilder"
    parent.mkdir()
    project = storage.create_project("X", PRESET_ID, 26, parent_dir=str(parent))
    folder = storage.project_dir(project.id)
    (folder / "project.json").unlink()
    with pytest.raises(FileNotFoundError):
        storage.project_dir(project.id)
    # entry still listed as missing
    assert storage.list_projects()[0].missing is True
    with pytest.raises(FileNotFoundError):
        storage.library().resolve(project.id)
    with pytest.raises(FileNotFoundError):
        storage.library().resolve("gibt-es-nicht-xxxx")


def test_cached_metadata_updated_when_changed(env):
    parent = env["tmp_path"] / "bilder"
    parent.mkdir()
    project = storage.create_project("Alt", PRESET_ID, 26, parent_dir=str(parent))
    folder = storage.project_dir(project.id)
    # externally change project.json title
    data = json.loads((folder / "project.json").read_text(encoding="utf-8"))
    data["title"] = "Neuer Titel"
    (folder / "project.json").write_text(json.dumps(data), encoding="utf-8")

    summaries = storage.list_projects()
    assert summaries[0].title == "Neuer Titel"
    entry = storage.library().get(project.id)
    assert entry.title == "Neuer Titel"


def test_sort_by_updated_at_desc(env):
    parent = env["tmp_path"] / "bilder"
    parent.mkdir()
    p1 = storage.create_project("A", PRESET_ID, 26, parent_dir=str(parent))
    p2 = storage.create_project("B", PRESET_ID, 26, parent_dir=str(parent))
    summaries = storage.list_projects()
    assert [s.id for s in summaries] == [p2.id, p1.id]


# ------------------------------------------------------------- deletion


def test_delete_only_unregisters_by_default(env):
    parent = env["tmp_path"] / "bilder"
    parent.mkdir()
    project = storage.create_project("Bleib", PRESET_ID, 26, parent_dir=str(parent))
    folder = storage.project_dir(project.id)

    storage.delete_project(project.id)  # files=False

    assert folder.is_dir()
    assert (folder / "project.json").is_file()
    assert storage.library().get(project.id) is None
    assert storage.list_projects() == []
    assert parent.is_dir()  # parent not deleted


def test_delete_with_files_uses_gio_trash(env, monkeypatch):
    parent = env["tmp_path"] / "bilder"
    parent.mkdir()
    project = storage.create_project("Weg", PRESET_ID, 26, parent_dir=str(parent))
    folder = storage.project_dir(project.id)

    calls = []

    class FakeResult:
        returncode = 0
        stderr = ""
        stdout = ""

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        assert kwargs.get("shell") is False
        # simulate trashing by removing folder
        shutil.rmtree(cmd[-1])
        return FakeResult()

    monkeypatch.setattr(storage.shutil, "which", lambda name: "/usr/bin/gio" if name == "gio" else None)
    monkeypatch.setattr(storage.subprocess, "run", fake_run)

    storage.delete_project(project.id, files=True)

    assert len(calls) == 1
    assert calls[0][0] == "/usr/bin/gio"
    assert calls[0][1] == "trash"
    assert calls[0][2] == str(folder)
    assert storage.library().get(project.id) is None
    assert not folder.exists()


def test_delete_with_files_never_uses_rmtree(env, monkeypatch):
    parent = env["tmp_path"] / "bilder"
    parent.mkdir()
    project = storage.create_project("Weg", PRESET_ID, 26, parent_dir=str(parent))

    def boom_rmtree(*a, **k):
        raise AssertionError("shutil.rmtree must not be called for delete files=true")

    class FakeResult:
        returncode = 0
        stderr = ""
        stdout = ""

    monkeypatch.setattr(storage.shutil, "rmtree", boom_rmtree)
    monkeypatch.setattr(storage.shutil, "which", lambda name: "/usr/bin/gio")
    monkeypatch.setattr(storage.subprocess, "run", lambda *a, **k: FakeResult())
    storage.delete_project(project.id, files=True)


def test_delete_with_files_gio_missing_raises(env, monkeypatch):
    parent = env["tmp_path"] / "bilder"
    parent.mkdir()
    project = storage.create_project("Weg", PRESET_ID, 26, parent_dir=str(parent))
    monkeypatch.setattr(storage.shutil, "which", lambda name: None)
    with pytest.raises(ValueError):
        storage.delete_project(project.id, files=True)
    # still registered since trashing failed
    assert storage.library().get(project.id) is not None


def test_delete_with_files_gio_failure_raises(env, monkeypatch):
    parent = env["tmp_path"] / "bilder"
    parent.mkdir()
    project = storage.create_project("Weg", PRESET_ID, 26, parent_dir=str(parent))

    class FakeResult:
        returncode = 1
        stderr = "nope"
        stdout = ""

    monkeypatch.setattr(storage.shutil, "which", lambda name: "/usr/bin/gio")
    monkeypatch.setattr(storage.subprocess, "run", lambda *a, **k: FakeResult())
    with pytest.raises(ValueError):
        storage.delete_project(project.id, files=True)


def test_delete_with_files_verifies_matching_id(env, monkeypatch):
    parent = env["tmp_path"] / "bilder"
    parent.mkdir()
    project = storage.create_project("Weg", PRESET_ID, 26, parent_dir=str(parent))
    folder = storage.project_dir(project.id)
    # tamper id in project.json
    data = json.loads((folder / "project.json").read_text(encoding="utf-8"))
    data["id"] = "anderes-projekt-xxxxxx"
    (folder / "project.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises((ValueError, FileNotFoundError)):
        storage.delete_project(project.id, files=True)


# ------------------------------------------------------------ relocate


def test_relocate(env):
    parent = env["tmp_path"] / "a"
    parent.mkdir()
    project = storage.create_project("X", PRESET_ID, 26, parent_dir=str(parent))
    folder = storage.project_dir(project.id)

    new_parent = env["tmp_path"] / "b"
    new_parent.mkdir()
    new_folder = new_parent / folder.name
    shutil.move(str(folder), str(new_folder))

    # missing at old location
    assert storage.list_projects()[0].missing is True

    entry = storage.library().relocate(project.id, new_folder)
    assert Path(entry.path) == new_folder.resolve()
    assert storage.project_dir(project.id) == new_folder.resolve()
    assert storage.list_projects()[0].missing is False
    assert storage.list_projects()[0].location == str(new_parent.resolve())


def test_relocate_requires_matching_project_json(env):
    parent = env["tmp_path"] / "a"
    parent.mkdir()
    project = storage.create_project("X", PRESET_ID, 26, parent_dir=str(parent))
    other = env["tmp_path"] / "other"
    other.mkdir()
    with pytest.raises((ValueError, FileNotFoundError)):
        storage.library().relocate(project.id, other)
    with pytest.raises(FileNotFoundError):
        storage.library().relocate("gibt-es-nicht-xxxxxx", other)


def test_relocate_api(env):
    from fastapi.testclient import TestClient

    from backend.app.main import app

    parent = env["tmp_path"] / "a"
    parent.mkdir()
    project = storage.create_project("X", PRESET_ID, 26, parent_dir=str(parent))
    folder = storage.project_dir(project.id)
    new_parent = env["tmp_path"] / "b"
    new_parent.mkdir()
    new_folder = new_parent / folder.name
    shutil.move(str(folder), str(new_folder))

    client = TestClient(app)
    r = client.post(f"/api/library/{project.id}/relocate", json={"path": str(new_folder)})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["id"] == project.id
    assert body["missing"] is False
    assert Path(body["path"]) == new_folder.resolve()
    # bad path
    r2 = client.post(f"/api/library/{project.id}/relocate", json={"path": str(new_parent)})
    assert r2.status_code == 400
    # unknown id
    r3 = client.post("/api/library/gibt-es-nicht-xxxxxx/relocate", json={"path": str(new_folder)})
    assert r3.status_code == 404


# ------------------------------------------------------------- import


def test_import_existing_folder(env):
    parent = env["tmp_path"] / "bilder"
    parent.mkdir()
    project = storage.create_project("X", PRESET_ID, 26, parent_dir=str(parent))
    folder = storage.project_dir(project.id)

    # forget then re-import
    storage.library().forget(project.id)
    assert storage.library().get(project.id) is None

    entry = storage.library().import_folder(folder)
    assert entry.id == project.id
    assert Path(entry.path) == folder.resolve()
    assert storage.project_dir(project.id) == folder.resolve()


def test_import_folder_api(env):
    from fastapi.testclient import TestClient

    from backend.app.main import app

    parent = env["tmp_path"] / "bilder"
    parent.mkdir()
    project = storage.create_project("X", PRESET_ID, 26, parent_dir=str(parent))
    folder = storage.project_dir(project.id)
    storage.library().forget(project.id)

    client = TestClient(app)
    r = client.post("/api/library/import", json={"path": str(folder)})
    assert r.status_code in (200, 201), r.text
    assert r.json()["id"] == project.id

    # no project.json
    r2 = client.post("/api/library/import", json={"path": str(parent)})
    assert r2.status_code == 400
    # missing folder
    r3 = client.post("/api/library/import", json={"path": str(parent / "nope")})
    assert r3.status_code == 400


def test_import_conflict_409_unless_old_missing(env):
    from fastapi.testclient import TestClient

    from backend.app.main import app

    a = env["tmp_path"] / "a"
    a.mkdir()
    b = env["tmp_path"] / "b"
    b.mkdir()
    project = storage.create_project("X", PRESET_ID, 26, parent_dir=str(a))
    folder_a = storage.project_dir(project.id)
    # copy the book to b (same id, different path), keep a intact
    folder_b = b / folder_a.name
    shutil.copytree(folder_a, folder_b)

    client = TestClient(app)
    # registered at a (exists); importing from b -> 409
    r = client.post("/api/library/import", json={"path": str(folder_b)})
    assert r.status_code == 409, r.text

    # now remove old location -> relocation allowed
    shutil.rmtree(folder_a)
    r2 = client.post("/api/library/import", json={"path": str(folder_b)})
    assert r2.status_code in (200, 201), r2.text
    assert Path(storage.library().get(project.id).path) == folder_b.resolve()


def test_import_validates_id(env):
    parent = env["tmp_path"] / "bilder"
    parent.mkdir()
    bad = parent / "kaputt"
    bad.mkdir()
    (bad / "project.json").write_text(json.dumps({
        "id": "../etc", "title": "x", "preset_id": PRESET_ID,
        "page_count": 26, "spreads": [],
    }), encoding="utf-8")
    with pytest.raises(ValueError):
        storage.library().import_folder(bad)


def test_find_by_path(env):
    parent = env["tmp_path"] / "bilder"
    parent.mkdir()
    project = storage.create_project("X", PRESET_ID, 26, parent_dir=str(parent))
    folder = storage.project_dir(project.id)
    entry = storage.library().find_by_path(folder)
    assert entry is not None and entry.id == project.id
    assert storage.library().find_by_path(parent) is None


# ------------------------------------------------------- legacy import


def test_scan_legacy_registers_repo_style_projects(tmp_path, monkeypatch):
    legacy = tmp_path / "projects"
    legacy.mkdir()
    # valid child
    child = legacy / "alt-projekt-abc123"
    child.mkdir()
    project = Project(id="alt-projekt-abc123", title="Alt", preset_id=PRESET_ID, page_count=26)
    (child / "project.json").write_text(project.model_dump_json(), encoding="utf-8")
    # invalid children
    (legacy / "not-a-book").mkdir()
    (legacy / "not-a-book" / "readme.txt").write_text("x", encoding="utf-8")
    (legacy / "kaputt").mkdir()
    (legacy / "kaputt" / "project.json").write_text("{nope", encoding="utf-8")
    (legacy / "some-file.txt").write_text("x", encoding="utf-8")

    lib = Library(tmp_path / "library.json", legacy_dir=legacy)
    entries = lib.entries()  # first use triggers scan
    ids = [e.id for e in entries]
    assert ids == ["alt-projekt-abc123"]
    assert lib.resolve("alt-projekt-abc123") == child.resolve()
    # file format
    data = json.loads((tmp_path / "library.json").read_text(encoding="utf-8"))
    assert data["version"] == 1
    assert isinstance(data["projects"], list)


def test_scan_legacy_missing_dir_does_not_crash(tmp_path):
    lib = Library(tmp_path / "library.json", legacy_dir=tmp_path / "does-not-exist")
    assert lib.entries() == []
    assert lib.scan_legacy() == []


def test_legacy_scan_only_once(tmp_path):
    legacy = tmp_path / "projects"
    legacy.mkdir()
    child = legacy / "alt-projekt-abc123"
    child.mkdir()
    project = Project(id="alt-projekt-abc123", title="Alt", preset_id=PRESET_ID, page_count=26)
    (child / "project.json").write_text(project.model_dump_json(), encoding="utf-8")

    lib = Library(tmp_path / "library.json", legacy_dir=legacy)
    assert len(lib.entries()) == 1
    lib.forget("alt-projekt-abc123")
    assert lib.entries() == []  # not re-imported


def test_existing_repo_project_keeps_working(tmp_path):
    """Existing projects in the repo's projects/ folder must keep working."""
    from backend.app.config import LEGACY_PROJECTS_DIR

    if not (LEGACY_PROJECTS_DIR / "projects").exists() and not LEGACY_PROJECTS_DIR.is_dir():
        pytest.skip("no legacy projects dir")
    storage.configure_library(tmp_path / "library.json", legacy_dir=LEGACY_PROJECTS_DIR)
    entries = storage.library().entries()
    # any repo projects are registered; nothing crashes
    for entry in entries:
        assert (Path(entry.path) / "project.json").is_file()
    summaries = storage.list_projects()
    assert all(not s.missing for s in summaries)


# ------------------------------------------------------------ corrupt


def test_corrupt_library_backed_up_and_legacy_scanned(tmp_path):
    legacy = tmp_path / "projects"
    legacy.mkdir()
    child = legacy / "alt-projekt-abc123"
    child.mkdir()
    project = Project(id="alt-projekt-abc123", title="Alt", preset_id=PRESET_ID, page_count=26)
    (child / "project.json").write_text(project.model_dump_json(), encoding="utf-8")

    index = tmp_path / "library.json"
    index.write_text("{ this is not json", encoding="utf-8")

    lib = Library(index, legacy_dir=legacy)
    entries = lib.entries()
    assert [e.id for e in entries] == ["alt-projekt-abc123"]
    # corrupt file backed up
    backups = list(tmp_path.glob("library.json.corrupt-*"))
    assert len(backups) == 1
    # new index written
    data = json.loads(index.read_text(encoding="utf-8"))
    assert data["version"] == 1


def test_corrupt_library_empty_structure(tmp_path):
    index = tmp_path / "library.json"
    index.write_text('{"version": 1, "projects": "nope"}', encoding="utf-8")
    lib = Library(index, legacy_dir=None)
    assert lib.entries() == []
    assert len(list(tmp_path.glob("library.json.corrupt-*"))) == 1


def test_library_atomic_write_format(env):
    parent = env["tmp_path"] / "bilder"
    parent.mkdir()
    storage.create_project("X", PRESET_ID, 26, parent_dir=str(parent))
    data = json.loads(env["library_file"].read_text(encoding="utf-8"))
    assert data["version"] == 1
    assert isinstance(data["projects"], list)
    entry = data["projects"][0]
    for key in ("id", "path", "title", "preset_id", "page_count", "updated_at", "registered_at"):
        assert key in entry
    assert Path(entry["path"]).is_absolute()
