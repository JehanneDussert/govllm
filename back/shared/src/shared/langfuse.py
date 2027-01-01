# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2

import base64
import logging
import uuid as _uuid
from datetime import UTC, datetime, timedelta

import httpx

logger = logging.getLogger(__name__)

# Trace and score uploads are best-effort observability (#75): explicit, separate
# connect/read timeouts so a slow Langfuse never stalls an evaluation.
DEFAULT_CONNECT_TIMEOUT = 5.0
DEFAULT_READ_TIMEOUT = 15.0


def _normalize_usage(usage: dict | None) -> dict | None:
    """Normalize OpenAI/LiteLLM token usage dict for Langfuse ingestion."""
    if not isinstance(usage, dict):
        return None
    mapping = (
        ("input", ("prompt_tokens", "input")),
        ("output", ("completion_tokens", "output")),
        ("total", ("total_tokens", "total")),
    )
    normalized: dict[str, int | str] = {}
    for target, keys in mapping:
        for key in keys:
            val = usage.get(key)
            if isinstance(val, int) and not isinstance(val, bool):
                normalized[target] = val
                break
    if not normalized:
        return None
    normalized["unit"] = "TOKENS"
    return normalized


def _compute_end_time(start_ts: str, latency_ms: float) -> str:
    try:
        start_dt = datetime.fromisoformat(start_ts)
        return (start_dt + timedelta(milliseconds=float(latency_ms))).isoformat()
    except ValueError:
        return start_ts


