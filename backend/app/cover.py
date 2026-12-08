"""Cover PDF rendering (hardcover wrap)."""
from __future__ import annotations

import os
from pathlib import Path

from . import geometry, images, presets
from .geometry import mm_to_pt
from .render import (
    FB_SANS_BOLD,
    _hex_to_rgb01,
    _draw_image_rect_pdf,
    _draw_text_on_rect_pdf,
    _rect_to_pdf_pt,
    _register_fonts,
)

# ------------------------------------------------------------------ helpers

def _load_cover_photo(project_id: str, photo_id: str | None):
    if not photo_id:
        return None
    try:
        img = images.open_oriented(project_id, photo_id)
    except (KeyError, FileNotFoundError, OSError, ValueError):
        return None  # missing photo: preflight errors; render what we can
    return img.convert("RGB")


# -------------------------------------------------------------------- main

def render_cover_pdf(project, preset, out_path) -> dict:
    """Render the hardcover wrap as one PDF 1.3 page."""
    from reportlab.pdfgen import canvas as _canvas

    _register_fonts()
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    geo = presets.cover_geometry(
        preset, project.page_count, project.spine_override_mm
    )
    width_mm = float(geo["width_mm"])
    height_mm = float(geo["height_mm"])
    spine_mm = float(geo["spine_mm"])
    wrap_mm = float(geo["wrap_mm"])
    page_w_pt = mm_to_pt(width_mm)
    page_h_pt = mm_to_pt(height_mm)
    page_clip = (0.0, 0.0, page_w_pt, page_h_pt)

    back = geo["back"]
    spine_rect = geo["spine"]
    front = geo["front"]
    trim_box = geo["trim_box"]
    barcode = geo["barcode"]

    cover = project.cover
    project_id = project.id

    canvas = _canvas.Canvas(
        str(out_path), pagesize=(page_w_pt, page_h_pt), pdfVersion=(1, 3),
        initialFontName=FB_SANS_BOLD,
    )
    canvas.setTitle(f"{cover.title} – Cover")
    canvas.setBleedBox((0.0, 0.0, page_w_pt, page_h_pt))
    tx0, ty0, tx1, ty1 = _rect_to_pdf_pt(trim_box, width_mm, height_mm, 0.0)
    canvas.setTrimBox((tx0, ty0, tx1, ty1))

    # Base colour under all cover photos, so a cover without photos still has
    # a readable (white on deep green) title instead of white on white.
    canvas.saveState()
    canvas.setFillColorRGB(18 / 255.0, 60 / 255.0, 56 / 255.0)
    canvas.rect(0.0, 0.0, page_w_pt, page_h_pt, stroke=0, fill=1)
    canvas.restoreState()

    tmpfiles: list[str] = []
    images_count = 0
    try:
        def draw_photo(photo_id, rect_mm, zoom=1.0, focus_x=0.5, focus_y=0.5):
            nonlocal images_count
            img = _load_cover_photo(project_id, photo_id)
            if img is None:
                return
            _draw_image_rect_pdf(
                canvas, img, rect_mm, width_mm, height_mm, 0.0, tmpfiles,
                zoom=zoom, focus_x=focus_x, focus_y=focus_y, clip_page_pdf=page_clip,
            )
            img.close()
            images_count += 1

        # ---- background image full cover (first)
        draw_photo(cover.background_photo_id, (0.0, 0.0, width_mm, height_mm))
        # ---- back / spine / front images, extended into the 15 mm wrap so the
        # printed sheet is full-bleed after wrapping around the boards.
        back_wrap = (0.0, 0.0, back[2], height_mm)
        spine_wrap = (spine_rect[0], 0.0, spine_rect[2], height_mm)
        front_wrap = (front[0], 0.0, width_mm, height_mm)
        draw_photo(cover.back_photo_id, back_wrap)
        draw_photo(cover.spine_photo_id, spine_wrap)
        draw_photo(cover.front_photo_id, front_wrap)

        # ---- title / subtitle on front
        title_color = cover.title_color or "#ffffff"
        text_color = cover.text_color or "#ffffff"
        inset = max(10.0, wrap_mm * 0.5)
        fx0, fy0, fx1, fy1 = front
        front_h = fy1 - fy0

        # Auto-fit the title to one line so it reads well on the front cover.
        from reportlab.pdfbase import pdfmetrics
        title_size = 54.0
        longest_line = max(cover.title.split("\n"), key=len) if cover.title else ""
        available_pt = mm_to_pt(max(10.0, (fx1 - fx0) - 2.0 * inset))
        while (
            title_size > 18.0
            and pdfmetrics.stringWidth(longest_line, FB_SANS_BOLD, title_size) > available_pt
        ):
            title_size -= 1.0

        if cover.title:
            _draw_text_on_rect_pdf(
                canvas, cover.title,
                (fx0 + inset, fy0 + inset, fx1 - inset, fy0 + inset + front_h * 0.5 - inset),
                width_mm, height_mm, 0.0,
                font="sans", size_pt=title_size, line_height=1.2, color=title_color,
                align="center", valign="middle", weight="bold", italic=False,
                clip_page_pdf=page_clip,
            )
        if cover.subtitle:
            _draw_text_on_rect_pdf(
                canvas, cover.subtitle,
                (fx0 + inset, fy0 + inset + front_h * 0.5, fx1 - inset, fy1 - inset),
                width_mm, height_mm, 0.0,
                font="sans", size_pt=18.0, line_height=1.3, color=text_color,
                align="center", valign="middle", weight="normal", italic=False,
                clip_page_pdf=page_clip,
            )

        # ---- spine text rotated 90 degrees (only if spine >= 6 mm)
        if spine_mm >= 6.0 and cover.spine_text:
            sx0, sy0, sx1, sy1 = spine_rect
            # spine PDF rect
            px0, py0, px1, py1 = _rect_to_pdf_pt(spine_rect, width_mm, height_mm, 0.0)
            cx = (px0 + px1) / 2.0
            cy = (py0 + py1) / 2.0
            # available length along spine = its height in pdf pt
            spine_len_pt = max(1.0, py1 - py0)
            canvas.saveState()
            p = canvas.beginPath()
            p.rect(px0, py0, px1 - px0, py1 - py0)
            canvas.clipPath(p, stroke=0, fill=0)
            canvas.translate(cx, cy)
            canvas.rotate(90)
            canvas.setFillColorRGB(*_hex_to_rgb01(text_color))
            canvas.setFont(FB_SANS_BOLD, 11.0)
            # truncate to spine length
            from reportlab.pdfbase import pdfmetrics
            from .render import _font_metrics
            text = cover.spine_text
            while text and pdfmetrics.stringWidth(text, FB_SANS_BOLD, 11.0) > spine_len_pt - 4.0:
                text = text[:-1]
            ascent, descent = _font_metrics(FB_SANS_BOLD, 11.0)
            baseline = -(ascent + descent) / 2.0
            canvas.drawCentredString(0.0, baseline, text)
            canvas.restoreState()

        # ---- barcode zone white (drawn last)
        if barcode is not None:
            bx0, by0, bx1, by1 = _rect_to_pdf_pt(barcode, width_mm, height_mm, 0.0)
            canvas.saveState()
            canvas.setFillColorRGB(1, 1, 1)
            canvas.setStrokeColorRGB(1, 1, 1)
            canvas.rect(bx0, by0, bx1 - bx0, by1 - by0, stroke=0, fill=1)
            canvas.restoreState()

        canvas.showPage()
        canvas.save()
    finally:
        for tmp in tmpfiles:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    size = out_path.stat().st_size if out_path.exists() else 0
    return {
        "pages": 1,
        "images": images_count,
        "bytes": size,
        # spine width is an estimate from the preset unless overridden
        "spine_mm": spine_mm,
        "spine_estimated": project.spine_override_mm is None,
        "spine_verified": bool(getattr(preset.cover.spine, "verified", False)),
        "spine_override_mm": project.spine_override_mm,
        "wrap_mm": wrap_mm,
        "width_mm": width_mm,
        "height_mm": height_mm,
    }
