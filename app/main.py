"""Fotobuch-Server – läuft nur lokal (127.0.0.1)."""

import os

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import image_pool, pdf_export, project as proj

app = FastAPI(title="Fotobuch", docs_url=None, redoc_url=None)

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")

_state = {"folder": None, "project": None}


class OpenFolder(BaseModel):
    path: str


class ProjectIn(BaseModel):
    project: dict


class ExportIn(BaseModel):
    mode: str  # "print" | "view"


def _require_folder():
    if not _state["folder"]:
        raise HTTPException(400, "Kein Fotobuch-Ordner geöffnet")
    return _state["folder"]


@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.post("/api/open")
def open_folder(body: OpenFolder):
    path = os.path.realpath(os.path.expanduser(body.path.strip()))
    if not os.path.isdir(path):
        raise HTTPException(400, f"Ordner nicht gefunden: {path}")
    _state["folder"] = path
    _state["project"] = proj.load(path)
    return {
        "folder": path,
        "images": image_pool.list_images(path),
        "project": _state["project"],
    }


@app.get("/api/images")
def images():
    return {"images": image_pool.list_images(_require_folder())}


@app.get("/api/thumb")
def thumb(name: str, size: int = 220):
    folder = _require_folder()
    try:
        p = image_pool.scaled_image(folder, name, max(40, min(size, 600)))
    except Exception as e:
        raise HTTPException(404, f"Bild nicht lesbar: {e}")
    return FileResponse(p, media_type="image/jpeg")


@app.get("/api/image")
def image(name: str):
    folder = _require_folder()
    try:
        p = image_pool.scaled_image(folder, name, max_px=2200)
    except Exception as e:
        raise HTTPException(404, f"Bild nicht lesbar: {e}")
    return FileResponse(p, media_type="image/jpeg")


@app.put("/api/project")
def put_project(body: ProjectIn):
    folder = _require_folder()
    p = body.project
    p["folder"] = folder
    for s in p.get("spreads", []):
        proj.sync_slots(s)
    proj.save(p)
    _state["project"] = p
    return {"ok": True}


@app.post("/api/export")
def export_pdf(body: ExportIn):
    p = _state["project"]
    if not p:
        raise HTTPException(400, "Kein Projekt geladen")
    try:
        if body.mode == "print":
            out, warnings = pdf_export.export_print(p)
        elif body.mode == "view":
            out, warnings = pdf_export.export_view(p)
        else:
            raise HTTPException(400, "Unbekannter Export-Modus")
    except Exception as e:
        raise HTTPException(500, f"Export fehlgeschlagen: {e}")
    return {"file": out, "download": f"/api/download?file={os.path.basename(out)}",
            "warnings": warnings}


@app.get("/api/download")
def download(file: str):
    folder = _require_folder()
    path = os.path.join(folder, os.path.basename(file))
    if not os.path.isfile(path):
        raise HTTPException(404, "Datei nicht gefunden")
    return FileResponse(path, filename=os.path.basename(file))


@app.exception_handler(ValueError)
def value_error_handler(request, exc):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def run(host="127.0.0.1", port=8765):
    import uvicorn
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    import sys
    run(port=int(sys.argv[1]) if len(sys.argv) > 1 else 8765)
