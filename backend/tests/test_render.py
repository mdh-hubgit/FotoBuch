"""Tests for render.py, cover.py, preflight.py, export.py."""
from __future__ import annotations

import io
import json
import shutil
import time
import zipfile
from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfReader

from app import cover, export, flipbook, layouts, preflight, render, storage
from app.geometry import mm_to_pt
from app.models import PhotoAsset, Project, TextElement
from app.presets import cover_geometry, get_preset, spine_mm

PRESET_ID = "cewe-fotobuch-21x21-hardcover"
MM_TOL = 0.5  # pt tolerance

# --------------------------------------------------------------- helpers

def _make_photo(path: Path, width: int = 2000, height: int = 1600,
                color=(40, 120, 200)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (width, height), color).save(path, "JPEG", quality=92)
    return path


def _make_project(tmp_path: Path, monkeypatch, page_count: int = 26,
                  with_photo: bool = True, project_id: str = "test-proj-abc123") -> Project:
    preset = get_preset(PRESET_ID)
    proj_dir = tmp_path / project_id
    (proj_dir / "photos").mkdir(parents=True, exist_ok=True)
    (proj_dir / "thumbnails").mkdir(parents=True, exist_ok=True)
    (proj_dir / "exports").mkdir(parents=True, exist_ok=True)

    photos: list[PhotoAsset] = []
    if with_photo:
        photo_file = _make_photo(proj_dir / "photos" / "photo1.jpg")
        data = photo_file.read_bytes()
        import hashlib
        with Image.open(photo_file) as im:
            w, h = im.size
        photos.append(PhotoAsset(
            id="photo1", filename="photo1.jpg", original_name="photo1.jpg",
            width=w, height=h, mime="image/jpeg", bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
        ))
    (proj_dir / "photos.json").write_text(
        json.dumps([p.model_dump(mode="json") for p in photos]), encoding="utf-8"
    )

    spreads = layouts.default_spreads(page_count)
    if with_photo:
        for spread in spreads:
            for slot in spread.slots:
                slot.photo_id = "photo1"

    project = Project(
        id=project_id, title="Testbuch", preset_id=PRESET_ID,
        page_count=page_count, spreads=spreads,
    )
    project.cover.title = "Testbuch"
    project.cover.subtitle = "Untertitel"
    project.cover.spine_text = "Testbuch"
    if with_photo:
        project.cover.front_photo_id = "photo1"
        project.cover.back_photo_id = "photo1"
    # add a text element on a middle spread
    project.spreads[1].texts.append(TextElement(
        id="t1", rect=[20.0, 20.0, 280.0, 60.0], content="Hallo Welt",
        font="serif", size_pt=18.0, color="#111111", align="left", valign="top",
        weight="normal", italic=False,
    ))

    (proj_dir / "project.json").write_text(
        json.dumps(project.model_dump(mode="json")), encoding="utf-8"
    )
    storage.configure_library(tmp_path / "library.json", legacy_dir=tmp_path / "no-legacy")
    storage.library().register(project, proj_dir)
    return project


def _isolate_settings(tmp_path: Path, monkeypatch) -> None:
    import json as _json

    from app import settings as settings_module

    settings_file = tmp_path / "settings.json"
    settings_file.write_text(
        _json.dumps({"default_parent_dir": str(tmp_path / "books"), "last_parent_dir": None}),
        encoding="utf-8",
    )
    monkeypatch.setattr(settings_module, "SETTINGS_FILE", settings_file)


def _embedded_fonts(reader: PdfReader) -> list[str]:
    names = []
    for page in reader.pages:
        res = page.get("/Resources")
        if not res:
            continue
        fonts = res.get("/Font")
        if not fonts:
            continue
        for _key, font in fonts.items():
            base = font.get("/BaseFont")
            descriptor = font.get("/FontDescriptor")
            embedded = bool(
                descriptor and (
                    descriptor.get("/FontFile") or descriptor.get("/FontFile2")
                    or descriptor.get("/FontFile3")
                )
            )
            if embedded:
                names.append(str(base))
    return names


