from __future__ import annotations

from dataclasses import dataclass, field
import json
from typing import Any, Protocol
import urllib.error
import urllib.request


class ChatClientError(RuntimeError):
    """Raised when an LLM transport request fails."""


@dataclass(frozen=True)
class ChatMessage:
    role: str  # "system" | "user" | "assistant"
    content: str


@dataclass(frozen=True)
class ChatRequest:
    model: str
    messages: list[ChatMessage]
    json_schema: dict[str, Any] | None = None
    temperature: float = 0.0
    timeout_sec: float = 45.0


@dataclass(frozen=True)
class ChatResponse:
    content: str
    model: str
    provider: str
    tokens_in: int = 0
    tokens_out: int = 0
    raw_metadata: dict[str, Any] = field(default_factory=dict)


class ChatClient(Protocol):
    def chat(self, request: ChatRequest) -> ChatResponse:
        ...


def _post_json(url: str, payload: dict[str, Any], headers: dict[str, str], timeout_sec: float) -> dict[str, Any]:
    try:
        import httpx  # type: ignore

        with httpx.Client(timeout=timeout_sec) as client:
            resp = client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            return resp.json()
    except ImportError:
        body = json.dumps(payload).encode("utf-8")
        req_headers = {"Content-Type": "application/json", **headers}
        req = urllib.request.Request(url, data=body, headers=req_headers, method="POST")
        try:
            is_local = "127.0.0.1" in url or "localhost" in url
            opener = (
                urllib.request.build_opener(urllib.request.ProxyHandler({}))
                if is_local
                else urllib.request.build_opener()
            )
            with opener.open(req, timeout=timeout_sec) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise ChatClientError(f"HTTP transport error calling {url}: {exc}") from exc


class OllamaHttpClient:
    """Direct HTTP client for local Ollama `/api/chat` with structured JSON schema support."""

    def __init__(self, base_url: str = "http://127.0.0.1:11434") -> None:
        self.base_url = base_url.rstrip("/")

    def chat(self, request: ChatRequest) -> ChatResponse:
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "stream": False,
            "options": {"temperature": request.temperature},
        }
        if request.json_schema is not None:
            payload["format"] = request.json_schema

        data = _post_json(f"{self.base_url}/api/chat", payload, {}, request.timeout_sec)
        msg = data.get("message", {})
        return ChatResponse(
            content=msg.get("content", ""),
            model=data.get("model", request.model),
            provider="ollama",
            tokens_in=int(data.get("prompt_eval_count", 0)),
            tokens_out=int(data.get("eval_count", 0)),
        )


class OpenAICompatibleClient:
    """Direct HTTP client for authorized cloud OpenAI-compatible endpoints."""

    def __init__(self, base_url: str, api_key: str) -> None:
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key

    def chat(self, request: ChatRequest) -> ChatResponse:
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "temperature": request.temperature,
        }
        if request.json_schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "uda_edit_plan", "schema": request.json_schema},
            }

        headers = {"Authorization": f"Bearer {self._api_key}"}
        data = _post_json(
            f"{self.base_url}/v1/chat/completions", payload, headers, request.timeout_sec
        )
        choices = data.get("choices", [])
        text = choices[0]["message"]["content"] if choices else ""
        usage = data.get("usage", {})
        return ChatResponse(
            content=text,
            model=data.get("model", request.model),
            provider="cloud_openai_compatible",
            tokens_in=int(usage.get("prompt_tokens", 0)),
            tokens_out=int(usage.get("completion_tokens", 0)),
        )
