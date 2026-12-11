"""Spread preview (Pillow) and inside-page PDF rendering (ReportLab)."""
from __future__ import annotations

import io
import os
import re
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import geometry, images
from .config import FONTS_DIR
from .geometry import mm_to_pt
from .models import ImageSlot, TextElement

MM_PER_INCH = geometry.MM_PER_INCH
PT_PER_INCH = geometry.PT_PER_INCH
MAX_DPI = 300
JPEG_QUALITY = 92

# ------------------------------------------------------------------ fonts

FB_SANS = "FotobuchSans"
FB_SANS_BOLD = "FotobuchSans-Bold"
FB_SANS_ITALIC = "FotobuchSans-Italic"
FB_SERIF = "FotobuchSerif"
FB_SERIF_BOLD = "FotobuchSerif-Bold"
FB_SERIF_ITALIC = "FotobuchSerif-Italic"

_FONT_FILES = {
    FB_SANS: "LiberationSans-Regular.ttf",
    FB_SANS_BOLD: "LiberationSans-Bold.ttf",
    FB_SANS_ITALIC: "LiberationSans-Italic.ttf",
    FB_SERIF: "LiberationSerif-Regular.ttf",
    FB_SERIF_BOLD: "LiberationSerif-Bold.ttf",
    FB_SERIF_ITALIC: "LiberationSerif-Italic.ttf",
}

_fonts_registered = False


def _register_fonts() -> None:
    """Register bundled Liberation TTF fonts with ReportLab exactly once."""
    global _fonts_registered
    if _fonts_registered:
        return
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for name, filename in _FONT_FILES.items():
        path = FONTS_DIR / filename
        if not path.is_file():
            raise FileNotFoundError(f"missing bundled font: {path}")
        pdfmetrics.registerFont(TTFont(name, str(path)))
    _fonts_registered = True


def _font_name(font: str, weight: str = "normal", italic: bool = False) -> str:
    family_sans = font != "serif"
    bold = weight == "bold"
    if family_sans:
        if bold:
            return FB_SANS_BOLD  # no bundled sans bold-italic; bold wins
        if italic:
            return FB_SANS_ITALIC
        return FB_SANS
    if bold:
        return FB_SERIF_BOLD  # no bundled serif bold-italic; bold wins
    if italic:
        return FB_SERIF_ITALIC
    return FB_SERIF


def _pil_font(font: str, weight: str, italic: bool, size_px: int) -> ImageFont.FreeTypeFont:
    name = _FONT_FILES[_font_name(font, weight, italic)]
    return ImageFont.truetype(str(FONTS_DIR / name), max(1, int(size_px)))


def _hex_to_rgb(color: str) -> tuple[int, int, int]:
    value = color.strip().lstrip("#")
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


def _hex_to_rgb01(color: str) -> tuple[float, float, float]:
    r, g, b = _hex_to_rgb(color)
    return (r / 255.0, g / 255.0, b / 255.0)


# ------------------------------------------------------------- rectangles

def _rect_to_pdf_pt(rect_mm, page_w_mm: float, page_h_mm: float, bleed_mm: float):
    """Convert a y-down mm rect (page-local trim origin) to PDF pt (y-up, page origin)."""
    x0, y0, x1, y1 = rect_mm
    x0 = float(x0) + bleed_mm
    x1 = float(x1) + bleed_mm
    y0 = float(y0) + bleed_mm
    y1 = float(y1) + bleed_mm
    return (
        mm_to_pt(x0),
        mm_to_pt(page_h_mm - y1),
        mm_to_pt(x1),
        mm_to_pt(page_h_mm - y0),
    )


def _rects_intersect(a, b) -> bool:
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


# ----------------------------------------------------------------- images

def _load_slot_image(project_id: str, slot) -> Image.Image:
    """Open photo via images.open_oriented, convert RGB. Raises if unresolvable."""
    photo_id = slot.photo_id
    if not photo_id:
        raise ValueError("slot has no photo_id")
    img = images.open_oriented(project_id, photo_id)  # KeyError / FileNotFoundError
    return img.convert("RGB")


