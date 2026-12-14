import logging
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from app.config import MODEL_FILENAMES, settings
from app.services.ollama_service import check_ollama_ready

logger = logging.getLogger(__name__)

CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_PROCESS_GROUP = 0x00000200


class ModelService:
    """Prepares inference: Ollama, or embedded llama-server (rollback)."""

    def __init__(self) -> None:
        self.ready = False
        self.error: str | None = None
        self.model_path: Path | None = None
        self.mmproj_path: Path | None = None
        self.server_path: Path | None = None
        self.process: subprocess.Popen | None = None
        self.log_path = settings.logs_dir / "llama-server.log"
        self._log_handle = None

    @property
    def uses_ollama(self) -> bool:
        return settings.inference_provider == "ollama"

    @property
    def base_url(self) -> str:
        if self.uses_ollama:
            return settings.ollama_base_url
        return f"http://{settings.llama_host}:{settings.llama_port}"

    def start(self) -> None:
        settings.logs_dir.mkdir(parents=True, exist_ok=True)
        settings.uploads_dir.mkdir(parents=True, exist_ok=True)
        if settings.inference_provider not in ("ollama", "llama"):
            self.ready = False
            self.error = (
                f"Unknown INFERENCE_PROVIDER '{settings.inference_provider}'. "
                "Use 'ollama' or 'llama'."
            )
            logger.error(self.error)
            return
        if self.uses_ollama:
            self._start_ollama()
            return
        self._start_llama()

    def _start_ollama(self) -> None:
        self.ready = False
        self.error = None
        self.process = None
        ready, error = check_ollama_ready()
        self.ready = ready
        self.error = error
        if ready:
            logger.info(
                "Ollama is ready model=%s base_url=%s",
                settings.ollama_model,
                settings.ollama_base_url,
            )
        else:
            logger.error("Ollama is not ready: %s", error)

    def _start_llama(self) -> None:
        if self.ready and self.process and self.process.poll() is None:
            return

        self.ready = False
        self.error = None

        model_path, model_error = _resolve_model_path()
        mmproj_path, mmproj_error = _resolve_mmproj_path()
        server_path, server_error = _resolve_llama_server()
        self.model_path = model_path
        self.mmproj_path = mmproj_path
        self.server_path = server_path

        problems = [item for item in (model_error, mmproj_error, server_error) if item]
        if problems:
            self.error = "\n".join(problems)
            logger.error("Model startup check failed: %s", self.error)
            return

        command = [
            str(server_path),
            "-m",
            str(model_path),
            "--mmproj",
            str(mmproj_path),
            "--host",
            settings.llama_host,
            "--port",
            str(settings.llama_port),
            "-c",
            str(settings.llama_ctx),
            "-t",
            str(settings.llama_threads),
            "-ngl",
            str(settings.llama_n_gpu_layers),
            "-np",
            "1",
            "-b",
            str(settings.llama_batch),
            "-ub",
            str(settings.llama_ubatch),
            "-lv",
            "2",
            "--offline",
        ]
        if not settings.llama_mmproj_gpu_offload:
            command.append("--no-mmproj-offload")
        logger.info(
            "Starting llama-server model=%s mmproj=%s ctx=%s threads=%s gpu_layers=%s "
            "mmproj_gpu_offload=%s batch=%s ubatch=%s",
            model_path.name,
            mmproj_path.name,
            settings.llama_ctx,
            settings.llama_threads,
            settings.llama_n_gpu_layers,
            settings.llama_mmproj_gpu_offload,
            settings.llama_batch,
            settings.llama_ubatch,
        )

        self._log_handle = open(self.log_path, "w", encoding="utf-8", errors="replace")
        env = os.environ.copy()
        env["OMP_NUM_THREADS"] = str(settings.llama_threads)
        popen_kwargs = {
            "cwd": str(server_path.parent),
            "stdout": self._log_handle,
            "stderr": subprocess.STDOUT,
            "env": env,
        }
        if sys.platform == "win32":
            popen_kwargs["creationflags"] = CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
        self.process = subprocess.Popen(command, **popen_kwargs)
        self._wait_until_ready()

    def stop(self) -> None:
        if self.uses_ollama:
            self.ready = False
            return
        process = self.process
        self.process = None
        self.ready = False
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
        if self._log_handle is not None:
            self._log_handle.close()
            self._log_handle = None

    def refresh(self) -> None:
        if self.uses_ollama:
            ready, error = check_ollama_ready()
            self.ready = ready
            if not ready:
                self.error = error
            elif error is None:
                self.error = None
            return
        process = self.process
        if process is not None and process.poll() is not None:
            self.ready = False
            if not self.error:
                self.error = "llama-server stopped unexpectedly.\n" + _read_tail(self.log_path)

    def health(self) -> dict:
        self.refresh()
        payload = {
            "status": "ok" if self.ready else "error",
            "ready": self.ready,
            "inference_provider": settings.inference_provider,
            "error": self.error,
        }
        if self.uses_ollama:
            payload.update(
                {
                    "ollama_base_url": settings.ollama_base_url,
                    "ollama_model": settings.ollama_model or None,
                }
            )
            return payload
        payload.update(
            {
                "model_path": str(self.model_path) if self.model_path else None,
                "mmproj_path": str(self.mmproj_path) if self.mmproj_path else None,
                "llama_server_path": str(self.server_path) if self.server_path else None,
                "llama_server_url": self.base_url if self.process and self.process.poll() is None else None,
            }
        )
        return payload

    def _wait_until_ready(self) -> None:
        health_url = f"{self.base_url}/health"
        deadline = time.time() + settings.llama_load_timeout
        while time.time() < deadline:
            process = self.process
            if process is None or process.poll() is not None:
                self._fail_startup("llama-server exited during startup.")
                return
            if _http_ok(health_url):
                self.ready = True
                self.error = None
                logger.info("Ministral model is loaded and ready")
                return
            time.sleep(1)

        self._fail_startup(
            f"llama-server did not become ready within {settings.llama_load_timeout} seconds."
        )

    def _fail_startup(self, message: str) -> None:
        if self._log_handle is not None:
            self._log_handle.flush()
        detail = _read_tail(self.log_path)
        self.stop()
        self.error = message if not detail else f"{message}\n{detail}"
        self.ready = False
        logger.error(self.error)


