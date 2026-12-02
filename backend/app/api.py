"""HTTP routes for Fotobuch Studio."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse

from . import images, layouts, presets, storage
from .models import (
    PageAdd,
    PhotoAsset,
    Project,
    ProjectCreate,
    ProjectSummary,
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
        for preset in sorted(presets.load_presets().values(), key=lambda p: p.id)
    ]


@router.get("/presets/{preset_id}")
def get_preset(preset_id: str) -> dict[str, Any]:
    return _get_preset(preset_id).model_dump(mode="json")


@router.get("/layouts")
def get_layouts() -> dict[str, Any]:
    return layouts.layouts_payload()


@router.get("/projects", response_model=list[ProjectSummary])
def list_projects() -> list[ProjectSummary]:
    return storage.list_projects()


@router.post("/projects", response_model=Project, status_code=201)
def create_project(payload: ProjectCreate) -> Project:
    try:
        return storage.create_project(payload.title, payload.preset_id, payload.page_count)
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
    return storage.save_project(payload)


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: str) -> Response:
    _load_project(project_id)
    try:
        storage.delete_project(project_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Projekt nicht gefunden.") from exc
    return Response(status_code=204)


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
def start_export(project_id: str) -> dict[str, str]:
    _load_project(project_id)

    from . import export

    try:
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
        path = export.job_zip_path(job_id)
    except NotImplementedError as exc:
        raise _not_implemented(exc) from exc
    except (KeyError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail="Export nicht gefunden.") from exc
    return FileResponse(
        path,
        media_type="application/zip",
        filename=f"{project_id}-export.zip",
    )


@router.post("/projects/{project_id}/pages", response_model=Project)
def add_pages(project_id: str, payload: PageAdd) -> Project:
    project = _load_project(project_id)
    try:
        return storage.add_pages(project, payload.count)
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
