"""Preflight checks producing a models.PreflightReport."""
from __future__ import annotations

from . import geometry, presets, storage
from .models import PreflightIssue, PreflightReport


def _err(code, message, spread_index=None, element_id=None):
    return PreflightIssue(severity="error", code=code, message=message,
                          spread_index=spread_index, element_id=element_id)


def _warn(code, message, spread_index=None, element_id=None):
    return PreflightIssue(severity="warning", code=code, message=message,
                          spread_index=spread_index, element_id=element_id)


def _info(code, message, spread_index=None, element_id=None):
    return PreflightIssue(severity="info", code=code, message=message,
                          spread_index=spread_index, element_id=element_id)


def _photos_for(project_id: str):
    try:
        return list(storage.load_photos(project_id))
    except Exception:
        return []


def _photo_file_ok(project_id: str, photo) -> bool:
    try:
        storage.photo_file(project_id, photo)
        return True
    except Exception:
        return False


def _photo_dimensions(project_id: str, photo) -> tuple[int, int]:
    """Oriented pixel size from the actual file; fall back to stored values."""
    try:
        from . import images
        with images.open_oriented(project_id, photo.id) as img:
            return int(img.width), int(img.height)
    except Exception:
        return int(photo.width), int(photo.height)


def run_preflight(project, preset) -> PreflightReport:
    errors: list[PreflightIssue] = []
    warnings: list[PreflightIssue] = []
    infos: list[PreflightIssue] = []

    trim_w = float(preset.trim_mm[0])
    trim_h = float(preset.trim_mm[1])
    fold = trim_w
    project_id = project.id

    # ---------------------------------------------------------- page count
    page_error = presets.validate_page_count(preset, project.page_count)
    if page_error:
        errors.append(_err("invalid_page_count", page_error))

    # -------------------------------------------------------------- photos
    photos = _photos_for(project_id)
    photo_by_id = {p.id: p for p in photos}

    # --------------------------------------------------------------- pages
    pages = []  # (spread_index, side)
    spread_count = len(project.spreads)
    for index, spread in enumerate(project.spreads):
        if spread.left_page is not None:
            pages.append((index, "left"))
        if spread.right_page is not None:
            pages.append((index, "right"))

    # no inside pages
    if not pages:
        errors.append(_err("no_inside_pages", "Keine Innenseiten vorhanden."))

    # spread/page structure sanity vs declared page_count
    if page_error is None and project.page_count != len(pages):
        errors.append(_err(
            "invalid_page_count",
            f"Seitenzahl {project.page_count} stimmt nicht mit {len(pages)} "
            f"gerenderten Seiten überein.",
        ))

    image_count = 0

    # -------------------------------------------------------------- slots
    from .layouts import MAX_FREE_PER_PAGE, count_free_slots

    for index, spread in enumerate(project.spreads):
        for side in ("left", "right"):
            if count_free_slots(spread, side, trim_w) > MAX_FREE_PER_PAGE:
                errors.append(_err(
                    "too_many_free_slots",
                    f"Maximal {MAX_FREE_PER_PAGE} freie Bildfelder pro Seite "
                    f"({'linke' if side == 'left' else 'rechte'} Seite).",
                    spread_index=index,
                ))
        for slot in spread.slots:
            rect = slot.rect
            slot_w = max(1e-6, rect[2] - rect[0])
            slot_h = max(1e-6, rect[3] - rect[1])

            if slot.role == "free":
                side = "left" if (rect[0] + rect[2]) / 2.0 < fold else "right"
                offset = 0.0 if side == "left" else trim_w
                outside = (
                    rect[0] < offset - 1e-6
                    or rect[2] > offset + trim_w + 1e-6
                    or rect[1] < -1e-6
                    or rect[3] > trim_h + 1e-6
                    or rect[0] < fold - 1e-6 < rect[2]
                )
                if outside:
                    warnings.append(_warn(
                        "free_slot_outside_page",
                        "Freies Bildfeld liegt außerhalb seiner Seite oder an der Falz.",
                        spread_index=index, element_id=slot.id,
                    ))

            if not slot.photo_id:
                warnings.append(_warn(
                    "slot_without_photo",
                    "Slot ohne Foto.", spread_index=index, element_id=slot.id,
                ))
                continue

            photo = photo_by_id.get(slot.photo_id)
            if photo is None:
                errors.append(_err(
                    "missing_photo_id",
                    f"Foto-ID unbekannt: {slot.photo_id}.",
                    spread_index=index, element_id=slot.id,
                ))
                continue
            if not _photo_file_ok(project_id, photo):
                errors.append(_err(
                    "missing_photo_file",
                    f"Fotodatei fehlt: {photo.filename}.",
                    spread_index=index, element_id=slot.id,
                ))
                continue
            image_count += 1

            img_w, img_h = _photo_dimensions(project_id, photo)
            dpi = geometry.effective_dpi(
                img_w, img_h, slot_w, slot_h,
                slot.zoom, slot.focus_x, slot.focus_y,
                fit=getattr(slot, "fit", "cover"),
            )
            if dpi < float(preset.min_dpi):
                errors.append(_err(
                    "dpi_below_minimum",
                    f"Effektive Auflösung {dpi:.1f} dpi < {preset.min_dpi} dpi "
                    f"(Minimum).",
                    spread_index=index, element_id=slot.id,
                ))
            elif dpi < float(preset.recommended_dpi):
                warnings.append(_warn(
                    "dpi_below_recommended",
                    f"Effektive Auflösung {dpi:.1f} dpi < {preset.recommended_dpi} dpi "
                    f"(empfohlen).",
                    spread_index=index, element_id=slot.id,
                ))

    # --------------------------------------------------------------- texts
    page_w = trim_w
    page_h = trim_h
    for index, spread in enumerate(project.spreads):
        for text in spread.texts:
            rect = text.rect
            side = "left" if (rect[0] + rect[2]) / 2.0 < fold else "right"
            crossing_fold = rect[0] < fold - 1e-6 < rect[2]
            # page-local safe check on the chosen page side
            safe_ok = geometry.text_fits_safe(preset, side, rect)
            if crossing_fold or not safe_ok:
                warnings.append(_warn(
                    "text_outside_safe",
                    "Text außerhalb des sicheren Bereichs oder an der Falz.",
                    spread_index=index, element_id=text.id,
                ))

    # --------------------------------------------------------------- cover
    cover = project.cover
    for label, pid in (
        ("background_photo_id", cover.background_photo_id),
        ("back_photo_id", cover.back_photo_id),
        ("spine_photo_id", cover.spine_photo_id),
        ("front_photo_id", cover.front_photo_id),
    ):
        if not pid:
            continue
        photo = photo_by_id.get(pid)
        if photo is None:
            errors.append(_err(
                "missing_photo_id",
                f"Cover-Foto-ID unbekannt ({label}): {pid}.",
                element_id=label,
            ))
        elif not _photo_file_ok(project_id, photo):
            errors.append(_err(
                "missing_photo_file",
                f"Cover-Fotodatei fehlt ({label}): {photo.filename}.",
                element_id=label,
            ))

    geo = presets.cover_geometry(preset, project.page_count, project.spine_override_mm)
    spine_mm = float(geo["spine_mm"])

    # spine width not confirmed
    if project.spine_override_mm is None and not preset.cover.spine.verified:
        warnings.append(_warn(
            "spine_unconfirmed",
            f"Rückenbreite nicht bestätigt (geschätzt {spine_mm} mm; "
            f"kein Override, Preset nicht verifiziert).",
        ))

    # The cover renderer always paints the barcode zone white last, so a photo
    # underneath it is harmless; note it instead of warning.
    barcode = geo["barcode"]
    if barcode is not None:
        back_rect = geo["back"]
        full = (0.0, 0.0, float(geo["width_mm"]), float(geo["height_mm"]))
        covering = []
        if cover.back_photo_id:
            covering.append(("back_photo_id", back_rect))
        if cover.background_photo_id:
            covering.append(("background_photo_id", full))
        for label, rect in covering:
            if geometry.rect_intersects(barcode, rect):
                infos.append(_info(
                    "barcode_cleared",
                    "Barcode-Fläche wird im Export weiß freigehalten.",
                ))
                break

    # --------------------------------------------------------------- infos
    page_count = len(pages)
    infos.append(_info("page_count", f"Seitenzahl: {page_count}."))
    infos.append(_info("spread_count", f"Anzahl Spreads: {spread_count}."))
    infos.append(_info("image_count", f"Anzahl Bilder (im Einsatz): {image_count}."))
    infos.append(_info("spine_mm", f"Rückenbreite (geschätzt): {spine_mm} mm."))

    stats = {
        "page_count": page_count,
        "spread_count": spread_count,
        "image_count": image_count,
        "spine_mm": spine_mm,
        "declared_page_count": project.page_count,
    }

    return PreflightReport(
        ok=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        infos=infos,
        stats=stats,
    )
