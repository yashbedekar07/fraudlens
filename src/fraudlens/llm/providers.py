"""One small interface for the language models: Ollama on this computer, Groq's free plan, or none (P3.7)."""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlparse

from fraudlens.settings import Settings

SEED = 42
MAX_TOKENS = 400
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


class ProviderError(RuntimeError):
    """No answer. `reason` is one of off, timeout, limit, error; it is saved and shown, details are not."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class Reply:
    text: str
    calls: tuple[ToolCall, ...]
    message: dict  # goes back to the same provider in the next round


class Provider(Protocol):
    name: str

    def chat(self, messages: list[dict], tools: list[dict], timeout: float) -> Reply: ...

    def tool_message(self, call: ToolCall, content: str) -> dict: ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None  # a redirect could carry the evidence or the key to another server


def _post(url: str, body: dict, timeout: float, headers: dict[str, str], proxies: dict | None) -> dict:
    handlers = [_NoRedirect()] + ([] if proxies is None else [urllib.request.ProxyHandler(proxies)])
    request = urllib.request.Request(
        url, json.dumps(body).encode(), {"Content-Type": "application/json", "User-Agent": "python-client", **headers}
    )
    try:
        with urllib.request.build_opener(*handlers).open(request, timeout=max(timeout, 0.1)) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise ProviderError("limit" if error.code == 429 else "error") from None
    except urllib.error.URLError as error:
        timed_out = isinstance(error.reason, (TimeoutError, socket.timeout))
        raise ProviderError("timeout" if timed_out else "off") from None
    except TimeoutError:
        raise ProviderError("timeout") from None
    except (OSError, ValueError):
        raise ProviderError("error") from None


def _reply(message: Any) -> Reply:
    """Both services use nearly the same message; Groq sends the arguments as a JSON string."""
    try:
        calls = []
        for number, call in enumerate(message.get("tool_calls") or []):
            arguments = call["function"].get("arguments") or {}
            if isinstance(arguments, str):
                arguments = json.loads(arguments)
            if not isinstance(arguments, dict):
                raise ValueError
            calls.append(ToolCall(call.get("id") or str(number), str(call["function"]["name"]), arguments))
        return Reply(str(message.get("content") or ""), tuple(calls), message)
    except (AttributeError, KeyError, TypeError, ValueError):
        raise ProviderError("error") from None


@dataclass(frozen=True)
class Ollama:
    model: str
    host: str = "http://127.0.0.1:11434"

    def __post_init__(self) -> None:
        parts = urlparse(self.host)
        if parts.scheme != "http" or parts.hostname not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("LLM_HOST must be on this computer, for example http://127.0.0.1:11434")

    @property
    def name(self) -> str:
        return f"ollama {self.model}"

    def chat(self, messages: list[dict], tools: list[dict], timeout: float) -> Reply:
        body = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "stream": False,
            "think": False,
            "options": {"temperature": 0, "seed": SEED, "num_predict": MAX_TOKENS},
        }
        data = _post(self.host.rstrip("/") + "/api/chat", body, timeout, {}, proxies={})
        return _reply(data.get("message") if isinstance(data, dict) else None)

    def tool_message(self, call: ToolCall, content: str) -> dict:
        return {"role": "tool", "tool_name": call.name, "content": content}


@dataclass(frozen=True)
class Groq:
    """Sends the evidence of the case to Groq. Only use it with synthetic data."""

    model: str
    key: str = field(repr=False)
    url: str = GROQ_URL

    def __post_init__(self) -> None:
        if not self.key or not self.model:
            raise ValueError("LLM_PROVIDER=groq needs GROQ_API_KEY and LLM_MODEL")

    @property
    def name(self) -> str:
        return f"groq {self.model}"

    def chat(self, messages: list[dict], tools: list[dict], timeout: float) -> Reply:
        body = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "seed": SEED,
            "max_completion_tokens": MAX_TOKENS,
            **({"tools": tools} if tools else {}),
        }
        data = _post(self.url, body, timeout, {"Authorization": f"Bearer {self.key}"}, proxies=None)
        try:
            return _reply(data["choices"][0]["message"])
        except (KeyError, IndexError, TypeError):
            raise ProviderError("error") from None

    def tool_message(self, call: ToolCall, content: str) -> dict:
        return {"role": "tool", "tool_call_id": call.id, "content": content}


def provider_from(settings: Settings) -> Provider | None:
    """None if the assistant is switched off. Raises ValueError for wrong settings."""
    if settings.llm_provider == "none":
        return None
    if settings.llm_provider == "ollama":
        return Ollama(settings.llm_model or "qwen3:4b", settings.llm_host)
    if settings.llm_provider == "groq":
        return Groq(settings.llm_model, settings.groq_api_key)
    raise ValueError("LLM_PROVIDER must be ollama, groq or none")
