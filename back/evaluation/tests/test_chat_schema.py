# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""Validation rules for ChatRequest."""

import pytest
from pydantic import ValidationError
from shared.schemas.chat import ChatMessage, ChatRequest


def test_chat_request_rejects_empty_messages():
    with pytest.raises(ValidationError) as exc_info:
        ChatRequest(messages=[], model="ollama/gemma3:4b")

    errors = exc_info.value.errors()
    assert any(err["loc"] == ("messages",) and err["type"] == "too_short" for err in errors)


def test_chat_request_accepts_non_empty_messages():
    req = ChatRequest(
        messages=[ChatMessage(role="user", content="hello")],
        model="ollama/gemma3:4b",
    )

    assert len(req.messages) == 1
    assert req.messages[0].content == "hello"
