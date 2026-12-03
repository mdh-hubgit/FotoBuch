"""Tests for config.external_env (AppImage environment sanitising)."""
from __future__ import annotations

from backend.app import config


def test_external_env_strips_bundle_variables(monkeypatch):
    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/.mount_Fotobu123/usr/lib")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/usr/lib")
    monkeypatch.setenv("LD_PRELOAD", "/tmp/.mount_Fotobu123/libpreload.so")
    monkeypatch.setenv("GSETTINGS_SCHEMA_DIR", "/tmp/.mount_Fotobu123/usr/share/glib-2.0/schemas")
    monkeypatch.setenv("QT_PLUGIN_PATH", "/tmp/.mount_Fotobu123/usr/plugins")
    monkeypatch.setenv("QML2_IMPORT_PATH", "/tmp/.mount_Fotobu123/usr/qml")
    monkeypatch.setenv("PYTHONHOME", "/tmp/.mount_Fotobu123/usr")
    monkeypatch.setenv("PYTHONPATH", "/tmp/.mount_Fotobu123/usr/lib/python")

    env = config.external_env()

    for key in config.BUNDLE_ENV_KEYS:
        assert key not in env


def test_external_env_strips_appimage_runtime_variables(monkeypatch):
    monkeypatch.setenv("APPDIR", "/tmp/.mount_Fotobu123")
    monkeypatch.setenv("APPIMAGE", "/home/user/App/Fotobuch-Studio.AppImage")
    monkeypatch.setenv("ARGV0", "/home/user/App/Fotobuch-Studio.AppImage")
    monkeypatch.setenv("OWD", "/home/user")

    env = config.external_env()

    for key in ("APPDIR", "APPIMAGE", "ARGV0", "OWD"):
        assert key not in env


def test_external_env_removes_appimage_directories_from_search_paths(monkeypatch):
    monkeypatch.setenv("APPDIR", "/tmp/.mount_Fotobu123")
    monkeypatch.setenv("PATH", "/tmp/.mount_Fotobu123/usr/bin:/usr/bin:/bin")
    monkeypatch.setenv(
        "XDG_DATA_DIRS",
        "/tmp/.mount_Fotobu123/usr/share:/tmp/.mount_OpenCode456/usr/share:/usr/share",
    )
    monkeypatch.setenv("XDG_CONFIG_DIRS", "/tmp/.mount_Fotobu123/etc/xdg:/etc/xdg")

    env = config.external_env()

    assert env["PATH"] == "/usr/bin:/bin"
    assert env["XDG_DATA_DIRS"] == "/usr/share"
    assert env["XDG_CONFIG_DIRS"] == "/etc/xdg"


def test_external_env_removes_extracted_appdir_paths(monkeypatch):
    monkeypatch.setenv("APPDIR", "/tmp/appimage_extract_123")
    monkeypatch.setenv("PATH", "/tmp/appimage_extract_123/usr/bin:/usr/bin")
    monkeypatch.setenv("XDG_DATA_DIRS", "/tmp/appimage_extract_123/usr/share")

    env = config.external_env()

    assert env["PATH"] == "/usr/bin"
    assert "XDG_DATA_DIRS" not in env


def test_external_env_keeps_normal_desktop_variables(monkeypatch):
    monkeypatch.setenv("DISPLAY", ":1")
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/run/user/1000")
    monkeypatch.setenv("LANG", "de_DE.UTF-8")

    env = config.external_env()

    assert env["DISPLAY"] == ":1"
    assert env["XDG_RUNTIME_DIR"] == "/run/user/1000"
    assert env["LANG"] == "de_DE.UTF-8"
