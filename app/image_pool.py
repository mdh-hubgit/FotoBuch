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


def scaled_image(folder, name, max_px, mtime=None):
    """Liefert Pfad einer auf max_px verkleinerten JPEG-Kopie (EXIF-rotiert, gecached)."""
    full = _safe_path(folder, name)
    if mtime is None:
        mtime = os.path.getmtime(full)
    os.makedirs(_thumb_cache_dir, exist_ok=True)
    h = hashlib.sha1(f"{name}|{mtime}|s{max_px}".encode()).hexdigest()[:20]
    cached = os.path.join(_thumb_cache_dir, f"s{max_px}_{h}.jpg")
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


def crop_image(folder, name, crop, w_mm, h_mm, dpi=settings.TARGET_DPI, bg=(255, 255, 255)):
    """Rendert ein Bild in einen Rahmen der Größe w_mm x h_mm.

    zoom >= 1: Bild füllt den Rahmen (Cover-Crop), Verschiebung über fx/fy.
    zoom < 1: Bild ist kleiner als der Rahmen; der Rest zeigt die
    Hintergrundfarbe bg (Rand-Effekt).
    Gibt Pfad der gerenderten JPEG-Datei zurück.
    """
    full = _safe_path(folder, name)
    bg = tuple(
        int(round(255 * c)) if isinstance(c, float) and c <= 1 else int(c)
        for c in bg)
    with Image.open(full) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        iw, ih = im.size
        W = max(1, int(round(w_mm / 25.4 * dpi)))
        H = max(1, int(round(h_mm / 25.4 * dpi)))
        zoom = max(0.1, float(crop.get("zoom", 1.0)))
        scale = max(W / iw, H / ih) * zoom
        sw, sh = iw * scale, ih * scale
        fx = min(1.0, max(0.0, float(crop.get("fx", 0.5))))
        fy = min(1.0, max(0.0, float(crop.get("fy", 0.5))))
        tx = fx * (sw - W)
        ty = fy * (sh - H)
        canvas = Image.new("RGB", (W, H), bg)
        canvas.paste(im, (int(round(tx)), int(round(ty))))
        os.makedirs(_thumb_cache_dir, exist_ok=True)
        mtime = os.path.getmtime(full)
        key = hashlib.sha1(
            f"{full}|{mtime}|{W}x{H}|{zoom:.4f}|{fx:.4f}|{fy:.4f}|{bg}".encode()
        ).hexdigest()[:24]
        out = os.path.join(_thumb_cache_dir, f"crop_{key}.jpg")
        if not os.path.isfile(out):
            canvas.save(out, "JPEG", quality=92)
        return out
