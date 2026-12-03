"""FastAPI application entry point."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .api import router
from .config import APP_VERSION, FRONTEND_DIST, IS_DESKTOP

app = FastAPI(title="Fotobuch Studio", version=APP_VERSION)
app.state.shutdown_callback = None
app.state.desktop = IS_DESKTOP


@app.get("/health")
def health() -> dict[str, str]:
    """Plain health endpoint used by the desktop launcher and probes."""
    return {"status": "ok", "service": "fotobuch-studio"}


app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)

if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIST), html=True), name="frontend")
