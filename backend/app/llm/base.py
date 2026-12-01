"""What every model provider must implement.

The extractor builds one `LLMRequest` per field group and asks a provider for JSON that
matches `schema`. Providers only translate that request into their own API call and
return (parsed JSON, normalised token usage). Nothing else in the app knows which
provider is in use.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class LLMRequest:
    system: str
    documents: str                  # all document chunks as text (stable across calls -> cacheable)
    task: str                       # field list + form context for this call
    schema: dict                    # JSON schema the answer must follow
    images: list[dict] = field(default_factory=list)  # {"chunk_id", "media_type", "data"(base64)}
    max_tokens: int = 32000


class ProviderError(RuntimeError):
    """A failure worth showing to the user as-is."""


class AuthError(ProviderError):
    pass


class LLMProvider(Protocol):
    provider: str   # e.g. "anthropic"
    model: str      # e.g. "claude-opus-5-5"

    def complete_json(self, req: LLMRequest) -> tuple[dict, dict]:
        """Return (answer, usage). usage keys: input, output, cache_read, cache_write (tokens)."""
        ...


def empty_usage() -> dict:
    return {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0}


def parse_json_loose(text: str) -> dict:
    """Parse model output that should be JSON but may be wrapped in a code fence or prose
    (providers without strict schema support)."""
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            return json.loads(text[start:end + 1])
        raise ProviderError("The model did not return valid JSON.")
