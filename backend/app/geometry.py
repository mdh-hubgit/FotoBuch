from __future__ import annotations

import math

MM_PER_INCH = 25.4
PT_PER_INCH = 72.0

Rect = tuple[float, float, float, float]


def mm_to_pt(mm: float) -> float:
    return float(mm) * PT_PER_INCH / MM_PER_INCH


def pt_to_mm(pt: float) -> float:
    return float(pt) * MM_PER_INCH / PT_PER_INCH


def rect_width(rect: Rect) -> float:
    return rect[2] - rect[0]


def rect_height(rect: Rect) -> float:
    return rect[3] - rect[1]


def rect_center(rect: Rect) -> tuple[float, float]:
    return ((rect[0] + rect[2]) / 2.0, (rect[1] + rect[3]) / 2.0)


def rect_intersects(a: Rect, b: Rect) -> bool:
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def clip_rect(rect: Rect, bounds: Rect) -> Rect | None:
    x0 = max(rect[0], bounds[0])
    y0 = max(rect[1], bounds[1])
    x1 = min(rect[2], bounds[2])
    y1 = min(rect[3], bounds[3])
    if x1 <= x0 or y1 <= y0:
        return None
    return (x0, y0, x1, y1)


def page_offset(side: str, page_w: float = 300.0) -> float:
    if side == "left":
        return 0.0
    if side == "right":
        return float(page_w)
    raise ValueError("side must be 'left' or 'right'")


def rect_on_page(rect: Rect, side: str, page_w: float = 300.0) -> Rect:
    offset = page_offset(side, page_w)
    return (rect[0] - offset, rect[1], rect[2] - offset, rect[3])


def to_pdf_rect(rect_mm: Rect, page_height_mm: float) -> Rect:
    x0, y0, x1, y1 = rect_mm
    return (
        mm_to_pt(x0),
        mm_to_pt(page_height_mm - y1),
        mm_to_pt(x1),
        mm_to_pt(page_height_mm - y0),
    )


def cover_crop_box(
    image_w_px: int,
    image_h_px: int,
    slot_w_mm: float,
    slot_h_mm: float,
    zoom: float = 1.0,
    focus_x: float = 0.5,
    focus_y: float = 0.5,
) -> tuple[int, int, int, int]:
    """Cover-fit source crop in integer pixels, aspect-matched to the slot."""
    img_w = int(image_w_px)
    img_h = int(image_h_px)
    if img_w <= 0 or img_h <= 0:
        raise ValueError("image dimensions must be positive")
    slot_w = float(slot_w_mm)
    slot_h = float(slot_h_mm)
    if slot_w <= 0 or slot_h <= 0:
        raise ValueError("slot dimensions must be positive")

    aspect = slot_w / slot_h
    zoom = max(1.0, float(zoom))
    fx = min(1.0, max(0.0, float(focus_x)))
    fy = min(1.0, max(0.0, float(focus_y)))

    image_aspect = img_w / img_h
    if image_aspect >= aspect:
        crop_h = float(img_h)
        crop_w = crop_h * aspect
    else:
        crop_w = float(img_w)
        crop_h = crop_w / aspect
    crop_w /= zoom
    crop_h /= zoom
    crop_w = max(1.0, crop_w)
    crop_h = max(1.0, crop_h)

    base_w = max(1, int(round(crop_w)))
    base_h = max(1, int(round(crop_h)))

    # Integer crops cannot match every aspect exactly. Derive the second side from
    # the first and try a small neighbourhood so wide/tall slots stay accurate too.
    candidates: set[tuple[int, int]] = set()
    for dh in range(-3, 4):
        h = base_h + dh
        if 1 <= h <= img_h:
            w = int(round(h * aspect))
            if 1 <= w <= img_w:
                candidates.add((w, h))
    for dw in range(-3, 4):
        w = base_w + dw
        if 1 <= w <= img_w:
            h = int(round(w / aspect))
            if 1 <= h <= img_h:
                candidates.add((w, h))
    if not candidates:
        w = min(img_w, max(1, base_w))
        h = min(img_h, max(1, base_h))
        candidates.add((w, h))

    def score(pair: tuple[int, int]) -> tuple[float, float]:
        w, h = pair
        relative_aspect_error = abs((w / h) - aspect) / aspect
        size_error = abs(w - crop_w) / crop_w + abs(h - crop_h) / crop_h
        return (relative_aspect_error, size_error)

    # Prefer an almost exact aspect match; allow up to 1 % crop-size deviation,
    # which is invisible in print but avoids visible stretching.
    feasible = [pair for pair in candidates if score(pair)[1] <= 0.01]
    pool = feasible or list(candidates)
    crop_w_i, crop_h_i = min(pool, key=score)
    max_x = max(0, img_w - crop_w_i)
    max_y = max(0, img_h - crop_h_i)
    left = int(round(fx * max_x))
    top = int(round(fy * max_y))
    left = min(max(left, 0), max_x)
    top = min(max(top, 0), max_y)
    return (left, top, left + crop_w_i, top + crop_h_i)


