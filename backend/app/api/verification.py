import asyncio
import json
import logging
import time

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import StreamingResponse

from app.config import settings
from app.schemas.verification import VerificationResponse
from app.services.inference_cancel import VerificationCancel, VerificationStopped, bind_cancel, reset_cancel
from app.services.inference_service import InferenceCallError, ModelNotReadyError
from app.services.verification_service import run_packet_verification, run_verification
from app.utils.file_utils import UploadError, looks_like_pdf, read_upload, sanitize_filename
from app.utils.json_parser import ExtractionParseError
from app.utils.verification_stream import iter_verification_stream_events

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/verify")
async def verify(
    request: Request,
    packet: UploadFile | None = File(None),
    form: UploadFile | None = File(None),
    kyc_documents: list[UploadFile] | None = File(None),
):
    primary = form if form is not None and form.filename else packet
    if primary is None or not primary.filename:
        raise HTTPException(
            status_code=400,
            detail="Upload a PDF packet (form then KYC documents) or a form plus separate KYC files.",
        )

    kyc_uploads = [upload for upload in (kyc_documents or []) if upload is not None and upload.filename]
    if len(kyc_uploads) > settings.max_kyc_documents:
        raise HTTPException(
            status_code=400,
            detail=f"Upload at most {settings.max_kyc_documents} KYC documents.",
        )

    try:
        form_bytes = await read_upload(primary, settings.max_upload_bytes)
        kyc_files = []
        for upload in kyc_uploads:
            kyc_files.append((upload.filename, await read_upload(upload, settings.max_upload_bytes)))
    except UploadError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    total_bytes = len(form_bytes) + sum(len(data) for _name, data in kyc_files)
    logger.info(
        "verification started form=%s kyc_count=%s upload_bytes=%s ndjson=%s",
        sanitize_filename(primary.filename),
        len(kyc_files),
        total_bytes,
        request.headers.get("accept") == "application/x-ndjson",
    )

    def run_work(progress):
        if kyc_files:
            return run_verification(primary.filename, form_bytes, kyc_files, on_progress=progress)
        if looks_like_pdf(form_bytes):
            return run_packet_verification(primary.filename, form_bytes, on_progress=progress)
        raise UploadError(
            "Upload at least one KYC document (PDF or image) when the upload is not a combined PDF packet.",
            status_code=400,
        )

    if request.headers.get("accept") == "application/x-ndjson":
        return StreamingResponse(
            _stream_verification(request, run_work),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    try:
        result = await asyncio.to_thread(run_work, None)
    except Exception as exc:
        _raise_http(exc)
    return VerificationResponse.model_validate(result)


async def _stream_verification(request: Request, work_fn):
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue = asyncio.Queue()
    started = time.perf_counter()
    cancel = VerificationCancel()

    def progress(event):
        loop.call_soon_threadsafe(queue.put_nowait, event)

    def work():
        token = bind_cancel(cancel)
        try:
            result = work_fn(progress)
            payload = VerificationResponse.model_validate(result).model_dump()
            loop.call_soon_threadsafe(queue.put_nowait, {"event": "completed", "result": payload})
        except VerificationStopped:
            logger.info(
                "verification stopped duration_ms=%s",
                int((time.perf_counter() - started) * 1000),
            )
        except Exception as exc:
            logger.warning(
                "verification worker failed duration_ms=%s error_type=%s",
                int((time.perf_counter() - started) * 1000),
                exc.__class__.__name__,
            )
            loop.call_soon_threadsafe(queue.put_nowait, {"event": "error", "detail": _error_detail(exc)})
        finally:
            reset_cancel(token)
            loop.call_soon_threadsafe(queue.put_nowait, None)

    task = asyncio.create_task(asyncio.to_thread(work))

    async def watch_disconnect():
        while not task.done():
            if await request.is_disconnected():
                cancel.cancel()
                return
            await asyncio.sleep(0.25)

    watcher = asyncio.create_task(watch_disconnect())
    client_disconnected = False
    try:
        async for item in iter_verification_stream_events(
            queue,
            task,
            settings.verification_stream_heartbeat_seconds,
        ):
            if await request.is_disconnected():
                client_disconnected = True
                cancel.cancel()
                logger.warning(
                    "verification client disconnected duration_ms=%s",
                    int((time.perf_counter() - started) * 1000),
                )
                break
            yield json.dumps(item).encode("utf-8") + b"\n"
    finally:
        if not task.done():
            cancel.cancel()
        watcher.cancel()
        await task
        try:
            await watcher
        except asyncio.CancelledError:
            pass
        logger.info(
            "verification stream closed duration_ms=%s client_disconnected=%s",
            int((time.perf_counter() - started) * 1000),
            client_disconnected or cancel.cancelled,
        )


def _raise_http(exc: Exception):
    if isinstance(exc, UploadError):
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    if isinstance(exc, ModelNotReadyError):
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if isinstance(exc, InferenceCallError):
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    if isinstance(exc, ExtractionParseError):
        raise HTTPException(status_code=502, detail=_error_detail(exc)) from exc
    raise exc


def _error_detail(exc: Exception) -> str:
    if isinstance(exc, ExtractionParseError) and exc.excerpt:
        return f"{exc} Excerpt: {exc.excerpt}"
    if isinstance(exc, (UploadError, ModelNotReadyError, InferenceCallError, ExtractionParseError)):
        return str(exc)
    logger.exception("verification failed")
    return "Verification failed."
