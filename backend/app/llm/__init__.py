"""Model providers. A model is named "provider:model", e.g. "gemini:gemini-2.5-pro".

Providers and the model menu are in backend/models.json; API keys are in .env.
To add an OpenAI-compatible provider, add it to models.json with its base_url. No code needed.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .anthropic_provider import AnthropicProvider
from .base import AuthError, LLMProvider, LLMRequest, ProviderError, empty_usage
from .openai_compatible import OpenAICompatibleProvider

__all__ = ["AuthError", "LLMProvider", "LLMRequest", "ProviderError", "empty_usage",
           "get_provider", "list_models", "default_model", "parse_spec"]

CONFIG_PATH = Path(__file__).resolve().parents[2] / "models.json"


def _config() -> dict:
    return json.loads(CONFIG_PATH.read_text())


def parse_spec(spec: str) -> tuple[str, str]:
    """'gemini:gemini-2.5-pro' -> ('gemini', 'gemini-2.5-pro')."""
    if ":" not in spec:
        raise ProviderError(f"Model '{spec}' needs a provider prefix, e.g. anthropic:{spec}")
    provider, model = spec.strip().split(":", 1)
    return provider, model


def _has_key(provider: str) -> bool:
    p = _config()["providers"].get(provider)
    return bool(p and os.getenv(p["key_env"]))


def list_models() -> list[dict]:
    cfg = _config()
    out = []
    for m in cfg["models"]:
        provider, _ = parse_spec(m["id"])
        p = cfg["providers"][provider]
        out.append({"id": m["id"], "label": m["label"], "provider": provider, "provider_label": p["label"],
                    "available": _has_key(provider), "missing": f"set {p['key_env']} in .env"})
    return out


def default_model() -> str | None:
    """EXTRACTION_MODEL if set, else the first model whose provider has a key."""
    if os.getenv("EXTRACTION_MODEL"):
        return os.environ["EXTRACTION_MODEL"]
    return next((m["id"] for m in list_models() if m["available"]), None)


def get_provider(spec: str) -> LLMProvider:
    provider, model = parse_spec(spec)
    p = _config()["providers"].get(provider)
    if not p:
        raise ProviderError(f"Unknown provider '{provider}'. Add it to backend/models.json.")
    key = os.getenv(p["key_env"])
    if not key:
        raise AuthError(f"No {p['label']} API key. Set {p['key_env']} in .env and restart.")
    if provider == "anthropic":
        return AnthropicProvider(model, api_key=key)
    return OpenAICompatibleProvider(provider, model, api_key=key, base_url=p.get("base_url"))
