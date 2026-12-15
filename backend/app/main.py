import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.approved_documents import router as approved_documents_router
from app.api.auth import current_user
from app.api.auth import router as auth_router
from app.api.consistency_reviews import router as consistency_reviews_router
from app.api.form_templates import router as form_templates_router
from app.api.health import router as health_router
from app.api.saved_records import router as saved_records_router
from app.config import settings
from app.db import database_configured

logger = logging.getLogger(__name__)

FRONTEND_DIST_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def _prepare_database() -> None:
    if not database_configured():
        logger.error("DATABASE_URL is not set. Sign-in and approved documents are unavailable.")
        return
    try:
        from app.services.auth_service import bootstrap_admin
        from app.services.migration_service import apply_migrations

        apply_migrations()
        bootstrap_admin()
    except Exception:
        logger.exception("Database setup failed. Sign-in and approved documents are unavailable.")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _prepare_database()
    logger.info("Started Bank Document Verification in DEMO (DB-only) mode.")
    yield


app = FastAPI(
    title="Bank Document Verification (Demo)",
    summary="DB-backed demo for bank operations review.",
    lifespan=lifespan,
)

cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://127.0.0.1:5173,http://localhost:5173",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["*"],
    allow_credentials=True,
)

signed_in = [Depends(current_user)]
app.include_router(health_router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(form_templates_router, prefix="/api", dependencies=signed_in)
app.include_router(approved_documents_router, prefix="/api")
app.include_router(consistency_reviews_router, prefix="/api")
app.include_router(saved_records_router, prefix="/api")


@app.post("/api/verify")
@app.post("/api/extract")
async def demo_extraction_disabled(request: Request):
    # Read the whole upload before answering. Replying early closes the socket while the browser
    # is still sending the file, which shows up as "connection was lost" instead of this message.
    await request.body()
    raise HTTPException(
        status_code=422,
        detail=(
            "Demo mode: no saved database record matched this document. "
            "Upload a document that is saved in the database, or manage records at /dashboard."
        ),
    )


if FRONTEND_DIST_DIR.is_dir():
    assets_dir = FRONTEND_DIST_DIR / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(status_code=404, detail="API endpoint not found.")
        candidate = (FRONTEND_DIST_DIR / full_path).resolve()
        if (
            full_path
            and candidate.is_file()
            and str(candidate).startswith(str(FRONTEND_DIST_DIR.resolve()))
        ):
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST_DIR / "index.html")
else:
    @app.get("/")
    def root():
        return {
            "service": "bank-document-verification-demo",
            "mode": "demo",
            "health": "/api/health",
            "dashboard": "/dashboard",
        }


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    port = int(os.getenv("PORT", str(settings.app_port)))
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=port,
        reload=False,
    )


if __name__ == "__main__":
    main()
