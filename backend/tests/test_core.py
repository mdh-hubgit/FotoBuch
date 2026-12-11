from __future__ import annotations

import io
import random

import pytest
from PIL import Image

from app import geometry, images, layouts, storage
from app.models import Project
from app.presets import (
    cover_geometry,
    get_preset,
    spine_mm,
    validate_page_count,
)

PRESET_ID = "cewe-fotobuch-21x21-hardcover"
PRESET = get_preset(PRESET_ID)


# ---------------------------------------------------------------- layouts


def test_default_spreads_follow_cewe_binding():
    spreads = layouts.default_spreads(26, PRESET)
    assert len(spreads) == 14
    assert spreads[0].left_page is None
    assert spreads[0].right_page == 1
    assert spreads[-1].left_page == 26
    assert spreads[-1].right_page is None
    assert layouts.page_numbers(spreads) == list(range(1, 27))
    for spread in spreads[1:-1]:
        assert spread.right_page == spread.left_page + 1


@pytest.mark.parametrize("page_count", [26, 30, 34, 80])
def test_page_numbers_are_complete_and_unique(page_count):
    spreads = layouts.default_spreads(page_count, PRESET)
    assert layouts.page_numbers(spreads) == list(range(1, page_count + 1))


def test_two_photo_formats_have_exact_aspect_ratios():
    expected = {"duo_square": 1.0, "duo_43": 4 / 3, "duo_169": 16 / 9}
    for layout_id, ratio in expected.items():
        layout = layouts.PAGE_LAYOUTS[layout_id]
        assert layout["scope"] == "page"
        assert layout.get("mirror") is True
        slots = [
            slot.rect
            for slot in layouts.page_slots(layout_id, "left", page_w=210, page_h=210)
        ]
        assert len(slots) == 2
        first, second = slots
        for x0, y0, x1, y1 in slots:
            assert (x1 - x0) / (y1 - y0) == pytest.approx(ratio)
            assert x0 >= 5 and y0 >= 5 and x1 <= 205 and y1 <= 205
        # diagonal: top-left first, bottom-right second, both 10 mm from the trim
        assert first[3] < second[1]
        assert first[0] == pytest.approx(10)
        assert first[1] == pytest.approx(10)
        assert second[2] == pytest.approx(200)
        assert second[3] == pytest.approx(200)


def test_two_photo_formats_are_mirrored_on_the_right_page():
    for layout_id in ("duo_square", "duo_43", "duo_169"):
        left = layouts.page_slots(layout_id, "left", page_w=210, page_h=210)
        right = layouts.page_slots(layout_id, "right", page_w=210, page_h=210)
        assert len(left) == len(right) == 2
        for left_slot, right_slot in zip(left, right):
            assert right_slot.rect[0] == pytest.approx(420 - left_slot.rect[2])
            assert right_slot.rect[2] == pytest.approx(420 - left_slot.rect[0])
            assert right_slot.rect[1] == left_slot.rect[1]
            assert right_slot.rect[3] == left_slot.rect[3]


def test_apply_page_layout_keeps_photos_in_order():
    spread = layouts.make_spread(1, 2, 3, PRESET)
    spread.slots[0].photo_id = "photo-a"
    spread.slots[1].photo_id = "photo-b"

    layouts.apply_page_layout(spread, "left", "duo", PRESET)

    left = [
        slot for slot in spread.slots
        if slot.role == "photo" and (slot.rect[0] + slot.rect[2]) / 2 < 210
    ]
    right = [
        slot for slot in spread.slots
        if slot.role == "photo" and (slot.rect[0] + slot.rect[2]) / 2 > 210
    ]
    assert len(left) == 2
    assert [slot.photo_id for slot in left] == ["photo-a", None]
    assert len(right) == 1
    assert right[0].photo_id == "photo-b"
    assert spread.page_layouts.left == "duo"


def test_apply_page_layout_quad_and_blank():
    spread = layouts.make_spread(1, 2, 3, PRESET)
    layouts.apply_page_layout(spread, "right", "quad", PRESET)
    right = [
        slot for slot in spread.slots
        if (slot.rect[0] + slot.rect[2]) / 2 > 210
    ]
    assert len(right) == 4
    layouts.apply_page_layout(spread, "right", "blank", PRESET)
    assert not [slot for slot in spread.slots if slot.rect[0] > 210]


