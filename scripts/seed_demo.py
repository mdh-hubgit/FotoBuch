"""Create a demo photo book that exercises all five layout features.

Run from the repository root:

    .venv/bin/python scripts/seed_demo.py [--parent-dir DIR]

The book is created as a self-contained folder (project.json, photos/,
thumbnails/, exports/), registered in the central library, and its final
path and id are printed.  Without ``--parent-dir`` the configured default
books directory is used.
"""
from __future__ import annotations

import argparse
import io
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import images, layouts, presets, storage  # noqa: E402
from app.models import TextElement  # noqa: E402

PRESET_ID = "cewe-fotobuch-20x20-hardcover"

PALETTES = [
    ((28, 78, 120), (250, 190, 90)),
    ((12, 96, 92), (240, 220, 170)),
    ((120, 52, 70), (245, 180, 140)),
    ((40, 60, 110), (170, 210, 235)),
    ((90, 70, 40), (235, 205, 150)),
    ((30, 90, 60), (200, 235, 190)),
    ((110, 40, 40), (250, 200, 160)),
    ((50, 50, 70), (210, 210, 230)),
]


def make_image(index: int, width: int, height: int) -> bytes:
    top, bottom = PALETTES[index % len(PALETTES)]
    image = Image.new("RGB", (width, height), top)
    draw = ImageDraw.Draw(image)

    for y in range(height):
        t = y / max(1, height - 1)
        color = tuple(int(top[c] * (1 - t) + bottom[c] * t) for c in range(3))
        draw.line([(0, y), (width, y)], fill=color)

    # Sun and layered hills make orientation and cropping obvious.
    radius = int(min(width, height) * 0.16)
    cx = int(width * (0.25 + 0.5 * ((index * 37) % 100) / 100))
    cy = int(height * 0.3)
    draw.ellipse(
        [cx - radius, cy - radius, cx + radius, cy + radius],
        fill=(255, 238, 190),
    )
    for layer in range(3):
        base = int(height * (0.58 + layer * 0.12))
        points = [(0, height)]
        for step in range(9):
            x = int(width * step / 8)
            wave = math.sin(step * 1.3 + index + layer) * height * 0.05
            points.append((x, int(base + wave)))
        points.append((width, height))
        shade = 40 + layer * 18
        draw.polygon(points, fill=(shade, shade + 25, shade + 20))

    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=90, optimize=True)
    return buffer.getvalue()


def main() -> None:
    parser = argparse.ArgumentParser(description="Demo-Fotobuch anlegen")
    parser.add_argument(
        "--parent-dir",
        default=None,
        help="Zielordner für das neue Fotobuch (Standard: konfigurierter Fotobuecher-Ordner)",
    )
    args = parser.parse_args()

    project = storage.create_project(
        "Demo Sommer 2026",
        PRESET_ID,
        26,
        parent_dir=args.parent_dir,
    )
    preset = presets.get_preset(PRESET_ID)

    landscape = [make_image(i, 4000, 2667) for i in range(4)]
    portrait = [make_image(i + 4, 2400, 3600) for i in range(4)]

    def upload(data: bytes, name: str) -> str:
        return images.import_photo(project.id, name, "image/jpeg", data).id

    wide = [upload(data, f"weit-{i}.jpg") for i, data in enumerate(landscape)]
    tall = [upload(data, f"hoch-{i}.jpg") for i, data in enumerate(portrait)]

    spreads = project.spreads

    # Page 1: single photo.
    spreads[0].slots[0].photo_id = wide[0]

    # Pages 2-3: one photo across the double page.
    layouts.apply_spread_layout(spreads[1], "hero", preset)
    spreads[1].slots[0].photo_id = wide[1]

    # Pages 4-5: two photos per page.
    layouts.apply_page_layout(spreads[2], "left", "duo", preset)
    layouts.apply_page_layout(spreads[2], "right", "duo", preset)
    for slot, photo_id in zip(spreads[2].slots, [tall[0], tall[1], tall[2], tall[3]]):
        slot.photo_id = photo_id

    # Pages 6-7: four photos per page.
    layouts.apply_page_layout(spreads[3], "left", "quad", preset)
    layouts.apply_page_layout(spreads[3], "right", "quad", preset)
    for index, slot in enumerate(spreads[3].slots):
        slot.photo_id = wide[index % len(wide)]

    # Pages 8-9: full-bleed background with two overlay photos and free text.
    layouts.apply_spread_layout(spreads[4], "background", preset)
    spreads[4].slots[0].photo_id = wide[2]
    overlays = [slot for slot in spreads[4].slots if slot.role == "photo"]
    for slot, photo_id in zip(overlays, [tall[1], tall[2]]):
        slot.photo_id = photo_id
    spreads[4].texts.append(TextElement(
        id="demo-title",
        rect=(16.0, 154.0, 190.0, 189.0),
        content="Am Meer",
        font="serif",
        size_pt=54,
        color="#ffffff",
        align="left",
        valign="bottom",
        weight="bold",
    ))

    # Pages 10-11: typographic spread.
    spreads[5].texts.append(TextElement(
        id="demo-chapter",
        rect=(27.0, 60.0, 373.0, 140.0),
        content="Sommer 2026",
        font="serif",
        size_pt=72,
        color="#1d2b36",
        align="center",
        valign="middle",
        weight="bold",
    ))
    spreads[5].texts.append(TextElement(
        id="demo-sub",
        rect=(53.0, 140.0, 347.0, 167.0),
        content="Ein Jahr zwischen Küste, Licht und Wind",
        font="sans",
        size_pt=20,
        color="#5b6b76",
        align="center",
        valign="top",
    ))

    # Remaining pages: one photo per page.
    photo_index = 0
    for spread in spreads[6:]:
        for slot in spread.slots:
            if slot.role == "photo":
                slot.photo_id = wide[photo_index % len(wide)]
                photo_index += 1

    project.cover.front_photo_id = wide[3]
    project.cover.back_photo_id = wide[0]
    project.cover.spine_photo_id = tall[3]
    project.cover.title = "Sommer 2026"
    project.cover.subtitle = "Ein Jahr am Meer"
    project.cover.spine_text = "SOMMER 2026"
    project.cover.title_color = "#ffffff"
    project.cover.text_color = "#ffffff"

    storage.save_project(project)
    final_path = storage.project_dir(project.id)
    print(f"Demo-Projekt angelegt: {project.id}")
    print(f"Pfad: {final_path}")
    print(f"Öffnen: http://127.0.0.1:5173  (Projektliste)")


if __name__ == "__main__":
    main()