def contain_display_rect(
    image_w_px: int,
    image_h_px: int,
    slot_w_mm: float,
    slot_h_mm: float,
    zoom: float = 1.0,
    focus_x: float = 0.5,
    focus_y: float = 0.5,
) -> tuple[float, float, float, float]:
    """Display rect (dx, dy, w, h in mm, relative to the slot) for contain fit.

    The whole photo is scaled to fit inside the slot; zoom scales it up from
    there (overflow is clipped by the slot). Focus positions the photo inside
    the slot: 0.5 centers it, 0/1 align to the edges.
    """
    img_w = int(image_w_px)
    img_h = int(image_h_px)
    if img_w <= 0 or img_h <= 0:
        raise ValueError("image dimensions must be positive")
    slot_w = float(slot_w_mm)
    slot_h = float(slot_h_mm)
    if slot_w <= 0 or slot_h <= 0:
        raise ValueError("slot dimensions must be positive")
    zoom = max(0.05, float(zoom))
    fx = min(1.0, max(0.0, float(focus_x)))
    fy = min(1.0, max(0.0, float(focus_y)))
    scale = min(slot_w / img_w, slot_h / img_h) * zoom
    disp_w = img_w * scale
    disp_h = img_h * scale
    dx = (slot_w - disp_w) * fx
    dy = (slot_h - disp_h) * fy
    return (dx, dy, disp_w, disp_h)


def effective_dpi(
    image_w_px: int,
    image_h_px: int,
    slot_w_mm: float,
    slot_h_mm: float,
    zoom: float = 1.0,
    focus_x: float = 0.5,
    focus_y: float = 0.5,
    fit: str = "cover",
) -> float:
    if fit == "contain":
        _dx, _dy, disp_w, disp_h = contain_display_rect(
            image_w_px, image_h_px, slot_w_mm, slot_h_mm, zoom, focus_x, focus_y
        )
        dpi_x = image_w_px / (disp_w / MM_PER_INCH)
        dpi_y = image_h_px / (disp_h / MM_PER_INCH)
        return float(min(dpi_x, dpi_y))
    left, top, right, bottom = cover_crop_box(
        image_w_px, image_h_px, slot_w_mm, slot_h_mm, zoom, focus_x, focus_y
    )
    crop_w = max(1, right - left)
    crop_h = max(1, bottom - top)
    dpi_x = crop_w / (slot_w_mm / MM_PER_INCH)
    dpi_y = crop_h / (slot_h_mm / MM_PER_INCH)
    return float(min(dpi_x, dpi_y))


def spread_bounds(preset) -> Rect:
    w, h = preset.trim_mm
    b = preset.bleed_mm
    return (-b, -b, 2.0 * w + b, h + b)


def page_trim_rect(preset, side: str) -> Rect:
    w, h = preset.trim_mm
    offset = page_offset(side, w)
    return (offset, 0.0, offset + w, h)


def page_media_rect(preset, side: str) -> Rect:
    w, h = preset.trim_mm
    b = preset.bleed_mm
    offset = page_offset(side, w)
    return (offset - b, -b, offset + w + b, h + b)


def page_safe_rect(preset, side: str) -> Rect:
    w, h = preset.trim_mm
    b = preset.bleed_mm
    offset = page_offset(side, w)
    left_inset = preset.gutter_mm if side == "right" else preset.safe_mm
    right_inset = preset.safe_mm if side == "right" else preset.gutter_mm
    return (
        offset + left_inset,
        preset.safe_mm,
        offset + w - right_inset,
        h - preset.safe_mm,
    )


def text_fits_safe(preset, side: str, rect: Rect) -> bool:
    safe = page_safe_rect(preset, side)
    return (
        rect[0] >= safe[0] - 1e-6
        and rect[1] >= safe[1] - 1e-6
        and rect[2] <= safe[2] + 1e-6
        and rect[3] <= safe[3] + 1e-6
    )
