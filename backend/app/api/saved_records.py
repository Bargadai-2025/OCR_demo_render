import asyncio
import json
import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.auth import require_admin
from app.db import DatabaseNotConfiguredError
from app.services import approved_document_service as service
from app.services.auth_service import AuthUser
from app.utils.file_utils import UploadError, read_upload
from app.config import settings

logger = logging.getLogger(__name__)
router = APIRouter()


class UpdateSavedRecordBody(BaseModel):
    extracted_json: dict = Field(...)
    company_name: str | None = None
    publish: bool = False


def _raise(exc: Exception) -> HTTPException:
    if isinstance(exc, service.ApprovedDocumentError):
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    if isinstance(exc, DatabaseNotConfiguredError):
        raise HTTPException(status_code=503, detail="The document database is not configured.") from exc
    if isinstance(exc, UploadError):
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    raise exc


@router.get("/saved-records")
async def list_saved_records(_admin: AuthUser = Depends(require_admin)):
    try:
        records = await asyncio.to_thread(service.list_saved_records)
    except Exception as exc:
        raise _raise(exc) from exc
    return {"records": records}


@router.get("/saved-records/{record_id}")
async def get_saved_record(record_id: int, _admin: AuthUser = Depends(require_admin)):
    try:
        record = await asyncio.to_thread(service.get_saved_record, record_id)
    except Exception as exc:
        raise _raise(exc) from exc
    if record is None:
        raise HTTPException(status_code=404, detail="The saved record was not found.")
    return {"record": record}


@router.get("/saved-records/{record_id}/file")
async def download_saved_file(record_id: int, _admin: AuthUser = Depends(require_admin)):
    try:
        record = await asyncio.to_thread(service.get_saved_record, record_id)
    except Exception as exc:
        raise _raise(exc) from exc
    path = service.resolve_stored_file(record["file_path"]) if record else None
    if path is None or not path.is_file():
        raise HTTPException(status_code=404, detail="The stored original file was not found.")
    return FileResponse(path, filename=record["document_name"])


@router.post("/saved-records/draft")
async def create_draft_saved_record(
    file: UploadFile = File(...),
    extracted_json: UploadFile = File(...),
    cin: str = Form(""),
    company_name: str = Form(""),
    admin: AuthUser = Depends(require_admin),
):
    try:
        file_bytes = await read_upload(file, settings.max_upload_bytes)
        payload = service.parse_extracted_json(await read_upload(extracted_json, settings.max_approved_json_bytes))
        saved = await asyncio.to_thread(
            service.upsert_draft_saved_record,
            document_name=file.filename or "",
            cin=cin,
            company_name=company_name,
            file_bytes=file_bytes,
            extracted_json=payload,
            admin_id=admin.id,
        )
    except Exception as exc:
        raise _raise(exc) from exc
    return {"record": saved}


@router.put("/saved-records/{record_id}")
async def update_saved_record(record_id: int, body: UpdateSavedRecordBody, admin: AuthUser = Depends(require_admin)):
    try:
        saved = await asyncio.to_thread(
            service.update_saved_record,
            record_id=record_id,
            extracted_json=body.extracted_json,
            company_name=body.company_name,
            publish=body.publish,
            admin_id=admin.id,
        )
    except Exception as exc:
        raise _raise(exc) from exc
    return {"record": saved}