def test_hero_replaces_everything_and_survives_page_layout_switch():
    spread = layouts.make_spread(1, 2, 3, PRESET)
    spread.slots[0].photo_id = "photo-a"
    layouts.apply_spread_layout(spread, "hero", PRESET)
    assert spread.spread_layout == "hero"
    assert len(spread.slots) == 1
    assert spread.slots[0].photo_id is None
    assert spread.slots[0].rect == (-3.0, -3.0, 423.0, 213.0)

    spread.slots[0].photo_id = "hero-photo"
    layouts.apply_page_layout(spread, "right", "quad", PRESET)
    assert spread.spread_layout == "none"
    assert len(spread.slots) == 4
    assert all(slot.role == "photo" for slot in spread.slots)
    assert [slot.photo_id for slot in spread.slots].count("hero-photo") == 1


def test_background_keeps_overlay_slots():
    spread = layouts.make_spread(1, 2, 3, PRESET)
    spread.slots[0].photo_id = "photo-a"
    layouts.apply_spread_layout(spread, "background", PRESET)
    assert spread.spread_layout == "background"
    backgrounds = [slot for slot in spread.slots if slot.role == "background"]
    assert len(backgrounds) == 1
    assert backgrounds[0].rect == (-3.0, -3.0, 423.0, 213.0)
    assert len([slot for slot in spread.slots if slot.role == "photo"]) == 2

    layouts.apply_page_layout(spread, "left", "duo", PRESET)
    assert len([slot for slot in spread.slots if slot.role == "background"]) == 1

    layouts.apply_spread_layout(spread, "none", PRESET)
    assert spread.spread_layout == "none"
    assert not [slot for slot in spread.slots if slot.role == "background"]


# ---------------------------------------------------------------- presets


def test_preset_values():
    preset = get_preset(PRESET_ID)
    assert preset.trim_mm == (210.0, 210.0)
    assert preset.bleed_mm == 3.0
    assert preset.first_page_side == "right"
    assert preset.page_step == 4 and preset.page_remainder == 2
    assert preset.color_policy == "srgb"
    assert preset.pdf_version == "1.3"
    assert preset.legacy is False


def test_legacy_preset_stays_loadable():
    from app import presets

    preset = get_preset("cewe-fotobuch-xl-30x30-hardcover")
    assert preset.trim_mm == (300.0, 300.0)
    assert preset.legacy is True
    assert preset.id not in [p.id for p in _selectable_presets()]
    assert presets.default_preset().id == PRESET_ID


def _selectable_presets():
    from app import presets

    return [p for p in presets.load_presets().values() if not p.legacy]


@pytest.mark.parametrize("count", [26, 30, 34, 202])
def test_valid_page_counts(count):
    assert validate_page_count(get_preset(PRESET_ID), count) is None


@pytest.mark.parametrize("count", [22, 24, 25, 28, 200, 204])
def test_invalid_page_counts(count):
    assert validate_page_count(get_preset(PRESET_ID), count) is not None


def test_spine_and_cover_geometry():
    preset = get_preset(PRESET_ID)
    assert spine_mm(preset, 26) == 6.6
    assert spine_mm(preset, 26, override_mm=12.5) == 12.5
    assert spine_mm(preset, 202) == pytest.approx(24.2, abs=0.01)

    geometry_ = cover_geometry(preset, 26)
    assert geometry_["spine_mm"] == 6.6
    assert geometry_["width_mm"] == 456.6
    assert geometry_["height_mm"] == 240.0
    back, spine, front = geometry_["back"], geometry_["spine"], geometry_["front"]
    assert back == (15.0, 15.0, 225.0, 225.0)
    assert spine == (225.0, 15.0, 231.6, 225.0)
    assert front == (231.6, 15.0, 441.6, 225.0)
    barcode = geometry_["barcode"]
    assert barcode is not None
    assert back[0] <= barcode[0] < barcode[2] <= back[2]
    assert back[1] <= barcode[1] < barcode[3] <= back[3]


# ---------------------------------------------------------------- geometry


def test_page_boxes():
    preset = get_preset(PRESET_ID)
    assert geometry.spread_bounds(preset) == (-3.0, -3.0, 423.0, 213.0)
    assert geometry.page_media_rect(preset, "left") == (-3.0, -3.0, 213.0, 213.0)
    assert geometry.page_media_rect(preset, "right") == (207.0, -3.0, 423.0, 213.0)
    assert geometry.page_trim_rect(preset, "right") == (210.0, 0.0, 420.0, 210.0)
    assert geometry.rect_on_page((210.0, 0.0, 420.0, 210.0), "right", 210.0) == (
        0.0, 0.0, 210.0, 210.0
    )


