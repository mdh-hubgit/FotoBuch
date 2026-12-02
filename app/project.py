"""Projektmodell und Persistenz (project.json im Fotobuch-Ordner)."""

import copy
import json
import os
import uuid

from . import layouts, settings

PROJECT_FILENAME = "project.json"

DEFAULT_BG_COLOR = "#3d4147"


def new_project(folder=None):
    return {
        "version": 1,
        "folder": folder,
        "title": "Mein Fotobuch",
        "spine_width_mm": settings.DEFAULT_SPINE_MM,
        "cover": {
            "enabled": True,
            "bg_color": "#ffffff",
            "front_image": None,
            "front_crop": default_crop(),
            "back_image": None,
            "back_crop": default_crop(),
            "spine_text": "",
            "spine_text_size": 20,
            "spine_text_color": "#111111",
            "texts": [],
        },
        "spreads": [new_spread(first=True)],
    }


def default_crop():
    return {"fx": 0.5, "fy": 0.5, "zoom": 1.0}


def new_spread(first=False):
    return {
        "id": uuid.uuid4().hex[:10],
        "kind": "single_right" if first else "double",
        "layout": "pages",
        "placement": "right" if first else "both",
        "page_layouts": {"left": "empty", "right": "two"} if first else {"left": "two", "right": "two"},
        "margin_mm": 0.0,
        "bg_color": DEFAULT_BG_COLOR,
        "bg_crop": default_crop(),
        "slots": [],
        "texts": [],
    }


def sync_slots(spread):
    """Passt die Slot-Belegung an das Layout an.

    Individuell vergrößerte/verkleinerte Rahmen (custom_rect) bleiben
    erhalten, solange der Slot-Key weiter existiert.
    """
    defs = layouts.spread_slots(spread["layout"], spread.get("placement", "right"),
                                spread.get("page_layouts"),
                                float(spread.get("margin_mm", 0) or 0))
    old = {s["key"]: s for s in spread.get("slots", [])}
    new_slots = []
    for d in defs:
        prev = old.get(d["key"])
        rect = d["rect"]
        if prev and prev.get("custom_rect") and prev.get("rect"):
            rect = prev["rect"]
        new_slots.append({
            "key": d["key"],
            "kind": d["kind"],
            "page": d["page"],
            "rect": rect,
            "custom_rect": bool(prev and prev.get("custom_rect")),
            "image": prev["image"] if prev else None,
            "crop": dict(prev["crop"]) if prev else default_crop(),
        })
    spread["slots"] = new_slots


def set_layout(spread, layout, placement=None):
    spread["layout"] = layout
    if placement is not None:
        spread["placement"] = placement
    if layout != "pages" and "placement" not in spread:
        spread["placement"] = "right"
    sync_slots(spread)


def set_page_layout(spread, side, page_layout):
    spread.setdefault("page_layouts", {})[side] = page_layout
    if spread["layout"] == "pages":
        sync_slots(spread)


def spread_page_count(spread):
    return 1 if spread.get("kind") == "single_right" else 2


def total_page_count(project):
    n = sum(spread_page_count(s) for s in project["spreads"])
    return n + 1  # + Umschlag/Deckblatt


def text_defaults():
    return {
        "x": 320, "y": 150, "w": 160, "h": 30,
        "text": "Dein Text",
        "size": 18,
        "color": "#111111",
        "align": "left",
        "bold": False,
        "font": "sans",
        "rotation": 0,
    }


def load(folder):
    path = os.path.join(folder, PROJECT_FILENAME)
    if not os.path.isfile(path):
        p = new_project(folder)
        save(p)
        return p
    with open(path, "r", encoding="utf-8") as f:
        p = json.load(f)
    p.setdefault("folder", folder)
    for s in p["spreads"]:
        s.setdefault("kind", "double")
        s.setdefault("layout", "pages")
        s.setdefault("placement", "right")
        s.setdefault("page_layouts", {"left": "empty", "right": "two"})
        s.setdefault("margin_mm", 0.0)
        s.setdefault("bg_color", DEFAULT_BG_COLOR)
        s.setdefault("bg_crop", default_crop())
        s.setdefault("texts", [])
        sync_slots(s)
    p.setdefault("cover", new_project()["cover"])
    return p


def save(project):
    folder = project.get("folder")
    if not folder:
        return
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, PROJECT_FILENAME)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(project, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