def _resolve_model_path() -> tuple[Path | None, str | None]:
    override = settings.model_path_override
    if override is not None:
        if override.is_file():
            return override, None
        return None, f"MODEL_PATH does not exist: {override}"

    searched = []
    for name in MODEL_FILENAMES:
        candidate = settings.project_root / "models" / name
        searched.append(str(candidate))
        if candidate.is_file():
            return candidate, None
    return None, "Model file not found. Looked for:\n" + "\n".join(searched)


def _resolve_mmproj_path() -> tuple[Path | None, str | None]:
    override = settings.mmproj_path_override
    if override is not None:
        if override.is_file():
            return override, None
        return None, f"MMPROJ_PATH does not exist: {override}"

    candidate = settings.project_root / "models" / "mmproj.gguf"
    if candidate.is_file():
        return candidate, None
    return None, f"Vision projector not found. Expected {candidate}"


def _resolve_llama_server() -> tuple[Path | None, str | None]:
    override = settings.llama_server_override
    if override is not None:
        if override.is_file():
            return override, None
        return None, f"LLAMA_SERVER does not exist: {override}"

    direct = settings.tools_dir / "llama-server.exe"
    if direct.is_file():
        return direct, None

    if settings.tools_dir.is_dir():
        matches = sorted(settings.tools_dir.rglob("llama-server.exe"))
        if matches:
            return matches[0], None

    discovered = shutil.which("llama-server") or shutil.which("llama-server.exe")
    if discovered:
        return Path(discovered), None

    return None, (
        "llama-server.exe was not found. Expected it under "
        f"{settings.tools_dir}. Install the Windows CPU build of llama.cpp "
        "or set LLAMA_SERVER."
    )


def _http_ok(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=2) as response:
            return 200 <= response.status < 300
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def _read_tail(path: Path, max_chars: int = 2000) -> str:
    if not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    if len(text) <= max_chars:
        return text
    return text[-max_chars:]


model_service = ModelService()