# ---------------------------------------------------------------- free slots


def test_free_slot_defaults_and_backward_compat():
    from app.models import ImageSlot

    # Old project JSON without "fit"/"role" still loads, defaulting to cover.
    slot = ImageSlot.model_validate({"id": "x", "rect": [0, 0, 10, 10]})
    assert slot.role == "photo"
    assert slot.fit == "cover"

    free = layouts.make_free_slot((220.0, 10.0, 300.0, 80.0), fit="contain")
    assert free.role == "free"
    assert free.fit == "contain"
    assert free.photo_id is None
    with pytest.raises(ValueError):
        layouts.make_free_slot((0.0, 0.0, 10.0, 10.0), fit="stretch")


def test_free_slot_limit_per_page():
    from app.models import Project

    spreads = layouts.default_spreads(26, PRESET)
    project = Project(
        id="free-test", title="T", preset_id=PRESET_ID, page_count=26, spreads=spreads
    )
    # spreads[1] = pages 2 (left) / 3 (right); page width is 210 mm.
    for i in range(layouts.MAX_FREE_PER_PAGE):
        spreads[1].slots.append(
            layouts.make_free_slot((220.0 + i, 10.0, 280.0 + i, 60.0))
        )
    assert layouts.count_free_slots(spreads[1], "right", 210.0) == 5
    assert layouts.count_free_slots(spreads[1], "left", 210.0) == 0
    storage.validate_free_slots(project, PRESET)  # 5 is allowed

    spreads[1].slots.append(layouts.make_free_slot((220.0, 100.0, 280.0, 150.0)))
    with pytest.raises(ValueError, match="freie Bildfelder"):
        storage.validate_free_slots(project, PRESET)


def test_contain_display_rect_and_dpi():
    # 2000x1000 photo in a square 100 mm slot: fits width, letterboxed vertically.
    dx, dy, w, h = geometry.contain_display_rect(2000, 1000, 100.0, 100.0)
    assert w == pytest.approx(100.0)
    assert h == pytest.approx(50.0)
    assert dx == pytest.approx(0.0)
    assert dy == pytest.approx(25.0)

    # Focus shifts the display rect within the slot.
    _dx, dy_top, _w, _h = geometry.contain_display_rect(
        2000, 1000, 100.0, 100.0, focus_y=0.0
    )
    assert dy_top == pytest.approx(0.0)

    # Effective dpi for contain uses the displayed (fitted) size.
    dpi = geometry.effective_dpi(2000, 1000, 100.0, 100.0, fit="contain")
    assert dpi == pytest.approx(2000 / (100.0 / 25.4))


def test_crop_box_is_bounded_and_aspect_matched():
    rng = random.Random(7)
    for _ in range(500):
        image_w = rng.randint(1000, 8000)
        image_h = rng.randint(1000, 8000)
        slot_w = rng.uniform(50.0, 600.0)
        slot_h = rng.uniform(50.0, 300.0)
        zoom = rng.choice([1.0, 1.0, 1.5, 2.0, 4.0])
        focus_x = rng.random()
        focus_y = rng.random()

        left, top, right, bottom = geometry.cover_crop_box(
            image_w, image_h, slot_w, slot_h, zoom, focus_x, focus_y
        )
        assert 0 <= left < right <= image_w
        assert 0 <= top < bottom <= image_h

        crop_w = right - left
        crop_h = bottom - top
        aspect_error = abs(crop_w - crop_h * (slot_w / slot_h))
        assert aspect_error <= 3.0, (image_w, image_h, slot_w, slot_h, aspect_error)


def test_crop_box_zoom_and_focus():
    full = geometry.cover_crop_box(4000, 2000, 100.0, 100.0, 1.0, 0.5, 0.5)
    zoomed = geometry.cover_crop_box(4000, 2000, 100.0, 100.0, 2.0, 0.5, 0.5)
    full_area = (full[2] - full[0]) * (full[3] - full[1])
    zoom_area = (zoomed[2] - zoomed[0]) * (zoomed[3] - zoomed[1])
    assert zoom_area <= full_area * 0.26
    assert zoom_area >= full_area * 0.24

    left_focus = geometry.cover_crop_box(4000, 2000, 100.0, 100.0, 1.0, 0.0, 0.5)
    right_focus = geometry.cover_crop_box(4000, 2000, 100.0, 100.0, 1.0, 1.0, 0.5)
    assert left_focus[0] == 0
    assert right_focus[2] == 4000


