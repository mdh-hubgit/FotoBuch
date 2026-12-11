from __future__ import annotations

from uuid import uuid4

from .models import ImageSlot, PageLayouts, Spread

Rect = tuple[float, float, float, float]

MAX_FREE_PER_PAGE = 5

# Layout templates are generated from the preset's trim size.  The same
# margins work for 21 x 21 cm and for legacy 30 x 30 cm books; only the page
# width/height and the bleed area change.
PAGE_MARGIN_MM = 10.0
SLOT_GAP_MM = 10.0


def _id(prefix: str) -> str:
    return f"{prefix}{uuid4().hex[:10]}"


PAGE_LAYOUTS: dict[str, dict] = {
    "blank": {
        "id": "blank",
        "label": "Leer",
        "scope": "page",
        "kind": "blank",
    },
    "single": {
        "id": "single",
        "label": "1 Foto",
        "scope": "page",
        "kind": "single",
    },
    "duo_square": {
        "id": "duo_square",
        "label": "2 Fotos · Quadrat",
        "scope": "page",
        "kind": "duo_square",
        "mirror": True,
    },
    "duo_43": {
        "id": "duo_43",
        "label": "2 Fotos · 4:3",
        "scope": "page",
        "kind": "duo_43",
        "mirror": True,
        "ratio": 4.0 / 3.0,
    },
    "duo_169": {
        "id": "duo_169",
        "label": "2 Fotos · 16:9",
        "scope": "page",
        "kind": "duo_169",
        "mirror": True,
        "ratio": 16.0 / 9.0,
    },
    "duo": {
        "id": "duo",
        "label": "2 Fotos · Hochformat",
        "scope": "page",
        "kind": "duo",
    },
    "quad": {
        "id": "quad",
        "label": "4 Fotos",
        "scope": "page",
        "kind": "quad",
    },
}

SPREAD_LAYOUTS: dict[str, dict] = {
    "none": {
        "id": "none",
        "label": "Kein Spread-Layout",
        "scope": "spread",
        "mode": "none",
    },
    "hero": {
        "id": "hero",
        "label": "Foto auf Doppelseite",
        "scope": "spread",
        "mode": "replace",
    },
    "background": {
        "id": "background",
        "label": "Foto als Hintergrund",
        "scope": "spread",
        "mode": "background",
    },
}


def _page_slot_rects(layout_id: str, page_w: float, page_h: float) -> list[Rect]:
    """Generate page-local slot rectangles for the requested trim size."""
    layout = PAGE_LAYOUTS[layout_id]
    kind = layout["kind"]
    if kind == "blank":
        return []

    margin = PAGE_MARGIN_MM
    gap = SLOT_GAP_MM
    left = margin
    top = margin
    right = page_w - margin
    bottom = page_h - margin
    inner_w = right - left
    inner_h = bottom - top

    if kind == "single":
        return [(left, top, right, bottom)]

    if kind == "duo":
        column_w = (inner_w - gap) / 2.0
        return [
            (left, top, left + column_w, bottom),
            (right - column_w, top, right, bottom),
        ]

    if kind == "quad":
        cell_w = (inner_w - gap) / 2.0
        cell_h = (inner_h - gap) / 2.0
        return [
            (left, top, left + cell_w, top + cell_h),
            (right - cell_w, top, right, top + cell_h),
            (left, bottom - cell_h, left + cell_w, bottom),
            (right - cell_w, bottom - cell_h, right, bottom),
        ]

    # Two diagonal frames (square, 4:3 or 16:9).
    if kind == "duo_square":
        size = min((inner_w - gap) / 2.0, (inner_h - gap) / 2.0)
        width = height = size
    else:
        ratio = float(layout["ratio"])
        height = (inner_h - gap) / 2.0
        width = height * ratio
        if width > inner_w:
            width = inner_w
            height = width / ratio
    return [
        (left, top, left + width, top + height),
        (right - width, bottom - height, right, bottom),
    ]


def _page_dims(preset=None) -> tuple[float, float]:
    if preset is None:
        return 300.0, 300.0
    trim_w, trim_h = preset.trim_mm
    return float(trim_w), float(trim_h)


