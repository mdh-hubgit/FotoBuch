"""dialog.pick_directory tests (subprocess mocked; no real dialog ever opens)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from backend.app import dialog


class FakeCompleted:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def test_kdialog_success(monkeypatch, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/kdialog" if name == "kdialog" else None)
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        assert kwargs.get("shell") is False
        assert kwargs.get("capture_output") is True
        assert kwargs.get("timeout")
        return FakeCompleted(0, stdout=str(tmp_path) + "\n")

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = dialog.pick_directory(start_dir=str(tmp_path), title="Wählen")
    assert result == str(tmp_path.resolve())
    assert calls[0][0] == "/usr/bin/kdialog"
    assert calls[0][1] == "--getexistingdirectory"
    assert calls[0][2] == str(tmp_path.resolve())
    assert "--title" in calls[0]


def test_dialog_does_not_leak_appimage_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/.mount_Fotobu123/usr/lib")
    monkeypatch.setenv("APPDIR", "/tmp/.mount_Fotobu123")
    monkeypatch.setenv("PATH", "/tmp/.mount_Fotobu123/usr/bin:/usr/bin:/bin")
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/kdialog" if name == "kdialog" else None)
    captured = {}

    def fake_run(cmd, **kwargs):
        captured.update(kwargs)
        return FakeCompleted(0, stdout=str(tmp_path) + "\n")

    monkeypatch.setattr(subprocess, "run", fake_run)
    dialog.pick_directory(start_dir=str(tmp_path), title="Wählen")

    assert "LD_LIBRARY_PATH" not in captured["env"]
    assert "APPDIR" not in captured["env"]
    assert captured["env"]["PATH"] == "/usr/bin:/bin"


def test_kdialog_cancel_returns_none(monkeypatch, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/kdialog" if name == "kdialog" else None)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: FakeCompleted(1, stdout=""))
    assert dialog.pick_directory(start_dir=str(tmp_path)) is None


def test_zenity_success(monkeypatch, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/zenity" if name == "zenity" else None)
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        assert kwargs.get("shell") is False
        return FakeCompleted(0, stdout=str(tmp_path) + "\n")

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = dialog.pick_directory(start_dir=str(tmp_path), title="T")
    assert result == str(tmp_path.resolve())
    assert calls[0][0] == "/usr/bin/zenity"
    assert "--file-selection" in calls[0]
    assert "--directory" in calls[0]
    assert any(a.startswith("--title=") for a in calls[0])


def test_zenity_cancel_returns_none(monkeypatch, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/zenity" if name == "zenity" else None)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: FakeCompleted(1, stdout=""))
    assert dialog.pick_directory() is None


def test_prefers_kdialog_over_zenity(monkeypatch, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda name: {"kdialog": "/k", "zenity": "/z"}.get(name))
    used = []

    def fake_run(cmd, **kwargs):
        used.append(cmd[0])
        return FakeCompleted(0, stdout=str(tmp_path))

    monkeypatch.setattr(subprocess, "run", fake_run)
    dialog.pick_directory(start_dir=str(tmp_path))
    assert used == ["/k"]


def test_neither_tool_raises(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match="Kein Ordnerdialog verfügbar."):
        dialog.pick_directory()


def test_path_normalization(monkeypatch, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/kdialog" if name == "kdialog" else None)
    weird = str(tmp_path / "." / "sub" / "..") + "\n"
    (tmp_path / "sub").mkdir()
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: FakeCompleted(0, stdout=weird))
    result = dialog.pick_directory(start_dir=str(tmp_path))
    assert result == str(tmp_path.resolve())
    assert Path(result).is_absolute()


def test_default_title_and_start(monkeypatch, tmp_path):
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/kdialog" if name == "kdialog" else None)
    seen = {}

    def fake_run(cmd, **kwargs):
        seen["cmd"] = cmd
        return FakeCompleted(1)

    monkeypatch.setattr(subprocess, "run", fake_run)
    dialog.pick_directory()
    assert seen["cmd"][3:] == ["--title", "Ordner waehlen"]