def test_effective_dpi_matches_slot():
    # 3000 x 2000 px in a 254 x 169.33 mm slot is exactly 300 dpi.
    dpi = geometry.effective_dpi(3000, 2000, 254.0, 254.0 * 2 / 3)
    assert dpi == pytest.approx(300.0, abs=1.0)
    # Zooming in uses a smaller part of the source for the same slot.
    zoomed = geometry.effective_dpi(3000, 2000, 254.0, 254.0 * 2 / 3, zoom=2.0)
    assert zoomed == pytest.approx(150.0, abs=1.0)


def test_text_safe_area_respects_gutter():
    preset = get_preset(PRESET_ID)
    assert geometry.text_fits_safe(preset, "right", (220.0, 10.0, 410.0, 200.0))
    assert not geometry.text_fits_safe(preset, "right", (215.0, 10.0, 410.0, 200.0))
    assert geometry.text_fits_safe(preset, "left", (10.0, 10.0, 200.0, 200.0))
    assert not geometry.text_fits_safe(preset, "left", (10.0, 10.0, 210.0, 200.0))


# ---------------------------------------------------------------- storage


@pytest.fixture()
def isolated_projects(tmp_path, monkeypatch):
    """Isolated library + settings; books created under tmp."""
    import json as _json

    from app import settings as settings_module

    storage.configure_library(tmp_path / "library.json", legacy_dir=None)
    settings_file = tmp_path / "settings.json"
    books_dir = tmp_path / "books"
    settings_file.write_text(
        _json.dumps({"default_parent_dir": str(books_dir), "last_parent_dir": None}),
        encoding="utf-8",
    )
    monkeypatch.setattr(settings_module, "SETTINGS_FILE", settings_file)
    return tmp_path


def test_insert_pages_after_middle_spread(isolated_projects):
    project = storage.create_project("Einfügen", PRESET_ID, 26)
    anchor = project.spreads[3]  # pages 6–7
    anchor.slots[0].photo_id = "anchor-photo"
    old_tail = project.spreads[4]  # pages 8–9
    old_tail.slots[0].photo_id = "tail-photo"
    old_tail_id = old_tail.id

    updated = storage.insert_pages(project, 3)

    assert updated.page_count == 30
    assert len(updated.spreads) == 16
    assert layouts.page_numbers(updated.spreads) == list(range(1, 31))
    assert (updated.spreads[0].left_page, updated.spreads[0].right_page) == (None, 1)
    assert (updated.spreads[-1].left_page, updated.spreads[-1].right_page) == (30, None)

    # anchor keeps its content and page numbers
    assert (updated.spreads[3].left_page, updated.spreads[3].right_page) == (6, 7)
    assert updated.spreads[3].slots[0].photo_id == "anchor-photo"

    # two fresh spreads fill pages 8–11
    for index, pages in ((4, (8, 9)), (5, (10, 11))):
        spread = updated.spreads[index]
        assert (spread.left_page, spread.right_page) == pages
        assert all(slot.photo_id is None for slot in spread.slots)
        assert spread.page_layouts.left == spread.page_layouts.right == "single"

    # the old tail moved down by four pages and kept its photo
    assert (updated.spreads[6].left_page, updated.spreads[6].right_page) == (12, 13)
    assert updated.spreads[6].slots[0].photo_id == "tail-photo"
    assert updated.spreads[6].id != old_tail_id

    ids = [spread.id for spread in updated.spreads]
    assert len(ids) == len(set(ids))


def test_insert_pages_after_first_spread(isolated_projects):
    project = storage.create_project("Anfang", PRESET_ID, 26)
    updated = storage.insert_pages(project, 0)

    assert updated.page_count == 30
    assert layouts.page_numbers(updated.spreads) == list(range(1, 31))
    assert (updated.spreads[0].left_page, updated.spreads[0].right_page) == (None, 1)
    assert (updated.spreads[1].left_page, updated.spreads[1].right_page) == (2, 3)
    assert (updated.spreads[2].left_page, updated.spreads[2].right_page) == (4, 5)
    assert (updated.spreads[3].left_page, updated.spreads[3].right_page) == (6, 7)


def test_delete_pages_at_end_keeps_last_page(isolated_projects):
    project = storage.create_project("Ende", PRESET_ID, 30)
    updated = storage.delete_pages(project, len(project.spreads) - 3)

    assert updated.page_count == 26
    assert layouts.page_numbers(updated.spreads) == list(range(1, 27))
    assert (updated.spreads[-1].left_page, updated.spreads[-1].right_page) == (26, None)


