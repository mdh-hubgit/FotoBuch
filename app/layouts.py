"""Layout-Templates für die Seitenoptionen.

Koordinatensystem:
- Doppelseite (Spread): 606 x 306 mm Datenformat inkl. Beschnitt.
  - Linke Seite Endformat:  x 3 .. 303
  - Rechte Seite Endformat: x 303 .. 603
- Alle Rechtecke: [x, y, w, h] in mm, Ursprung oben links im Datenformat.

Slots vom Typ "photo" nehmen Bilder auf. Overlay-Slots ("overlay") erhalten
automatisch einen schmalen weißen Rahmen.

margin: zusätzlicher Rand in mm, um den Foto-Bereiche vom Seitenrand
eingezogen werden (CEWE: Rand lassen).
"""

from . import settings

MARGIN = 25.0     # Grundabstand der Overlay-Fotos vom Zuschnittrand
GAP = 10.0        # Lücke zwischen Overlay-Fotos
FRAME = 3.0       # weißer Rahmen um Overlay-Fotos

PAGE_LAYOUTS = ("empty", "one", "two", "four")
SPREAD_LAYOUTS = ("pages", "full", "bg2", "bg4")

LAYOUT_LABELS = {
    "pages": "Einzelseiten gestalten",
    "full": "Foto auf Doppelseite",
    "bg2": "Hintergrundfoto + 2 Fotos",
    "bg4": "Hintergrundfoto + 4 Fotos",
}
PAGE_LAYOUT_LABELS = {
    "empty": "Leer / nur Text",
    "one": "1 Foto",
    "two": "2 Fotos",
    "four": "4 Fotos",
}


def _inset(rect, m):
    if m <= 0:
        return rect
    return [rect[0] + m, rect[1] + m, rect[2] - 2 * m, rect[3] - 2 * m]


def _page_rects(page_layout, margin):
    if page_layout == "one":
        return [_inset([0, 0, 300, 300], margin)]
    if page_layout == "two":
        return [
            _inset([0, 0, 150, 300], margin),
            _inset([150, 0, 150, 300], margin),
        ]
    if page_layout == "four":
        return [
            _inset([0, 0, 150, 150], margin),
            _inset([150, 0, 150, 150], margin),
            _inset([0, 150, 150, 150], margin),
            _inset([150, 150, 150, 150], margin),
        ]
    return []


def _page_offset(side):
    return settings.BLEED_MM if side == "left" else settings.BLEED_MM + settings.PAGE_MM


def page_slots(page_layout, margin=0.0):
    """Slots einer Einzelseite in Seitenkoordinaten (0..300)."""
    return [{"key": f"p{i}", "kind": "photo", "rect": r}
            for i, r in enumerate(_page_rects(page_layout, margin))]


def spread_slots(layout, placement="right", page_layouts=None, margin=0.0):
    """Liefert die Slot-Liste eines Spreads in Spread-Koordinaten.

    placement: "left" | "right" | "both" (nur relevant für layout "pages").
    page_layouts: {"left": "one"|"two"|"four"|"empty", "right": ...} für layout "pages".
    Jeder Slot: {key, kind, page, rect} – page ist "spread", "left" oder "right".
    """
    slots = []
    if layout == "full":
        slots.append({"key": "bg", "kind": "photo", "page": "spread",
                      "rect": _inset([0, 0, settings.SPREAD_W_MM, settings.SPREAD_H_MM], margin)})
    elif layout in ("bg2", "bg4"):
        slots.append({"key": "bg", "kind": "photo", "page": "spread",
                      "rect": _inset([0, 0, settings.SPREAD_W_MM, settings.SPREAD_H_MM], margin)})
        x0 = settings.BLEED_MM + MARGIN + margin
        x1 = settings.BLEED_MM + 2 * settings.PAGE_MM - MARGIN - margin
        y0 = settings.BLEED_MM + MARGIN + margin
        y1 = settings.SPREAD_H_MM - settings.BLEED_MM - MARGIN - margin
        if layout == "bg2":
            w = (x1 - x0 - GAP) / 2
            rects = [[x0, y0, w, y1 - y0], [x0 + w + GAP, y0, w, y1 - y0]]
        else:
            w = (x1 - x0 - GAP) / 2
            h = (y1 - y0 - GAP) / 2
            rects = [
                [x0, y0, w, h], [x0 + w + GAP, y0, w, h],
                [x0, y0 + h + GAP, w, h], [x0 + w + GAP, y0 + h + GAP, w, h],
            ]
        for i, r in enumerate(rects):
            slots.append({"key": f"ov{i}", "kind": "overlay", "page": "spread", "rect": r})
    else:  # pages
        page_layouts = page_layouts or {}
        for side in ("left", "right"):
            if placement == "right" and side == "left":
                continue
            if placement == "left" and side == "right":
                continue
            off = _page_offset(side)
            for i, r in enumerate(_page_rects(page_layouts.get(side, "empty"), margin)):
                slots.append({"key": f"{side}{i}", "kind": "photo", "page": side,
                              "rect": [r[0] + off, r[1], r[2], r[3]]})
    return slots
