"""Build the body of a Responses API request from the entry's options."""

import hashlib
import json
from collections.abc import Mapping
from typing import Any

from .const import (
    CONF_CHAT_MODEL,
    CONF_MAX_TOKENS,
    CONF_REASONING_EFFORT,
    CONF_SERVICE_TIER,
    CONF_STORE_RESPONSES,
    CONF_TEMPERATURE,
    CONF_TOP_P,
    CONF_VERBOSITY,
    DEFAULT_CHAT_MODEL,
    DEFAULT_MAX_TOKENS,
    DEFAULT_REASONING_EFFORT,
    DEFAULT_SERVICE_TIER,
    DEFAULT_STORE_RESPONSES,
    DEFAULT_TEMPERATURE,
    DEFAULT_TOP_P,
    DEFAULT_VERBOSITY,
    PROMPT_CACHE_TTL,
)

# Models that take reasoning settings, and those that also take verbosity.
_REASONING_PREFIXES = ("o", "gpt-5", "gpt-6")
_VERBOSITY_PREFIXES = ("gpt-5", "gpt-6")
# Models that keep the cache with prompt_cache_options; older ones use
# prompt_cache_retention, and the smallest old ones support neither.
_CACHE_OPTIONS_PREFIXES = ("gpt-5.6", "gpt-6")
_NO_EXTENDED_CACHE_PREFIXES = (
    "gpt-3.5",
    "gpt-4-turbo",
    "gpt-4o",
    "gpt-4.1-mini",
    "gpt-4.1-nano",
    "gpt-5-mini",
    "gpt-5-nano",
)


def build_payload(
    options: Mapping[str, Any],
    input_items: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    *,
    cache_key: str,
    safety_identifier: str | None = None,
    cache_breakpoint: bool = False,
) -> dict[str, Any]:
    """Return the request body (without ``stream``).

    With ``cache_breakpoint`` the first item (the system prompt: instructions,
    device list) is marked as a cache breakpoint on models that support it.
    Without one, OpenAI writes the cache only for the whole request, so a new
    conversation, which shares just that first part, never hits the cache.
    """
    model = str(options.get(CONF_CHAT_MODEL) or DEFAULT_CHAT_MODEL)
    if cache_breakpoint and model.startswith(_CACHE_OPTIONS_PREFIXES):
        input_items = _with_breakpoint_on_first(input_items)
    payload: dict[str, Any] = {
        "model": model,
        "input": input_items,
        "max_output_tokens": int(options.get(CONF_MAX_TOKENS, DEFAULT_MAX_TOKENS)),
        "store": bool(options.get(CONF_STORE_RESPONSES, DEFAULT_STORE_RESPONSES)),
        "service_tier": str(options.get(CONF_SERVICE_TIER, DEFAULT_SERVICE_TIER)),
        "prompt_cache_key": cache_key,
    }
    if safety_identifier:
        payload["safety_identifier"] = safety_identifier

    effort: str | None = None
    if model.startswith(_REASONING_PREFIXES):
        effort = str(options.get(CONF_REASONING_EFFORT, DEFAULT_REASONING_EFFORT))
        payload["reasoning"] = {"effort": effort}
        if effort != "none":
            # Without stored responses, reasoning only carries over between
            # tool rounds as encrypted content.
            payload["include"] = ["reasoning.encrypted_content"]
    if model.startswith(_VERBOSITY_PREFIXES):
        payload["text"] = {
            "verbosity": str(options.get(CONF_VERBOSITY, DEFAULT_VERBOSITY))
        }
    if not model.startswith(_VERBOSITY_PREFIXES) or effort == "none":
        payload["temperature"] = float(options.get(CONF_TEMPERATURE, DEFAULT_TEMPERATURE))
        payload["top_p"] = float(options.get(CONF_TOP_P, DEFAULT_TOP_P))

    if not model.startswith(_NO_EXTENDED_CACHE_PREFIXES):
        if model.startswith(_CACHE_OPTIONS_PREFIXES):
            payload["prompt_cache_options"] = {"ttl": PROMPT_CACHE_TTL}
        else:
            payload["prompt_cache_retention"] = "24h"

    if tools:
        payload["tools"] = tools
    return payload


def _with_breakpoint_on_first(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return the items with the first message's text marked as a breakpoint."""
    if not items:
        return items
    first = items[0]
    content = first.get("content")
    if first.get("type") != "message" or not isinstance(content, str) or not content:
        return items
    marked = {
        **first,
        "content": [
            {
                "type": "input_text",
                "text": content,
                "prompt_cache_breakpoint": {"mode": "explicit"},
            }
        ],
    }
    return [marked, *items[1:]]


def prefix_fingerprint(payload: dict[str, Any]) -> str:
    """Short hashes of the parts OpenAI caches: the tools and the first item.

    Logged once per turn: equal hashes across conversations mean the prefix
    is the same, so a cache miss lies elsewhere.
    """

    def short(value: Any) -> str:
        raw = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8]

    tools = payload.get("tools") or []
    first = (payload.get("input") or [None])[0]
    return f"tools={short(tools)} ({len(tools)}) first_item={short(first)}"
