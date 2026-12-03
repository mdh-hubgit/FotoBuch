"""Native directory-picker dialogs (kdialog / zenity), no shell.

``pick_directory`` returns a normalized absolute path string, or ``None`` if
the user cancels (return code 1).  If neither tool is installed it raises
``RuntimeError("Kein Ordnerdialog verfügbar.")``.

Tests should monkeypatch :func:`pick_directory`; a real dialog is never
opened in the test suite.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from .config import external_env

DEFAULT_TITLE = "Ordner waehlen"
DIALOG_TIMEOUT = 300  # generous; a human is interacting


def _normalize_output(raw: str) -> str | None:
    text = raw.strip()
    if not text:
        return None
    return str(Path(text).expanduser().resolve())


def _start_dir(start_dir: str | None) -> str:
    if start_dir:
        candidate = Path(start_dir).expanduser()
        if candidate.is_dir():
            return str(candidate.resolve())
        if candidate.parent.is_dir():
            return str(candidate.parent.resolve())
        return str(candidate.resolve())
    return str(Path.home())


def pick_directory(start_dir: str | None = None, title: str = DEFAULT_TITLE) -> str | None:
    """Ask the user for a directory; ``None`` on cancel."""
    title = title or DEFAULT_TITLE
    start = _start_dir(start_dir)

    kdialog = shutil.which("kdialog")
    zenity = shutil.which("zenity")

    if kdialog is None and zenity is None:
        raise RuntimeError("Kein Ordnerdialog verfügbar.")

    if kdialog is not None:
        try:
            result = subprocess.run(
                [kdialog, "--getexistingdirectory", start, "--title", title],
                capture_output=True,
                text=True,
                timeout=DIALOG_TIMEOUT,
                shell=False,
                check=False,
                env=external_env(),
            )
        except (OSError, subprocess.TimeoutExpired):
            result = None
        if result is not None:
            if result.returncode == 1:
                return None  # cancelled
            if result.returncode == 0:
                return _normalize_output(result.stdout)
            # unexpected failure: fall through to zenity if available

    if zenity is not None:
        # zenity wants a filename default; a directory needs a trailing slash
        filename = start if start.endswith(os.sep) else start + os.sep
        try:
            result = subprocess.run(
                [
                    zenity,
                    "--file-selection",
                    "--directory",
                    f"--title={title}",
                    f"--filename={filename}",
                ],
                capture_output=True,
                text=True,
                timeout=DIALOG_TIMEOUT,
                shell=False,
                check=False,
                env=external_env(),
            )
        except (OSError, subprocess.TimeoutExpired):
            result = None
        if result is not None:
            if result.returncode == 1:
                return None  # cancelled
            if result.returncode == 0:
                return _normalize_output(result.stdout)

    if kdialog is not None or zenity is not None:
        # tool present but failed without cancelling
        return None
    raise RuntimeError("Kein Ordnerdialog verfügbar.")  # pragma: no cover