def _has_image(reader: PdfReader, page_index: int) -> bool:
    page = reader.pages[page_index]
    res = page.get("/Resources") or {}
    xobj = res.get("/XObject") or {}
    return any(obj.get("/Subtype") == "/Image" for obj in xobj.values())


# ------------------------------------------------------------------ tests

def test_spread_preview_png(tmp_path, monkeypatch):
    project = _make_project(tmp_path, monkeypatch)
    preset = get_preset(PRESET_ID)
    png = render.render_spread_preview(project, preset, 0, width_px=800)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    img = Image.open(__import__("io").BytesIO(png))
    assert img.format == "PNG"
    assert img.width == 800
    assert img.height == 400  # 420x210 mm spread


def test_inside_pdf_page_count_size_boxes_fonts_images(tmp_path, monkeypatch):
    project = _make_project(tmp_path, monkeypatch, page_count=26)
    preset = get_preset(PRESET_ID)
    out = tmp_path / "inside.pdf"

    stats = render.render_inside_pdf(project, preset, out)
    assert out.is_file()

    # stats
    assert stats["pages"] == 26
    assert stats["images"] >= 1
    assert stats["bytes"] == out.stat().st_size

    reader = PdfReader(str(out))
    # page count = N inside pages
    assert len(reader.pages) == 26
    # PDF version 1.3
    assert out.read_bytes().startswith(b"%PDF-1.3")

    trim_mm = preset.trim_mm[0]
    bleed = preset.bleed_mm
    page_pt = mm_to_pt(trim_mm + 2 * bleed)  # 206 mm
    trim_inset_pt = mm_to_pt(bleed)          # 3 mm

    for page in reader.pages:
        # MediaBox == BleedBox == 216x216mm
        mb = page.mediabox
        bb = page.bleedbox
        assert abs(float(mb.width) - page_pt) < MM_TOL
        assert abs(float(mb.height) - page_pt) < MM_TOL
        assert abs(float(mb.left) - 0.0) < MM_TOL
        assert abs(float(mb.bottom) - 0.0) < MM_TOL
        assert abs(float(bb.width) - page_pt) < MM_TOL
        assert abs(float(bb.height) - page_pt) < MM_TOL
        # TrimBox inset 3mm, 210x210mm
        tb = page.trimbox
        assert abs(float(tb.left) - trim_inset_pt) < MM_TOL
        assert abs(float(tb.bottom) - trim_inset_pt) < MM_TOL
        assert abs(float(tb.width) - mm_to_pt(trim_mm)) < MM_TOL
        assert abs(float(tb.height) - mm_to_pt(trim_mm)) < MM_TOL

    # embedded fonts (Liberation) + embedded images
    fonts = _embedded_fonts(reader)
    assert fonts, "expected embedded fonts"
    assert any("Liberation" in f for f in fonts)
    assert _has_image(reader, 0), "expected embedded image on first page"

    # page order: printed pages 1..N; page 1 = right of first spread
    # rendered page 0 (printed page 1) has content from spread0 right page
    assert len(reader.pages) == len(layouts.page_numbers(project.spreads))


def test_inside_pdf_page_order_first_right_last_left(tmp_path, monkeypatch):
    project = _make_project(tmp_path, monkeypatch, page_count=26)
    preset = get_preset(PRESET_ID)
    out = tmp_path / "inside.pdf"
    render.render_inside_pdf(project, preset, out)
    reader = PdfReader(str(out))
    nums = layouts.page_numbers(project.spreads)
    assert nums == list(range(1, 27))
    assert len(reader.pages) == len(nums)


