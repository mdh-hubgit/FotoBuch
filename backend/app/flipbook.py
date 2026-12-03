"""HTML5 flipbook export.

Renders every printed side with the existing Pillow preview pipeline, crops the
pages to trim size (no bleed), and packs a self-contained StPageFlip bundle
into a ZIP.  The result works offline in a browser on Android and iPad; no
server and no network access are required.
"""
from __future__ import annotations

import io
import json
import shutil
import tempfile
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw

from . import geometry, images, presets, render
from .config import ASSETS_DIR

FLIPBOOK_ASSETS_DIR = ASSETS_DIR / "flipbook"
PAGE_WIDTH_PX = 2000
WEBP_QUALITY = 82
PAGE_BACKGROUND = (255, 255, 255)
BLANK_BACKGROUND = (244, 239, 228)
# Under the cover photos, so a cover without photos still looks designed.
COVER_BACKGROUND = (18, 60, 56)
TEXT_ASSET_FILES = [
    "index.html",
    "flipbook.css",
    "flipbook.js",
    "stPageFlip.css",
    "page-flip.browser.js",
]
BINARY_ASSET_FILES = ["icon-180.png", "icon-192.png", "icon-512.png"]


# ------------------------------------------------------------------ helpers

def _load_photo(project_id: str, photo_id: str | None) -> Image.Image | None:
    if not photo_id:
        return None
    try:
        return images.open_oriented(project_id, photo_id).convert("RGB")
    except (KeyError, FileNotFoundError, OSError, ValueError):
        return None  # preflight handles the print export; keep the flipbook renderable


def _target_box(rect_mm, scale: float) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = rect_mm
    return (
        int(round(float(x0) * scale)),
        int(round(float(y0) * scale)),
        int(round(float(x1) * scale)),
        int(round(float(y1) * scale)),
    )


def _paste_cover_cropped(
    canvas: Image.Image,
    photo: Image.Image | None,
    rect_mm,
    scale: float,
    zoom: float = 1.0,
    focus_x: float = 0.5,
    focus_y: float = 0.5,
) -> None:
    if photo is None:
        return
    x0, y0, x1, y1 = rect_mm
    width_mm = max(1e-6, float(x1) - float(x0))
    height_mm = max(1e-6, float(y1) - float(y0))
    box = _target_box(rect_mm, scale)
    target_w = max(1, box[2] - box[0])
    target_h = max(1, box[3] - box[1])
    try:
        crop = geometry.cover_crop_box(
            photo.width, photo.height, width_mm, height_mm, zoom, focus_x, focus_y
        )
        cropped = photo.crop(crop).convert("RGB").resize(
            (target_w, target_h), Image.Resampling.LANCZOS
        )
    except (ValueError, OSError):
        return
    canvas.paste(cropped, (box[0], box[1]))


def _draw_text_block(
    draw: ImageDraw.ImageDraw,
    content: str,
    rect_mm,
    scale: float,
    font,
    line_height: float,
    color: tuple[int, int, int],
    valign: str = "middle",
    align: str = "center",
) -> None:
    if not content:
        return
    x0, y0, x1, y1 = _target_box(rect_mm, scale)
    rect_w = max(1.0, float(x1 - x0))
    rect_h = max(1.0, float(y1 - y0))

    def measure(text: str) -> float:
        return font.getlength(text)

    lines = render._wrap_text(content, rect_w, measure)
    if not lines:
        return
    line_h = font.size * line_height
    block_h = line_h * len(lines)
    if valign == "middle":
        top = y0 + max(0.0, (rect_h - block_h) / 2.0)
    elif valign == "bottom":
        top = y1 - block_h
    else:
        top = float(y0)

    for index, line in enumerate(lines):
        ty = top + index * line_h
        if align == "center":
            draw.text((x0 + rect_w / 2.0, ty), line, font=font, fill=color, anchor="ma")
        elif align == "right":
            draw.text((x1, ty), line, font=font, fill=color, anchor="ra")
        else:
            draw.text((x0, ty), line, font=font, fill=color, anchor="la")


def _save_webp(image: Image.Image, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "WEBP", quality=WEBP_QUALITY, method=4)


# ------------------------------------------------------------------- covers

