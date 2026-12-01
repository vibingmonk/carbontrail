"""OpenAI, and anything with an OpenAI-compatible API (Gemini uses this via its compatible endpoint)."""
from __future__ import annotations

import openai

from .base import AuthError, LLMRequest, ProviderError, parse_json_loose


class OpenAICompatibleProvider:
    def __init__(self, provider: str, model: str, api_key: str | None, base_url: str | None = None):
        self.provider = provider
        self.model = model
        self.client = openai.OpenAI(api_key=api_key, base_url=base_url, max_retries=3)

    def complete_json(self, req: LLMRequest) -> tuple[dict, dict]:
        content: list[dict] = [{"type": "text", "text": "<documents>\n" + req.documents + "\n</documents>"}]
        for img in req.images:
            content.append({"type": "text", "text": f"Image for chunk [{img['chunk_id']}]:"})
            content.append({"type": "image_url",
                            "image_url": {"url": f"data:{img['media_type']};base64,{img['data']}"}})
        content.append({"type": "text", "text": req.task})
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": req.system}, {"role": "user", "content": content}],
                response_format={"type": "json_schema",
                                 "json_schema": {"name": "extraction", "schema": req.schema, "strict": True}},
            )
        except openai.AuthenticationError as e:
            raise AuthError(f"{self.provider} rejected the API key.") from e
        except openai.APIStatusError as e:
            raise ProviderError(f"{self.provider} error {e.status_code}: {_message(e)}") from e
        except openai.APIError as e:
            raise ProviderError(f"{self.provider}: {e}") from e

        msg = resp.choices[0].message
        if getattr(msg, "refusal", None):
            raise ProviderError("The model declined to process these documents.")
        if resp.choices[0].finish_reason == "length":
            raise ProviderError("The model's answer was cut off.")
        u = resp.usage
        cached = getattr(getattr(u, "prompt_tokens_details", None), "cached_tokens", 0) or 0
        usage = {"input": u.prompt_tokens - cached, "output": u.completion_tokens,
                 "cache_read": cached, "cache_write": 0}
        return parse_json_loose(msg.content or ""), usage


def _message(e: "openai.APIStatusError") -> str:
    """The provider's own explanation (e.g. 'model no longer available', 'quota exceeded')."""
    body = e.body
    if isinstance(body, list) and body:
        body = body[0]
    if isinstance(body, dict):
        err = body.get("error", body)
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"]).split("\n")[0][:300]
    return str(e)[:300]
