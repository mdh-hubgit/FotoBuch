"""Central project library index.

The library maps project id -> absolute path of the (portable) book folder.
File format at ``LIBRARY_FILE``::

    {"version": 1, "projects": [LibraryEntry, ...]}

Writes are atomic.  A corrupt index file is backed up to
``<name>.corrupt-<timestamp>``, a warning is logged, and an empty index is
used, after which legacy projects are scanned again.

On first use, valid direct children of ``LEGACY_PROJECTS_DIR`` (folders with a
``project.json``) that are not yet in the index are auto-registered once.
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from .config import LEGACY_PROJECTS_DIR
from .models import LibraryEntry, Project, utcnow

logger = logging.getLogger(__name__)

LIBRARY_VERSION = 1

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,80}$")


def _resolve(path: Path | str) -> Path:
    return Path(path).expanduser().resolve()


def _timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")


def _atomic_write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _backup_corrupt(path: Path) -> None:
    target = path.with_name(f"{path.name}.corrupt-{_timestamp()}")
    try:
        os.replace(path, target)
        logger.warning("Beschädigte Bibliotheksdatei gesichert als %s", target)
    except OSError:
        logger.warning("Beschädigte Bibliotheksdatei konnte nicht gesichert werden: %s", path)


def _read_index(index_file: Path) -> list[LibraryEntry]:
    if not index_file.is_file():
        return []
    try:
        raw = json.loads(index_file.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("library index must be an object")
        projects = raw.get("projects")
        if not isinstance(projects, list):
            raise ValueError("library index 'projects' must be a list")
        return [LibraryEntry.model_validate(item) for item in projects]
    except (OSError, ValueError) as exc:
        logger.warning("Bibliotheksdatei ist beschädigt (%s); starte mit leerer Bibliothek.", exc)
        _backup_corrupt(index_file)
        return []


def _load_project_from(folder: Path) -> Project:
    """Load and validate ``<folder>/project.json``."""
    project_json = folder / "project.json"
    if not folder.is_dir():
        raise FileNotFoundError(f"Ordner nicht gefunden: {folder}")
    if not project_json.is_file():
        raise FileNotFoundError(f"Keine project.json in {folder}")
    try:
        raw = json.loads(project_json.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"project.json ist ungültig: {exc}") from exc
    except OSError as exc:
        raise FileNotFoundError(f"project.json nicht lesbar: {exc}") from exc
    try:
        return Project.model_validate(raw)
    except ValueError as exc:
        raise ValueError(f"project.json ist ungültig: {exc}") from exc


class Library:
    """A JSON-file-backed index of known photo-book projects."""

    def __init__(
        self,
        index_file: Path,
        legacy_dir: Path | None = LEGACY_PROJECTS_DIR,
    ) -> None:
        self.index_file = Path(index_file).expanduser()
        self.legacy_dir = Path(legacy_dir).expanduser() if legacy_dir is not None else None
        self._entries: list[LibraryEntry] = []
        self._loaded = False
        self._legacy_imported = False

    # ------------------------------------------------------------ io

    def load(self) -> "Library":
        """(Re)load the index from disk."""
        self._entries = _read_index(self.index_file)
        self._loaded = True
        return self

    def _load_from_disk(self) -> None:
        self.load()

    def _save(self) -> None:
        data = {
            "version": LIBRARY_VERSION,
            "projects": [e.model_dump(mode="json") for e in self._entries],
        }
        _atomic_write_json(self.index_file, data)

    # ------------------------------------------------------- internals

    def _find(self, project_id: str) -> LibraryEntry | None:
        for entry in self._entries:
            if entry.id == project_id:
                return entry
        return None

    def _ensure_ready(self) -> None:
        if not self._loaded:
            self._load_from_disk()
        self._ensure_legacy_imported()

    def _ensure_legacy_imported(self) -> None:
        if self._legacy_imported:
            return
        self._legacy_imported = True
        try:
            self.scan_legacy()
        except Exception as exc:  # noqa: BLE001 - legacy scan must never crash
            logger.warning("Legacy-Import fehlgeschlagen: %s", exc)

    # -------------------------------------------------------- public

    def entries(self) -> list[LibraryEntry]:
        self._ensure_ready()
        return [e.model_copy() for e in self._entries]

    def get(self, project_id: str) -> LibraryEntry | None:
        self._ensure_ready()
        entry = self._find(project_id)
        return entry.model_copy() if entry else None

    def resolve(self, project_id: str) -> Path:
        """Absolute path of a project; FileNotFoundError if missing."""
        self._ensure_ready()
        entry = self._find(project_id)
        if entry is None:
            raise FileNotFoundError(f"Projekt nicht in der Bibliothek: {project_id}")
        path = Path(entry.path).expanduser()
        if not path.is_dir() or not (path / "project.json").is_file():
            raise FileNotFoundError(f"Projektordner oder project.json fehlt: {path}")
        return path

    def register(self, project: Project, path: Path) -> LibraryEntry:
        """Add or replace the entry for ``project.id``."""
        self._ensure_ready()
        resolved = _resolve(path)
        existing = self._find(project.id)
        registered_at = existing.registered_at if existing else utcnow()
        entry = LibraryEntry(
            id=project.id,
            path=str(resolved),
            title=project.title,
            preset_id=project.preset_id,
            page_count=project.page_count,
            updated_at=project.updated_at,
            registered_at=registered_at,
        )
        if existing is not None:
            self._entries = [entry if e.id == project.id else e for e in self._entries]
        else:
            self._entries.append(entry)
        self._save()
        return entry.model_copy()

    def forget(self, project_id: str) -> bool:
        """Remove an entry; files on disk are not touched."""
        self._ensure_ready()
        before = len(self._entries)
        self._entries = [e for e in self._entries if e.id != project_id]
        changed = len(self._entries) != before
        if changed:
            self._save()
        return changed

    def relocate(self, project_id: str, new_path: Path) -> LibraryEntry:
        """Point an existing id at a new folder (validated project.json)."""
        self._ensure_ready()
        existing = self._find(project_id)
        if existing is None:
            raise FileNotFoundError(f"Projekt nicht in der Bibliothek: {project_id}")
        resolved = _resolve(new_path)
        try:
            project = _load_project_from(resolved)
        except FileNotFoundError as exc:
            raise ValueError("Der Ordner enthält kein passendes Fotobuch.") from exc
        if project.id != project_id:
            raise ValueError(
                f"Ordner enthält ein anderes Projekt ({project.id}), erwartet {project_id}."
            )
        updated = existing.model_copy(update={
            "path": str(resolved),
            "title": project.title,
            "preset_id": project.preset_id,
            "page_count": project.page_count,
            "updated_at": project.updated_at,
        })
        self._entries = [updated if e.id == project_id else e for e in self._entries]
        self._save()
        return updated.model_copy()

    def find_by_path(self, path: Path) -> LibraryEntry | None:
        self._ensure_ready()
        resolved = _resolve(path)
        for entry in self._entries:
            if Path(entry.path).expanduser().resolve() == resolved:
                return entry.model_copy()
        return None

    def import_folder(self, path: Path) -> LibraryEntry:
        """Register an existing book folder (validated project.json)."""
        self._ensure_ready()
        resolved = _resolve(path)
        project = _load_project_from(resolved)
        if not ID_RE.match(project.id):
            raise ValueError(f"Ungültige Projekt-ID in project.json: {project.id!r}")
        return self.register(project, resolved)

    def scan_legacy(self) -> list[LibraryEntry]:
        """One-time import of valid legacy project folders."""
        self._legacy_imported = True
        added: list[LibraryEntry] = []
        legacy = self.legacy_dir
        if legacy is None or not legacy.is_dir():
            return added
        try:
            children = sorted(legacy.iterdir())
        except OSError:
            return added
        for child in children:
            try:
                if not child.is_dir():
                    continue
                if not (child / "project.json").is_file():
                    continue
                project = _load_project_from(child)
            except (OSError, ValueError):
                continue
            if not ID_RE.match(project.id):
                continue
            if self._find(project.id) is not None:
                continue
            entry = LibraryEntry(
                id=project.id,
                path=str(_resolve(child)),
                title=project.title,
                preset_id=project.preset_id,
                page_count=project.page_count,
                updated_at=project.updated_at,
                registered_at=utcnow(),
            )
            self._entries.append(entry)
            added.append(entry)
        if added:
            self._save()
        return added