def _render_cover_wrap(project, preset, page_px: int) -> tuple[Image.Image, dict]:
    """Render the full hardcover wrap with Pillow and return it plus geometry."""
    geo = presets.cover_geometry(preset, project.page_count, project.spine_override_mm)
    width_mm = float(geo["width_mm"])
    height_mm = float(geo["height_mm"])
    wrap_mm = float(geo["wrap_mm"])
    scale = float(page_px) / float(preset.trim_mm[0])

    canvas = Image.new(
        "RGB",
        (max(1, int(round(width_mm * scale))), max(1, int(round(height_mm * scale)))),
        COVER_BACKGROUND,
    )
    project_id = project.id
    cover = project.cover

    def draw_photo(photo_id: str | None, rect_mm) -> None:
        photo = _load_photo(project_id, photo_id)
        if photo is None:
            return
        try:
            _paste_cover_cropped(canvas, photo, rect_mm, scale)
        finally:
            photo.close()

    back = geo["back"]
    spine_rect = geo["spine"]
    front = geo["front"]

    draw_photo(cover.background_photo_id, (0.0, 0.0, width_mm, height_mm))
    # Mirror cover.py: photos extend into the wrap so the wrap is covered.
    draw_photo(cover.back_photo_id, (0.0, 0.0, back[2], height_mm))
    draw_photo(cover.spine_photo_id, (spine_rect[0], 0.0, spine_rect[2], height_mm))
    draw_photo(cover.front_photo_id, (front[0], 0.0, width_mm, height_mm))

    draw = ImageDraw.Draw(canvas)
    inset = max(10.0, wrap_mm * 0.5)
    fx0, fy0, fx1, fy1 = front
    front_h = fy1 - fy0

    title = cover.title or ""
    if title:
        longest = max(title.split("\n"), key=len)
        size_pt = 54.0
        max_width_px = max(10.0, (float(fx1) - float(fx0) - 2.0 * inset) * scale)
        font = render._pil_font("sans", "bold", False, 1)
        while size_pt > 18.0:
            font = render._pil_font(
                "sans", "bold", False,
                max(1, int(round(size_pt * geometry.MM_PER_INCH / geometry.PT_PER_INCH * scale))),
            )
            if font.getlength(longest) <= max_width_px:
                break
            size_pt -= 2.0
        _draw_text_block(
            draw, title,
            (fx0 + inset, fy0 + inset, fx1 - inset, fy0 + inset + front_h * 0.5 - inset),
            scale, font, 1.2, render._hex_to_rgb(cover.title_color or "#ffffff"),
            valign="middle",
        )

    if cover.subtitle:
        font = render._pil_font(
            "sans", "normal", False,
            max(1, int(round(18.0 * geometry.MM_PER_INCH / geometry.PT_PER_INCH * scale))),
        )
        _draw_text_block(
            draw, cover.subtitle,
            (fx0 + inset, fy0 + inset + front_h * 0.5, fx1 - inset, fy1 - inset),
            scale, font, 1.3, render._hex_to_rgb(cover.text_color or "#ffffff"),
            valign="middle",
        )

    # The printed barcode box is intentionally not part of the digital edition.
    return canvas, geo


def _crop_cover(wrap: Image.Image, rect_mm, scale: float) -> Image.Image:
    x0, y0, x1, y1 = _target_box(rect_mm, scale)
    return wrap.crop((x0, y0, x1, y1)).convert("RGB")


# ---------------------------------------------------------------- interiors

def _render_interior_pages(
    project,
    preset,
    pages_dir: Path,
    page_px: int,
    progress_cb=None,
) -> list[dict]:
    trim_w = float(preset.trim_mm[0])
    spreads = project.spreads
    total = max(1, len(spreads))
    entries: list[dict] = []

    for index, spread in enumerate(spreads):
        png = render.render_spread_preview(project, preset, index, width_px=page_px * 2)
        with Image.open(io.BytesIO(png)) as spread_img:
            spread_img.load()
            width, height = spread_img.size
            half = width // 2
            sides = {
                "left": spread_img.crop((0, 0, half, height)),
                "right": spread_img.crop((width - half, 0, width, height)),
            }
            for side in ("left", "right"):
                page_no = spread.left_page if side == "left" else spread.right_page
                if page_no is None:
                    entries.append({"blank": True, "label": "Umschlag innen"})
                    continue
                filename = f"page-{page_no:03d}.webp"
                _save_webp(sides[side], pages_dir / filename)
                entries.append(
                    {
                        "src": f"pages/{filename}",
                        "label": str(page_no),
                        "density": "soft",
                        "blank": False,
                    }
                )
        if progress_cb is not None:
            progress_cb((index + 1) / total)

    # ``page_px`` is per printed side; ``trim_w`` only documents the intent.
    _ = trim_w
    return entries


# ------------------------------------------------------------------ bundle