def _prepare_jpeg(img: Image.Image, crop_box, slot_w_mm: float, slot_h_mm: float,
                  tmpfiles: list[str]) -> str:
    """Crop, downscale to <= MAX_DPI (never upscale), save JPEG q92 to a temp file."""
    cropped = img.crop(crop_box)
    if cropped.width < 1 or cropped.height < 1:
        raise ValueError("empty crop")
    cropped = cropped.convert("RGB")

    max_w = max(1, int(round(slot_w_mm / MM_PER_INCH * MAX_DPI)))
    max_h = max(1, int(round(slot_h_mm / MM_PER_INCH * MAX_DPI)))
    if cropped.width > max_w or cropped.height > max_h:
        scale = min(max_w / cropped.width, max_h / cropped.height)
        new_w = max(1, int(round(cropped.width * scale)))
        new_h = max(1, int(round(cropped.height * scale)))
        if new_w < cropped.width or new_h < cropped.height:
            cropped = cropped.resize((new_w, new_h), Image.Resampling.LANCZOS)

    fd, tmpname = tempfile.mkstemp(prefix="fotobuch-img-", suffix=".jpg")
    os.close(fd)
    cropped.save(tmpname, "JPEG", quality=JPEG_QUALITY)
    tmpfiles.append(tmpname)
    return tmpname


def _draw_image_rect_pdf(canvas, img: Image.Image, rect_mm, page_w_mm: float,
                         page_h_mm: float, bleed_mm: float, tmpfiles: list[str],
                         zoom: float = 1.0, focus_x: float = 0.5, focus_y: float = 0.5,
                         clip_mm=None, clip_page_pdf=None, fit: str = "cover") -> None:
    """Draw image into rect (page-local mm), clipped.

    fit="cover" crops the photo to fill the rect; fit="contain" shows the
    whole photo inside the rect (letterboxed, transparent margins stay page).
    """
    x0, y0, x1, y1 = rect_mm
    slot_w_mm = max(1e-6, float(x1) - float(x0))
    slot_h_mm = max(1e-6, float(y1) - float(y0))
    if fit == "contain":
        dx, dy, disp_w, disp_h = geometry.contain_display_rect(
            img.width, img.height, slot_w_mm, slot_h_mm, zoom, focus_x, focus_y
        )
        tmp = _prepare_jpeg(
            img, (0, 0, img.width, img.height), disp_w, disp_h, tmpfiles
        )
        draw_rect_mm = (x0 + dx, y0 + dy, x0 + dx + disp_w, y0 + dy + disp_h)
    else:
        crop_box = geometry.cover_crop_box(
            img.width, img.height, slot_w_mm, slot_h_mm, zoom, focus_x, focus_y
        )
        tmp = _prepare_jpeg(img, crop_box, slot_w_mm, slot_h_mm, tmpfiles)
        draw_rect_mm = rect_mm
    px0, py0, px1, py1 = _rect_to_pdf_pt(draw_rect_mm, page_w_mm, page_h_mm, bleed_mm)
    # clip to the slot rect (matters for contain with zoom overflow)
    cx0, cy0, cx1, cy1 = _rect_to_pdf_pt(rect_mm, page_w_mm, page_h_mm, bleed_mm)

    canvas.saveState()
    # clip to page
    if clip_page_pdf is not None:
        p = canvas.beginPath()
        p.rect(*clip_page_pdf)
        canvas.clipPath(p, stroke=0, fill=0)
    # clip to target rect (tight), slight inset epsilon not needed
    p = canvas.beginPath()
    p.rect(cx0, cy0, cx1 - cx0, cy1 - cy0)
    canvas.clipPath(p, stroke=0, fill=0)
    canvas.drawImage(tmp, px0, py0, px1 - px0, py1 - py0,
                     preserveAspectRatio=False, mask=None)
    canvas.restoreState()


# ------------------------------------------------------------------ text

_WS_RE = re.compile(r"\s+")


def _wrap_text(content: str, max_width_pt: float, measure) -> list[str]:
    """Word-wrap to max_width_pt, honoring explicit newlines; hard-break long words."""
    lines: list[str] = []
    for raw in content.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw.strip() == "":
            lines.append("")
            continue
        words = raw.split(" ")
        current = ""
        for word in words:
            if word == "":
                continue
            candidate = word if current == "" else current + " " + word
            if measure(candidate) <= max_width_pt or current == "":
                current = candidate
            else:
                lines.append(current)
                current = word
            # hard-break words that alone exceed the width
            while measure(current) > max_width_pt and len(current) > 1:
                # find longest prefix that fits
                lo, hi = 1, len(current)
                best = 1
                while lo <= hi:
                    mid = (lo + hi) // 2
                    if measure(current[:mid]) <= max_width_pt:
                        best = mid
                        lo = mid + 1
                    else:
                        hi = mid - 1
                if best >= len(current):
                    break
                lines.append(current[:best])
                current = current[best:]
        lines.append(current)
    return lines


