# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
"""Detect UTF-8 text that was decoded as Windows-1252 ("Ã©" instead of "é").

Used by `groundtruth.py seed` and by the tests that guard the corpus files. Standard
library only.
"""

from __future__ import annotations

import re
from typing import Any, Iterator


def _cp1252(byte: int) -> str:
    """Character shown for a byte; the 5 bytes cp1252 leaves undefined become C1 controls."""
    try:
        return bytes([byte]).decode("cp1252")
    except UnicodeDecodeError:
        return chr(byte)


_CONT = "[" + "".join(re.escape(_cp1252(b)) for b in range(0x80, 0xC0)) + "]"
# Lead bytes of the characters found in Western texts: C2/C3 Latin-1 (é, «, no-break space),
# C5 œ/Œ, E2 dashes, quotes, €, arrows, EF BOM and U+FFFD, F0 emoji. Not every lead byte: a
# capital "É" followed by a no-break space and "»" is valid French.
_DAMAGED = re.compile(
    f"[{_cp1252(0xC2)}{_cp1252(0xC3)}]{_CONT}"
    f"|{_cp1252(0xC5)}[{_cp1252(0x92)}{_cp1252(0x93)}]"
    f"|[{_cp1252(0xE2)}{_cp1252(0xEF)}]{_CONT}{{2}}"
    f"|{_cp1252(0xF0)}{_CONT}{{3}}"
    "|\ufffd"
)


def find_damaged(text: str) -> list[str]:
    """Damaged sequences of a string, in order; empty if the text is sound."""
    return _DAMAGED.findall(text)


def walk(data: Any, path: str = "") -> Iterator[tuple[str, str]]:
    """(path, string) for every string of a JSON value, keys included."""
    if isinstance(data, str):
        yield path, data
    elif isinstance(data, dict):
        for k, v in data.items():
            yield f"{path}.{k} (key)", k
            yield from walk(v, f"{path}.{k}")
    elif isinstance(data, list):
        for i, v in enumerate(data):
            yield from walk(v, f"{path}[{i}]")


def damaged_fields(data: Any) -> dict[str, list[str]]:
    """path -> damaged sequences, for every damaged string of a JSON value."""
    return {p: hits for p, s in walk(data) if (hits := find_damaged(s))}
