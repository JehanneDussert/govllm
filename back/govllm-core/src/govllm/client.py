"""The client a Judge sends its requests through: injected, OpenAI-compatible.

A Judge never opens a connection itself. It receives a ChatClient; OpenAICompatible
covers any server exposing POST {base_url}/chat/completions (LiteLLM, Ollama's /v1,
vLLM, hosted APIs). Any object with the same `chat` method can be injected instead
(for tests, a different transport, or a server-specific client).
"""

from __future__ import annotations

import json
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

Message = Mapping[str, str]


@dataclass(frozen=True)
class ChatResponse:
    """Outcome of one request.

    content: the message content returned (None if the call failed or the server
    returned no content). error: why the call failed (HTTP status, timeout,
    unexpected response shape), else None.
    """

    content: str | None
    error: str | None
    latency_ms: int


def encode_body(
    model: str, messages: Sequence[Message], params: Mapping[str, Any]
) -> bytes:
    """Request body, serialised here rather than by httpx so that the bytes do not
    depend on the httpx version: compact JSON, UTF-8, non-ASCII kept (what httpx
    0.28+ sends for json=..., and what the published runs sent; httpx 0.27 added
    spaces). Key order: model, messages, stream, then params in their order."""
    body = {
        "model": model,
        "messages": [dict(m) for m in messages],
        "stream": False,
        **params,
    }
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode(
        "utf-8"
    )


class ChatClient(Protocol):
    async def chat(
        self,
        model: str,
        messages: Sequence[Message],
        params: Mapping[str, Any],
        timeout: float,
    ) -> ChatResponse:
        """Send one non-streaming chat completion; never raise on a failed call."""
        ...


class OpenAICompatible:
    """POST {base_url}/chat/completions with an injected httpx.AsyncClient.

    Body: encode_body() (the golden tests compare it to the byte, whatever the
    httpx version). Authorization: "Bearer <api_key>" when a key is
    given. The httpx client is owned by the caller, who closes it; when none is
    given, one is created and closed by aclose() or `async with`.
    """

    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self._owned = http_client is None
        self.http_client = http_client if http_client is not None else httpx.AsyncClient()

    async def chat(
        self,
        model: str,
        messages: Sequence[Message],
        params: Mapping[str, Any],
        timeout: float,
    ) -> ChatResponse:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        t0 = time.monotonic()
        try:
            r = await self.http_client.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                content=encode_body(model, messages, params),
                timeout=timeout,
            )
            r.raise_for_status()
            content = r.json()["choices"][0]["message"]["content"]
        except Exception as e:  # any failure is reported, never raised
            return ChatResponse(None, str(e), int((time.monotonic() - t0) * 1000))
        return ChatResponse(
            content if isinstance(content, str) else None,
            None,
            int((time.monotonic() - t0) * 1000),
        )

    async def aclose(self) -> None:
        """Close the httpx client if this object created it."""
        if self._owned:
            await self.http_client.aclose()

    async def __aenter__(self) -> OpenAICompatible:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()
