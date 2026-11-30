from __future__ import annotations

import hashlib
import io
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from .models import PhotoAsset
from .storage import (
    add_photo,
    get_photo,
    load_photos,
    photo_file,
    photos_dir,
    thumbnail_file,
    thumbnails_dir,
)

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp"}
MAX_UPLOAD_BYTES = 80 * 1024 * 1024


def _normalise_extension(filename: str, image_format: str | None) -> str:
    ext = Path(filename).suffix.lower()
    if ext == ".jpeg":
        ext = ".jpg"
    if ext == ".tif":
        ext = ".tiff"
    if ext in ALLOWED_EXTENSIONS:
        return ext
    by_format = {
        "JPEG": ".jpg",
        "PNG": ".png",
        "WEBP": ".webp",
        "TIFF": ".tiff",
        "BMP": ".bmp",
    }
    if image_format in by_format:
        return by_format[image_format]
    raise ValueError("Nicht unterstütztes Bildformat. Erlaubt: JPG, PNG, WEBP, TIFF, BMP.")


def import_photo(project_id: str, filename: str, content_type: str | None,
                 data: bytes) -> PhotoAsset:
    if not data:
        raise ValueError("Leere Datei.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("Bild ist größer als 80 MB.")

    digest = hashlib.sha256(data).hexdigest()
    for existing in load_photos(project_id):
        if existing.sha256 == digest:
            return existing

    try:
        with Image.open(io.BytesIO(data)) as img:
            img.load()
            oriented = ImageOps.exif_transpose(img)
            width, height = oriented.size
            image_format = img.format
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError("Datei ist kein lesbares Bild.") from exc

    ext = _normalise_extension(filename, image_format)
    photo_id = digest[:16]
    stored_name = f"{photo_id}{ext}"

    target = photos_dir(project_id) / stored_name
    target.write_bytes(data)

    try:
        with Image.open(target) as img:
            oriented = ImageOps.exif_transpose(img).convert("RGB")
            oriented.thumbnail((480, 480), Image.Resampling.LANCZOS)
            thumb_path = thumbnails_dir(project_id) / f"{photo_id}.jpg"
            oriented.save(thumb_path, "JPEG", quality=85, optimize=True)
    except Exception:
        target.unlink(missing_ok=True)
        raise

    photo = PhotoAsset(
        id=photo_id,
        filename=stored_name,
        original_name=Path(filename).name,
        width=width,
        height=height,
        mime=content_type or (Image.MIME.get(image_format or "", "image/jpeg")),
        bytes=len(data),
        sha256=digest,
    )
    add_photo(project_id, photo)
    return photo


def photo_path(project_id: str, photo_id: str) -> Path:
    return photo_file(project_id, get_photo(project_id, photo_id))


def thumbnail_path(project_id: str, photo_id: str) -> Path:
    get_photo(project_id, photo_id)
    return thumbnail_file(project_id, photo_id)


def open_oriented(project_id: str, photo_id: str) -> Image.Image:
    path = photo_path(project_id, photo_id)
    img = Image.open(path)
    img.load()
    return ImageOps.exif_transpose(img)