def _font_metrics(font_name: str, size_pt: float):
    from reportlab.pdfbase import pdfmetrics

    face = pdfmetrics.getFont(font_name).face
    upem = getattr(face, "unitsPerEm", 1000) or 1000
    ascent = (getattr(face, "ascent", 0.8 * upem) / upem) * size_pt
    descent = (getattr(face, "descent", -0.2 * upem) / upem) * size_pt
    return ascent, descent


def _draw_text_on_rect_pdf(canvas, content: str, rect_mm, page_w_mm: float, page_h_mm: float,
                           bleed_mm: float, *, font: str = "serif", size_pt: float = 12.0,
                           line_height: float = 1.3, color: str = "#111111", align: str = "left",
                           valign: str = "top", weight: str = "normal", italic: bool = False,
                           clip_page_pdf=None, offset_mm: float = 0.0) -> None:
    from reportlab.pdfbase import pdfmetrics

    if not content:
        return
    font_name = _font_name(font, weight, italic)
    size_pt = float(size_pt)

    x0, y0, x1, y1 = rect_mm
    x0 = float(x0) - offset_mm + bleed_mm
    x1 = float(x1) - offset_mm + bleed_mm
    y0 = float(y0) + bleed_mm
    y1 = float(y1) + bleed_mm

    X0 = mm_to_pt(x0)
    X1 = mm_to_pt(x1)
    # PDF y-up: rect top in pdf = page_h - y0, bottom = page_h - y1
    page_h_pt = mm_to_pt(page_h_mm)
    rect_top = page_h_pt - mm_to_pt(y0)
    rect_bottom = page_h_pt - mm_to_pt(y1)
    rect_w = max(0.0, X1 - X0)
    rect_h = max(0.0, rect_top - rect_bottom)

    def measure(s: str) -> float:
        return pdfmetrics.stringWidth(s, font_name, size_pt)

    lines = _wrap_text(content, rect_w, measure)
    if not lines:
        return
    line_h = size_pt * float(line_height)
    block_h = len(lines) * line_h
    ascent, descent = _font_metrics(font_name, size_pt)
    text_h = ascent - descent
    baseline_offset = ascent + (line_h - text_h) / 2.0

    if valign == "middle":
        block_top = rect_top - max(0.0, (rect_h - block_h) / 2.0)
    elif valign == "bottom":
        block_top = rect_bottom + block_h
    else:  # top
        block_top = rect_top

    canvas.saveState()
    if clip_page_pdf is not None:
        p = canvas.beginPath()
        p.rect(*clip_page_pdf)
        canvas.clipPath(p, stroke=0, fill=0)
    canvas.setFillColorRGB(*_hex_to_rgb01(color))
    canvas.setFont(font_name, size_pt)

    for i, line in enumerate(lines):
        baseline = block_top - i * line_h - baseline_offset
        if align == "center":
            canvas.drawCentredString((X0 + X1) / 2.0, baseline, line)
        elif align == "right":
            canvas.drawRightString(X1, baseline, line)
        else:
            canvas.drawString(X0, baseline, line)
    canvas.restoreState()


def _draw_pdf_text(canvas, elem: TextElement, page_w_mm: float, page_h_mm: float,
                   bleed_mm: float, offset_mm: float, clip_page_pdf=None) -> None:
    # shift spread coords -> page-local coords
    x0, y0, x1, y1 = elem.rect
    rect = (x0 - offset_mm, y0, x1 - offset_mm, y1)
    _draw_text_on_rect_pdf(
        canvas, elem.content, rect, page_w_mm, page_h_mm, bleed_mm,
        font=elem.font, size_pt=elem.size_pt, line_height=elem.line_height,
        color=elem.color, align=elem.align, valign=elem.valign,
        weight=elem.weight, italic=elem.italic, clip_page_pdf=clip_page_pdf,
    )


# ---------------------------------------------------------------- preview

def _sorted_slots(slots: list[ImageSlot]) -> list[ImageSlot]:
    """Stable sort: background first, then template photos, free frames on top."""
    backgrounds = [s for s in slots if s.role == "background"]
    photos = [s for s in slots if s.role == "photo"]
    free = [s for s in slots if s.role == "free"]
    others = [s for s in slots if s.role not in ("background", "photo", "free")]
    return backgrounds + photos + others + free