def _write_text_assets(bundle: Path, title: str, page_total: int) -> None:
    import html

    for name in TEXT_ASSET_FILES:
        source = FLIPBOOK_ASSETS_DIR / name
        if not source.is_file():
            raise FileNotFoundError(f"Flipbook-Vorlage fehlt: {source}")
        target = bundle / name
        if name == "index.html":
            text = source.read_text(encoding="utf-8")
            safe_title = html.escape(title or "Fotobuch")
            text = text.replace("__TITLE__", safe_title)
            text = text.replace("__PAGES__", str(page_total))
            target.write_text(text, encoding="utf-8")
        else:
            shutil.copy2(source, target)

    for name in BINARY_ASSET_FILES:
        source = FLIPBOOK_ASSETS_DIR / name
        if not source.is_file():
            raise FileNotFoundError(f"Flipbook-Grafik fehlt: {source}")
        shutil.copy2(source, bundle / name)

    manifest = {
        "name": title or "Fotobuch",
        "short_name": (title or "Fotobuch")[:24],
        "start_url": "./index.html",
        "scope": "./",
        "display": "standalone",
        "orientation": "any",
        "background_color": "#0b1f1d",
        "theme_color": "#0d2b28",
        "icons": [
            {"src": "icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        ],
    }
    (bundle / "manifest.webmanifest").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _write_readme(bundle: Path, title: str) -> None:
    content = f"""Fotobuch: {title}

Dieses ZIP enthält ein eigenständiges HTML5-Flipbook. Es benötigt keinen
Server und keine Internetverbindung.

Öffnen am Computer
  1. ZIP entpacken.
  2. index.html im Browser öffnen.

Android
  1. ZIP entpacken (z. B. mit der Dateien-App).
  2. index.html mit Chrome öffnen.

iPad
  1. ZIP in der Dateien-App entpacken.
  2. index.html antippen. Falls die Vorschau kein Buch anzeigt, die Datei
     über "Teilen" in Safari öffnen oder eine Dateimanager-App verwenden,
     die lokale HTML-Dateien im Browser startet.

Blättern: wischen, Pfeiltasten, Slider oder Seitenübersicht.
"""
    (bundle / "LIESMICH.txt").write_text(content, encoding="utf-8")


def _write_book_js(bundle: Path, title: str, pages: list[dict]) -> None:
    data = {"title": title or "Fotobuch", "pages": pages}
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("</", "<\\/")
    (bundle / "book.js").write_text(
        "window.FOTOBOOK = " + payload + ";\n", encoding="utf-8"
    )


def _zip_bundle(bundle: Path, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w") as zf:
        for path in sorted(bundle.rglob("*")):
            if not path.is_file():
                continue
            arcname = path.relative_to(bundle).as_posix()
            if path.suffix.lower() in (".webp", ".png", ".jpg", ".jpeg"):
                zf.write(path, arcname, compress_type=zipfile.ZIP_STORED)
            else:
                zf.write(path, arcname, compress_type=zipfile.ZIP_DEFLATED)


# -------------------------------------------------------------------- main

def build_flipbook_zip(
    project,
    preset,
    out_path,
    page_px: int | None = None,
    progress_cb=None,
) -> dict:
    """Render ``project`` into a self-contained flipbook ZIP."""
    out_path = Path(out_path)
    page_px = max(600, int(page_px if page_px is not None else PAGE_WIDTH_PX))
    tmpdir = Path(tempfile.mkdtemp(prefix=f"fotobuch-flipbook-{project.id}-"))
    bundle = tmpdir / "bundle"
    pages_dir = bundle / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)

    def report(value: float, message: str | None = None) -> None:
        if progress_cb is not None:
            progress_cb(max(0.0, min(1.0, value)), message)

    try:
        report(0.02, "Cover rendern…")
        wrap, geo = _render_cover_wrap(project, preset, page_px)
        scale = float(page_px) / float(preset.trim_mm[0])
        _save_webp(_crop_cover(wrap, geo["front"], scale), pages_dir / "cover-front.webp")
        _save_webp(_crop_cover(wrap, geo["back"], scale), pages_dir / "cover-back.webp")
        wrap.close()

        report(0.10, "Seiten rendern…")
        interior = _render_interior_pages(
            project,
            preset,
            pages_dir,
            page_px,
            progress_cb=lambda frac: report(0.10 + 0.78 * frac, "Seiten rendern…"),
        )

        pages: list[dict] = [
            {
                "src": "pages/cover-front.webp",
                "label": "Cover",
                "density": "hard",
                "blank": False,
            }
        ]
        pages.extend(interior)
        pages.append(
            {
                "src": "pages/cover-back.webp",
                "label": "Rückseite",
                "density": "hard",
                "blank": False,
            }
        )

        report(0.90, "Buch zusammenstellen…")
        _write_text_assets(bundle, project.title, len(pages))
        _write_book_js(bundle, project.title, pages)
        _write_readme(bundle, project.title)

        report(0.96, "ZIP schreiben…")
        _zip_bundle(bundle, out_path)
        report(1.0, "Fertig.")

        return {
            "pages": len(pages),
            "inner_pages": project.page_count,
            "bytes": out_path.stat().st_size if out_path.exists() else 0,
            "page_width": page_px,
        }
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
