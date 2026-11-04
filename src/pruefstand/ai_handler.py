"""Model access behind a small handler interface (cf. PR-Agent's BaseAiHandler).

Only an OpenAI-compatible chat-completions endpoint is implemented, without
extra dependencies. The handler exists only when the environment opts in to
both model processing and source-code transfer.
"""

from __future__ import annotations

import json
import os
from typing import Any, Protocol

from .integrations import IntegrationError, _json_request, _secure_endpoint

_TRUE = {"1", "true", "yes"}


class AiHandler(Protocol):
    model: str

    def chat(self, system: str, user: str) -> dict[str, Any]:
        """Return the model's JSON object answer."""


class OpenAICompatibleHandler:
    """One request per call: temperature 0, JSON mode, no tools, no retries, no logging."""

    def __init__(self, base_url: str, api_key: str, model: str, *, timeout: int = 60) -> None:
        if not _secure_endpoint(base_url):
            raise IntegrationError("model base URL must use HTTPS (HTTP is allowed only for loopback development)")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def chat(self, system: str, user: str) -> dict[str, Any]:
        response, _ = _json_request(
            self.base_url + "/chat/completions", method="POST",
            headers={"Authorization": f"Bearer {self.api_key}"},
            body={"model": self.model, "temperature": 0,
                  "messages": [{"role": "system", "content": system},
                               {"role": "user", "content": user}],
                  "response_format": {"type": "json_object"}},
            timeout=self.timeout)
        try:
            value = json.loads(response["choices"][0]["message"]["content"])
        except (TypeError, KeyError, IndexError, json.JSONDecodeError) as exc:
            raise IntegrationError("model returned an invalid structured response") from exc
        if not isinstance(value, dict):
            raise IntegrationError("model returned an invalid structured response")
        return value


def handler_from_env() -> OpenAICompatibleHandler | None:
    """Return a handler only if model use and source transfer are both authorized."""
    if os.getenv("PRUEFSTAND_LLM_ENABLED", "").lower() not in _TRUE:
        return None
    if os.getenv("PRUEFSTAND_LLM_ALLOW_SOURCE", "").lower() not in _TRUE:
        raise IntegrationError("model review requires explicit source-code processing authorization")
    base, key, model = (os.getenv(name, "") for name in
                        ("PRUEFSTAND_LLM_BASE_URL", "PRUEFSTAND_LLM_API_KEY", "PRUEFSTAND_LLM_MODEL"))
    if not base or not key or not model:
        raise IntegrationError("model URL, key, and model must all be configured")
    return OpenAICompatibleHandler(base, key, model)
