import re
import secrets
import shutil
import time
from pathlib import Path

from app.config import settings

_SESSION_ID = re.compile(r"^[A-Za-z0-9_-]{16,80}$")
_DOC_ID = re.compile(r"^[A-Za-z0-9_-]{8,32}$")
_MAX_AGE_SECONDS = 6 * 60 * 60


def create_session() -> str:
    sweep_expired_sessions()
    session_id = secrets.token_urlsafe(24)
    (settings.uploads_dir / "sessions" / session_id).mkdir(parents=True, exist_ok=True)
    return session_id


def new_document_id() -> str:
    return secrets.token_urlsafe(9)


def save_page_preview(session_id: str, doc_id: str, page_number: int, source: Path) -> str:
    if resolve_page(session_id, doc_id, page_number, require_file=False) is None and not _ids_ok(
        session_id, doc_id, page_number
    ):
        raise ValueError("Invalid document preview path.")
    destination_dir = settings.uploads_dir / "sessions" / session_id / doc_id
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / f"page-{page_number}.jpg"
    shutil.copyfile(source, destination)
    return f"/api/sessions/{session_id}/documents/{doc_id}/pages/{page_number}"


def resolve_page(session_id: str, doc_id: str, page_number: int, require_file: bool = True) -> Path | None:
    if not _ids_ok(session_id, doc_id, page_number):
        return None
    root = (settings.uploads_dir / "sessions" / session_id).resolve()
    path = (root / doc_id / f"page-{page_number}.jpg").resolve()
    if not path.is_relative_to(root):
        return None
    if require_file and not path.is_file():
        return None
    return path


def sweep_expired_sessions() -> None:
    root = settings.uploads_dir / "sessions"
    if not root.is_dir():
        return
    cutoff = time.time() - _MAX_AGE_SECONDS
    for child in root.iterdir():
        try:
            if child.is_dir() and child.stat().st_mtime < cutoff:
                shutil.rmtree(child, ignore_errors=True)
        except OSError:
            continue


def _ids_ok(session_id: str, doc_id: str, page_number: int) -> bool:
    if not isinstance(page_number, int) or isinstance(page_number, bool):
        return False
    if page_number < 1 or page_number > settings.max_pdf_pages:
        return False
    return bool(_SESSION_ID.fullmatch(session_id) and _DOC_ID.fullmatch(doc_id))
