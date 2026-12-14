import base64
import logging
import threading
import time

import httpx

from app.config import settings
from app.prompts.document_classifier_prompt import PAGE_CLASSIFIER_PROMPT
from app.prompts.extraction_prompt import EXTRACTION_PROMPT
from app.prompts.form_field_prompt import FORM_GENDER_PROMPT, FORM_PAN_PROMPT
from app.prompts.json_correction_prompt import JSON_CORRECTION_PROMPT
from app.prompts.kyc_field_fallback_prompt import (
    DRIVING_LICENCE_NUMBER_PROMPT,
    KYC_DEMOGRAPHICS_PROMPT,
    PASSPORT_NUMBER_PROMPT,
)
from app.prompts.kyc_identifier_prompt import AADHAAR_NUMBER_PROMPT, PAN_NUMBER_PROMPT
from app.prompts.name_fallback_prompt import NAME_FALLBACK_PROMPT
from app.services.kyc_identifier_service import reconcile_identifiers_in_fields
from app.services.inference_cancel import VerificationStopped, current_cancel, raise_if_stopped
from app.services.model_service import model_service
from app.services.field_mapping_service import enrich_extracted_fields
from app.utils.json_parser import (
    ExtractionParseError,
    _excerpt,
    parse_extraction_json,
    pop_truncated_repair_flag,
)

logger = logging.getLogger(__name__)


class ModelNotReadyError(RuntimeError):
    pass


class InferenceCallError(RuntimeError):
    pass