def render_spread_preview(project, preset, spread_index: int, width_px: int = 1200) -> bytes:
    """Return a PNG preview of one spread. White background; slots then texts."""
    spreads = project.spreads
    if spread_index < 0 or spread_index >= len(spreads):
        raise IndexError(f"spread_index {spread_index} out of range (0..{len(spreads)-1})")
    spread = spreads[spread_index]

    trim_w, trim_h = preset.trim_mm
    spread_w_mm = float(trim_w) * 2.0
    spread_h_mm = float(trim_h)
    scale = float(width_px) / spread_w_mm
    canvas_w = max(1, int(round(width_px)))
    canvas_h = max(1, int(round(spread_h_mm * scale)))

    img = Image.new("RGB", (canvas_w, canvas_h), (255, 255, 255))
    draw = ImageDraw.Draw(img)

    project_id = project.id

    # ---- slots (background first)
    for slot in _sorted_slots(spread.slots):
        if not slot.photo_id:
            continue
        try:
            photo = images.open_oriented(project_id, slot.photo_id).convert("RGB")
        except (KeyError, FileNotFoundError, OSError, ValueError):
            continue
        x0, y0, x1, y1 = slot.rect
        px0 = int(round(x0 * scale))
        py0 = int(round(y0 * scale))
        px1 = int(round(x1 * scale))
        py1 = int(round(y1 * scale))
        slot_w_px = max(1, px1 - px0)
        slot_h_px = max(1, py1 - py0)
        slot_w_mm = max(1e-6, float(x1) - float(x0))
        slot_h_mm = max(1e-6, float(y1) - float(y0))
        try:
            if getattr(slot, "fit", "cover") == "contain":
                dx, dy, disp_w, disp_h = geometry.contain_display_rect(
                    photo.width, photo.height, slot_w_mm, slot_h_mm,
                    slot.zoom, slot.focus_x, slot.focus_y,
                )
                disp_w_px = max(1, int(round(disp_w * scale)))
                disp_h_px = max(1, int(round(disp_h * scale)))
                cropped = photo.convert("RGB").resize(
                    (disp_w_px, disp_h_px), Image.Resampling.LANCZOS
                )
                paste_x = px0 + int(round(dx * scale))
                paste_y = py0 + int(round(dy * scale))
                # clip to the slot rect (zoom overflow must not spill over)
                vis_x0 = max(px0, paste_x)
                vis_y0 = max(py0, paste_y)
                vis_x1 = min(px1, paste_x + disp_w_px)
                vis_y1 = min(py1, paste_y + disp_h_px)
                if vis_x1 > vis_x0 and vis_y1 > vis_y0:
                    piece = cropped.crop(
                        (vis_x0 - paste_x, vis_y0 - paste_y,
                         vis_x1 - paste_x, vis_y1 - paste_y)
                    )
                    img.paste(piece, (vis_x0, vis_y0))
            else:
                crop_box = geometry.cover_crop_box(
                    photo.width, photo.height, slot_w_mm, slot_h_mm,
                    slot.zoom, slot.focus_x, slot.focus_y,
                )
                cropped = photo.crop(crop_box).convert("RGB").resize(
                    (slot_w_px, slot_h_px), Image.Resampling.LANCZOS
                )
                img.paste(cropped, (px0, py0))
        except (ValueError, OSError):
            continue

    # ---- texts
    for elem in spread.texts:
        if not elem.content:
            continue
        font = _pil_font(
            elem.font, elem.weight, elem.italic,
            size_px=int(round(elem.size_pt / PT_PER_INCH * MM_PER_INCH * scale)),
        )
        rx0, ry0, rx1, ry1 = elem.rect
        X0 = rx0 * scale
        Y0 = ry0 * scale
        X1 = rx1 * scale
        Y1 = ry1 * scale
        rect_w = max(1.0, X1 - X0)
        rect_h = max(1.0, Y1 - Y0)
        color = _hex_to_rgb(elem.color)

        def measure(s: str) -> float:
            return font.getlength(s)

        lines = _wrap_text(elem.content, rect_w, measure)
        line_h = (elem.size_pt / PT_PER_INCH * MM_PER_INCH * scale) * elem.line_height
        block_h = len(lines) * line_h
        if elem.valign == "middle":
            block_top = Y0 + max(0.0, (rect_h - block_h) / 2.0)
        elif elem.valign == "bottom":
            block_top = Y1 - block_h
        else:
            block_top = Y0
        for i, line in enumerate(lines):
            ty = block_top + i * line_h
            if elem.align == "center":
                tx = X0 + rect_w / 2.0
                anchor = "ma"
            elif elem.align == "right":
                tx = X1
                anchor = "ra"
            else:
                tx = X0
                anchor = "la"
            try:
                draw.text((tx, ty), line, font=font, fill=color, anchor=anchor)
            except TypeError:
                # older Pillow without anchor
                draw.text((tx, ty), line, font=font, fill=color)

    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


