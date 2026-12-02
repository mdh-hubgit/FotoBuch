"""PDF-Export: druckfertiges CEWE-PDF (Spreads inkl. Beschnitt) und Ansichts-PDF."""

import os
import tempfile

import pymupdf

from . import image_pool, layouts, settings

MM = settings.MM_TO_PT


def _mm_rect(r):
    return pymupdf.Rect(r[0] * MM, r[1] * MM, (r[0] + r[2]) * MM, (r[1] + r[3]) * MM)


def _extend_for_bleed(rect, bounds, bleed=settings.BLEED_MM):
    """Erweitert ein mm-Rechteck an Kanten, die an den Datenformatrand stoßen."""
    x, y, w, h = rect
    bx0, by0, bx1, by1 = bounds
    if abs(x - bx0) < 0.01:
        x, w = x - bleed, w + bleed
    if abs(x + w - bx1) < 0.01:
        w += bleed
    if abs(y - by0) < 0.01:
        y, h = y - bleed, h + bleed
    if abs(y + h - by1) < 0.01:
        h += bleed
    return [x, y, w, h]


def _clamp_to_page(rect, side):
    """Hält Seitenslots an der Bindung und am Außenrand (kein Überlaufen)."""
    x, y, w, h = rect
    if side == "left":
        x0, x1 = settings.BLEED_MM, settings.BLEED_MM + settings.PAGE_MM
    else:
        x0, x1 = settings.BLEED_MM + settings.PAGE_MM, settings.BLEED_MM + 2 * settings.PAGE_MM
    x = max(x, x0)
    if x + w > x1:
        w = x1 - x
    return [x, y, max(0.0, w), max(0.0, h)]


def _font_file(font, bold):
    """Embedded-TTF für pymupdf bereitstellen (aus pymupdf-fonts)."""
    names = {
        ("sans", False): "notos", ("sans", True): "notosb",
        ("ubuntu", False): "ubunt", ("ubuntu", True): "ubuntb",
        ("fira", False): "figo", ("fira", True): "figbo",
        ("mono", False): "fimono", ("mono", True): "fimonob",
    }
    name = names.get((font, bool(bold)), "notos")
    try:
        f = pymupdf.Font(name)
        buf = f.buffer
        out = os.path.join(tempfile.gettempdir(), f"fb_{name}.ttf")
        if not os.path.isfile(out):
            with open(out, "wb") as fh:
                fh.write(buf)
        return out
    except Exception:
        return None


def _hex_color(h):
    h = (h or "#000000").lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except ValueError:
        return (0, 0, 0)


def _insert_image(page, folder, slot, rect_mm, warnings, ctx, bg):
    name = slot.get("image")
    if not name:
        warnings.append(f"Leeres Bildfeld auf {ctx}")
        return
    try:
        path = image_pool.crop_image(folder, name, slot.get("crop", {}),
                                     rect_mm[2], rect_mm[3], bg=bg)
    except Exception as e:
        warnings.append(f"Bild '{name}' konnte nicht geladen werden ({e}) – {ctx}")
        return
    page.insert_image(_mm_rect(rect_mm), filename=path, keep_proportion=False)


def _dpi_warnings(folder, slot, rect_mm, warnings, ctx):
    name = slot.get("image")
    if not name:
        return
    try:
        iw, ih = image_pool.image_size(folder, name)
    except Exception:
        return
    zoom = max(0.1, float(slot.get("crop", {}).get("zoom", 1.0)))
    base = max(rect_mm[2] / iw, rect_mm[3] / ih) * zoom
    dpi = 25.4 / base if base else 0
    if dpi < settings.MIN_DPI_WARN:
        warnings.append(
            f"Niedrige Auflösung: '{name}' ergibt auf {ctx} nur ~{dpi:.0f} dpi "
            f"(empfohlen ≥ {settings.MIN_DPI_WARN} dpi)")


def _insert_text(page, t, region_offset=0.0, region_clip=None, ctx="", warnings=None):
    text = (t.get("text") or "").strip()
    if not text:
        return
    x = t["x"] - region_offset
    y, w, h = t["y"], t["w"], t["h"]
    if region_clip is not None:
        if x + w <= region_clip[0] or x >= region_clip[1]:
            return
    fontfile = _font_file(t.get("font", "sans"), t.get("bold"))
    kwargs = dict(
        fontsize=float(t.get("size", 18)),
        color=_hex_color(t.get("color")),
        align={"left": 0, "center": 1, "right": 2}.get(t.get("align", "left"), 0),
    )
    if fontfile:
        kwargs.update(fontname="F0", fontfile=fontfile)
    rot = int(t.get("rotation") or 0) % 360
    if rot:
        kwargs["rotate"] = rot
    rect = pymupdf.Rect(x * MM, y * MM, (x + w) * MM, (y + h) * MM)
    remaining = page.insert_textbox(rect, text, **kwargs)
    if remaining < 0 and warnings is not None:
        warnings.append(f"Text passt nicht in sein Feld ({ctx}): '{text[:30]}…'")


