#!/usr/bin/env python3
"""Desktop launcher for Fotobuch Studio.

Starts the FastAPI/uvicorn server on a private loopback port, waits until the
health endpoint is ready, opens the default browser and keeps running until the
in-app "Beenden" button or SIGINT/SIGTERM stops it.

This module is the PyInstaller entry point.  It must set the desktop
environment before importing ``backend.app`` so config.py can resolve the
right paths.
"""
from __future__ import annotations

import argparse
import atexit
import fcntl
import json
import logging
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

APP_NAME = "Fotobuch Studio"
APP_VERSION = "1.1.1"


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="fotobuch-studio", description=APP_NAME)
    parser.add_argument("--no-browser", action="store_true", help="Server starten, aber keinen Browser oeffnen")
    parser.add_argument("--port", type=int, default=0, help="Fester Port (Standard: freier Port)")
    parser.add_argument("--data-dir", type=Path, default=None, help="Wurzel fuer Bibliothek, Einstellungen und Cache")
    parser.add_argument("--books-dir", type=Path, default=None, help="Standardordner fuer neue Fotobuecher")
    parser.add_argument("--version", action="store_true", help="Version ausgeben")
    return parser.parse_args(argv)


def _apply_environment(args: argparse.Namespace) -> None:
    os.environ.setdefault("FOTOBOOK_DESKTOP", "1")
    if args.data_dir:
        root = args.data_dir.expanduser().resolve()
        os.environ["FOTOBOOK_DATA_DIR"] = str(root / "data")
        os.environ["FOTOBOOK_CONFIG_DIR"] = str(root / "config")
        os.environ["FOTOBOOK_CACHE_DIR"] = str(root / "cache")
        os.environ["FOTOBOOK_STATE_DIR"] = str(root / "state")
    if args.books_dir:
        os.environ["FOTOBOOK_BOOKS_DIR"] = str(args.books_dir.expanduser().resolve())


def _setup_logging(log_file: Path) -> logging.Logger:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)
    stream = logging.StreamHandler(sys.stderr)
    stream.setFormatter(fmt)
    logger.addHandler(stream)
    return logger


def _external_env() -> dict[str, str]:
    """Environment for external desktop helpers (import lazily: env is set in main)."""
    try:
        from backend.app.config import external_env  # noqa: PLC0415

        return external_env()
    except Exception:
        # The error dialog path may run before the backend is importable.
        env = os.environ.copy()
        for key in (
            "LD_LIBRARY_PATH",
            "LD_LIBRARY_PATH_ORIG",
            "LD_PRELOAD",
            "PYTHONHOME",
            "PYTHONPATH",
            "GSETTINGS_SCHEMA_DIR",
            "QT_PLUGIN_PATH",
            "QML2_IMPORT_PATH",
            "QT_QPA_PLATFORM_PLUGIN_PATH",
            "GI_TYPELIB_PATH",
            "APPDIR",
            "APPIMAGE",
            "ARGV0",
            "OWD",
        ):
            env.pop(key, None)
        return env


def _show_error(message: str) -> None:
    """Best-effort desktop error dialog; never raise."""
    commands: list[list[str]] = []
    if shutil.which("kdialog"):
        commands.append(["kdialog", "--error", message])
    if shutil.which("zenity"):
        commands.append(["zenity", "--error", "--text", message])
    if shutil.which("notify-send"):
        commands.append(["notify-send", APP_NAME, message])
    env = _external_env()
    for command in commands:
        try:
            subprocess.run(command, check=False, timeout=15, env=env)
            return
        except Exception:
            continue