class InferenceService:
    def __init__(self) -> None:
        self._lock = threading.Lock()

    def classify_packet_page(self, image_path) -> dict:
        """Short vision pass: document type and new-doc start flag for one page."""
        result = self._extract(image_path, PAGE_CLASSIFIER_PROMPT, settings.llama_packet_classify_max_tokens)
        doc_type = (result.get("document_type") or "other").strip().lower()
        is_new = result.get("is_new_document_start")
        if is_new is None and isinstance(result.get("fields"), dict):
            fields = result["fields"]
            for key in ("is_new_document_start", "is_new_start", "new_document"):
                if key in fields:
                    val = fields[key]
                    is_new = val.get("value") if isinstance(val, dict) else val
                    break
        if isinstance(is_new, str):
            is_new = is_new.strip().lower() in ("true", "yes", "1")
        title = result.get("title_on_page")
        if title is None and isinstance(result.get("fields"), dict):
            for key in ("title_on_page", "title", "header"):
                if key in result["fields"]:
                    val = result["fields"][key]
                    title = val.get("value") if isinstance(val, dict) else val
                    break
        return {
            "document_type": doc_type,
            "is_new_document_start": bool(is_new) if is_new is not None else True,
            "title_on_page": title,
        }

    def extract_image(
        self,
        image_path,
        source_filename: str | None = None,
        *,
        prompt_suffix: str | None = None,
    ) -> dict:
        model_service.refresh()
        if not model_service.ready:
            raise ModelNotReadyError(model_service.error or "The vision model is not ready.")

        prompt = EXTRACTION_PROMPT
        if prompt_suffix:
            prompt = f"{EXTRACTION_PROMPT}\n{prompt_suffix}"
        parsed = self._extract(image_path, prompt, settings.llama_max_tokens)
        parsed["fields"] = reconcile_identifiers_in_fields(
            parsed.get("fields"),
            parsed.get("document_type"),
            source_filename,
        )
        return parsed

    def extract_aadhaar_number(self, image_path) -> dict:
        return self._extract(
            image_path,
            AADHAAR_NUMBER_PROMPT,
            settings.llama_kyc_identifier_fallback_max_tokens,
        )

    def extract_pan_number(self, image_path) -> dict:
        return self._extract(
            image_path,
            PAN_NUMBER_PROMPT,
            settings.llama_kyc_identifier_fallback_max_tokens,
        )

    def extract_form_pan(self, image_path) -> dict:
        """PAN-only pass for a form page. Does not use the PAN-card prompt."""
        return self._extract(
            image_path,
            FORM_PAN_PROMPT,
            settings.llama_kyc_identifier_fallback_max_tokens,
        )

    def extract_form_gender(self, image_path) -> dict:
        """Gender-only pass for a form page. Returns null when the selection is unclear."""
        return self._extract(
            image_path,
            FORM_GENDER_PROMPT,
            settings.llama_kyc_identifier_fallback_max_tokens,
        )

    def extract_form_handwriting_field(self, image_path, prompt: str) -> dict:
        """Single-field crop pass for onboarding-form handwriting."""
        return self._extract(
            image_path,
            prompt,
            settings.llama_kyc_identifier_fallback_max_tokens,
        )

    def extract_kyc_demographics(self, image_path) -> dict:
        return self._extract(
            image_path,
            KYC_DEMOGRAPHICS_PROMPT,
            settings.llama_kyc_identifier_fallback_max_tokens,
        )

    def extract_driving_licence_number(self, image_path) -> dict:
        return self._extract(
            image_path,
            DRIVING_LICENCE_NUMBER_PROMPT,
            settings.llama_kyc_identifier_fallback_max_tokens,
        )

    def extract_passport_number(self, image_path) -> dict:
        return self._extract(
            image_path,
            PASSPORT_NUMBER_PROMPT,
            settings.llama_kyc_identifier_fallback_max_tokens,
        )

    def extract_applicant_name(self, image_path) -> dict:
        """Short second pass for title, first, middle, and last name only."""
        return self._extract(
            image_path,
            NAME_FALLBACK_PROMPT,
            settings.llama_name_fallback_max_tokens,
        )

    def _extract(self, image_path, prompt: str, max_tokens: int) -> dict:
        model_service.refresh()
        if not model_service.ready:
            raise ModelNotReadyError(model_service.error or "The vision model is not ready.")

        lock_wait_started = time.perf_counter()
        with self._lock:
            lock_wait_ms = int((time.perf_counter() - lock_wait_started) * 1000)
            model_service.refresh()
            if not model_service.ready:
                raise ModelNotReadyError(model_service.error or "The vision model is not ready.")
            image_bytes = image_path.stat().st_size
            raw_text = self._complete(image_path, prompt, max_tokens)
            parsed = self._parse_with_optional_retry(image_path, prompt, max_tokens, raw_text)
            logger.info(
                "inference extract finished lock_wait_ms=%s image_bytes=%s max_tokens=%s",
                lock_wait_ms,
                image_bytes,
                max_tokens,
            )
        parsed["fields"] = enrich_extracted_fields(
            parsed.get("fields"),
            parsed.get("document_type"),
        )
        return parsed

    def _parse_with_optional_retry(
        self,
        image_path,
        prompt: str,
        max_tokens: int,
        raw_text: str,
    ) -> dict:
        last_error: ExtractionParseError | None = None
        for attempt in range(2):
            try:
                parsed = parse_extraction_json(raw_text)
            except ExtractionParseError as exc:
                last_error = exc
                if attempt == 0:
                    logger.warning("extraction JSON parse failed; retrying with correction prompt")
                    raw_text = self._complete_json_correction(
                        image_path, prompt, max_tokens, exc.excerpt or raw_text
                    )
                    continue
                raise

            truncated = pop_truncated_repair_flag(parsed)
            if truncated and attempt == 0:
                logger.warning("extraction JSON was truncated; retrying with correction prompt")
                raw_text = self._complete_json_correction(
                    image_path, prompt, max_tokens, raw_text
                )
                continue
            if truncated:
                raise ExtractionParseError(
                    "The model response was truncated and could not be recovered.",
                    excerpt=_excerpt(raw_text),
                )
            return parsed

        if last_error is not None:
            raise last_error
        raise ExtractionParseError("The model did not return valid JSON.")

    def _complete_json_correction(
        self,
        image_path,
        prompt: str,
        max_tokens: int,
        failed_text: str,
    ) -> str:
        excerpt = _excerpt(failed_text, limit=1200)
        correction = JSON_CORRECTION_PROMPT.replace("{failed_excerpt}", excerpt)
        combined = f"{prompt}\n\n---\n\n{correction}"
        return self._complete(image_path, combined, max_tokens)

    def _complete(self, image_path, prompt: str, max_tokens: int) -> str:
        raise_if_stopped()
        encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
        if model_service.uses_ollama:
            return self._complete_ollama(encoded, prompt, max_tokens)
        return self._complete_llama(encoded, prompt, max_tokens)

    def _post_model(self, url: str, payload: dict) -> httpx.Response:
        raise_if_stopped()
        cancel = current_cancel()
        try:
            with httpx.Client(timeout=settings.llama_request_timeout) as client:
                if cancel is not None:
                    cancel.attach(client)
                raise_if_stopped()
                response = client.post(url, json=payload)
                response.read()
                return response
        except VerificationStopped:
            raise
        except Exception as exc:
            if cancel is not None and cancel.cancelled:
                raise VerificationStopped("Verification stopped.") from exc
            raise

    def _complete_ollama(self, encoded_image: str, prompt: str, max_tokens: int) -> str:
        url = f"{settings.ollama_base_url}/api/chat"
        payload = {
            "model": settings.ollama_model,
            "messages": [{"role": "user", "content": prompt, "images": [encoded_image]}],
            "stream": False,
            "options": {"temperature": 0, "num_predict": max_tokens},
        }
        call_started = time.perf_counter()
        try:
            response = self._post_model(url, payload)
        except httpx.TimeoutException as exc:
            raise InferenceCallError(
                "The vision model timed out before returning a result."
            ) from exc
        except httpx.HTTPError as exc:
            raise InferenceCallError(
                f"Could not reach Ollama at {settings.ollama_base_url}."
            ) from exc

        if response.status_code >= 400:
            detail = " ".join(response.text.split())[:500]
            if response.status_code == 404 or "not found" in detail.lower():
                raise ModelNotReadyError(
                    f"Ollama model '{settings.ollama_model}' is not available. "
                    f"Pull it on the server with: ollama pull {settings.ollama_model.split(':')[0]}"
                )
            raise InferenceCallError(f"Ollama returned HTTP {response.status_code}: {detail}")

        try:
            body = response.json()
            content = body["message"]["content"]
        except (ValueError, KeyError, TypeError) as exc:
            raise InferenceCallError("Ollama returned an unexpected response.") from exc

        text = _message_text(content)
        if not text.strip():
            raise InferenceCallError("The vision model returned an empty response.")
        logger.info(
            "ollama vision call finished duration_ms=%s response_chars=%s max_tokens=%s model=%s",
            int((time.perf_counter() - call_started) * 1000),
            len(text),
            max_tokens,
            settings.ollama_model,
        )
        return text

    def _complete_llama(self, encoded_image: str, prompt: str, max_tokens: int) -> str:
        payload = {
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{encoded_image}"},
                        },
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
            "temperature": 0,
            "max_tokens": max_tokens,
            "stream": False,
        }
        url = f"{model_service.base_url}/v1/chat/completions"
        call_started = time.perf_counter()
        try:
            response = self._post_model(url, payload)
        except httpx.TimeoutException as exc:
            raise InferenceCallError(
                "The vision model timed out before returning a result."
            ) from exc
        except httpx.HTTPError as exc:
            raise InferenceCallError("Could not reach the local vision model.") from exc

        if response.status_code >= 400:
            detail = " ".join(response.text.split())[:500]
            raise InferenceCallError(
                f"llama-server returned HTTP {response.status_code}: {detail}"
            )

        try:
            body = response.json()
            content = body["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise InferenceCallError("llama-server returned an unexpected response.") from exc

        text = _message_text(content)
        if not text.strip():
            raise InferenceCallError("The vision model returned an empty response.")
        logger.info(
            "vision model call finished duration_ms=%s response_chars=%s max_tokens=%s",
            int((time.perf_counter() - call_started) * 1000),
            len(text),
            max_tokens,
        )
        return text


def _message_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                parts.append(str(item.get("text") or ""))
        return "\n".join(parts)
    return str(content)


inference_service = InferenceService()
