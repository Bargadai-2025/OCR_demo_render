import asyncio
import logging
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.services.document_reference_builder import build_reference_from_sample_pdf
from app.services.document_reference_service import get_reference, list_references, save_reference
from app.utils.file_utils import UploadError, looks_like_pdf, read_upload

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/document-references")
def document_references_list():
    return {"references": list_references()}


@router.get("/document-references/{reference_id}")
def document_reference_get(reference_id: str):
    reference = get_reference(reference_id)
    if reference is None:
        raise HTTPException(status_code=404, detail="Document reference not found.")
    return reference


@router.post("/document-references/build-from-sample")
async def document_reference_build_from_sample(
    file: UploadFile = File(...),
    rule_key: str = "moa",
    reference_id: str | None = None,
):
    """Analyse a filled sample PDF once and store structural extraction hints (no fixed coordinates)."""
    try:
        data = await read_upload(file, 50 * 1024 * 1024)
    except UploadError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    if not looks_like_pdf(data):
        raise HTTPException(status_code=400, detail="Upload a PDF sample.")

    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(data)
        tmp_path = Path(tmp.name)

    try:
        reference = await asyncio.to_thread(
            build_reference_from_sample_pdf,
            tmp_path,
            rule_key=rule_key,
            reference_id=reference_id,
        )
        path = save_reference(reference)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        tmp_path.unlink(missing_ok=True)

    logger.info("built document reference reference_id=%s rule_key=%s", reference.get("reference_id"), rule_key)
    return {"reference_id": reference.get("reference_id"), "saved_to": str(path), "reference": reference}