def _read_state(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _write_state(path: Path, port: int) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(
            {
                "pid": os.getpid(),
                "port": port,
                "started_at": time.time(),
                "version": APP_VERSION,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    os.replace(tmp, path)


def _remove_state(path: Path, pid: int | None = None) -> None:
    state = _read_state(path)
    if state is not None and pid is not None and state.get("pid") != pid:
        return
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def _acquire_lock(path: Path) -> object | None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "w", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    return handle


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _health_ok(port: int, timeout: float = 1.0) -> bool:
    url = f"http://127.0.0.1:{port}/api/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            if response.status != 200:
                return False
            data = json.loads(response.read().decode("utf-8"))
            return data.get("status") == "ok" and data.get("service") == "fotobuch-studio"
    except Exception:
        return False


def _wait_for_health(port: int, timeout: float = 45.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _health_ok(port, timeout=1.0):
            return True
        time.sleep(0.25)
    return False


def _open_browser(port: int) -> None:
    url = f"http://127.0.0.1:{port}/"
    env = _external_env()
    # Do not use webbrowser.open() first: it spawns xdg-open with the
    # AppImage's LD_LIBRARY_PATH, which can crash KDE's kde-open with SIGBUS.
    for name, command in (
        ("xdg-open", ["xdg-open", url]),
        ("gio", ["gio", "open", url]),
        ("kde-open", ["kde-open", url]),
    ):
        if not shutil.which(name):
            continue
        try:
            subprocess.Popen(
                command,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return
        except OSError:
            continue

    # Last resort (source checkouts / unusual desktops): temporarily hide the
    # bundle variables so webbrowser's child process gets system libraries.
    from backend.app.config import BUNDLE_ENV_KEYS  # noqa: PLC0415

    saved = {key: os.environ.pop(key) for key in BUNDLE_ENV_KEYS if key in os.environ}
    try:
        webbrowser.open(url, new=2)
    except Exception:
        logging.getLogger(__name__).exception("Browser konnte nicht geoeffnet werden")
    finally:
        os.environ.update(saved)


def _open_existing(state_file: Path, open_browser: bool = True) -> bool:
    """Open the browser for an already running instance, if healthy."""
    state = _read_state(state_file)
    if not state:
        return False
    try:
        port = int(state["port"])
    except (KeyError, TypeError, ValueError):
        return False
    if not _health_ok(port, timeout=1.5):
        return False
    if open_browser:
        _open_browser(port)
    return True


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.version:
        print(f"{APP_NAME} {APP_VERSION}")
        return 0

    _apply_environment(args)

    # When run from a source checkout (not the frozen bundle), make the repo
    # root importable before importing ``backend``.
    if not getattr(sys, "frozen", False):
        repo_root = Path(__file__).resolve().parent.parent
        if str(repo_root) not in sys.path:
            sys.path.insert(0, str(repo_root))

    # Import only after the environment has been prepared.
    from backend.app.config import STATE_DIR  # noqa: PLC0415
    from backend.app.main import app  # noqa: PLC0415

    state_file = STATE_DIR / "state.json"
    lock_file = STATE_DIR / "launcher.lock"
    logger = _setup_logging(STATE_DIR / "server.log")
    logger.info("%s %s startet (pid=%s)", APP_NAME, APP_VERSION, os.getpid())

    lock = _acquire_lock(lock_file)
    if lock is None:
        # Another instance is starting or running.  Wait briefly for its state.
        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            if _open_existing(state_file, open_browser=not args.no_browser):
                logger.info("Bereits laufende Instanz gefunden.")
                return 0
            time.sleep(0.25)
        message = "Fotobuch Studio startet bereits, ist aber nicht erreichbar."
        logger.error(message)
        _show_error(message)
        return 1

    atexit.register(_remove_state, state_file, os.getpid())

    if _open_existing(state_file, open_browser=not args.no_browser):
        logger.info("Bereits laufende Instanz gefunden.")
        _remove_state(state_file, os.getpid())
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
            lock.close()
        except Exception:
            pass
        return 0

    # Remove a stale state file from a previous crashed run.
    _remove_state(state_file)

    port = args.port or _free_port()
    server = None
    server_thread = None
    try:
        import uvicorn  # noqa: PLC0415

        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            loop="asyncio",
            http="h11",
            ws="none",
            log_config=None,
            access_log=False,
        )
        server = uvicorn.Server(config)
        stop = threading.Event()

        def request_shutdown() -> None:
            logger.info("Beenden angefordert.")
            stop.set()
            if server is not None:
                server.should_exit = True

        app.state.shutdown_callback = request_shutdown
        app.state.desktop = True

        def on_signal(signum, _frame) -> None:
            logger.info("Signal %s empfangen.", signum)
            request_shutdown()

        signal.signal(signal.SIGINT, on_signal)
        signal.signal(signal.SIGTERM, on_signal)

        server_thread = threading.Thread(target=server.run, name="fotobuch-server", daemon=True)
        server_thread.start()

        if not _wait_for_health(port):
            if server_thread.is_alive():
                message = "Der lokale Server wurde nicht rechtzeitig bereit."
            else:
                message = "Der lokale Server konnte nicht gestartet werden. Details: server.log"
            logger.error(message)
            _show_error(message)
            return 1

        _write_state(state_file, port)
        logger.info("Server bereit auf http://127.0.0.1:%s", port)
        if not args.no_browser:
            _open_browser(port)

        # Keep the main thread alive and reactive to signals and the API callback.
        while server_thread.is_alive() and not stop.is_set():
            server_thread.join(timeout=0.5)

        if stop.is_set():
            server_thread.join(timeout=10.0)
        return 0
    except Exception:
        logger.exception("Unerwarteter Fehler beim Start")
        _show_error("Fotobuch Studio konnte nicht gestartet werden. Details: server.log")
        return 1
    finally:
        _remove_state(state_file, os.getpid())
        try:
            if server is not None:
                server.should_exit = True
        except Exception:
            pass
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
            lock.close()
        except Exception:
            pass
        logger.info("Beendet.")


if __name__ == "__main__":
    raise SystemExit(main())
