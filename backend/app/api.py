"""HTTP routes for Fotobuch Studio."""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse

from . import dialog, images, layouts, presets, settings, storage
from .config import APP_VERSION, DEFAULT_BOOKS_DIR, IS_DESKTOP
from .models import (
    AppSettings,
    LibraryImportRequest,
    PageAdd,
    PageDelete,
    PageInsert,
    PhotoAsset,
    PickDirectoryRequest,
    Project,
    ProjectCreate,
    ProjectSummary,
    RelocateRequest,
    SettingsUpdate,
)
from .presets import validate_page_count

router = APIRouter(prefix="/api")


def _load_project(project_id: str) -> Project:
    try:
        return storage.load_project(project_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Projekt nicht gefunden.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _get_preset(preset_id: str):
    try:
        return presets.get_preset(preset_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Unbekanntes Preset: {preset_id}") from exc


def _not_implemented(exc: NotImplementedError) -> HTTPException:
    return HTTPException(status_code=501, detail=str(exc) or "Noch nicht implementiert.")


def _photo_or_404(project_id: str, photo_id: str) -> PhotoAsset:
    try:
        return storage.get_photo(project_id, photo_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Foto nicht gefunden.") from exc


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "fotobuch-studio"}


@router.get("/presets")
def list_presets() -> list[dict[str, Any]]:
    return [
        preset.model_dump(mode="json")
        for preset in sorted(
            presets.load_presets().values(),
            key=lambda preset: (preset.legacy, preset.id),
        )
    ]


@router.get("/presets/{preset_id}")
def get_preset(preset_id: str) -> dict[str, Any]:
    return _get_preset(preset_id).model_dump(mode="json")


@router.get("/layouts")
def get_layouts(preset_id: str | None = Query(default=None)) -> dict[str, Any]:
    preset = _get_preset(preset_id) if preset_id else presets.default_preset()
    return layouts.layouts_payload(preset)


# ------------------------------------------------------------- settings


@router.get("/settings", response_model=AppSettings)
def get_settings_endpoint() -> AppSettings:
    return settings.get_settings()


@router.put("/settings", response_model=AppSettings)
def update_settings_endpoint(payload: SettingsUpdate) -> AppSettings:
    return settings.update_settings(last_parent_dir=payload.last_parent_dir)


# -------------------------------------------------------------- system


@router.post("/system/pick-directory")
def pick_directory(payload: PickDirectoryRequest) -> dict[str, Any]:
    try:
        result = dialog.pick_directory(
            start_dir=payload.start_dir,
            title=payload.title or "Ordner waehlen",
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc
    if result is None:
        return {"path": None, "cancelled": True}
    return {"path": result, "cancelled": False}


@router.get("/app-info")
def app_info() -> dict[str, Any]:
    return {
        "desktop": IS_DESKTOP,
        "version": APP_VERSION,
        "books_dir": str(DEFAULT_BOOKS_DIR),
    }


@router.post("/shutdown")
def shutdown(request: Request) -> dict[str, bool]:
    if not IS_DESKTOP:
        raise HTTPException(status_code=403, detail="Nicht erlaubt.")
    callback = getattr(request.app.state, "shutdown_callback", None)
    if callback is not None:
        threading.Timer(0.2, callback).start()
    return {"ok": True}


# ------------------------------------------------------------ projects


@router.get("/projects", response_model=list[ProjectSummary])
def list_projects() -> list[ProjectSummary]:
    return storage.list_projects()


@router.post("/projects", response_model=Project, status_code=201)
def create_project(payload: ProjectCreate) -> Project:
    try:
        return storage.create_project(
            payload.title,
            payload.preset_id,
            payload.page_count,
            parent_dir=payload.parent_dir,
            folder_name=payload.folder_name,
        )
    except storage.ProjectExistsError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "message": str(exc) or "An diesem Ort gibt es bereits ein Fotobuch.",
                "existing_project_id": exc.existing_project_id,
            },
        ) from exc
    except KeyError as exc:
        raise HTTPException(
            status_code=400, detail=f"Unbekanntes Preset: {payload.preset_id}"
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/projects/{project_id}", response_model=Project)
def get_project(project_id: str) -> Project:
    return _load_project(project_id)


@router.put("/projects/{project_id}", response_model=Project)
def update_project(project_id: str, payload: Project) -> Project:
    if payload.id != project_id:
        raise HTTPException(status_code=400, detail="Projekt-ID im Body passt nicht zum Pfad.")
    existing = _load_project(project_id)

    preset = _get_preset(payload.preset_id)
    error = validate_page_count(preset, payload.page_count)
    if error:
        raise HTTPException(status_code=400, detail=error)

    payload.created_at = existing.created_at
    try:
        return storage.save_project(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: str, files: bool = Query(default=False)) -> Response:
    try:
        storage.delete_project(project_id, files=files)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Projekt nicht gefunden.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(status_code=204)


@router.post("/projects/{project_id}/reveal", status_code=204)
def reveal_project(project_id: str) -> Response:
    try:
        storage.reveal_project(project_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Projekt nicht gefunden.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(status_code=204)


# ------------------------------------------------------------ library


def _project_summary_from_folder(folder: Path, registered_as: str | None = None) -> ProjectSummary:
    project_json = folder / "project.json"
    try:
        data = json.loads(project_json.read_text(encoding="utf-8"))
        project = Project.model_validate(data)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=400, detail="Der Ordner enthält keine project.json.") from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="project.json ist ungültig.") from exc
    return ProjectSummary(
        id=project.id,
        title=project.title,
        preset_id=project.preset_id,
        page_count=project.page_count,
        updated_at=project.updated_at,
        cover_thumb_url=storage._cover_thumb_url(project),
        path=str(folder),
        location=str(folder.parent),
        missing=not folder.is_dir(),
    )


@router.post("/library/import", response_model=ProjectSummary)
def library_import(payload: LibraryImportRequest) -> ProjectSummary:
    folder = Path(payload.path).expanduser()
    if not folder.is_dir():
        raise HTTPException(status_code=400, detail="Der Ordner existiert nicht.")
    project_json = folder / "project.json"
    if not project_json.is_file():
        raise HTTPException(status_code=400, detail="Der Ordner enthält keine project.json.")
    try:
        data = json.loads(project_json.read_text(encoding="utf-8"))
        project = Project.model_validate(data)
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="project.json ist ungültig.") from exc
    if not storage._ID_RE.match(project.id):
        raise HTTPException(status_code=400, detail="Ungültige Projekt-ID in project.json.")

    resolved = folder.resolve()
    lib = storage.library()
    existing = lib.get(project.id)
    if existing is not None:
        existing_path = Path(existing.path).expanduser().resolve()
        if existing_path != resolved:
            old_missing = (not existing_path.is_dir()) or (not (existing_path / "project.json").is_file())
            if not old_missing:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "message": "Ein Projekt mit dieser ID ist bereits an einem anderen Ort registriert.",
                        "existing_project_id": project.id,
                        "existing_path": existing.path,
                    },
                )
            # old location is gone -> treat as relocation

    entry = lib.import_folder(resolved)
    summary = _project_summary_from_folder(resolved, registered_as=entry.id)
    return summary


