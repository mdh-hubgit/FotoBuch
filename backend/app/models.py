from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .config import DEFAULT_BOOKS_DIR

Rect = tuple[float, float, float, float]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PageLayouts(BaseModel):
    left: str = "blank"
    right: str = "blank"


class ImageSlot(BaseModel):
    id: str
    rect: Rect
    photo_id: str | None = None
    zoom: float = Field(default=1.0, ge=1.0, le=20.0)
    focus_x: float = Field(default=0.5, ge=0.0, le=1.0)
    focus_y: float = Field(default=0.5, ge=0.0, le=1.0)
    role: Literal["photo", "background", "free"] = "photo"
    # "cover" = cropped/filled (Ausschnitt), "contain" = whole photo visible.
    fit: Literal["cover", "contain"] = "cover"

    @field_validator("rect")
    @classmethod
    def _rect_valid(cls, value: Rect) -> Rect:
        x0, y0, x1, y1 = value
        if x1 <= x0 or y1 <= y0:
            raise ValueError("rect must have x1 > x0 and y1 > y0")
        return value


class TextElement(BaseModel):
    id: str
    rect: Rect
    content: str = "Text"
    font: Literal["sans", "serif"] = "serif"
    size_pt: float = Field(default=24.0, ge=4.0, le=200.0)
    line_height: float = Field(default=1.3, ge=0.8, le=3.0)
    color: str = "#111111"
    align: Literal["left", "center", "right"] = "left"
    valign: Literal["top", "middle", "bottom"] = "top"
    weight: Literal["normal", "bold"] = "normal"
    italic: bool = False

    @field_validator("rect")
    @classmethod
    def _rect_valid(cls, value: Rect) -> Rect:
        x0, y0, x1, y1 = value
        if x1 <= x0 or y1 <= y0:
            raise ValueError("rect must have x1 > x0 and y1 > y0")
        return value

    @field_validator("color")
    @classmethod
    def _color_valid(cls, value: str) -> str:
        value = value.strip()
        if len(value) != 7 or not value.startswith("#"):
            raise ValueError("color must be #rrggbb")
        int(value[1:], 16)
        return value.lower()


class Spread(BaseModel):
    id: str
    left_page: int | None = None
    right_page: int | None = None
    page_layouts: PageLayouts = Field(default_factory=PageLayouts)
    spread_layout: Literal["none", "hero", "background"] = "none"
    slots: list[ImageSlot] = Field(default_factory=list)
    texts: list[TextElement] = Field(default_factory=list)

    @field_validator("right_page")
    @classmethod
    def _pages_present(cls, value: int | None) -> int | None:
        if value is not None and value < 1:
            raise ValueError("page numbers are 1-based")
        return value


class Cover(BaseModel):
    front_photo_id: str | None = None
    back_photo_id: str | None = None
    spine_photo_id: str | None = None
    background_photo_id: str | None = None
    title: str = ""
    subtitle: str = ""
    spine_text: str = ""
    title_color: str = "#ffffff"
    text_color: str = "#ffffff"

    @field_validator("title_color", "text_color")
    @classmethod
    def _color_valid(cls, value: str) -> str:
        value = value.strip()
        if len(value) != 7 or not value.startswith("#"):
            raise ValueError("color must be #rrggbb")
        int(value[1:], 16)
        return value.lower()


class Project(BaseModel):
    schema_version: int = 1
    id: str
    title: str
    preset_id: str
    page_count: int = Field(ge=1)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    spine_override_mm: float | None = Field(default=None, ge=1.0, le=60.0)
    spreads: list[Spread] = Field(default_factory=list)
    cover: Cover = Field(default_factory=Cover)


class ProjectSummary(BaseModel):
    id: str
    title: str
    preset_id: str
    page_count: int
    updated_at: datetime
    cover_thumb_url: str | None = None
    path: str | None = None
    location: str | None = None
    missing: bool = False


class ProjectCreate(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    preset_id: str
    page_count: int | None = None
    parent_dir: str | None = None
    folder_name: str | None = None


class AppSettings(BaseModel):
    default_parent_dir: str = str(DEFAULT_BOOKS_DIR)
    last_parent_dir: str | None = None


class LibraryEntry(BaseModel):
    id: str
    path: str
    title: str
    preset_id: str
    page_count: int
    updated_at: datetime
    registered_at: datetime


class PickDirectoryRequest(BaseModel):
    start_dir: str | None = None
    title: str = "Ordner waehlen"


class LibraryImportRequest(BaseModel):
    path: str


class RelocateRequest(BaseModel):
    path: str


class SettingsUpdate(BaseModel):
    last_parent_dir: str | None = None


class PageAdd(BaseModel):
    count: int = 4


class PageInsert(BaseModel):
    count: int = 4
    after_spread: int = Field(ge=0)


class PageDelete(BaseModel):
    count: int = 4
    start_spread: int = Field(ge=0)


class PhotoAsset(BaseModel):
    id: str
    filename: str
    original_name: str
    width: int
    height: int
    mime: str
    bytes: int
    sha256: str
    created_at: datetime = Field(default_factory=utcnow)


class PreflightIssue(BaseModel):
    severity: Literal["error", "warning", "info"]
    code: str
    message: str
    spread_index: int | None = None
    element_id: str | None = None


class PreflightReport(BaseModel):
    ok: bool
    errors: list[PreflightIssue] = Field(default_factory=list)
    warnings: list[PreflightIssue] = Field(default_factory=list)
    infos: list[PreflightIssue] = Field(default_factory=list)
    stats: dict[str, float | int | str] = Field(default_factory=dict)


class ExportJobStatus(BaseModel):
    id: str
    status: Literal["queued", "running", "done", "error"] = "queued"
    progress: float = 0.0
    message: str = ""
    error: str | None = None
    files: list[str] = Field(default_factory=list)
