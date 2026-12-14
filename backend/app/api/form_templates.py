import asyncio
import logging
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.services.form_template_builder import build_template_from_blank_pdf
from app.services.form_template_service import list_templates, save_template, get_template
from app.utils.file_utils import UploadError, read_upload, looks_like_pdf

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/form-templates")
def form_templates_list():
    return {"templates": list_templates()}


@router.get("/form-templates/{template_id}")
def form_template_get(template_id: str):
    template = get_template(template_id)
    if template is None:
        raise HTTPException(status_code=404, detail="Form template not found.")
    return template


@router.post("/form-templates/build-from-blank")
async def form_template_build_from_blank(
    file: UploadFile = File(...),
    template_id: str | None = None,
):
    """Analyse a blank PDF once and store a reusable template."""
    try:
        data = await read_upload(file, 50 * 1024 * 1024)
    except UploadError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    if not looks_like_pdf(data):
        raise HTTPException(status_code=400, detail="Upload a blank PDF form.")

    import tempfile

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(data)
        tmp_path = Path(tmp.name)

    try:
        template = await asyncio.to_thread(
            build_template_from_blank_pdf,
            tmp_path,
            template_id=template_id or None,
        )
        path = save_template(template)
    finally:
        tmp_path.unlink(missing_ok=True)

    logger.info("built form template template_id=%s", template.get("template_id"))
    return {"template_id": template.get("template_id"), "saved_to": str(path), "template": template}
