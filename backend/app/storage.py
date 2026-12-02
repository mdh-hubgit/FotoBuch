from __future__ import annotations

import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .config import PROJECTS_DIR
from .layouts import default_spreads, make_spread, page_slots
from .models import PhotoAsset, Project, ProjectSummary, utcnow
from .presets import get_preset, validate_page_count

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,80}$")


def slugify(text: str) -> str:
    text = text.strip().lower()
    text = text.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")[:40] or "fotobuch"


def project_dir(project_id: str) -> Path:
    if not _ID_RE.match(project_id):
        raise ValueError("invalid project id")
    path = PROJECTS_DIR / project_id
    if not path.is_dir():
        raise FileNotFoundError(project_id)
    return path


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
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def save_project(project: Project) -> Project:
    project.updated_at = utcnow()
    _atomic_write_json(project_json_path(project.id), project.model_dump(mode="json"))
    return project


def load_project(project_id: str) -> Project:
    data = json.loads(project_json_path(project_id).read_text(encoding="utf-8"))
    return Project.model_validate(data)


def create_project(title: str, preset_id: str, page_count: int | None = None) -> Project:
    preset = get_preset(preset_id)
    if page_count is None:
        page_count = preset.default_pages
    error = validate_page_count(preset, page_count)
    if error:
        raise ValueError(error)

    base = slugify(title)
    project_id = f"{base}-{uuid4().hex[:6]}"
    path = PROJECTS_DIR / project_id
    path.mkdir(parents=True)
    for sub in ("photos", "thumbnails", "exports"):
        (path / sub).mkdir()

    project = Project(
        id=project_id,
        title=title.strip(),
        preset_id=preset_id,
        page_count=page_count,
        spreads=default_spreads(page_count),
    )
    project.cover.title = project.title
    save_project(project)
    _atomic_write_json(photos_json_path(project_id), [])
    return project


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


def list_projects() -> list[ProjectSummary]:
    summaries: list[ProjectSummary] = []
    for path in sorted(PROJECTS_DIR.iterdir()):
        if not path.is_dir():
            continue
        try:
            project = load_project(path.name)
        except Exception:
            continue
        summaries.append(ProjectSummary(
            id=project.id,
            title=project.title,
            preset_id=project.preset_id,
            page_count=project.page_count,
            updated_at=project.updated_at,
            cover_thumb_url=_cover_thumb_url(project),
        ))
    summaries.sort(key=lambda s: s.updated_at, reverse=True)
    return summaries


def delete_project(project_id: str) -> None:
    path = project_dir(project_id)
    shutil.rmtree(path)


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
    for _ in range(count // 4):
        last = project.spreads[-1]
        if last.left_page != page or last.right_page is not None:
            raise ValueError("invalid last spread")
        last.right_page = page + 1
        last.page_layouts.right = "single"
        last.slots.extend(page_slots("single", "right"))
        project.spreads.append(make_spread(len(project.spreads), page + 2, page + 3))
        project.spreads.append(make_spread(len(project.spreads), page + 4, None))
        page += 4

    project.page_count = new_count
    return save_project(project)


def touch_project(project_id: str) -> None:
    project = load_project(project_id)
    project.updated_at = datetime.now(timezone.utc)
    save_project(project)
