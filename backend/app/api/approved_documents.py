import asyncio
import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from app.api.auth import current_user, require_admin
from app.config import settings
from app.db import DatabaseNotConfiguredError
from app.services import approved_document_service as service
from app.services.auth_service import AuthUser
from app.utils.file_utils import UploadError, read_upload

logger = logging.getLogger(__name__)
router = APIRouter()


def _raise(exc: Exception):
    if isinstance(exc, service.ApprovedDocumentError):
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    if isinstance(exc, UploadError):
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    if isinstance(exc, DatabaseNotConfiguredError):
        raise HTTPException(status_code=503, detail="The document database is not configured.") from exc
    raise exc


@router.get("/approved-documents")
async def list_documents(_admin: AuthUser = Depends(require_admin)):
    try:
        documents = await asyncio.to_thread(service.list_approved_documents)
    except Exception as exc:
        return _raise(exc)
    return {"documents": documents}


@router.get("/approved-documents/{document_id}")
async def get_document(document_id: int, _admin: AuthUser = Depends(require_admin)):
    try:
        document = await asyncio.to_thread(service.get_approved_document, document_id)
    except Exception as exc:
        return _raise(exc)
    if document is None:
        raise HTTPException(status_code=404, detail="The saved document was not found.")
    return {"document": document}


@router.get("/approved-documents/{document_id}/file")
async def download_document(document_id: int, _admin: AuthUser = Depends(require_admin)):
    try:
        document = await asyncio.to_thread(service.get_approved_document, document_id)
    except Exception as exc:
        return _raise(exc)
    path = service.resolve_stored_file(document["file_path"]) if document else None
    if path is None or not path.is_file():
        raise HTTPException(status_code=404, detail="The stored original file was not found.")
    return FileResponse(path, filename=document["document_name"])


@router.delete("/approved-documents/{document_id}")
async def delete_document(document_id: int, _admin: AuthUser = Depends(require_admin)):
    try:
        deleted = await asyncio.to_thread(service.delete_approved_document, document_id)
    except Exception as exc:
        return _raise(exc)
    return {"deleted": deleted}


@router.post("/approved-documents/match")
async def match_document(
    file: UploadFile = File(...),
    cin: str = Form(""),
    _user: AuthUser = Depends(current_user),
):
    """Look up an Admin-approved result for this upload. Never calls the extraction model."""
    try:
        file_bytes = await read_upload(file, settings.max_upload_bytes)
        result = await asyncio.to_thread(service.match_approved_document, file.filename or "", file_bytes, cin)
    except Exception as exc:
        return _raise(exc)
    logger.info("approved match matched=%s reason=%s", result.matched, result.reason)
    if not result.matched:
        return {"matched": False, "reason": result.reason}
    record = result.record
    return {
        "matched": True,
        "reason": result.reason,
        "document": {key: record[key] for key in ("id", "document_name", "cin", "result_kind", "approved_at")},
        "result_kind": record["result_kind"],
        "extracted_json": record["extracted_json"],
    }
