"""Cover PDF rendering (export milestone)."""
from __future__ import annotations

from pathlib import Path


def render_cover_pdf(project, preset, out_path: str | Path) -> dict:
    """Render the hardcover wrap as one PDF page."""
    raise NotImplementedError("render_cover_pdf")
