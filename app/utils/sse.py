# app/utils/sse.py
"""Server-Sent Events text framing (pure functions)."""
from typing import Optional

_BANNED = ("\r", "\n")


def format_event(event: str, data: str, event_id: Optional[int] = None) -> str:
    """One SSE message. ``data`` may contain newlines: each line becomes a ``data:`` line."""
    if any(char in event for char in _BANNED):
        raise ValueError("event name cannot contain line breaks")
    lines = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event}")
    for line in data.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        lines.append(f"data: {line}")
    return "\n".join(lines) + "\n\n"


def format_comment(text: str = "ping") -> str:
    """A comment line: ignored by the browser, keeps proxies from closing an idle stream."""
    return f": {text.replace(chr(10), ' ').replace(chr(13), ' ')}\n\n"


def format_retry(milliseconds: int) -> str:
    return f"retry: {int(milliseconds)}\n\n"