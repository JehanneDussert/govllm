# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2

from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(..., min_length=1)
    model: str
    stream: bool = False
    session_id: str | None = None


class ChatResponse(BaseModel):
    content: str
    model: str
    latency_ms: float
    trace_id: str | None = None  # Langfuse trace of this call
    generation_temperature: float | None = None
    generation_seed: int | None = None
