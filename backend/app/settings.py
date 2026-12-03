"""Application settings persisted as JSON (atomic writes, corrupt-safe)."""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from .config import SETTINGS_FILE as _CONFIG_SETTINGS_FILE
from .models import AppSettings

logger = logging.getLogger(__name__)

# Module-level so tests can point it at a temporary file.
SETTINGS_FILE: Path = Path(_CONFIG_SETTINGS_FILE)


def _norm_path(value: str) -> str:
    return str(Path(value).expanduser().resolve())


def _normalize(settings: AppSettings) -> AppSettings:
    raw_default = settings.default_parent_dir or AppSettings().default_parent_dir
    default = _norm_path(raw_default)
    last = _norm_path(settings.last_parent_dir) if settings.last_parent_dir else None
    return AppSettings(default_parent_dir=default, last_parent_dir=last)


def _timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")


def _backup_corrupt(path: Path) -> None:
    target = path.with_name(f"{path.name}.corrupt-{_timestamp()}")
    try:
        os.replace(path, target)
        logger.warning("Beschädigte Einstellungsdatei gesichert als %s", target)
    except OSError:
        logger.warning("Beschädigte Einstellungsdatei konnte nicht gesichert werden: %s", path)


def _save(settings: AppSettings, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(
        json.dumps(settings.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(tmp, path)


def get_settings() -> AppSettings:
    """Load settings; missing or corrupt file -> defaults."""
    path = Path(SETTINGS_FILE).expanduser()
    if not path.is_file():
        return _normalize(AppSettings())
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("settings must be a JSON object")
        settings = AppSettings.model_validate(raw)
    except (OSError, ValueError) as exc:
        logger.warning("Einstellungen sind beschädigt (%s); verwende Standardwerte.", exc)
        _backup_corrupt(path)
        return _normalize(AppSettings())
    return _normalize(settings)


def update_settings(last_parent_dir: str | None) -> AppSettings:
    """Persist ``last_parent_dir`` (normalized); returns updated settings."""
    path = Path(SETTINGS_FILE).expanduser()
    settings = get_settings()
    if last_parent_dir is None or str(last_parent_dir).strip() == "":
        settings.last_parent_dir = None
    else:
        settings.last_parent_dir = _norm_path(str(last_parent_dir))
    _save(_normalize(settings), path)
    return get_settings()
