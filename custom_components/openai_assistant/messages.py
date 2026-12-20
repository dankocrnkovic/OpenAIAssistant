"""Turn Home Assistant chat log content into Responses API input items.

Works on any objects shaped like the chat log content classes (role,
content, tool_calls, tool_call_id, tool_name, result, native), so it is
tested without Home Assistant.
"""

from collections.abc import Callable, Iterable
import json
from typing import Any


def _default_dumps(value: Any) -> str:
    return json.dumps(value, default=str, ensure_ascii=False)


def convert(
    contents: Iterable[Any], dumps: Callable[[Any], str] = _default_dumps
) -> list[dict[str, Any]]:
    """Return the input items for the given chat log content."""
    items: list[dict[str, Any]] = []
    for content in contents:
        role = content.role
        if role == "tool_result":
            result = content.result
            items.append(
                {
                    "type": "function_call_output",
                    "call_id": content.tool_call_id,
                    "output": dumps(
                        {"data": result.data, "error": bool(result.error)}
                    ),
                }
            )
            continue

        # A reasoning item goes before what the model produced after it.
        native = getattr(content, "native", None) if role == "assistant" else None
        if (
            isinstance(native, dict)
            and native.get("type") == "reasoning"
            and native.get("encrypted_content")
        ):
            items.append(native)

        if content.content:
            items.append(
                {
                    "type": "message",
                    "role": "developer" if role == "system" else role,
                    "content": content.content,
                }
            )

        if role != "assistant":
            continue

        for tool_call in getattr(content, "tool_calls", None) or ():
            if getattr(tool_call, "external", False):
                continue
            items.append(
                {
                    "type": "function_call",
                    "call_id": tool_call.id,
                    "name": tool_call.tool_name,
                    "arguments": dumps(tool_call.tool_args),
                }
            )
    return items


def _developer(text: str) -> dict[str, Any]:
    return {"type": "message", "role": "developer", "content": text}


def with_turn_context(
    items: list[dict[str, Any]], before: str | None, after: str | None
) -> list[dict[str, Any]]:
    """Put ``before`` right before and ``after`` right after the last user message.

    Both are part of this request only; the chat log never keeps them, so
    earlier turns stay byte-identical and the cached prefix holds. ``before``
    carries the live state, ``after`` the reply language: what the model reads
    last weighs most, and a reminder placed before the user's message did not
    stop gpt-6-luna from answering in the user's language.
    """
    if not before and not after:
        return items
    for index in range(len(items) - 1, -1, -1):
        item = items[index]
        if item.get("type") == "message" and item.get("role") == "user":
            return [
                *items[:index],
                *([_developer(before)] if before else []),
                item,
                *([_developer(after)] if after else []),
                *items[index + 1 :],
            ]
    return [*items, *(_developer(text) for text in (before, after) if text)]