class LangfuseClient:
    def __init__(
        self,
        host: str,
        public_key: str,
        secret_key: str,
        connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
        read_timeout: float = DEFAULT_READ_TIMEOUT,
    ):
        self.host = host
        self._public_key = public_key
        self._secret_key = secret_key
        self._connect_timeout = connect_timeout
        self._read_timeout = read_timeout

    def _write_timeout(self) -> httpx.Timeout:
        return httpx.Timeout(self._read_timeout, connect=self._connect_timeout)

    def _auth_header(self) -> dict:
        token = base64.b64encode(
            f"{self._public_key}:{self._secret_key}".encode()
        ).decode()
        return {"Authorization": f"Basic {token}"}

    async def get_traces(self, limit: int = 50) -> list[dict]:
        MAX_PER_PAGE = 100  # Langfuse v2 hard cap per request
        all_traces: list[dict] = []
        page = 1
        remaining = limit
        async with httpx.AsyncClient(timeout=30) as client:
            while remaining > 0:
                page_limit = min(remaining, MAX_PER_PAGE)
                r = await client.get(
                    f"{self.host}/api/public/traces",
                    headers=self._auth_header(),
                    params={"limit": page_limit, "page": page},
                )
                r.raise_for_status()
                batch = r.json().get("data", [])
                all_traces.extend(batch)
                remaining -= len(batch)
                if len(batch) < page_limit:
                    break
                page += 1
        return all_traces[:limit]

    async def get_model_from_observation(self, trace_id: str) -> str:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.get(
                f"{self.host}/api/public/observations",
                headers=self._auth_header(),
                params={"traceId": trace_id, "limit": 1},
            )
            if r.status_code != 200:
                return "unknown"
        obs = r.json().get("data", [])
        return obs[0]["model"] if obs and obs[0].get("model") else "unknown"

    async def get_trace_scores(self, trace_id: str) -> list[dict]:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.get(
                f"{self.host}/api/public/scores",
                headers=self._auth_header(),
                params={"traceId": trace_id},
            )
            if r.status_code != 200:
                return []
        all_scores = r.json().get("data", [])
        # Langfuse may return unfiltered results — keep only scores for this trace
        return [s for s in all_scores if s.get("traceId") == trace_id]

    async def create_trace(
        self,
        trace_id: str,
        name: str,
        input: str,
        output: str,
        model: str,
        started_at: str | None = None,
        latency_ms: int | None = None,
        metadata: dict | None = None,
    ) -> None:
        ts = started_at or datetime.now(UTC).isoformat()
        batch: list[dict] = [
            {
                "type": "trace-create",
                "id": str(_uuid.uuid4()),
                "timestamp": ts,
                "body": {
                    "id": trace_id,
                    "name": name,
                    "timestamp": ts,
                    "input": input,
                    "output": output,
                    "metadata": metadata or {},
                },
            }
        ]
        if latency_ms is not None:
            end_ts = _compute_end_time(ts, latency_ms)
            batch.append(
                {
                    "type": "generation-create",
                    "id": str(_uuid.uuid4()),
                    "timestamp": ts,
                    "body": {
                        "id": f"{trace_id}-gen",
                        "traceId": trace_id,
                        "name": "llm-generation",
                        "model": model,
                        "input": [{"role": "user", "content": input}],
                        "output": output,
                        "startTime": ts,
                        "endTime": end_ts,
                    },
                }
            )
        try:
            async with httpx.AsyncClient(timeout=self._write_timeout()) as client:
                await client.post(
                    f"{self.host}/api/public/ingestion",
                    headers=self._auth_header(),
                    json={"batch": batch},
                )
        except httpx.HTTPError as exc:
            logger.warning(
                f"Langfuse create_trace failed for trace {trace_id}: "
                f"{type(exc).__name__}: {exc}"
            )

    async def record_generation(
        self,
        trace_id: str,
        model: str,
        messages: list[dict],
        output: str,
        started_at: str | None = None,
        latency_ms: float | None = None,
        usage: dict | None = None,
        name: str = "chat",
        session_id: str | None = None,
        metadata: dict | None = None,
    ) -> None:
        """Record a gateway LLM call as a Langfuse trace + generation (#19)."""
        ts = started_at or datetime.now(UTC).isoformat()
        end_ts = _compute_end_time(ts, latency_ms) if latency_ms is not None else ts
        last_input = messages[-1].get("content", "") if messages else ""
        gen_body: dict = {
            "id": f"{trace_id}-gen",
            "traceId": trace_id,
            "name": "llm-generation",
            "model": model,
            "input": messages,
            "output": output,
            "startTime": ts,
            "endTime": end_ts,
        }
        norm_usage = _normalize_usage(usage)
        if norm_usage is not None:
            gen_body["usage"] = norm_usage
        if metadata:
            gen_body["metadata"] = metadata

        trace_body: dict = {
            "id": trace_id,
            "name": name,
            "timestamp": ts,
            "input": last_input,
            "output": output,
            "metadata": metadata or {},
        }
        if session_id:
            trace_body["sessionId"] = session_id

        batch: list[dict] = [
            {
                "type": "trace-create",
                "id": str(_uuid.uuid4()),
                "timestamp": ts,
                "body": trace_body,
            },
            {
                "type": "generation-create",
                "id": str(_uuid.uuid4()),
                "timestamp": ts,
                "body": gen_body,
            },
        ]
        try:
            async with httpx.AsyncClient(timeout=self._write_timeout()) as client:
                await client.post(
                    f"{self.host}/api/public/ingestion",
                    headers=self._auth_header(),
                    json={"batch": batch},
                )
        except httpx.HTTPError as exc:
            logger.warning(
                f"Langfuse record_generation failed for trace {trace_id}: "
                f"{type(exc).__name__}: {exc}"
            )

    async def push_score(
        self, trace_id: str, score: float, name: str = "answer_relevancy"
    ) -> None:
        # Only called from the evaluation service — observability is read-only
        try:
            async with httpx.AsyncClient(timeout=self._write_timeout()) as client:
                await client.post(
                    f"{self.host}/api/public/scores",
                    headers=self._auth_header(),
                    json={"name": name, "value": score, "traceId": trace_id},
                )
        except httpx.HTTPError as exc:
            logger.warning(
                f"Langfuse push_score failed for trace {trace_id} ({name}): "
                f"{type(exc).__name__}: {exc}"
            )
