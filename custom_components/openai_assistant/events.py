"""Turn the events of a streamed OpenAI response into neutral pieces.

The pieces map one to one onto Home Assistant's chat log deltas (see
conversation.py): a new assistant message, a piece of text, a tool call,
a reasoning item to send back next time, and the end of the response.
Home Assistant runs a tool as soon as its call arrives.
"""

import json
import time
from collections.abc import AsyncIterable, AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any

from .client import ResponseError, redact


@dataclass(frozen=True, slots=True)
class NewMessage:
    """The next output item starts: HA begins a new assistant message."""


@dataclass(frozen=True, slots=True)
class TextDelta:
    """A piece of the reply text."""

    text: str


@dataclass(frozen=True, slots=True)
class ToolCall:
    """The model asks for a function call; arguments are complete."""

    call_id: str
    name: str
    arguments: dict[str, Any]
    at_ms: int


@dataclass(frozen=True, slots=True)
class Reasoning:
    """A reasoning item to pass back on the next request."""

    item: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Usage:
    """Token counts of one response."""

    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True, slots=True)
class Finished:
    """The response completed."""

    usage: Usage | None
    timing: dict[str, int] = field(default_factory=dict)


type Piece = NewMessage | TextDelta | ToolCall | Reasoning | Finished


def parse_usage(usage: Any) -> Usage | None:
    """Read the token counts of a response, if any."""
    if not isinstance(usage, dict):
        return None
    details = usage.get("input_tokens_details") or {}
    return Usage(
        input_tokens=int(usage.get("input_tokens") or 0),
        cached_tokens=int(details.get("cached_tokens") or 0)
        if isinstance(details, dict)
        else 0,
        output_tokens=int(usage.get("output_tokens") or 0),
    )


def _incomplete_reason(response: dict[str, Any]) -> str:
    details = response.get("incomplete_details") or {}
    reason = str(details.get("reason") or "unknown reason")
    return {
        "max_output_tokens": "max output tokens reached",
        "content_filter": "content filter triggered",
    }.get(reason, reason)


def _error_text(error: Any, fallback: str = "unknown error") -> str:
    """The redacted message of an error object, with its code or type."""
    if not isinstance(error, dict):
        return fallback
    message = str(error.get("message") or fallback)
    if code := error.get("code") or error.get("type"):
        message = f"{message} [{code}]"
    return redact(message)


def _ends_with_empty_message(response: dict[str, Any]) -> bool:
    """The model answered with an explicitly empty text (a silent reply)."""
    output = response.get("output") or []
    if not output or not isinstance(last := output[-1], dict):
        return False
    if last.get("type") != "message" or last.get("status") != "completed":
        return False
    parts = last.get("content") or []
    return bool(parts) and all(
        part.get("type") == "output_text" and part.get("text") == "" for part in parts
    )


async def transform(
    events: AsyncIterable[dict[str, Any]],
    clock: Callable[[], float] = time.monotonic,
) -> AsyncIterator[Piece]:
    """Yield the pieces of one streamed response.

    Raises ResponseError when the response fails or stops incomplete.
    """
    start = clock()

    def elapsed_ms() -> int:
        return int((clock() - start) * 1000)

    timing: dict[str, int] = {}
    calls: dict[str, dict[str, str]] = {}

    async for event in events:
        kind = event.get("type")
        timing.setdefault("first_event", elapsed_ms())

        if kind == "response.output_item.added":
            item = event.get("item") or {}
            if item.get("type") == "function_call":
                calls[str(item.get("id"))] = {
                    "call_id": str(item.get("call_id") or item.get("id")),
                    "name": str(item.get("name") or ""),
                    "arguments": str(item.get("arguments") or ""),
                }
            yield NewMessage()

        elif kind == "response.output_text.delta":
            if text := event.get("delta"):
                timing.setdefault("first_text", elapsed_ms())
                yield TextDelta(str(text))

        elif kind == "response.function_call_arguments.delta":
            if (call := calls.get(str(event.get("item_id")))) is not None:
                call["arguments"] += str(event.get("delta") or "")

        elif kind == "response.function_call_arguments.done":
            call = calls.pop(str(event.get("item_id")), None)
            if call is None:
                continue
            raw = event.get("arguments")
            arguments_text = str(raw) if raw is not None else call["arguments"]
            try:
                arguments = json.loads(arguments_text) if arguments_text else {}
            except ValueError:
                arguments = {}
            if not isinstance(arguments, dict):
                arguments = {}
            at = elapsed_ms()
            timing["last_tool_call"] = at
            yield ToolCall(call["call_id"], call["name"], arguments, at)

        elif kind == "response.output_item.done":
            item = event.get("item") or {}
            if item.get("type") == "reasoning" and item.get("encrypted_content"):
                yield Reasoning(
                    {
                        "type": "reasoning",
                        "id": item.get("id"),
                        "summary": [],
                        "encrypted_content": item["encrypted_content"],
                    }
                )

        elif kind == "response.completed":
            response = event.get("response") or {}
            if _ends_with_empty_message(response):
                yield TextDelta("")
            timing["completed"] = elapsed_ms()
            yield Finished(parse_usage(response.get("usage")), timing)
            return

        elif kind == "response.incomplete":
            response = event.get("response") or {}
            raise ResponseError(
                f"OpenAI response incomplete: {_incomplete_reason(response)}"
            )

        elif kind == "response.failed":
            response = event.get("response") or {}
            error = response.get("error") or {}
            message = _error_text(error, "unknown reason")
            raise ResponseError(f"OpenAI response failed: {message}")

        elif kind == "error":
            # The API reference puts code and message on the event itself, but
            # an error event on 2026-12-18 had no top-level message ("unknown
            # error" was all we logged): read a nested "error" object first.
            nested = event.get("error")
            message = _error_text(nested if isinstance(nested, dict) else event)
            raise ResponseError(f"OpenAI response error: {message}")

    raise ResponseError("OpenAI response ended without completing")