# -------------------------------------------------------------- inside PDF

def _collect_pages(project, preset):
    """One entry per printed page: (spread_index, side, offset_mm, page_no)."""
    trim_w = float(preset.trim_mm[0])
    pages = []
    for index, spread in enumerate(project.spreads):
        if spread.left_page is not None:
            pages.append((index, "left", geometry.page_offset("left", trim_w), spread.left_page))
        if spread.right_page is not None:
            pages.append((index, "right", geometry.page_offset("right", trim_w), spread.right_page))
    # stable sort by printed page number (correct printed order); stable for ties
    pages.sort(key=lambda p: p[3])
    return pages


def render_inside_pdf(project, preset, out_path, progress_cb=None) -> dict:
    """Render all inside pages as a single print-ready PDF 1.3."""
    from reportlab.pdfgen import canvas as _canvas

    _register_fonts()
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    trim_w = float(preset.trim_mm[0])
    trim_h = float(preset.trim_mm[1])
    bleed = float(preset.bleed_mm)
    page_w_mm = trim_w + 2.0 * bleed
    page_h_mm = trim_h + 2.0 * bleed
    page_w_pt = mm_to_pt(page_w_mm)
    page_h_pt = mm_to_pt(page_h_mm)
    bleed_pt = mm_to_pt(bleed)
    page_clip = (0.0, 0.0, page_w_pt, page_h_pt)
    page_bounds_mm = (-bleed, -bleed, trim_w + bleed, trim_h + bleed)

    pages = _collect_pages(project, preset)
    total = len(pages)

    canvas = _canvas.Canvas(
        str(out_path), pagesize=(page_w_pt, page_h_pt), pdfVersion=(1, 3),
        initialFontName=FB_SANS,
    )
    canvas.setTitle(str(getattr(project, "title", "") or "Fotobuch"))
    canvas.setBleedBox((0.0, 0.0, page_w_pt, page_h_pt))
    canvas.setTrimBox((bleed_pt, bleed_pt, page_w_pt - bleed_pt, page_h_pt - bleed_pt))

    tmpfiles: list[str] = []
    rendered_slots: set[tuple] = set()
    project_id = project.id

    try:
        for i, (spread_index, side, offset, _page_no) in enumerate(pages):
            spread = project.spreads[spread_index]

            # clip whole page content
            # ---- background slots first, then photo slots
            for slot in _sorted_slots(spread.slots):
                x0, y0, x1, y1 = slot.rect
                page_local = (x0 - offset, y0, x1 - offset, y1)
                if not _rects_intersect(page_local, page_bounds_mm):
                    continue
                if not slot.photo_id:
                    continue  # empty slot: preflight warns; nothing to draw
                try:
                    img = _load_slot_image(project_id, slot)
                except (KeyError, FileNotFoundError, OSError, ValueError):
                    continue  # missing photo: preflight errors; render what we can
                slot_key = (spread_index, slot.id)
                rendered_slots.add(slot_key)
                canvas.saveState()
                p = canvas.beginPath()
                p.rect(*page_clip)
                canvas.clipPath(p, stroke=0, fill=0)
                _draw_image_rect_pdf(
                    canvas, img, page_local, page_w_mm, page_h_mm, bleed, tmpfiles,
                    zoom=slot.zoom, focus_x=slot.focus_x, focus_y=slot.focus_y,
                    clip_page_pdf=page_clip,
                    fit=getattr(slot, "fit", "cover"),
                )
                canvas.restoreState()
                img.close()

            # ---- texts last, clipped to page
            for elem in spread.texts:
                if not elem.content:
                    continue
                canvas.saveState()
                p = canvas.beginPath()
                p.rect(*page_clip)
                canvas.clipPath(p, stroke=0, fill=0)
                _draw_pdf_text(canvas, elem, page_w_mm, page_h_mm, bleed, offset, page_clip)
                canvas.restoreState()

            canvas.showPage()
            if progress_cb is not None:
                progress_cb((i + 1) / total if total else 1.0)

        canvas.save()
    finally:
        for tmp in tmpfiles:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    size = out_path.stat().st_size if out_path.exists() else 0
    return {"pages": total, "images": len(rendered_slots), "bytes": size}
