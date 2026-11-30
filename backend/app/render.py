"""Spread preview and inside-page PDF rendering (export milestone)."""
from __future__ import annotations

from pathlib import Path


def render_spread_preview(project, preset, spread_index: int, width_px: int = 1200) -> bytes:
    """Return a PNG preview of one spread."""
    raise NotImplementedError("render_spread_preview")


def render_inside_pdf(project, preset, out_path: str | Path, progress_cb=None) -> dict:
    """Render all inside pages as a single print-ready PDF."""
    raise NotImplementedError("render_inside_pdf")
