"""Optional TrOCR reader for onboarding-form crop / char-cell handwriting."""

from __future__ import annotations

import logging
import re
import threading
from pathlib import Path

from app.config import settings

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_PROCESSOR = None
_MODEL = None
_DEVICE: str | None = None
_LOAD_ERROR: str | None = None


def trocr_crop_active() -> bool:
    """True when crop/char reads should attempt TrOCR (hybrid or trocr-only)."""
    if not settings.trocr_enabled:
        return False
    return settings.handwriting_crop_engine in ("trocr", "hybrid", "both")


def trocr_vlm_fallback() -> bool:
    """When TrOCR misses, fall back to the vision model (hybrid)."""
    return settings.handwriting_crop_engine in ("hybrid", "both")


def postprocess_trocr_text(text: str, kind: str) -> str:
    text = (text or "").strip()
    text = text.replace("\n", " ")
    text = re.sub(r"\s+", " ", text)
    if kind in {"pan", "cin", "phone", "text", "date"}:
        if kind in {"pan", "cin", "text", "date"}:
            text = re.sub(r"\s+", "", text)
    if kind == "pan":
        text = re.sub(r"[^A-Za-z0-9]", "", text).upper()
    if kind == "cin":
        text = re.sub(r"[^A-Za-z0-9]", "", text).upper()
    if kind == "phone":
        digits = re.sub(r"\D", "", text)
        if digits.startswith("91") and len(digits) >= 12:
            digits = digits[-10:]
        text = digits
    if kind == "email":
        text = text.replace(" ", "").lower()
    if kind == "name":
        text = text.upper()
    if kind == "date":
        text = re.sub(r"[^0-9/.-]", "", text)
    return text


def _ensure_loaded() -> bool:
    global _PROCESSOR, _MODEL, _DEVICE, _LOAD_ERROR
    if _MODEL is not None and _PROCESSOR is not None:
        return True
    if _LOAD_ERROR is not None:
        return False
    with _LOCK:
        if _MODEL is not None and _PROCESSOR is not None:
            return True
        if _LOAD_ERROR is not None:
            return False
        try:
            import torch
            from PIL import Image
            from transformers import TrOCRProcessor, VisionEncoderDecoderModel
        except ImportError as exc:
            _LOAD_ERROR = f"TrOCR dependencies missing: {exc}"
            logger.warning(_LOAD_ERROR)
            return False
        model_id = settings.trocr_model_id or "microsoft/trocr-base-handwritten"
        try:
            logger.info("Loading TrOCR model=%s ...", model_id)
            processor = TrOCRProcessor.from_pretrained(model_id)
            model = VisionEncoderDecoderModel.from_pretrained(model_id)
            model.eval()
            device = settings.trocr_device
            if device == "auto":
                device = "cuda" if torch.cuda.is_available() else "cpu"
            model.to(device)
            _PROCESSOR = processor
            _MODEL = model
            _DEVICE = device
            logger.info("TrOCR ready device=%s", device)
            return True
        except Exception as exc:  # noqa: BLE001 — surface load failures once
            _LOAD_ERROR = str(exc)
            logger.error("TrOCR load failed: %s", exc)
            return False
    return _MODEL is not None


def read_crop(image_path: Path, kind: str) -> str | None:
    """Run TrOCR on a crop; return post-processed text or None."""
    if not trocr_crop_active():
        return None
    if not _ensure_loaded():
        return None
    try:
        from PIL import Image
        import torch
    except ImportError:
        return None
    with _LOCK:
        try:
            image = Image.open(image_path).convert("RGB")
            pixels = _PROCESSOR(images=image, return_tensors="pt").pixel_values
            if _DEVICE:
                pixels = pixels.to(_DEVICE)
            with torch.no_grad():
                ids = _MODEL.generate(pixels, max_new_tokens=settings.trocr_max_new_tokens)
            raw = _PROCESSOR.batch_decode(ids, skip_special_tokens=True)[0]
        except Exception as exc:  # noqa: BLE001
            logger.warning("TrOCR read failed path=%s error=%s", image_path, exc)
            return None
    text = postprocess_trocr_text(raw, kind)
    return text or None


def load_error() -> str | None:
    return _LOAD_ERROR


def reset_for_tests() -> None:
    """Clear cached model (unit tests only)."""
    global _PROCESSOR, _MODEL, _DEVICE, _LOAD_ERROR
    with _LOCK:
        _PROCESSOR = None
        _MODEL = None
        _DEVICE = None
        _LOAD_ERROR = None