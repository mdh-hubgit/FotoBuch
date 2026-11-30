"""Export job manager (export milestone)."""
from __future__ import annotations

from pathlib import Path


def start_export(project_id: str) -> str:
    raise NotImplementedError("start_export")


def get_job(job_id: str):
    raise NotImplementedError("get_job")


def job_zip_path(job_id: str) -> Path:
    raise NotImplementedError("job_zip_path")
