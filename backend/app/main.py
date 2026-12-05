"""FastAPI app, bound to 127.0.0.1 only.

Daily use: scripts/clipper.ps1 starts this backend, which also serves the built UI (frontend/dist), and opens it in an
app window. Development: scripts/dev.ps1 runs the Vite dev server next to it.
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import errors
from app.api.routes import router
from app.api.clips import router as clips_router
from app.api.autopilot import router as autopilot_router
from app.api.operator import router as operator_router
from app.api.mascot import router as mascot_router
from app.api.workspace import router as workspace_router
from app.api.research import router as research_router
from app.core.config import REPO_ROOT, get_settings
from app.core.instance import InstanceLock, setup_file_logging
from app.core.tools import check_ffmpeg
from app.db import migrate
from app.db.session import init_engine
from app.jobs import pipelines, render  # noqa: F401  (registers job pipelines)
from app.jobs.runner import JobRunner

log = logging.getLogger("clipper")
runner = JobRunner()
UI_DIST = REPO_ROOT / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    st = get_settings()
    st.data_dir.mkdir(parents=True, exist_ok=True)
    lock = None
    if app.state.start_runner:
        # Only the instance that runs jobs needs to be unique; this fails fast if another backend holds the lock.
        lock = InstanceLock(st.data_dir / "backend.lock")
        lock.acquire()
        log.info("log file: %s", setup_file_logging(st.data_dir / "logs"))
    backup = migrate.backup_if_upgrading(st.db_path, st.data_dir / "backups")
    if backup:
        log.info("database backed up before migration: %s", backup)
    migrate.upgrade(st.db_path)
    init_engine(st.db_path)
    ff = check_ffmpeg(st.ffmpeg_path, st.ffprobe_path)
    if not ff.ok:
        log.error("FFmpeg problems: %s. Set CLIPPER_FFMPEG_PATH / CLIPPER_FFPROBE_PATH.", "; ".join(ff.problems))
    if app.state.start_runner:
        runner.start()
    log.info("Reze backend started")
    try:
        yield
    finally:
        runner.stop()
        if lock:
            lock.release()
        log.info("Reze backend stopped")


def _mount_ui(app: FastAPI) -> None:
    """Serve the built UI from this backend so daily use needs no Node process. Client-side routes fall back to
    index.html; /api is never shadowed."""
    if not (UI_DIST / "index.html").is_file():
        return
    app.mount("/assets", StaticFiles(directory=UI_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            from app.api.errors import ApiError
            raise ApiError(404, "not_found", f"no endpoint /{path}")
        f = UI_DIST / path
        if path and f.is_file() and UI_DIST in f.resolve().parents:
            return FileResponse(f)
        return FileResponse(UI_DIST / "index.html")


def create_app(start_runner: bool = True, serve_ui: bool = True) -> FastAPI:
    app = FastAPI(title="Clipper Agent", version="0.1.0", lifespan=lifespan)
    app.state.start_runner = start_runner
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                       allow_methods=["*"], allow_headers=["*"])
    errors.install(app)
    app.include_router(router)
    app.include_router(workspace_router)
    app.include_router(mascot_router)
    app.include_router(clips_router)
    app.include_router(autopilot_router)
    app.include_router(operator_router)
    app.include_router(research_router)
    if serve_ui:
        _mount_ui(app)
    return app


app = create_app()