def _text_outside_safety(t, warnings, ctx):
    x0, x1 = t["x"], t["x"] + t["w"]
    y0, y1 = t["y"], t["y"] + t["h"]
    outer_l = settings.BLEED_MM + settings.SAFETY_OUTER_MM
    outer_r = settings.BLEED_MM + 2 * settings.PAGE_MM - settings.SAFETY_OUTER_MM
    outer_t = settings.BLEED_MM + settings.SAFETY_OUTER_MM
    outer_b = settings.SPREAD_H_MM - settings.BLEED_MM - settings.SAFETY_OUTER_MM
    spine = settings.BLEED_MM + settings.PAGE_MM
    msgs = []
    if x0 < outer_l or x1 > outer_r or y0 < outer_t or y1 > outer_b:
        msgs.append(f"Text zu nah am Zuschnittrand ({ctx})")
    if x0 < spine + settings.SAFETY_SPINE_MM and x1 > spine - settings.SAFETY_SPINE_MM:
        msgs.append(f"Text liegt im Bindungsbereich ({ctx})")
    for m in msgs:
        if m not in warnings:
            warnings.append(m)


def _fill_bg(page, rect_mm, color):
    page.draw_rect(_mm_rect(rect_mm), color=None, fill=color)


def _draw_spread(doc, project, spread, warnings):
    folder = project["folder"]
    page = doc.new_page(width=settings.SPREAD_W_MM * MM, height=settings.SPREAD_H_MM * MM)
    page.draw_rect(page.rect, color=None, fill=(1, 1, 1))
    single_right = spread.get("kind") == "single_right"
    ctx_base = "Einzel-/Startseite" if single_right else "Doppelseite"
    spine_x = settings.BLEED_MM + settings.PAGE_MM
    bg = _hex_color(spread.get("bg_color") or "#ffffff")
    margin = float(spread.get("margin_mm", 0) or 0)
    bounds = (0, 0, settings.SPREAD_W_MM, settings.SPREAD_H_MM)

    if single_right:
        _fill_bg(page, [spine_x, 0, settings.BLEED_MM + settings.PAGE_MM,
                        settings.SPREAD_H_MM], bg)
    else:
        _fill_bg(page, [0, 0, settings.SPREAD_W_MM, settings.SPREAD_H_MM], bg)

    defs = {d["key"]: d for d in layouts.spread_slots(
        spread["layout"], spread.get("placement", "right"), spread.get("page_layouts"), margin)}

    if spread["layout"] in ("full", "bg2", "bg4"):
        bg_slot = next((s for s in spread["slots"] if s["key"] == "bg"), None)
        if bg_slot:
            r = _extend_for_bleed(defs["bg"]["rect"], bounds)
            _insert_image(page, folder, bg_slot, r, warnings, ctx_base, bg)
            _dpi_warnings(folder, bg_slot, r, warnings, ctx_base)
        for slot in spread["slots"]:
            d = defs.get(slot["key"])
            if not d or d["kind"] != "overlay":
                continue
            r = slot.get("rect") or d["rect"]
            page.draw_rect(_mm_rect([r[0] - layouts.FRAME, r[1] - layouts.FRAME,
                                     r[2] + 2 * layouts.FRAME, r[3] + 2 * layouts.FRAME]),
                           color=None, fill=(1, 1, 1))
            _insert_image(page, folder, slot, r, warnings, ctx_base, bg)
            _dpi_warnings(folder, slot, r, warnings, ctx_base)
    else:
        for slot in spread["slots"]:
            d = defs.get(slot["key"])
            if not d:
                continue
            if single_right and d["page"] == "left":
                warnings.append("Inhalt auf linker Seite der Startseite wird beim Druck ignoriert "
                                "(die Startseite ist eine Einzelseite rechts)")
                continue
            r = slot.get("rect") or d["rect"]
            if not slot.get("custom_rect"):
                r = _extend_for_bleed(_clamp_to_page(r, d["page"]), bounds)
            else:
                r = _clamp_to_page(r, d["page"])
            _insert_image(page, folder, slot, r, warnings, ctx_base, bg)
            _dpi_warnings(folder, slot, r, warnings, ctx_base)

    for t in spread.get("texts", []):
        if single_right and t["x"] + t["w"] <= spine_x + 0.01:
            continue
        _insert_text(page, t, ctx=ctx_base, warnings=warnings)
        _text_outside_safety(t, warnings, ctx_base)
    return page