@router.post("/library/{project_id}/relocate", response_model=ProjectSummary)
def library_relocate(project_id: str, payload: RelocateRequest) -> ProjectSummary:
    lib = storage.library()
    folder = Path(payload.path).expanduser()
    try:
        lib.relocate(project_id, folder.resolve())
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Projekt nicht gefunden.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    resolved = folder.resolve()
    return _project_summary_from_folder(resolved, registered_as=project_id)


# -------------------------------------------------------- photos etc.


@router.post("/projects/{project_id}/photos", response_model=PhotoAsset, status_code=201)
async def upload_photo(project_id: str, file: UploadFile = File(...)) -> PhotoAsset:
    _load_project(project_id)
    data = await file.read()
    try:
        return images.import_photo(
            project_id,
            file.filename or "upload",
            file.content_type,
            data,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/projects/{project_id}/photos", response_model=list[PhotoAsset])
def list_photos(project_id: str) -> list[PhotoAsset]:
    _load_project(project_id)
    return storage.load_photos(project_id)


@router.get("/projects/{project_id}/photos/{photo_id}/thumbnail")
def photo_thumbnail(project_id: str, photo_id: str) -> FileResponse:
    _load_project(project_id)
    _photo_or_404(project_id, photo_id)
    try:
        path = images.thumbnail_path(project_id, photo_id)
    except (KeyError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail="Thumbnail nicht gefunden.") from exc
    return FileResponse(path, media_type="image/jpeg")


@router.get("/projects/{project_id}/photos/{photo_id}/file")
def photo_file(project_id: str, photo_id: str) -> FileResponse:
    _load_project(project_id)
    photo = _photo_or_404(project_id, photo_id)
    try:
        path = storage.photo_file(project_id, photo)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Datei nicht gefunden.") from exc
    return FileResponse(path, media_type=photo.mime)


@router.get("/projects/{project_id}/preview/{spread_index}")
def preview_spread(
    project_id: str,
    spread_index: int,
    width: int = Query(default=1200, ge=64, le=4000),
) -> Response:
    project = _load_project(project_id)
    preset = _get_preset(project.preset_id)
    if spread_index < 0 or spread_index >= len(project.spreads):
        raise HTTPException(status_code=404, detail="Spread nicht gefunden.")

    from . import render

    try:
        png = render.render_spread_preview(project, preset, spread_index, width)
    except NotImplementedError as exc:
        raise _not_implemented(exc) from exc
    return Response(content=png, media_type="image/png")


@router.post("/projects/{project_id}/preflight")
def run_preflight(project_id: str) -> Any:
    project = _load_project(project_id)
    preset = _get_preset(project.preset_id)

    from . import preflight

    try:
        return preflight.run_preflight(project, preset)
    except NotImplementedError as exc:
        raise _not_implemented(exc) from exc


@router.post("/projects/{project_id}/export")
def start_export(
    project_id: str,
    kind: str = Query(default="print", pattern="^(print|flipbook)$"),
) -> dict[str, str]:
    _load_project(project_id)

    from . import export

    try:
        if kind == "flipbook":
            job_id = export.start_flipbook_export(project_id)
        else:
            job_id = export.start_export(project_id)
    except NotImplementedError as exc:
        raise _not_implemented(exc) from exc
    except (KeyError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail="Projekt nicht gefunden.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"job_id": job_id}


@router.get("/projects/{project_id}/export/{job_id}")
def export_status(project_id: str, job_id: str) -> Any:
    _load_project(project_id)

    from . import export

    try:
        return export.get_job(job_id)
    except NotImplementedError as exc:
        raise _not_implemented(exc) from exc
    except (KeyError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail="Export-Job nicht gefunden.") from exc


@router.get("/projects/{project_id}/export/{job_id}/download")
def export_download(project_id: str, job_id: str) -> FileResponse:
    _load_project(project_id)

    from . import export

    try:
        export.get_job(job_id)
        kind = export.job_kind(job_id)
        path = export.job_zip_path(job_id)
    except NotImplementedError as exc:
        raise _not_implemented(exc) from exc
    except (KeyError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail="Export nicht gefunden.") from exc
    suffix = "flipbook" if kind == "flipbook" else "export"
    return FileResponse(
        path,
        media_type="application/zip",
        filename=f"{project_id}-{suffix}.zip",
    )


@router.post("/projects/{project_id}/pages", response_model=Project)
def add_pages(project_id: str, payload: PageAdd) -> Project:
    project = _load_project(project_id)
    try:
        return storage.add_pages(project, payload.count)
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/projects/{project_id}/pages/insert", response_model=Project)
def insert_pages(project_id: str, payload: PageInsert) -> Project:
    project = _load_project(project_id)
    try:
        return storage.insert_pages(project, payload.after_spread, payload.count)
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/projects/{project_id}/pages/delete", response_model=Project)
def delete_pages(project_id: str, payload: PageDelete) -> Project:
    project = _load_project(project_id)
    try:
        return storage.delete_pages(project, payload.start_spread, payload.count)
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
