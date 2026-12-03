from __future__ import annotations

import os
import sys
from pathlib import Path

APP_VERSION = "1.0.0"
IS_DESKTOP = os.environ.get("FOTOBOOK_DESKTOP") == "1"

# In a PyInstaller bundle ``_MEIPASS`` contains the data files while the
# executable lives in ``usr/lib/fotobuch-studio`` inside the AppImage.
if getattr(sys, "frozen", False):
    RESOURCE_ROOT = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    PROJECT_ROOT = Path(sys.executable).resolve().parent
else:
    PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
    RESOURCE_ROOT = PROJECT_ROOT

BASE_DIR = RESOURCE_ROOT / "backend"
PRESETS_DIR = BASE_DIR / "presets"
ASSETS_DIR = BASE_DIR / "assets"
FONTS_DIR = ASSETS_DIR / "fonts"
FRONTEND_DIST = RESOURCE_ROOT / "frontend" / "dist"


def _env_path(name: str, default: Path) -> Path:
    raw = os.environ.get(name)
    return Path(raw).expanduser() if raw else default


def _xdg(name: str, fallback: str) -> Path:
    raw = os.environ.get(name)
    return Path(raw).expanduser() if raw else Path.home() / fallback


# User data: library index, settings, caches and desktop state.  The photo
# books themselves live wherever the user chooses (default: ~/Fotobuecher).
DATA_DIR = _env_path("FOTOBOOK_DATA_DIR", _xdg("XDG_DATA_HOME", ".local/share") / "fotobuch-studio")
CONFIG_DIR = _env_path("FOTOBOOK_CONFIG_DIR", _xdg("XDG_CONFIG_HOME", ".config") / "fotobuch-studio")
CACHE_DIR = _env_path("FOTOBOOK_CACHE_DIR", _xdg("XDG_CACHE_HOME", ".cache") / "fotobuch-studio")
STATE_DIR = _env_path("FOTOBOOK_STATE_DIR", _xdg("XDG_STATE_HOME", ".local/state") / "fotobuch-studio")

LIBRARY_FILE = _env_path("FOTOBOOK_LIBRARY_FILE", DATA_DIR / "library.json")
SETTINGS_FILE = _env_path("FOTOBOOK_SETTINGS_FILE", CONFIG_DIR / "settings.json")
DEFAULT_BOOKS_DIR = _env_path("FOTOBOOK_BOOKS_DIR", Path.home() / "Fotobuecher")

# Legacy location from the pre-library versions.  It is imported once.
LEGACY_PROJECTS_DIR = PROJECT_ROOT / "projects"
# Compatibility alias for modules/tests that still refer to the old default.
PROJECTS_DIR = LEGACY_PROJECTS_DIR
EXPORT_CACHE_DIR = CACHE_DIR / "exports"

# Only writable locations are created here.  Resource directories live inside
# the (read-only) AppImage and must already exist in the bundle.
for directory in (DATA_DIR, CONFIG_DIR, CACHE_DIR, STATE_DIR, EXPORT_CACHE_DIR):
    directory.mkdir(parents=True, exist_ok=True)
