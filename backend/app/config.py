from __future__ import annotations

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent          # backend/
PROJECT_ROOT = BASE_DIR.parent                             # fotobuch-studio/
PROJECTS_DIR = PROJECT_ROOT / "projects"
PRESETS_DIR = BASE_DIR / "presets"
ASSETS_DIR = BASE_DIR / "assets"
FONTS_DIR = ASSETS_DIR / "fonts"
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
EXPORT_CACHE_DIR = PROJECT_ROOT / ".cache" / "exports"

for directory in (PROJECTS_DIR, ASSETS_DIR, FONTS_DIR, EXPORT_CACHE_DIR):
    directory.mkdir(parents=True, exist_ok=True)
