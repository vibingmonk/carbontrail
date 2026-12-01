"""Anthropic (Claude) via the official SDK: structured outputs, prompt caching, effort."""
from __future__ import annotations

import json
import os

import anthropic

from .base import AuthError, LLMRequest, ProviderError, parse_json_loose


class AnthropicProvider:
    provider = "anthropic"

    def __init__(self, model: str, api_key: str | None = None):
        self.model = model
        kwargs = {"max_retries": 3}
        if api_key:
            kwargs["api_key"] = api_key
        self.client = anthropic.Anthropic(**kwargs)

    def complete_json(self, req: LLMRequest) -> tuple[dict, dict]:
        content: list[dict] = [{"type": "text", "text": "<documents>\n" + req.documents + "\n</documents>"}]
        for img in req.images:
            content.append({"type": "text", "text": f"Image for chunk [{img['chunk_id']}]:"})
            content.append({"type": "image", "source": {"type": "base64", "media_type": img["media_type"],
                                                        "data": img["data"]}})
        # cache everything up to here: the documents are identical across field groups
        content[-1] = {**content[-1], "cache_control": {"type": "ephemeral"}}
        content.append({"type": "text", "text": req.task})

        effort = None if "haiku" in self.model else os.getenv("EXTRACTION_EFFORT", "high")
        output_config: dict = {"format": {"type": "json_schema", "schema": req.schema}}
        if effort:
            output_config["effort"] = effort
        try:
            with self.client.beta.messages.stream(
                model=self.model,
                max_tokens=req.max_tokens,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                output_config=output_config,
                system=req.system,
                messages=[{"role": "user", "content": content}],
            ) as stream:
                msg = stream.get_final_message()
        except anthropic.AuthenticationError as e:
            raise AuthError("Anthropic rejected the API key (ANTHROPIC_API_KEY).") from e
        except TypeError as e:  # SDK raises this when no key is configured at all
            if "authentication" in str(e).lower():
                raise AuthError("No Anthropic API key. Set ANTHROPIC_API_KEY in .env.") from e
            raise

        if msg.stop_reason == "refusal":
            raise ProviderError("The model declined to process these documents.")
        if msg.stop_reason == "max_tokens":
            raise ProviderError("The model's answer was cut off (max_tokens).")
        text = next((b.text for b in msg.content if b.type == "text"), None)
        if not text:
            raise ProviderError("The model returned no output.")
        u = msg.usage
        usage = {"input": u.input_tokens, "output": u.output_tokens,
                 "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
                 "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0}
        try:
            return json.loads(text), usage
        except json.JSONDecodeError:
            return parse_json_loose(text), usage