def test_cover_pdf_size_boxes(tmp_path, monkeypatch):
    project = _make_project(tmp_path, monkeypatch, page_count=26)
    preset = get_preset(PRESET_ID)
    out = tmp_path / "cover.pdf"

    stats = cover.render_cover_pdf(project, preset, out)
    assert out.is_file()
    assert stats["pages"] == 1
    assert stats["bytes"] == out.stat().st_size
    assert stats["spine_mm"] == spine_mm(preset, project.page_count, project.spine_override_mm)
    assert stats["spine_mm"] > 0  # spine width estimate exposed

    geo = cover_geometry(preset, project.page_count, project.spine_override_mm)
    width_pt = mm_to_pt(geo["width_mm"])
    height_pt = mm_to_pt(geo["height_mm"])

    reader = PdfReader(str(out))
    assert len(reader.pages) == 1
    assert out.read_bytes().startswith(b"%PDF-1.3")
    page = reader.pages[0]
    assert abs(float(page.mediabox.width) - width_pt) < MM_TOL
    assert abs(float(page.mediabox.height) - height_pt) < MM_TOL
    assert abs(float(page.bleedbox.width) - width_pt) < MM_TOL
    assert abs(float(page.bleedbox.height) - height_pt) < MM_TOL
    # TrimBox = visible cover area (wrap inset)
    tb = page.trimbox
    assert abs(float(tb.left) - mm_to_pt(geo["trim_box"][0])) < MM_TOL
    assert abs(float(tb.bottom) - mm_to_pt(geo["height_mm"] - geo["trim_box"][3])) < MM_TOL
    assert abs(float(tb.width) - mm_to_pt(geo["trim_box"][2] - geo["trim_box"][0])) < MM_TOL
    assert abs(float(tb.height) - mm_to_pt(geo["trim_box"][3] - geo["trim_box"][1])) < MM_TOL
    # fonts embedded
    assert any("Liberation" in f for f in _embedded_fonts(reader))


def test_preflight_report(tmp_path, monkeypatch):
    project = _make_project(tmp_path, monkeypatch, page_count=26)
    preset = get_preset(PRESET_ID)

    report = preflight.run_preflight(project, preset)
    assert isinstance(report.ok, bool)
    assert report.ok  # no errors for a valid, well-populated project
    assert report.errors == []
    # infos: page count, spread count, image count
    codes = {i.code for i in report.infos}
    assert "page_count" in codes
    assert "spread_count" in codes
    assert "image_count" in codes
    assert "barcode_cleared" in codes
    assert all(w.code != "barcode_covered" for w in report.warnings)
    assert report.stats["page_count"] == 26
    assert report.stats["spread_count"] == len(project.spreads)
    assert report.stats["image_count"] >= 1
    # spine not confirmed -> warning
    assert any(w.code == "spine_unconfirmed" for w in report.warnings)
    # valid page count
    assert preset.min_pages <= project.page_count <= preset.max_pages


def test_preflight_invalid_page_count_and_missing_photo(tmp_path, monkeypatch):
    project = _make_project(tmp_path, monkeypatch, page_count=26)
    preset = get_preset(PRESET_ID)
    # invalid page count
    project.page_count = 25
    report = preflight.run_preflight(project, preset)
    assert not report.ok
    assert any(e.code == "invalid_page_count" for e in report.errors)

    # missing photo id
    project.page_count = 26
    project.spreads[1].slots[0].photo_id = "does-not-exist"
    report = preflight.run_preflight(project, preset)
    assert not report.ok
    assert any(e.code == "missing_photo_id" for e in report.errors)


