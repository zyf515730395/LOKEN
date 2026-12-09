"""Shared configuration and runtime selection for local paper-model requests."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys


QWEN4_MODEL = "PaperReader-Qwen4-35B-A3B"
LEGACY_QWEN38_MODEL = "PaperReader-Qwen3.8"
SGLANG_SERVICE = "sglang-paper.service"
LEGACY_VLLM_SERVICE = "vllm-paper.service"
ALLOWED_SERVICES = (SGLANG_SERVICE, LEGACY_VLLM_SERVICE)
SERVICE_MODELS = {
    SGLANG_SERVICE: QWEN4_MODEL,
    LEGACY_VLLM_SERVICE: LEGACY_QWEN38_MODEL,
}

DEFAULT_MODEL_TIMEOUT_SECONDS = 900
DEFAULT_MODEL_MAX_TOKENS = 8192
MAX_MODEL_WORKERS = 32

_ROOT = Path(__file__).resolve().parents[2]
_RUNTIME_CONFIG = _ROOT / "ops" / "model-runtime.json"


def _read_runtime_override() -> dict:
    try:
        data = json.loads(_RUNTIME_CONFIG.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {}


def resolve_runtime_service() -> str:
    """Resolve the active local model systemd service (SGLang Qwen4 first, safe fallback to vLLM Qwen3.8)."""
    env_service = os.environ.get("TOGOS_WSL_MODEL_SERVICE", "").strip()
    if env_service in ALLOWED_SERVICES:
        return env_service
    cfg_service = str(_read_runtime_override().get("service", "")).strip()
    if cfg_service in ALLOWED_SERVICES:
        return cfg_service
    if sys.platform == "linux":
        if Path(f"/etc/systemd/system/{SGLANG_SERVICE}").exists():
            return SGLANG_SERVICE
        if Path(f"/etc/systemd/system/{LEGACY_VLLM_SERVICE}").exists():
            return LEGACY_VLLM_SERVICE
    return SGLANG_SERVICE


def expected_model_for_service(service: str) -> str:
    """Return the served-model-name expected for the given systemd unit."""
    return SERVICE_MODELS.get(service, QWEN4_MODEL)


def resolve_default_model() -> str:
    """Resolve the default served-model-name from env, local ops config, or active service."""
    env_model = os.environ.get("TOGOS_WSL_LLM_MODEL", "").strip()
    if env_model:
        return env_model
    cfg_model = str(_read_runtime_override().get("model", "")).strip()
    if cfg_model:
        return cfg_model
    return expected_model_for_service(resolve_runtime_service())


DEFAULT_SERVICE = resolve_runtime_service()
DEFAULT_MODEL = resolve_default_model()
DEFAULT_MODEL_WORKERS = 2 if DEFAULT_SERVICE == SGLANG_SERVICE else 4