def _spread_dims(preset=None) -> tuple[float, float, float]:
    page_w, page_h = _page_dims(preset)
    bleed = float(preset.bleed_mm) if preset is not None else 3.0
    return page_w, page_h, bleed


def layouts_payload(preset=None) -> dict:
    page_w, page_h = _page_dims(preset)
    page = []
    for layout in PAGE_LAYOUTS.values():
        item = {key: value for key, value in layout.items() if key != "kind"}
        item["slots"] = [
            list(rect) for rect in _page_slot_rects(layout["id"], page_w, page_h)
        ]
        page.append(item)

    page_w, page_h, bleed = _spread_dims(preset)
    spread = []
    for layout in SPREAD_LAYOUTS.values():
        item = dict(layout)
        if layout["id"] == "none":
            item["slots"] = []
        else:
            item["slots"] = [[
                -bleed,
                -bleed,
                2.0 * page_w + bleed,
                page_h + bleed,
            ]]
        spread.append(item)
    return {"page": page, "spread": spread}


def page_slots(
    layout_id: str,
    side: str,
    offset: float | None = None,
    *,
    page_w: float = 300.0,
    page_h: float = 300.0,
) -> list[ImageSlot]:
    if layout_id not in PAGE_LAYOUTS:
        raise ValueError(f"unknown page layout: {layout_id}")
    if side not in ("left", "right"):
        raise ValueError("side must be 'left' or 'right'")
    if offset is None:
        offset = 0.0 if side == "left" else page_w
    layout = PAGE_LAYOUTS[layout_id]
    mirror = bool(layout.get("mirror")) and side == "right"
    slots: list[ImageSlot] = []
    for x0, y0, x1, y1 in _page_slot_rects(layout_id, page_w, page_h):
        if mirror:
            # Mirror the page-local preview horizontally for the right page.
            x0, x1 = page_w - x1, page_w - x0
        slots.append(ImageSlot(
            id=_id("sl"),
            rect=(x0 + offset, y0, x1 + offset, y1),
        ))
    return slots


def spread_slots(
    layout_id: str,
    *,
    page_w: float = 300.0,
    page_h: float = 300.0,
    bleed: float = 3.0,
) -> list[ImageSlot]:
    if layout_id not in SPREAD_LAYOUTS:
        raise ValueError(f"unknown spread layout: {layout_id}")
    if layout_id == "none":
        return []
    role = "background" if layout_id == "background" else "photo"
    rect = (-bleed, -bleed, 2.0 * page_w + bleed, page_h + bleed)
    return [ImageSlot(id=_id("sl"), rect=rect, role=role)]


def _page_layouts(left_page: int | None, right_page: int | None) -> PageLayouts:
    return PageLayouts(
        left="single" if left_page is not None else "blank",
        right="single" if right_page is not None else "blank",
    )


def make_spread(
    index: int,
    left_page: int | None,
    right_page: int | None,
    preset=None,
) -> Spread:
    page_w, page_h = _page_dims(preset)
    layouts = _page_layouts(left_page, right_page)
    slots: list[ImageSlot] = []
    if left_page is not None:
        slots.extend(page_slots(layouts.left, "left", page_w=page_w, page_h=page_h))
    if right_page is not None:
        slots.extend(page_slots(layouts.right, "right", page_w=page_w, page_h=page_h))
    return Spread(
        id=f"s{index:03d}",
        left_page=left_page,
        right_page=right_page,
        page_layouts=layouts,
        slots=slots,
    )


def default_spreads(page_count: int, preset=None) -> list[Spread]:
    """CEWE binding: page 1 is a single right page, the last page a single left page."""
    if page_count < 2:
        raise ValueError("page_count must be at least 2")
    spreads: list[Spread] = [
        make_spread(0, None, 1, preset),
    ]
    page = 2
    while page + 1 < page_count:
        spreads.append(make_spread(len(spreads), page, page + 1, preset))
        page += 2
    spreads.append(make_spread(len(spreads), page_count, None, preset))
    return spreads


