from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.services.session_service import resolve_page

router = APIRouter()


@router.get("/sessions/{session_id}/documents/{doc_id}/pages/{page}")
def document_page(session_id: str, doc_id: str, page: int):
    path = resolve_page(session_id, doc_id, page)
    if path is None:
        raise HTTPException(status_code=404, detail="Document page not found.")
    return FileResponse(path, media_type="image/jpeg")
