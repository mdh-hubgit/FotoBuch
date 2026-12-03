from __future__ import annotations

from uuid import uuid4

from .models import ImageSlot, PageLayouts, Spread

Rect = tuple[float, float, float, float]


def _id(prefix: str) -> str:
    return f"{prefix}{uuid4().hex[:10]}"


PAGE_LAYOUTS: dict[str, dict] = {
    "blank": {
        "id": "blank",
        "label": "Leer",
        "scope": "page",
        "slots": [],
    },
    "single": {
        "id": "single",
        "label": "1 Foto",
        "scope": "page",
        "slots": [[10.0, 10.0, 290.0, 290.0]],
    },
    "duo_square": {
        "id": "duo_square",
        "label": "2 Fotos · Quadrat",
        "scope": "page",
        "mirror": True,
        "slots": [
            [10.0, 10.0, 145.0, 145.0],
            [155.0, 155.0, 290.0, 290.0],
        ],
    },
    "duo_43": {
        "id": "duo_43",
        "label": "2 Fotos · 4:3",
        "scope": "page",
        "mirror": True,
        "slots": [
            [10.0, 10.0, 190.0, 145.0],
            [110.0, 155.0, 290.0, 290.0],
        ],
    },
    "duo_169": {
        "id": "duo_169",
        "label": "2 Fotos · 16:9",
        "scope": "page",
        "mirror": True,
        "slots": [
            [10.0, 10.0, 250.0, 145.0],
            [50.0, 155.0, 290.0, 290.0],
        ],
    },
    "duo": {
        "id": "duo",
        "label": "2 Fotos · Hochformat",
        "scope": "page",
        "slots": [
            [10.0, 10.0, 145.0, 290.0],
            [155.0, 10.0, 290.0, 290.0],
        ],
    },
    "quad": {
        "id": "quad",
        "label": "4 Fotos",
        "scope": "page",
        "slots": [
            [10.0, 10.0, 145.0, 145.0],
            [155.0, 10.0, 290.0, 145.0],
            [10.0, 155.0, 145.0, 290.0],
            [155.0, 155.0, 290.0, 290.0],
        ],
    },
}

SPREAD_LAYOUTS: dict[str, dict] = {
    "none": {
        "id": "none",
        "label": "Kein Spread-Layout",
        "scope": "spread",
        "mode": "none",
        "slots": [],
    },
    "hero": {
        "id": "hero",
        "label": "Foto auf Doppelseite",
        "scope": "spread",
        "mode": "replace",
        "slots": [[-3.0, -3.0, 603.0, 303.0]],
    },
    "background": {
        "id": "background",
        "label": "Foto als Hintergrund",
        "scope": "spread",
        "mode": "background",
        "slots": [[-3.0, -3.0, 603.0, 303.0]],
    },
}


def layouts_payload() -> dict:
    return {
        "page": list(PAGE_LAYOUTS.values()),
        "spread": list(SPREAD_LAYOUTS.values()),
    }


def page_slots(layout_id: str, side: str, offset: float | None = None) -> list[ImageSlot]:
    if layout_id not in PAGE_LAYOUTS:
        raise ValueError(f"unknown page layout: {layout_id}")
    if side not in ("left", "right"):
        raise ValueError("side must be 'left' or 'right'")
    if offset is None:
        offset = 0.0 if side == "left" else 300.0
    layout = PAGE_LAYOUTS[layout_id]
    mirror = bool(layout.get("mirror")) and side == "right"
    slots: list[ImageSlot] = []
    for x0, y0, x1, y1 in layout["slots"]:
        if mirror:
            # Mirror the page-local preview horizontally for the right page.
            x0, x1 = 300.0 - x1, 300.0 - x0
        slots.append(ImageSlot(
            id=_id("sl"),
            rect=(x0 + offset, y0, x1 + offset, y1),
        ))
    return slots


def spread_slots(layout_id: str) -> list[ImageSlot]:
    if layout_id not in SPREAD_LAYOUTS:
        raise ValueError(f"unknown spread layout: {layout_id}")
    layout = SPREAD_LAYOUTS[layout_id]
    role = "background" if layout_id == "background" else "photo"
    return [
        ImageSlot(id=_id("sl"), rect=tuple(rect), role=role)
        for rect in layout["slots"]
    ]


def _page_layouts(left_page: int | None, right_page: int | None) -> PageLayouts:
    return PageLayouts(
        left="single" if left_page is not None else "blank",
        right="single" if right_page is not None else "blank",
    )


def make_spread(index: int, left_page: int | None, right_page: int | None) -> Spread:
    layouts = _page_layouts(left_page, right_page)
    slots: list[ImageSlot] = []
    if left_page is not None:
        slots.extend(page_slots(layouts.left, "left"))
    if right_page is not None:
        slots.extend(page_slots(layouts.right, "right"))
    return Spread(
        id=f"s{index:03d}",
        left_page=left_page,
        right_page=right_page,
        page_layouts=layouts,
        slots=slots,
    )


def default_spreads(page_count: int) -> list[Spread]:
    """CEWE binding: page 1 is a single right page, the last page a single left page."""
    if page_count < 2:
        raise ValueError("page_count must be at least 2")
    spreads: list[Spread] = [
        make_spread(0, None, 1),
    ]
    page = 2
    while page + 1 < page_count:
        spreads.append(make_spread(len(spreads), page, page + 1))
        page += 2
    spreads.append(make_spread(len(spreads), page_count, None))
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


def side_for_slot(spread: Spread, slot: ImageSlot) -> str | None:
    center = (slot.rect[0] + slot.rect[2]) / 2
    if center < 300:
        return "left" if spread.left_page is not None else None
    return "right" if spread.right_page is not None else None


def apply_page_layout(spread: Spread, side: str, layout_id: str) -> None:
    """Replace photo slots on one page, keeping existing photos in order."""
    if side not in ("left", "right"):
        raise ValueError("side must be 'left' or 'right'")
    if layout_id not in PAGE_LAYOUTS:
        raise ValueError(f"unknown page layout: {layout_id}")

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
            if slot.role == "photo" and side_for_slot(spread, slot) == side and slot.photo_id
        ]
    kept = [
        slot for slot in spread.slots
        if not (slot.role == "photo" and side_for_slot(spread, slot) == side)
    ]
    offset = 0.0 if side == "left" else 300.0
    new_slots = page_slots(layout_id, side, offset)
    for slot, photo_id in zip(new_slots, old_photo_ids):
        slot.photo_id = photo_id
    spread.slots = kept + new_slots
    if side == "left":
        spread.page_layouts.left = layout_id
    else:
        spread.page_layouts.right = layout_id


def apply_spread_layout(spread: Spread, layout_id: str) -> None:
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
    if layout_id == "hero":
        spread.slots = spread_slots("hero")
        spread.spread_layout = "hero"
        return
    # background: keep overlay slots and photos, replace only the background slot
    spread.slots = [s for s in spread.slots if s.role != "background"]
    spread.slots = spread_slots("background") + spread.slots
    spread.spread_layout = "background"