def _cover_geometry(project):
    """Liefert (datenformat_mm, Regionen) des montierten Umschlags."""
    spine = float(project.get("spine_width_mm", settings.DEFAULT_SPINE_MM))
    b = settings.COVER_BLEED_MM
    ov = settings.COVER_OVERHANG_MM
    w = 2 * settings.PAGE_MM + spine + 2 * b
    h = settings.PAGE_MM + 2 * ov + 2 * b
    y = b + ov
    regions = {
        "back": [b, y, settings.PAGE_MM, settings.PAGE_MM],
        "spine": [b + settings.PAGE_MM, y, spine, settings.PAGE_MM],
        "front": [b + settings.PAGE_MM + spine, y, settings.PAGE_MM, settings.PAGE_MM],
    }
    return (w, h), regions, (b, b + 2 * ov, w - b, h - b - 0.0)


def _draw_cover(doc, project, warnings):
    cover = project["cover"]
    folder = project["folder"]
    (w, h), regions, trim = _cover_geometry(project)
    page = doc.new_page(width=w * MM, height=h * MM)
    page.draw_rect(page.rect, color=None, fill=_hex_color(cover.get("bg_color", "#ffffff")))
    bounds = (0, 0, w, h)
    bg = _hex_color(cover.get("bg_color", "#ffffff"))

    for key in ("back", "front"):
        slot = {"image": cover.get(f"{key}_image"), "crop": cover.get(f"{key}_crop", {})}
        r = _extend_for_bleed(regions[key], bounds, bleed=settings.COVER_BLEED_MM)
        if slot["image"]:
            _insert_image(page, folder, slot, r, warnings, f"Umschlag ({key})", bg)
            _dpi_warnings(folder, slot, r, warnings, f"Umschlag ({key})")

    spine_text = (cover.get("spine_text") or "").strip()
    if spine_text:
        sp = regions["spine"]
        t = {"x": sp[0], "y": sp[1] + sp[3] * 0.25, "w": sp[3] * 0.5, "h": sp[2],
             "text": spine_text, "size": cover.get("spine_text_size", 20),
             "color": cover.get("spine_text_color", "#111111"),
             "align": "center", "bold": False, "font": "sans", "rotation": 90}
        _insert_text(page, t, ctx="Buchrücken")

    for t in cover.get("texts", []):
        _insert_text(page, t, ctx="Umschlag", warnings=warnings)
    return page


def export_print(project):
    """Druck-PDF: Umschlagsseite + Doppelseiten 606x306 mm inkl. Beschnitt."""
    warnings = []
    doc = pymupdf.open()
    if project["cover"].get("enabled", True):
        _draw_cover(doc, project, warnings)
    interior_pages = sum(1 if s.get("kind") == "single_right" else 2
                         for s in project["spreads"])
    if interior_pages % 2 != 0:
        warnings.append("Gesamtseitenzahl (innen) ist ungerade – CEWE ergänzt automatisch "
                        "eine leere Schlussseite")
    for spread in project["spreads"]:
        _draw_spread(doc, project, spread, warnings)
    out = os.path.join(project["folder"], "fotobuch_druck.pdf")
    doc.save(out, garbage=4, deflate=True)
    doc.close()
    return out, warnings


def export_view(project):
    """Ansichts-PDF: Deckblatt, dann jede Seite einzeln 30x30 cm (für PC/Tablet)."""
    warnings = []
    spread_doc = pymupdf.open()
    cover_page_no = None
    if project["cover"].get("enabled", True):
        cover_page_no = _draw_cover(spread_doc, project, warnings).number
    pages_meta = []
    if cover_page_no is not None:
        pages_meta.append((cover_page_no, "cover_front"))
    for spread in project["spreads"]:
        pno = spread_doc.page_count
        _draw_spread(spread_doc, project, spread, warnings)
        if spread.get("kind") == "single_right":
            pages_meta.append((pno, "right"))
        else:
            pages_meta.append((pno, "left"))
            pages_meta.append((pno, "right"))

    doc = pymupdf.open()
    page_mm = settings.PAGE_MM
    for src_no, side in pages_meta:
        if side == "cover_front":
            (w, h), regions, _ = _cover_geometry(project)
            fr = regions["front"]
            clip = pymupdf.Rect(fr[0] * MM, fr[1] * MM,
                                (fr[0] + fr[2]) * MM, (fr[1] + fr[3]) * MM)
            page = doc.new_page(width=fr[2] * MM, height=fr[3] * MM)
            page.show_pdf_page(page.rect, spread_doc, src_no, clip=clip)
            continue
        x0 = settings.BLEED_MM if side == "left" else settings.BLEED_MM + page_mm
        clip = pymupdf.Rect(x0 * MM, settings.BLEED_MM * MM,
                            (x0 + page_mm) * MM, (settings.BLEED_MM + page_mm) * MM)
        page = doc.new_page(width=page_mm * MM, height=page_mm * MM)
        page.show_pdf_page(page.rect, spread_doc, src_no, clip=clip)
    out = os.path.join(project["folder"], "fotobuch_ansicht.pdf")
    doc.save(out, garbage=4, deflate=True)
    doc.close()
    spread_doc.close()
    return out, warnings
