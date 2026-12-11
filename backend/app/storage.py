"""Project storage: library-resolved book folders, photos, spreads.

Every book is a self-contained, portable folder::

    <folder>/project.json
    <folder>/photos/
    <folder>/thumbnails/
    <folder>/exports/

The central library index (see :mod:`app.library`) maps project id ->
absolute folder path.  New books can be created in any user-chosen parent
directory; existing projects in the legacy ``projects/`` directory keep
working via one-time legacy import.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from . import settings
from .config import DEFAULT_BOOKS_DIR, LEGACY_PROJECTS_DIR, LIBRARY_FILE, RESOURCE_ROOT, external_env
from .layouts import MAX_FREE_PER_PAGE, count_free_slots, default_spreads, make_spread, page_slots
from .library import Library
from .models import PhotoAsset, Project, ProjectSummary, Spread, utcnow
from .presets import get_preset, validate_page_count

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,80}$")

MAX_FOLDER_NAME = 80
FALLBACK_FOLDER_NAME = "Fotobuch"

# German umlaut transliteration (applied before any lower-casing).
_TRANSLITERATIONS = {
    "ä": "ae",
    "ö": "oe",
    "ü": "ue",
    "Ä": "Ae",
    "Ö": "Oe",
    "Ü": "Ue",
    "ß": "ss",
    "ẞ": "SS",
}


class ProjectExistsError(Exception):
    """A book folder already exists at the target location."""

    def __init__(self, message: str, existing_project_id: str | None = None) -> None:
        super().__init__(message)
        self.existing_project_id = existing_project_id


# ---------------------------------------------------------------- library

_library = Library(Path(LIBRARY_FILE), legacy_dir=Path(LEGACY_PROJECTS_DIR))

_KEEP_LEGACY: object = object()


def library() -> Library:
    """The module-level default library."""
    return _library


def configure_library(path: Path, legacy_dir=_KEEP_LEGACY) -> Library:
    """Point the default library at a different index file (tests).

    Clears legacy-import state.  By default keeps scanning
    :data:`LEGACY_PROJECTS_DIR`; pass ``legacy_dir=...`` to override or
    ``legacy_dir=None`` to disable legacy scanning.
    """
    global _library
    if legacy_dir is _KEEP_LEGACY:
        legacy: Path | None = Path(LEGACY_PROJECTS_DIR)
    elif legacy_dir is None:
        legacy = None
    else:
        legacy = Path(legacy_dir).expanduser()
    _library = Library(Path(path).expanduser(), legacy_dir=legacy)
    return _library


# ---------------------------------------------------------------- helpers


def slugify(text: str) -> str:
    text = text.strip().lower()
    text = text.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")[:40] or "fotobuch"


def safe_folder_name(text: str | None, fallback: str = FALLBACK_FOLDER_NAME) -> str:
    """Safe, portable folder name.

    Transliterates ä->ae, ö->oe, ü->ue, ß->ss (no umlauts); removes ``/``,
    ``\\``, NUL and control characters; trims leading/trailing dots and
    spaces; max 80 chars; falls back to ``"Fotobuch"``.  Spaces are allowed.
    """
    if text is None:
        return fallback
    name = str(text)
    for source, target in _TRANSLITERATIONS.items():
        name = name.replace(source, target)
    # remove path separators, NUL and control characters
    cleaned_chars = []
    for ch in name:
        if ch in ("/", "\\", "\x00"):
            continue
        if unicodedata.category(ch) in ("Cc", "Cf"):
            continue
        if ord(ch) < 32 or ord(ch) == 127:
            continue
        cleaned_chars.append(ch)
    name = "".join(cleaned_chars)
    name = name.strip(" .\t\r\n\x0b\x0c")
    name = name.strip(" .")
    if len(name) > MAX_FOLDER_NAME:
        name = name[:MAX_FOLDER_NAME].strip(" .\t\r\n\x0b\x0c").strip(" .")
    if not name:
        return fallback
    return name


def _resolve_path(value: str | os.PathLike[str]) -> Path:
    return Path(value).expanduser().resolve()


def project_dir(project_id: str) -> Path:
    """Resolve a project id to its folder via the library."""
    if not _ID_RE.match(project_id):
        raise ValueError("Ungültige Projekt-ID.")
    return _library.resolve(project_id)


def photos_dir(project_id: str) -> Path:
    path = project_dir(project_id) / "photos"
    path.mkdir(exist_ok=True)
    return path


def thumbnails_dir(project_id: str) -> Path:
    path = project_dir(project_id) / "thumbnails"
    path.mkdir(exist_ok=True)
    return path


def exports_dir(project_id: str) -> Path:
    path = project_dir(project_id) / "exports"
    path.mkdir(exist_ok=True)
    return path


def project_json_path(project_id: str) -> Path:
    return project_dir(project_id) / "project.json"


def photos_json_path(project_id: str) -> Path:
    return project_dir(project_id) / "photos.json"


def _atomic_write_json(path: Path, data) -> None:
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def validate_free_slots(project: Project, preset) -> None:
    """At most MAX_FREE_PER_PAGE free frames per printed page."""
    page_w = float(preset.trim_mm[0])
    for spread in project.spreads:
        for side in ("left", "right"):
            if count_free_slots(spread, side, page_w) > MAX_FREE_PER_PAGE:
                raise ValueError(
                    f"Maximal {MAX_FREE_PER_PAGE} freie Bildfelder pro Seite "
                    f"(Spread {spread.id}, {'linke' if side == 'left' else 'rechte'} Seite)."
                )


def save_project(project: Project) -> Project:
    """Persist project.json atomically; fails clearly if folder is missing."""
    try:
        validate_free_slots(project, get_preset(project.preset_id))
    except KeyError:
        pass  # unknown preset is reported by the API layer
    project.updated_at = utcnow()
    directory = project_dir(project.id)
    if not directory.is_dir():
        raise FileNotFoundError(f"Projektordner fehlt: {directory}")
    _atomic_write_json(directory / "project.json", project.model_dump(mode="json"))
    return project


def load_project(project_id: str) -> Project:
    path = project_json_path(project_id)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"project.json ist ungültig: {exc}") from exc
    return Project.model_validate(data)


# ------------------------------------------------------------- creation


def _existing_book_id(final: Path) -> str | None:
    """If ``final`` contains a valid project.json, return its id."""
    project_json = final / "project.json"
    if not project_json.is_file():
        return None
    try:
        data = json.loads(project_json.read_text(encoding="utf-8"))
        project = Project.model_validate(data)
    except (OSError, ValueError):
        return None
    return project.id


def _dir_nonempty(final: Path) -> bool:
    try:
        return any(final.iterdir())
    except OSError:
        return True


def _probe_writable(parent: Path) -> None:
    """Verify ``parent`` is writable with a real temp-file probe."""
    probe = parent / f".fotobuch-write-test-{uuid4().hex}"
    try:
        with open(probe, "w", encoding="utf-8") as handle:
            handle.write("ok")
        probe.unlink()
    except OSError as exc:
        raise ValueError("Der Ordner ist nicht beschreibbar.") from exc
    finally:
        try:
            probe.unlink(missing_ok=True)
        except OSError:
            pass


def _reject_inside_resource_root(final: Path) -> None:
    resource_root = RESOURCE_ROOT.resolve()
    if final == resource_root or resource_root in final.parents:
        raise ValueError("Fotobücher können nicht im Programmordner angelegt werden.")


def create_project(
    title: str,
    preset_id: str,
    page_count: int | None = None,
    parent_dir: str | os.PathLike[str] | None = None,
    folder_name: str | None = None,
) -> Project:
    """Create a self-contained book folder and register it in the library."""
    preset = get_preset(preset_id)
    if page_count is None:
        page_count = preset.default_pages
    error = validate_page_count(preset, page_count)
    if error:
        raise ValueError(error)

    # ------------------------------------------------------- pick parent
    app_settings = settings.get_settings()
    if app_settings.default_parent_dir:
        default_dir = _resolve_path(app_settings.default_parent_dir)
    else:
        default_dir = _resolve_path(str(DEFAULT_BOOKS_DIR))

    if parent_dir is not None:
        parent = _resolve_path(parent_dir)
        explicit_parent = True
    else:
        chosen = app_settings.last_parent_dir or app_settings.default_parent_dir
        parent = _resolve_path(chosen)
        explicit_parent = False

    if not parent.exists():
        if parent == default_dir:
            # create the default books dir if it does not exist
            parent.mkdir(parents=True, exist_ok=True)
        elif explicit_parent:
            # explicitly chosen parents must already exist
            raise ValueError("Der ausgewählte Ordner existiert nicht.")
        else:
            raise ValueError("Der ausgewählte Ordner existiert nicht.")
    elif not parent.is_dir():
        raise ValueError("Der ausgewählte Ort ist kein Ordner.")

    # ------------------------------------------------------ folder name
    folder = safe_folder_name(folder_name) if folder_name else safe_folder_name(title)
    final = (parent / folder).resolve()
    _reject_inside_resource_root(final)
    # defensive: must be a direct child of parent
    if final.parent != parent:
        raise ValueError("Ungültiger Ordnername.")

    _probe_writable(parent)

    # -------------------------------------------------------- collision
    final_created = not final.exists()
    if not final_created:
        if not final.is_dir():
            raise ValueError("Der Ordner ist bereits vorhanden und nicht leer.")
        existing_id = _existing_book_id(final)
        if existing_id is not None:
            raise ProjectExistsError(
                "An diesem Ort gibt es bereits ein Fotobuch.",
                existing_project_id=existing_id,
            )
        if _dir_nonempty(final):
            raise ValueError("Der Ordner ist bereits vorhanden und nicht leer.")
        # empty existing directory: allowed

    # ------------------------------------------------------------ build
    base = slugify(title)
    project_id = f"{base}-{uuid4().hex[:6]}"
    created_paths: list[Path] = []
    try:
        final.mkdir(parents=False, exist_ok=True)
        if final_created:
            created_paths.append(final)
        for sub in ("photos", "thumbnails", "exports"):
            sub_path = final / sub
            sub_path.mkdir()
            created_paths.append(sub_path)

        project = Project(
            id=project_id,
            title=title.strip(),
            preset_id=preset_id,
            page_count=page_count,
            spreads=default_spreads(page_count, preset),
        )
        project.cover.title = project.title
        project.updated_at = utcnow()

        project_json = final / "project.json"
        photos_json = final / "photos.json"
        _atomic_write_json(project_json, project.model_dump(mode="json"))
        created_paths.append(project_json)
        _atomic_write_json(photos_json, [])
        created_paths.append(photos_json)

        # ---------------------------------------------- register
        _library.register(project, final)
    except Exception:
        _cleanup_new(final, final_created, created_paths)
        raise
    return project


def _cleanup_new(final: Path, final_created: bool, created_paths: list[Path]) -> None:
    """Remove only what this call created."""
    try:
        if final_created:
            shutil.rmtree(final, ignore_errors=True)
            return
        for path in sorted(created_paths, key=lambda p: len(p.parts), reverse=True):
            try:
                if path.is_dir():
                    path.rmdir()  # only removes empty dirs
                else:
                    path.unlink(missing_ok=True)
            except OSError:
                pass
    except OSError:
        pass


# ------------------------------------------------------------ listing


def _cover_thumb_url(project) -> str | None:
    """First usable photo for the project card: cover, then any spread slot."""
    photo_id = project.cover.front_photo_id or project.cover.background_photo_id
    if not photo_id:
        for spread in project.spreads:
            for slot in spread.slots:
                if slot.photo_id:
                    photo_id = slot.photo_id
                    break
            if photo_id:
                break
    if not photo_id:
        return None
    return f"/api/projects/{project.id}/photos/{photo_id}/thumbnail"


def _summary_from_project(project: Project, path: Path, missing: bool = False) -> ProjectSummary:
    return ProjectSummary(
        id=project.id,
        title=project.title,
        preset_id=project.preset_id,
        page_count=project.page_count,
        updated_at=project.updated_at,
        cover_thumb_url=None if missing else _cover_thumb_url(project),
        path=str(path),
        location=str(path.parent),
        missing=missing,
    )


def list_projects() -> list[ProjectSummary]:
    """All library entries; missing folders are listed with missing=true."""
    lib = _library
    entries = lib.entries()
    summaries: list[ProjectSummary] = []
    for entry in entries:
        path = Path(entry.path).expanduser()
        project: Project | None = None
        try:
            if path.is_dir() and (path / "project.json").is_file():
                project = Project.model_validate(
                    json.loads((path / "project.json").read_text(encoding="utf-8"))
                )
        except Exception:  # noqa: BLE001 - fall back to cached metadata
            project = None

        if project is None:
            summaries.append(ProjectSummary(
                id=entry.id,
                title=entry.title,
                preset_id=entry.preset_id,
                page_count=entry.page_count,
                updated_at=entry.updated_at,
                cover_thumb_url=None,
                path=str(path),
                location=str(path.parent),
                missing=True,
            ))
            continue

        summaries.append(_summary_from_project(project, path, missing=False))
        # best-effort cache refresh
        try:
            current = lib.get(project.id)
            if current is not None and (
                current.title != project.title
                or current.preset_id != project.preset_id
                or current.page_count != project.page_count
                or current.updated_at != project.updated_at
                or current.path != str(path.resolve())
            ):
                lib.register(project, path)
        except Exception:  # noqa: BLE001 - cache update is best effort
            pass

    summaries.sort(key=lambda s: s.updated_at, reverse=True)
    return summaries


# ------------------------------------------------------------ deletion


def _move_to_trash(path: Path) -> None:
    gio = shutil.which("gio")
    if not gio:
        raise ValueError("Papierkorb ist nicht verfügbar (gio fehlt).")
    try:
        result = subprocess.run(
            [gio, "trash", str(path)],
            capture_output=True,
            text=True,
            timeout=120,
            shell=False,
            check=False,
            env=external_env(),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("Verschieben in den Papierkorb fehlgeschlagen.") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise ValueError(
            "Verschieben in den Papierkorb fehlgeschlagen." + (f" {detail}" if detail else "")
        )


def delete_project(project_id: str, files: bool = False) -> None:
    """Unregister; with ``files=True`` move the verified folder to trash."""
    if not _ID_RE.match(project_id):
        raise ValueError("Ungültige Projekt-ID.")
    lib = _library
    if lib.get(project_id) is None:
        raise FileNotFoundError(project_id)
    if files:
        try:
            path = lib.resolve(project_id)  # folder + project.json must exist
        except FileNotFoundError as exc:
            raise ValueError("Projektordner oder project.json fehlt.") from exc
        # verify the folder really is this book
        try:
            data = json.loads((path / "project.json").read_text(encoding="utf-8"))
            project = Project.model_validate(data)
        except (OSError, ValueError) as exc:
            raise ValueError("Projektordner ist ungültig.") from exc
        if project.id != project_id:
            raise ValueError("Projektordner gehört zu einem anderen Projekt.")
        _move_to_trash(path)  # never shutil.rmtree
    lib.forget(project_id)


def reveal_project(project_id: str) -> bool:
    """Open the project folder (or its parent if missing) with xdg-open."""
    if not _ID_RE.match(project_id):
        raise ValueError("Ungültige Projekt-ID.")
    entry = _library.get(project_id)
    if entry is None:
        raise FileNotFoundError(project_id)
    path = Path(entry.path).expanduser()
    target = path if path.is_dir() else path.parent
    opener = shutil.which("xdg-open")
    if not opener:
        return False  # no-op if unavailable
    try:
        subprocess.Popen(
            [opener, str(target)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            shell=False,
            env=external_env(),
        )
    except OSError:
        return False
    return True


# ------------------------------------------------------------- photos


def load_photos(project_id: str) -> list[PhotoAsset]:
    path = photos_json_path(project_id)
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return [PhotoAsset.model_validate(item) for item in data]


def save_photos(project_id: str, photos: list[PhotoAsset]) -> None:
    _atomic_write_json(photos_json_path(project_id), [p.model_dump(mode="json") for p in photos])


def add_photo(project_id: str, photo: PhotoAsset) -> None:
    photos = load_photos(project_id)
    if any(p.sha256 == photo.sha256 for p in photos):
        return
    photos.append(photo)
    save_photos(project_id, photos)


def get_photo(project_id: str, photo_id: str) -> PhotoAsset:
    for photo in load_photos(project_id):
        if photo.id == photo_id:
            return photo
    raise KeyError(photo_id)


def photo_file(project_id: str, photo: PhotoAsset) -> Path:
    path = photos_dir(project_id) / photo.filename
    if not path.is_file():
        raise FileNotFoundError(photo.filename)
    return path


def thumbnail_file(project_id: str, photo_id: str) -> Path:
    path = thumbnails_dir(project_id) / f"{photo_id}.jpg"
    if not path.is_file():
        raise FileNotFoundError(photo_id)
    return path


def add_pages(project: Project, count: int) -> Project:
    preset = get_preset(project.preset_id)
    if count <= 0 or count % 4 != 0:
        raise ValueError("CEWE-Seiten können nur in 4er-Schritten hinzugefügt werden.")
    new_count = project.page_count + count
    error = validate_page_count(preset, new_count)
    if error:
        raise ValueError(error)

    page = project.page_count
    trim_w, trim_h = (float(v) for v in preset.trim_mm)
    for _ in range(count // 4):
        last = project.spreads[-1]
        if last.left_page != page or last.right_page is not None:
            raise ValueError("invalid last spread")
        last.right_page = page + 1
        last.page_layouts.right = "single"
        last.slots.extend(page_slots(
            "single", "right", page_w=trim_w, page_h=trim_h
        ))
        project.spreads.append(make_spread(len(project.spreads), page + 2, page + 3, preset))
        project.spreads.append(make_spread(len(project.spreads), page + 4, None, preset))
        page += 4

    project.page_count = new_count
    return save_project(project)


def _renumber_spread_ids(spreads: list[Spread]) -> None:
    """Keep spread ids stable-looking after structural edits."""
    for index, spread in enumerate(spreads):
        spread.id = f"s{index:03d}"


def insert_pages(project: Project, after_spread: int, count: int = 4) -> Project:
    """Insert blank pages after a spread, keeping CEWE's 4-page grid.

    ``after_spread`` is a spread index. Inserting after the last spread is the
    same as appending at the end of the book. New pages are full spreads and
    start with the single-photo layout; all following page numbers shift by
    ``count``.
    """
    if count <= 0 or count % 4 != 0:
        raise ValueError("CEWE-Seiten können nur in 4er-Schritten eingefügt werden.")
    spreads = project.spreads
    if not spreads or after_spread < 0 or after_spread >= len(spreads):
        raise ValueError("Ungültige Einfügeposition.")

    # Appending after the final single-left page has its own re-pairing rule.
    if after_spread == len(spreads) - 1:
        return add_pages(project, count)

    preset = get_preset(project.preset_id)
    new_count = project.page_count + count
    error = validate_page_count(preset, new_count)
    if error:
        raise ValueError(error)

    anchor = spreads[after_spread]
    if anchor.right_page is None:
        raise ValueError("Nach dieser Doppelseite kann nicht eingefügt werden.")

    first_new_page = anchor.right_page + 1
    tail = spreads[after_spread + 1:]
    for spread in tail:
        if spread.left_page is not None:
            spread.left_page += count
        if spread.right_page is not None:
            spread.right_page += count

    added: list[Spread] = []
    for block in range(count // 4):
        start = first_new_page + block * 4
        added.append(make_spread(0, start, start + 1, preset))
        added.append(make_spread(0, start + 2, start + 3, preset))

    spreads[after_spread + 1:] = added + tail
    _renumber_spread_ids(spreads)
    project.page_count = new_count
    return save_project(project)


def delete_pages(project: Project, start_spread: int, count: int = 4) -> Project:
    """Delete whole spreads (4 pages by default) between first and last page.

    Only complete spreads can be removed: page 1 (first spread) and the final
    left page (last spread) stay in place. Remaining page numbers shift down by
    ``count``.
    """
    if count <= 0 or count % 4 != 0:
        raise ValueError("CEWE-Seiten können nur in 4er-Schritten gelöscht werden.")
    spreads = project.spreads
    end = start_spread + (count // 4) * 2
    if start_spread < 1 or end > len(spreads) - 1:
        raise ValueError(
            "Es können nur komplette Doppelseiten zwischen der ersten und letzten Seite gelöscht werden."
        )

    removed = spreads[start_spread:end]
    if len(removed) != (count // 4) * 2 or any(
        spread.left_page is None or spread.right_page is None for spread in removed
    ):
        raise ValueError(
            "Es können nur komplette Doppelseiten zwischen der ersten und letzten Seite gelöscht werden."
        )

    preset = get_preset(project.preset_id)
    new_count = project.page_count - count
    error = validate_page_count(preset, new_count)
    if error:
        raise ValueError(error)

    del spreads[start_spread:end]
    for spread in spreads[start_spread:]:
        if spread.left_page is not None:
            spread.left_page -= count
        if spread.right_page is not None:
            spread.right_page -= count

    _renumber_spread_ids(spreads)
    project.page_count = new_count
    return save_project(project)


def touch_project(project_id: str) -> None:
    project = load_project(project_id)
    project.updated_at = datetime.now(timezone.utc)
    save_project(project)
