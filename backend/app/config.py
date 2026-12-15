import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_ROOT.parent

load_dotenv(PROJECT_ROOT / ".env")

MODEL_FILENAMES = (
    "ministral-3b.gguf",
    "mistralai_Ministral-3-3B-Instruct-2512-Q4_K_M.gguf",
)


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_path(name: str) -> Path | None:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return None
    return Path(raw).expanduser()


def _env_str(name: str, default: str = "") -> str:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip()


class Settings:
    project_root = PROJECT_ROOT
    uploads_dir = PROJECT_ROOT / "uploads"
    logs_dir = PROJECT_ROOT / "logs"
    tools_dir = PROJECT_ROOT / "tools" / "llama"

    # ollama (default) | llama — llama.cpp subprocess rollback
    inference_provider = _env_str("INFERENCE_PROVIDER", "ollama").lower()
    ollama_base_url = _env_str("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    ollama_model = _env_str("OLLAMA_MODEL")

    llama_host = os.getenv("LLAMA_HOST", "127.0.0.1")
    llama_port = _env_int("LLAMA_PORT", 8081)
    llama_ctx = _env_int("LLAMA_CTX", 4096)
    llama_threads = _env_int("LLAMA_THREADS", 4)
    llama_n_gpu_layers = _env_int("LLAMA_N_GPU_LAYERS", 0)
    # When GPU layers are used, offload mmproj to GPU by default (omit --no-mmproj-offload).
    llama_mmproj_gpu_offload = _env_bool(
        "LLAMA_MMPROJ_GPU_OFFLOAD",
        _env_int("LLAMA_N_GPU_LAYERS", 0) != 0,
    )
    llama_batch = _env_int("LLAMA_BATCH", 512)
    llama_ubatch = _env_int("LLAMA_UBATCH", 128)
    llama_max_tokens = _env_int("LLAMA_MAX_TOKENS", 2000)
    llama_name_fallback_max_tokens = _env_int("LLAMA_NAME_FALLBACK_MAX_TOKENS", 400)
    llama_packet_classify_max_tokens = _env_int("LLAMA_PACKET_CLASSIFY_MAX_TOKENS", 320)
    llama_kyc_identifier_fallback_max_tokens = _env_int("LLAMA_KYC_IDENTIFIER_FALLBACK_MAX_TOKENS", 350)
    llama_load_timeout = _env_int("LLAMA_LOAD_TIMEOUT_SECONDS", 300)
    llama_request_timeout = _env_int("LLAMA_REQUEST_TIMEOUT_SECONDS", 600)

    verification_stream_heartbeat_seconds = _env_int("VERIFICATION_STREAM_HEARTBEAT_SECONDS", 15)

    app_port = _env_int("APP_PORT", 8000)
    max_upload_bytes = _env_int("MAX_UPLOAD_BYTES", 100 * 1024 * 1024)
    max_image_side = _env_int("MAX_IMAGE_SIDE", 1600)
    max_pdf_pages = _env_int("MAX_PDF_PAGES", 50)
    max_kyc_documents = _env_int("MAX_KYC_DOCUMENTS", 5)
    max_packet_segments = _env_int("MAX_PACKET_SEGMENTS", 25)
    onboarding_form_pages = _env_int("ONBOARDING_FORM_PAGES", 6)
    pdf_dpi = _env_int("PDF_DPI", 150)
    # Onboarding-form pages only (attachments keep pdf_dpi / max_image_side).
    form_pdf_dpi = _env_int("FORM_PDF_DPI", 220)
    form_max_image_side = _env_int("FORM_MAX_IMAGE_SIDE", 2200)
    # 0 or negative = no per-page cap (check every critical field).
    form_handwriting_max_fields_per_page = _env_int("FORM_HANDWRITING_MAX_FIELDS_PER_PAGE", 0)

    # Handwriting crop engine: hybrid = TrOCR first, vision LM on miss; trocr | vlm
    trocr_enabled = _env_bool("TROCR_ENABLED", False)
    trocr_model_id = _env_str("TROCR_MODEL_ID", "microsoft/trocr-base-handwritten")
    handwriting_crop_engine = _env_str("HANDWRITING_CROP_ENGINE", "hybrid").lower()
    trocr_device = _env_str("TROCR_DEVICE", "auto").lower()  # auto | cpu | cuda
    trocr_max_new_tokens = _env_int("TROCR_MAX_NEW_TOKENS", 64)

    # A match score above this percentage is MATCHED. Scores are 0-100.
    match_matched_above = 45
    # A NOT_MATCHED result on these fields fails the case. Other mismatches ask for review.
    hard_mismatch_fields = frozenset({
        "pan",
        "aadhaar",
        "passport_number",
        "driving_licence_number",
        "date_of_birth",
    })

    # PostgreSQL connection, e.g. postgresql://user:password@127.0.0.1:5432/ocr_product
    database_url = _env_str("DATABASE_URL")
    migrations_dir = BACKEND_ROOT / "migrations"
    approved_documents_dir = PROJECT_ROOT / "uploads" / "approved"
    max_approved_json_bytes = _env_int("MAX_APPROVED_JSON_BYTES", 64 * 1024 * 1024)

    # Signs login cookies. When unset, a random key is used and logins end on restart.
    auth_secret_key = _env_str("AUTH_SECRET_KEY")
    auth_token_ttl_minutes = _env_int("AUTH_TOKEN_TTL_MINUTES", 8 * 60)
    auth_cookie_name = _env_str("AUTH_COOKIE_NAME", "ocr_session")
    auth_cookie_secure = _env_bool("AUTH_COOKIE_SECURE", False)
    # Optional first-run admin. Created only when no admin account exists yet.
    bootstrap_admin_username = _env_str("BOOTSTRAP_ADMIN_USERNAME")
    bootstrap_admin_password = _env_str("BOOTSTRAP_ADMIN_PASSWORD")

    model_path_override = _env_path("MODEL_PATH")
    mmproj_path_override = _env_path("MMPROJ_PATH")
    llama_server_override = _env_path("LLAMA_SERVER")


settings = Settings()