def test_insert_pages_at_end_uses_append_rules(isolated_projects):
    project = storage.create_project("Anhängen", PRESET_ID, 26)
    updated = storage.insert_pages(project, len(project.spreads) - 1)

    assert updated.page_count == 30
    assert layouts.page_numbers(updated.spreads) == list(range(1, 31))
    assert (updated.spreads[-3].left_page, updated.spreads[-3].right_page) == (26, 27)
    assert (updated.spreads[-2].left_page, updated.spreads[-2].right_page) == (28, 29)
    assert (updated.spreads[-1].left_page, updated.spreads[-1].right_page) == (30, None)


def test_delete_pages_renumbers_and_keeps_following_content(isolated_projects):
    project = storage.create_project("Löschen", PRESET_ID, 30)
    following = project.spreads[3]  # pages 6–7
    following.slots[0].photo_id = "keep-photo"

    updated = storage.delete_pages(project, 1)

    assert updated.page_count == 26
    assert len(updated.spreads) == 14
    assert layouts.page_numbers(updated.spreads) == list(range(1, 27))
    assert (updated.spreads[0].left_page, updated.spreads[0].right_page) == (None, 1)
    assert (updated.spreads[1].left_page, updated.spreads[1].right_page) == (2, 3)
    assert updated.spreads[1].slots[0].photo_id == "keep-photo"
    assert (updated.spreads[-1].left_page, updated.spreads[-1].right_page) == (26, None)


def test_page_structure_edits_reject_invalid_requests(isolated_projects):
    project = storage.create_project("Grenzen", PRESET_ID, 26)

    with pytest.raises(ValueError):
        storage.insert_pages(project, 0, 2)
    with pytest.raises(ValueError):
        storage.insert_pages(project, 99)
    with pytest.raises(ValueError):
        storage.delete_pages(project, 1)  # would drop below 26 pages
    with pytest.raises(ValueError):
        storage.delete_pages(project, 0)

    larger = storage.add_pages(project, 4)
    with pytest.raises(ValueError):
        storage.delete_pages(larger, 0)
    with pytest.raises(ValueError):
        storage.delete_pages(larger, len(larger.spreads) - 2)  # includes the last page


def test_project_lifecycle(isolated_projects):
    project = storage.create_project("Sommer 2026", PRESET_ID, 26)
    assert project.id.startswith("sommer-2026-")
    assert isinstance(project, Project)
    assert project.cover.title == "Sommer 2026"

    loaded = storage.load_project(project.id)
    assert loaded.page_count == 26
    assert len(loaded.spreads) == 14

    loaded.title = "Sommer am Meer"
    storage.save_project(loaded)
    assert storage.load_project(project.id).title == "Sommer am Meer"

    summaries = storage.list_projects()
    assert [summary.id for summary in summaries] == [project.id]
    assert summaries[0].cover_thumb_url is None

    storage.add_pages(loaded, 4)
    assert loaded.page_count == 30
    assert layouts.page_numbers(loaded.spreads) == list(range(1, 31))
    assert storage.load_project(project.id).page_count == 30

    with pytest.raises(ValueError):
        storage.add_pages(loaded, 2)

    storage.delete_project(project.id)
    assert storage.list_projects() == []


def test_create_project_rejects_invalid_page_count(isolated_projects):
    with pytest.raises(ValueError):
        storage.create_project("Ungültig", PRESET_ID, 28)


def test_project_id_traversal_is_rejected(isolated_projects):
    with pytest.raises(ValueError):
        storage.project_dir("../etc")


def test_photo_import_creates_thumbnail_and_deduplicates(isolated_projects):
    project = storage.create_project("Fotos", PRESET_ID, 26)
    buffer = io.BytesIO()
    Image.new("RGB", (640, 480), (200, 30, 40)).save(buffer, "JPEG")
    data = buffer.getvalue()

    photo = images.import_photo(project.id, "strand.jpg", "image/jpeg", data)
    assert (photo.width, photo.height) == (640, 480)
    assert photo.filename == f"{photo.id}.jpg"
    assert images.photo_path(project.id, photo.id).is_file()
    assert images.thumbnail_path(project.id, photo.id).is_file()

    duplicate = images.import_photo(project.id, "strand-kopie.jpg", "image/jpeg", data)
    assert duplicate.id == photo.id
    assert len(storage.load_photos(project.id)) == 1

    with pytest.raises(ValueError):
        images.import_photo(project.id, "kaputt.jpg", "image/jpeg", b"not an image")
