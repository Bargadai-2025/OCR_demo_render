import asyncio
import logging
import time

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.config import settings
from app.schemas.extraction import ExtractionResponse
from app.services.document_service import cleanup_temp, prepare_image
from app.services.inference_service import (
    InferenceCallError,
    ModelNotReadyError,
    inference_service,
)
from app.utils.file_utils import UploadError, read_upload, sanitize_filename
from app.utils.json_parser import ExtractionParseError

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/extract", response_model=ExtractionResponse)
async def extract(file: UploadFile = File(...)):
    started = time.perf_counter()
    safe_name = sanitize_filename(file.filename)
    temp_dir = None
    try:
        data = await read_upload(file, settings.max_upload_bytes)
        temp_dir, prepared = prepare_image(data, safe_name)
        logger.info("extraction started filename=%s bytes=%s", safe_name, len(data))
        result = await asyncio.to_thread(inference_service.extract_image, prepared)
    except UploadError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except ModelNotReadyError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except InferenceCallError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ExtractionParseError as exc:
        detail = str(exc)
        if exc.excerpt:
            detail = f"{detail} Excerpt: {exc.excerpt}"
        raise HTTPException(status_code=502, detail=detail) from exc
    finally:
        cleanup_temp(temp_dir)

    duration_ms = int((time.perf_counter() - started) * 1000)
    logger.info(
        "extraction finished filename=%s duration_ms=%s document_type=%s field_count=%s",
        safe_name,
        duration_ms,
        result.get("document_type"),
        len(result.get("fields") or {}),
    )
    return result
