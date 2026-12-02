"""Bildordner scannen, Thumbnails und skalierte Ausgaben liefern."""

import hashlib
import os
import tempfile

from PIL import Image, ImageOps

from . import settings

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

_thumb_cache_dir = os.path.join(tempfile.gettempdir(), "fotobuch_cache")


def _safe_path(folder, name):
    base = os.path.realpath(folder)
    full = os.path.realpath(os.path.join(base, name))
    if not full.startswith(base + os.sep):
        raise ValueError("Pfad außerhalb des Fotobuch-Ordners")
    return full


def list_images(folder):
    if not folder or not os.path.isdir(folder):
        return []
    out = []
    for root, dirs, files in os.walk(folder):
        dirs.sort()
        for f in sorted(files):
            ext = os.path.splitext(f)[1].lower()
            if ext in settings.IMAGE_EXTS:
                rel = os.path.relpath(os.path.join(root, f), folder)
                out.append(rel.replace(os.sep, "/"))
    return out


def _cached_path(name, mtime, prefix, max_px):
    h = hashlib.sha1(f"{name}|{mtime}|{prefix}".encode()).hexdigest()[:20]
    return os.path.join(_thumb_cache_dir, f"{prefix}_{h}.jpg")


def scaled_image(folder, name, max_px, mtime=None):
    """Liefert Pfad einer auf max_px verkleinerten JPEG-Kopie (EXIF-rotiert, gecached)."""
    full = _safe_path(folder, name)
    if mtime is None:
        mtime = os.path.getmtime(full)
    os.makedirs(_thumb_cache_dir, exist_ok=True)
    cached = _cached_path(name, mtime, f"s{max_px}", max_px)
    if os.path.isfile(cached):
        return cached
    with Image.open(full) as im:
        im = ImageOps.exif_transpose(im)
        im = im.convert("RGB")
        im.thumbnail((max_px, max_px), Image.LANCZOS)
        im.save(cached, "JPEG", quality=85)
    return cached


def image_size(folder, name):
    full = _safe_path(folder, name)
    with Image.open(full) as im:
        im = ImageOps.exif_transpose(im)
        return im.size


def cover_crop(folder, name, crop, w_mm, h_mm, dpi=settings.TARGET_DPI):
    """Beschneidet ein Bild 'cover'-artig auf das Slot-Seitenverhältnis.

    Berücksichtigt Fokus (fx, fy in 0..1) und zoom (>=1).
    Gibt Pfad einer temporären JPEG-Datei in Zielpixelgröße zurück.
    """
    full = _safe_path(folder, name)
    with Image.open(full) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        iw, ih = im.size
        target_w = max(1, int(round(w_mm / 25.4 * dpi)))
        target_h = max(1, int(round(h_mm / 25.4 * dpi)))
        base = max(target_w / iw, target_h / ih)
        scale = base * max(1.0, float(crop.get("zoom", 1.0)))
        sw, sh = iw * scale, ih * scale
        fx = min(1.0, max(0.0, float(crop.get("fx", 0.5))))
        fy = min(1.0, max(0.0, float(crop.get("fy", 0.5))))
        cx = fx * sw
        cy = fy * sh
        left = min(max(0.0, cx - target_w / 2), max(0.0, sw - target_w))
        top = min(max(0.0, cy - target_h / 2), max(0.0, sh - target_h))
        box = (
            int(left / scale), int(top / scale),
            int((left + target_w) / scale), int((top + target_h) / scale),
        )
        im = im.crop(box)
        os.makedirs(_thumb_cache_dir, exist_ok=True)
        key = hashlib.sha1(f"{full}|{mtime_or_0(full)}|{box}|{target_w}x{target_h}".encode()).hexdigest()[:24]
        out = os.path.join(_thumb_cache_dir, f"crop_{key}.jpg")
        if not os.path.isfile(out):
            im.save(out, "JPEG", quality=92)
        return out


def mtime_or_0(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0
