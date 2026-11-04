"""Model access behind a small handler interface (cf. PR-Agent's BaseAiHandler).

Only an OpenAI-compatible chat-completions endpoint is implemented (OpenAI,
OpenRouter, local servers), without extra dependencies. The handler exists
only when the environment opts in to both model processing and source-code
transfer.
"""

from __future__ import annotations

import json
import os
import re
import urllib.parse
from typing import Any, Protocol

from .integrations import IntegrationError, _json_request, _secure_endpoint

_TRUE = {"1", "true", "yes"}


class AiHandler(Protocol):
    model: str

    def chat(self, system: str, user: str) -> dict[str, Any]:
        """Return the model's JSON object answer."""


_FENCE = re.compile(r"^```(?:json)?\s*\n(.*)\n```\s*$", re.DOTALL)


def _parse_json_content(content: Any) -> dict[str, Any]:
    """Parse the model's JSON object; tolerate one surrounding Markdown code fence."""
    if not isinstance(content, str):
        raise IntegrationError("model returned an invalid structured response")
    text = content.strip()
    fenced = _FENCE.match(text)
    if fenced:
        text = fenced.group(1)
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise IntegrationError("model returned an invalid structured response") from exc
    if not isinstance(value, dict):
        raise IntegrationError("model returned an invalid structured response")
    return value


def is_openrouter(base_url: str) -> bool:
    return (urllib.parse.urlparse(base_url).hostname or "").lower() == "openrouter.ai"


class OpenAICompatibleHandler:
    """One request per call: JSON mode, no tools, no retries, no logging.

    For OpenRouter the request also routes only to providers that support all
    parameters (so JSON mode is not silently dropped) and that do not collect
    data; ``zdr`` additionally restricts routing to zero-data-retention
    endpoints. ``temperature`` is omitted there because requiring it would
    exclude models that do not accept sampling parameters.
    """

    def __init__(self, base_url: str, api_key: str, model: str, *, timeout: int = 120,
                 zdr: bool = False) -> None:
        if not _secure_endpoint(base_url):
            raise IntegrationError("model base URL must use HTTPS (HTTP is allowed only for loopback development)")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.openrouter = is_openrouter(base_url)
        self.zdr = zdr

    def request_body(self, system: str, user: str) -> dict[str, Any]:
        body: dict[str, Any] = {"model": self.model,
                                "messages": [{"role": "system", "content": system},
                                             {"role": "user", "content": user}],
                                "response_format": {"type": "json_object"}}
        if self.openrouter:
            body["provider"] = {"require_parameters": True, "data_collection": "deny"}
            if self.zdr:
                body["provider"]["zdr"] = True
        else:
            body["temperature"] = 0
        return body

    def chat(self, system: str, user: str) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {self.api_key}"}
        if self.openrouter:
            headers["X-Title"] = "Pruefstand"
        response, _ = _json_request(self.base_url + "/chat/completions", method="POST", headers=headers,
                                    body=self.request_body(system, user), timeout=self.timeout)
        # Some gateways report failures inside an HTTP 200 body; never echo their text.
        if not isinstance(response, dict) or "error" in response:
            raise IntegrationError("model service reported an error")
        try:
            choice = response["choices"][0]
            if not isinstance(choice, dict) or choice.get("error"):
                raise IntegrationError("model service reported an error")
            if choice.get("finish_reason") == "length":
                raise IntegrationError("model response was truncated (finish_reason=length)")
            content = choice["message"]["content"]
        except (TypeError, KeyError, IndexError) as exc:
            raise IntegrationError("model returned an invalid structured response") from exc
        return _parse_json_content(content)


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
    zdr = os.getenv("PRUEFSTAND_LLM_OPENROUTER_ZDR", "").lower() in _TRUE
    return OpenAICompatibleHandler(base, key, model, zdr=zdr)


MAX_RECORDING_BYTES = 10_000_000
MAX_RECORDING_ENTRIES = 10_000


def prompt_fingerprint(model: str, system: str, user: str) -> str:
    """Stable key for one exact model request; prompts themselves are not stored."""
    import hashlib

    return hashlib.sha256(json.dumps([model, system, user], ensure_ascii=False).encode("utf-8")).hexdigest()


class RecordingHandler:
    """Wraps a real handler and appends ``{key, model, response}`` lines to a JSONL file.

    Only the request fingerprint is stored, never the diff or prompt, so the
    recording holds model output only.
    """

    def __init__(self, inner: AiHandler, path: "os.PathLike[str] | str") -> None:
        self.inner, self.path, self.model = inner, path, inner.model

    def chat(self, system: str, user: str) -> dict[str, Any]:
        response = self.inner.chat(system, user)
        line = json.dumps({"key": prompt_fingerprint(self.model, system, user), "model": self.model,
                           "response": response}, ensure_ascii=False) + "\n"
        try:
            size = os.path.getsize(self.path)
        except OSError:
            size = 0
        if size + len(line.encode("utf-8")) > MAX_RECORDING_BYTES:
            raise IntegrationError("model recording exceeds the configured size limit")
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(line)
        return response


class ReplayHandler:
    """Answers from a recording; any change to prompt, diff, context or settings is a miss."""

    def __init__(self, path: "os.PathLike[str] | str") -> None:
        try:
            with open(path, "rb") as handle:
                raw = handle.read(MAX_RECORDING_BYTES + 1)
        except OSError as exc:
            raise IntegrationError("model recording is unavailable") from exc
        if len(raw) > MAX_RECORDING_BYTES:
            raise IntegrationError("model recording exceeds the configured size limit")
        self.responses: dict[str, dict[str, Any]] = {}
        models: set[str] = set()
        try:
            text = raw.decode("utf-8")
        except UnicodeError as exc:
            raise IntegrationError("model recording is not UTF-8") from exc
        for number, line in enumerate(text.splitlines(), start=1):
            if not line.strip():
                continue
            if number > MAX_RECORDING_ENTRIES:
                raise IntegrationError("model recording has too many entries")
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                raise IntegrationError(f"model recording line {number} is not valid JSON") from exc
            if (not isinstance(item, dict) or not isinstance(item.get("key"), str)
                    or not isinstance(item.get("model"), str) or not isinstance(item.get("response"), dict)):
                raise IntegrationError(f"model recording line {number} has an invalid shape")
            self.responses[item["key"]] = item["response"]
            models.add(item["model"])
        if len(models) > 1:
            raise IntegrationError("model recording mixes several models")
        self.model = models.pop() if models else "replay"

    def chat(self, system: str, user: str) -> dict[str, Any]:
        key = prompt_fingerprint(self.model, system, user)
        if key not in self.responses:
            raise IntegrationError("no recorded model response matches this request "
                                   "(prompt, diff, context or settings changed)")
        return json.loads(json.dumps(self.responses[key]))


def build_handler(*, record: "os.PathLike[str] | str | None" = None,
                  replay: "os.PathLike[str] | str | None" = None) -> AiHandler | None:
    """Choose live, recording or replay model access.

    Replay sends nothing anywhere and therefore needs no model opt-in; tools
    still apply every secret and context gate before asking it.
    """
    if record and replay:
        raise ValueError("use either record or replay, not both")
    if replay:
        return ReplayHandler(replay)
    handler = handler_from_env()
    if record:
        if handler is None:
            raise IntegrationError("recording requires enabled model processing (PRUEFSTAND_LLM_ENABLED)")
        return RecordingHandler(handler, record)
    return handler
