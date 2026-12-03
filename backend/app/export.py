"""In-process export job manager (threading + lock)."""
from __future__ import annotations

import json
import tempfile
import threading
import zipfile
from pathlib import Path
from uuid import uuid4

from . import cover, flipbook, preflight, presets, render, storage
from .models import ExportJobStatus

_LOCK = threading.Lock()
_JOBS: dict[str, ExportJobStatus] = {}
_ZIPS: dict[str, Path] = {}
_TMPDIRS: dict[str, Path] = {}
_KINDS: dict[str, str] = {}

ZIP_CONTENTS = ["inside.pdf", "cover.pdf", "preflight.json"]
FLIPBOOK_CONTENTS = ["index.html", "book.js", "pages/", "LIESMICH.txt"]


def _set(job_id: str, **fields) -> None:
    with _LOCK:
        job = _JOBS[job_id]
        for key, value in fields.items():
            setattr(job, key, value)


def start_export(project_id: str) -> str:
    """Validate the project, then start a background export job; return job_id."""
    project = storage.load_project(project_id)
    preset = presets.get_preset(project.preset_id)
    report = preflight.run_preflight(project, preset)
    if not report.ok:
        details = "; ".join(issue.message for issue in report.errors[:3])
        raise ValueError(f"Export durch Preflight blockiert: {details}")

    job_id = uuid4().hex
    with _LOCK:
        _JOBS[job_id] = ExportJobStatus(id=job_id, status="queued", progress=0.0,
                                        message="Wartend…", error=None, files=[])
        _KINDS[job_id] = "print"
    thread = threading.Thread(target=_run, args=(job_id, project_id), daemon=True)
    thread.start()
    return job_id


def start_flipbook_export(project_id: str) -> str:
    """Start a digital flipbook export.  No print preflight gate: the HTML
    edition is a preview and may intentionally contain unfinished pages."""
    project = storage.load_project(project_id)
    presets.get_preset(project.preset_id)  # unknown preset -> KeyError

    job_id = uuid4().hex
    with _LOCK:
        _JOBS[job_id] = ExportJobStatus(id=job_id, status="queued", progress=0.0,
                                        message="Wartend…", error=None, files=[])
        _KINDS[job_id] = "flipbook"
    thread = threading.Thread(target=_run_flipbook, args=(job_id, project_id), daemon=True)
    thread.start()
    return job_id


def job_kind(job_id: str) -> str:
    with _LOCK:
        if job_id not in _JOBS:
            raise KeyError(job_id)
        return _KINDS.get(job_id, "print")


def get_job(job_id: str) -> ExportJobStatus:
    with _LOCK:
        job = _JOBS.get(job_id)
        if job is None:
            raise KeyError(job_id)
        return job.model_copy()


def job_zip_path(job_id: str) -> Path:
    with _LOCK:
        if job_id not in _JOBS:
            raise KeyError(job_id)
        path = _ZIPS.get(job_id)
    if path is None or not Path(path).is_file():
        raise FileNotFoundError(job_id)
    return Path(path)


def _run(job_id: str, project_id: str) -> None:
    tmpdir: Path | None = None
    try:
        _set(job_id, status="running", progress=0.01, message="Export gestartet…")

        project = storage.load_project(project_id)
        preset = presets.get_preset(project.preset_id)

        tmpdir = Path(tempfile.mkdtemp(prefix=f"fotobuch-export-{project_id}-"))
        with _LOCK:
            _TMPDIRS[job_id] = tmpdir

        inside_path = tmpdir / "inside.pdf"
        cover_path = tmpdir / "cover.pdf"
        preflight_path = tmpdir / "preflight.json"
        zip_path = tmpdir / f"fotobuch-{project_id}.zip"

        # ---- inside pages (progress 0.02..0.70)
        def on_progress(frac: float) -> None:
            try:
                frac = max(0.0, min(1.0, float(frac)))
            except (TypeError, ValueError):
                frac = 0.0
            _set(job_id, progress=0.02 + frac * 0.68, message="Innenseiten…")

        _set(job_id, progress=0.02, message="Innenseiten rendern…")
        inside_stats = render.render_inside_pdf(project, preset, inside_path, progress_cb=on_progress)

        # ---- cover (0.70..0.85)
        _set(job_id, progress=0.72, message="Cover rendern…")
        cover_stats = cover.render_cover_pdf(project, preset, cover_path)

        # ---- preflight (0.85..0.90)
        _set(job_id, progress=0.86, message="Preflight…")
        report = preflight.run_preflight(project, preset)
        preflight_path.write_text(
            json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        # ---- zip (0.90..1.0)
        _set(job_id, progress=0.92, message="ZIP schreiben…")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(inside_path, "inside.pdf")
            zf.write(cover_path, "cover.pdf")
            zf.write(preflight_path, "preflight.json")

        with _LOCK:
            _ZIPS[job_id] = zip_path
        _set(
            job_id, status="done", progress=1.0, message="Fertig.", error=None,
            files=list(ZIP_CONTENTS),
        )
    except Exception as exc:  # noqa: BLE001 - report any failure into status
        _set(job_id, status="error", error=f"{type(exc).__name__}: {exc}",
             message="Export fehlgeschlagen.")


def _run_flipbook(job_id: str, project_id: str) -> None:
    tmpdir: Path | None = None
    try:
        _set(job_id, status="running", progress=0.01, message="Flipbook wird vorbereitet…")

        project = storage.load_project(project_id)
        preset = presets.get_preset(project.preset_id)

        tmpdir = Path(tempfile.mkdtemp(prefix=f"fotobuch-flipbook-{project_id}-"))
        with _LOCK:
            _TMPDIRS[job_id] = tmpdir
        zip_path = tmpdir / f"fotobuch-{project_id}-flipbook.zip"

        def on_progress(frac: float, message: str | None = None) -> None:
            try:
                value = max(0.01, min(0.99, float(frac)))
            except (TypeError, ValueError):
                value = 0.01
            _set(job_id, progress=value, message=message or "Flipbook rendern…")

        flipbook.build_flipbook_zip(
            project, preset, zip_path, progress_cb=on_progress
        )

        with _LOCK:
            _ZIPS[job_id] = zip_path
        _set(
            job_id, status="done", progress=1.0, message="Fertig.", error=None,
            files=list(FLIPBOOK_CONTENTS),
        )
    except Exception as exc:  # noqa: BLE001 - report any failure into status
        _set(job_id, status="error", error=f"{type(exc).__name__}: {exc}",
             message="Flipbook-Export fehlgeschlagen.")
