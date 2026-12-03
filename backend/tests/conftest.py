from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# make "backend.app.*" imports work when pytest is not started at repo root
REPO_ROOT = BACKEND_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


@pytest.fixture()
def isolated_storage(tmp_path, monkeypatch):
    """Isolated library index + settings file + tmp book parents.

    - storage.configure_library(tmp_path/"library.json")
    - settings.SETTINGS_FILE -> tmp_path/"settings.json"
    - default_parent_dir -> tmp_path/"books"
    - no legacy scanning
    Never touches ~/Fotobuecher, ~/.local/share or the repo's projects/.
    """
    from app import settings as settings_module
    from app import storage

    library_file = tmp_path / "library.json"
    storage.configure_library(library_file, legacy_dir=None)

    settings_file = tmp_path / "settings.json"
    books_dir = tmp_path / "books"
    settings_file.write_text(
        json.dumps({"default_parent_dir": str(books_dir), "last_parent_dir": None}),
        encoding="utf-8",
    )
    monkeypatch.setattr(settings_module, "SETTINGS_FILE", settings_file)

    return {
        "tmp_path": tmp_path,
        "library_file": library_file,
        "settings_file": settings_file,
        "books_dir": books_dir,
        "parent_dir": tmp_path / "parents",
    }
