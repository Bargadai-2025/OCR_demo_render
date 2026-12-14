"""Ollama availability checks (no model download from the app)."""

import json
import logging
import urllib.error
import urllib.request

from app.config import settings

logger = logging.getLogger(__name__)


def ollama_tags_url() -> str:
    return f"{settings.ollama_base_url}/api/tags"


def fetch_installed_models() -> tuple[list[str], str | None]:
    """Return model names from Ollama tags API, or ([], error_message)."""
    try:
        request = urllib.request.Request(ollama_tags_url(), method="GET")
        with urllib.request.urlopen(request, timeout=5) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return [], f"Ollama returned HTTP {exc.code} from /api/tags."
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return [], f"Could not reach Ollama at {settings.ollama_base_url}: {exc}"

    models = []
    for item in body.get("models") or []:
        name = item.get("name") or item.get("model")
        if name:
            models.append(str(name))
    return models, None


def model_is_available(model_name: str, installed: list[str]) -> bool:
    if not model_name:
        return False
    if model_name in installed:
        return True
    # Tags may omit ":latest" while pull uses it, and vice versa.
    base = model_name.split(":")[0]
    for item in installed:
        if item == base or item.split(":")[0] == base:
            return True
    return False


def check_ollama_ready() -> tuple[bool, str | None]:
    if not settings.ollama_model:
        return False, "OLLAMA_MODEL is not set. Configure the vision model name in .env."

    installed, err = fetch_installed_models()
    if err:
        return False, err
    if not model_is_available(settings.ollama_model, installed):
        return False, (
            f"Ollama does not have model '{settings.ollama_model}'. "
            f"On the server run: ollama pull {settings.ollama_model.split(':')[0]}"
        )
    return True, None