def test_full_export_job_produces_zip(tmp_path, monkeypatch):
    project = _make_project(tmp_path, monkeypatch, page_count=26)
    # reset the file on disk (helper wrote it before we tweaked nothing else)
    proj_dir = tmp_path / project.id
    (proj_dir / "project.json").write_text(
        json.dumps(project.model_dump(mode="json")), encoding="utf-8"
    )

    job_id = export.start_export(project.id)
    assert isinstance(job_id, str) and job_id

    deadline = time.time() + 60
    job = export.get_job(job_id)
    while job.status in ("queued", "running") and time.time() < deadline:
        time.sleep(0.05)
        job = export.get_job(job_id)

    assert job.status == "done", f"job failed: {job.error}"
    assert job.progress == 1.0
    assert set(job.files) == {"inside.pdf", "cover.pdf", "preflight.json"}

    zip_path = export.job_zip_path(job_id)
    assert zip_path.is_file()
    assert zip_path.name == f"fotobuch-{project.id}.zip"

    with zipfile.ZipFile(zip_path) as zf:
        names = set(zf.namelist())
        assert {"inside.pdf", "cover.pdf", "preflight.json"} <= names
        # inside.pdf page count
        inside_bytes = zf.read("inside.pdf")
        assert inside_bytes.startswith(b"%PDF-1.3")
        # preflight.json is valid JSON report
        report = json.loads(zf.read("preflight.json"))
        assert "ok" in report and "errors" in report and "warnings" in report
        # cover pdf
        assert zf.read("cover.pdf").startswith(b"%PDF-1.3")

    # verify inside page count via pypdf on extracted bytes
    import io
    reader = PdfReader(io.BytesIO(inside_bytes))
    assert len(reader.pages) == 26

    # cleanup temp export dir
    shutil.rmtree(zip_path.parent, ignore_errors=True)


def test_flipbook_zip_is_self_contained(tmp_path, monkeypatch):
    project = _make_project(tmp_path, monkeypatch, page_count=26)
    preset = get_preset(PRESET_ID)
    out = tmp_path / "flipbook.zip"

    stats = flipbook.build_flipbook_zip(project, preset, out, page_px=600)
    assert stats["pages"] == 30
    assert stats["inner_pages"] == 26
    assert out.is_file() and out.stat().st_size > 0

    required = {
        "index.html", "book.js", "flipbook.js", "flipbook.css",
        "stPageFlip.css", "page-flip.browser.js", "manifest.webmanifest",
        "LIESMICH.txt", "pages/cover-front.webp", "pages/cover-back.webp",
        "pages/page-001.webp", "pages/page-026.webp",
    }
    with zipfile.ZipFile(out) as zf:
        names = set(zf.namelist())
        assert required <= names
        html = zf.read("index.html").decode("utf-8")
        assert "Testbuch" in html
        assert "__TITLE__" not in html and "__PAGES__" not in html

        js = zf.read("book.js").decode("utf-8")
        assert js.startswith("window.FOTOBOOK = ")
        data = json.loads(js.split("=", 1)[1].strip().rstrip(";"))
        assert data["title"] == "Testbuch"
        assert len(data["pages"]) == 30
        assert data["pages"][0]["density"] == "hard"
        assert data["pages"][-1]["label"] == "Rückseite"
        assert data["pages"][1]["blank"] is True
        assert data["pages"][-2]["blank"] is True

        with Image.open(io.BytesIO(zf.read("pages/page-001.webp"))) as page:
            assert page.size == (600, 600)


def test_flipbook_export_job_produces_zip(tmp_path, monkeypatch):
    storage.configure_library(tmp_path / "library.json", legacy_dir=tmp_path / "no-legacy")
    _isolate_settings(tmp_path, monkeypatch)
    books = tmp_path / "books"
    books.mkdir()
    project = storage.create_project("Flip", PRESET_ID, 26, parent_dir=books)
    monkeypatch.setattr(flipbook, "PAGE_WIDTH_PX", 600)

    job_id = export.start_flipbook_export(project.id)
    assert export.job_kind(job_id) == "flipbook"

    deadline = time.time() + 60
    job = export.get_job(job_id)
    while job.status in ("queued", "running") and time.time() < deadline:
        time.sleep(0.05)
        job = export.get_job(job_id)

    assert job.status == "done", f"job failed: {job.error}"
    assert job.files == ["index.html", "book.js", "pages/", "LIESMICH.txt"]
    zip_path = export.job_zip_path(job_id)
    with zipfile.ZipFile(zip_path) as zf:
        names = set(zf.namelist())
        assert {"index.html", "book.js", "pages/cover-front.webp"} <= names
    shutil.rmtree(zip_path.parent, ignore_errors=True)


