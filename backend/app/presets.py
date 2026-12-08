from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from .config import PRESETS_DIR


class SpineSettings(BaseModel):
    mode: Literal["formula", "fixed"] = "formula"
    sheet_thickness_mm: float = 0.2
    board_allowance_mm: float = 4.0
    min_spine_mm: float = 6.0
    max_spine_mm: float = 40.0
    fixed_mm: float | None = None
    verified: bool = False
    note: str = ""


class BarcodeSettings(BaseModel):
    enabled: bool = True
    width_mm: float = 45.0
    height_mm: float = 30.0
    margin_mm: float = 10.0
    note: str = ""


class CoverSettings(BaseModel):
    wrap_mm: float = 15.0
    bleed_mm: float = 0.0
    spine: SpineSettings = Field(default_factory=SpineSettings)
    barcode: BarcodeSettings = Field(default_factory=BarcodeSettings)


class Preset(BaseModel):
    id: str
    provider: str
    product: str
    format_label: str
    trim_mm: tuple[float, float]
    bleed_mm: float
    safe_mm: float
    gutter_mm: float
    min_pages: int
    max_pages: int
    default_pages: int
    page_step: int
    page_remainder: int
    first_page_side: Literal["left", "right"] = "right"
    color_policy: Literal["srgb", "cmyk"] = "srgb"
    icc_profile: str = "sRGB.icc"
    pdf_version: str = "1.3"
    min_dpi: int = 90
    recommended_dpi: int = 300
    crop_marks: bool = False
    page_mode: Literal["single", "spread"] = "single"
    hardcover: bool = True
    legacy: bool = False
    cover: CoverSettings = Field(default_factory=CoverSettings)
    notes: list[str] = Field(default_factory=list)


@lru_cache(maxsize=1)
def load_presets() -> dict[str, Preset]:
    presets: dict[str, Preset] = {}
    for path in sorted(PRESETS_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        preset = Preset.model_validate(data)
        presets[preset.id] = preset
    return presets


def get_preset(preset_id: str) -> Preset:
    presets = load_presets()
    if preset_id not in presets:
        raise KeyError(f"unknown preset: {preset_id}")
    return presets[preset_id]


def default_preset() -> Preset:
    """The preset offered for new books; legacy formats stay loadable only."""
    presets = load_presets()
    selectable = [preset for preset in presets.values() if not preset.legacy]
    return sorted(selectable or list(presets.values()), key=lambda preset: preset.id)[0]


def validate_page_count(preset: Preset, page_count: int) -> str | None:
    if page_count < preset.min_pages:
        return f"Mindestens {preset.min_pages} Seiten für {preset.product}."
    if page_count > preset.max_pages:
        return f"Maximal {preset.max_pages} Seiten für {preset.product}."
    if page_count % preset.page_step != preset.page_remainder:
        allowed = [
            n for n in range(preset.min_pages, min(preset.max_pages, page_count + 12) + 1)
            if n % preset.page_step == preset.page_remainder
        ]
        return (
            f"Seitenzahl muss {preset.page_remainder} modulo {preset.page_step} sein "
            f"(z. B. {', '.join(map(str, allowed[:4]))})."
        )
    return None


def spine_mm(preset: Preset, page_count: int, override_mm: float | None = None) -> float:
    if override_mm is not None:
        return round(float(override_mm), 2)
    spine = preset.cover.spine
    if spine.mode == "fixed" and spine.fixed_mm:
        value = spine.fixed_mm
    else:
        value = (page_count / 2.0) * spine.sheet_thickness_mm + spine.board_allowance_mm
    return round(min(spine.max_spine_mm, max(spine.min_spine_mm, value)), 2)


def cover_geometry(preset: Preset, page_count: int,
                   override_spine_mm: float | None = None) -> dict:
    trim_w, trim_h = preset.trim_mm
    wrap = preset.cover.wrap_mm
    spine = spine_mm(preset, page_count, override_spine_mm)
    width = 2.0 * trim_w + spine + 2.0 * wrap
    height = trim_h + 2.0 * wrap

    back = (wrap, wrap, wrap + trim_w, wrap + trim_h)
    spine_rect = (wrap + trim_w, wrap, wrap + trim_w + spine, wrap + trim_h)
    front = (wrap + trim_w + spine, wrap, wrap + 2.0 * trim_w + spine, wrap + trim_h)
    trim_box = (wrap, wrap, wrap + 2.0 * trim_w + spine, wrap + trim_h)

    barcode = None
    if preset.cover.barcode.enabled:
        b = preset.cover.barcode
        barcode = (
            back[2] - b.margin_mm - b.width_mm,
            back[3] - b.margin_mm - b.height_mm,
            back[2] - b.margin_mm,
            back[3] - b.margin_mm,
        )

    return {
        "width_mm": round(width, 2),
        "height_mm": round(height, 2),
        "spine_mm": spine,
        "wrap_mm": wrap,
        "back": back,
        "spine": spine_rect,
        "front": front,
        "trim_box": trim_box,
        "barcode": barcode,
        "page_count": page_count,
    }


def preset_summary(preset: Preset) -> dict:
    return {
        "id": preset.id,
        "provider": preset.provider,
        "product": preset.product,
        "format_label": preset.format_label,
        "trim_mm": preset.trim_mm,
        "min_pages": preset.min_pages,
        "max_pages": preset.max_pages,
        "default_pages": preset.default_pages,
        "page_step": preset.page_step,
        "page_remainder": preset.page_remainder,
        "color_policy": preset.color_policy,
        "legacy": preset.legacy,
    }