def page_numbers(spreads: list[Spread]) -> list[int]:
    numbers: list[int] = []
    for spread in spreads:
        if spread.left_page is not None:
            numbers.append(spread.left_page)
        if spread.right_page is not None:
            numbers.append(spread.right_page)
    return numbers


def spread_for_page(spreads: list[Spread], page_no: int) -> tuple[int, str] | None:
    for index, spread in enumerate(spreads):
        if spread.left_page == page_no:
            return index, "left"
        if spread.right_page == page_no:
            return index, "right"
    return None


def count_free_slots(spread: Spread, side: str, page_w: float = 300.0) -> int:
    """Number of free frames whose center lies on the given page side."""
    return sum(
        1
        for slot in spread.slots
        if slot.role == "free" and side_for_slot(spread, slot, page_w) == side
    )


def make_free_slot(rect: Rect, fit: str = "cover") -> ImageSlot:
    """A freely placed frame; rect is in spread coordinates (mm)."""
    if fit not in ("cover", "contain"):
        raise ValueError("fit must be 'cover' or 'contain'")
    return ImageSlot(id=_id("sl"), rect=rect, role="free", fit=fit)


def side_for_slot(spread: Spread, slot: ImageSlot, page_w: float = 300.0) -> str | None:
    center = (slot.rect[0] + slot.rect[2]) / 2
    if center < page_w:
        return "left" if spread.left_page is not None else None
    return "right" if spread.right_page is not None else None


def apply_page_layout(spread: Spread, side: str, layout_id: str, preset=None) -> None:
    """Replace photo slots on one page, keeping existing photos in order."""
    if side not in ("left", "right"):
        raise ValueError("side must be 'left' or 'right'")
    if layout_id not in PAGE_LAYOUTS:
        raise ValueError(f"unknown page layout: {layout_id}")

    page_w, page_h = _page_dims(preset)
    page_no = spread.left_page if side == "left" else spread.right_page
    if page_no is None:
        raise ValueError(f"spread has no {side} page")

    if spread.spread_layout == "hero":
        # The hero slot covers both pages; keep its photo and drop the full-spread slot.
        old_photo_ids = [s.photo_id for s in spread.slots if s.role == "photo" and s.photo_id]
        spread.slots = []
        spread.spread_layout = "none"
    else:
        old_photo_ids = [
            slot.photo_id
            for slot in spread.slots
            if slot.role == "photo"
            and side_for_slot(spread, slot, page_w) == side
            and slot.photo_id
        ]
    kept = [
        slot for slot in spread.slots
        if not (slot.role == "photo" and side_for_slot(spread, slot, page_w) == side)
    ]
    offset = 0.0 if side == "left" else page_w
    new_slots = page_slots(
        layout_id, side, offset, page_w=page_w, page_h=page_h
    )
    for slot, photo_id in zip(new_slots, old_photo_ids):
        slot.photo_id = photo_id
    spread.slots = kept + new_slots
    if side == "left":
        spread.page_layouts.left = layout_id
    else:
        spread.page_layouts.right = layout_id


def apply_spread_layout(spread: Spread, layout_id: str, preset=None) -> None:
    if layout_id not in SPREAD_LAYOUTS:
        raise ValueError(f"unknown spread layout: {layout_id}")
    if layout_id == "none":
        if spread.spread_layout == "hero":
            # Hero replaced every page slot, so removing it clears them all.
            spread.slots = []
        else:
            spread.slots = [s for s in spread.slots if s.role != "background"]
        spread.spread_layout = "none"
        return
    page_w, page_h, bleed = _spread_dims(preset)
    if layout_id == "hero":
        spread.slots = spread_slots(
            "hero", page_w=page_w, page_h=page_h, bleed=bleed
        )
        spread.spread_layout = "hero"
        return
    # background: keep overlay slots and photos, replace only the background slot
    spread.slots = [s for s in spread.slots if s.role != "background"]
    spread.slots = spread_slots(
        "background", page_w=page_w, page_h=page_h, bleed=bleed
    ) + spread.slots
    spread.spread_layout = "background"