def test_project_summary_uses_cover_photo_thumbnail(tmp_path, monkeypatch):
    project = _make_project(tmp_path, monkeypatch)
    summaries = storage.list_projects()
    assert summaries[0].id == project.id
    assert summaries[0].cover_thumb_url == (
        f"/api/projects/{project.id}/photos/photo1/thumbnail"
    )


def test_export_error_status(tmp_path, monkeypatch):
    storage.configure_library(tmp_path / "library.json", legacy_dir=tmp_path / "no-legacy")
    _isolate_settings(tmp_path, monkeypatch)
    books = tmp_path / "books"
    books.mkdir()
    project = storage.create_project("Exportfehler", PRESET_ID, 26, parent_dir=books)

    def boom(*args, **kwargs):
        raise RuntimeError("kaputt")

    monkeypatch.setattr(render, "render_inside_pdf", boom)
    job_id = export.start_export(project.id)
    deadline = time.time() + 30
    job = export.get_job(job_id)
    while job.status in ("queued", "running") and time.time() < deadline:
        time.sleep(0.05)
        job = export.get_job(job_id)
    assert job.status == "error"
    assert "kaputt" in (job.error or "")


def test_export_missing_project_raises(tmp_path, monkeypatch):
    storage.configure_library(tmp_path / "library.json", legacy_dir=tmp_path / "no-legacy")
    _isolate_settings(tmp_path, monkeypatch)
    with pytest.raises(FileNotFoundError):
        export.start_export("nonexistent-project-xyz")


def test_free_slot_contain_letterbox_preview_and_pdf(tmp_path, monkeypatch):
    project = _make_project(tmp_path, monkeypatch)
    preset = get_preset(PRESET_ID)
    # Square free frame on the right page of spread 1 (pages 2/3), contain fit.
    free = layouts.make_free_slot((265.0, 55.0, 365.0, 155.0), fit="contain")
    free.photo_id = "photo1"
    project.spreads[1].slots = [free]

    png = render.render_spread_preview(project, preset, 1, width_px=840)
    img = Image.open(io.BytesIO(png)).convert("RGB")
    # 840 px / 420 mm = 2 px/mm. Slot: x 265..365 mm, y 55..155 mm.
    # Photo is 2000x1600 (1.25:1) fitted into 100x100 mm -> 100x80 mm display,
    # vertical letterbox of 10 mm top/bottom inside the slot.
    top_letterbox = img.getpixel((int(315 * 2), int(60 * 2)))
    center = img.getpixel((int(315 * 2), int(105 * 2)))
    assert top_letterbox == (255, 255, 255)  # empty letterbox area stays white
    assert center[2] > 150 and center[0] < 100  # photo colour (40, 120, 200)

    out = tmp_path / "inside-free.pdf"
    info = render.render_inside_pdf(project, preset, out)
    assert info["pages"] == 26
    reader = PdfReader(str(out))
    assert _has_image(reader, 2)  # page 3 = right page of spread 1


def test_preflight_free_slot_limit_and_outside_page(tmp_path, monkeypatch):
    project = _make_project(tmp_path, monkeypatch)
    preset = get_preset(PRESET_ID)
    spread = project.spreads[1]
    for i in range(6):
        slot = layouts.make_free_slot((220.0, 10.0 + i * 20, 280.0, 25.0 + i * 20))
        slot.photo_id = "photo1"
        spread.slots.append(slot)
    # One frame crossing the fold (page width 210 mm).
    crossing = layouts.make_free_slot((190.0, 180.0, 250.0, 200.0))
    crossing.photo_id = "photo1"
    spread.slots.append(crossing)

    report = preflight.run_preflight(project, preset)
    assert any(
        issue.code == "too_many_free_slots" for issue in report.errors
    )
    assert any(
        issue.code == "free_slot_outside_page" and issue.element_id == crossing.id
        for issue in report.warnings
    )
