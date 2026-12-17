"""Tests for swapping the context block and building the request body."""

from openai_assistant.prompt import (
    VOICE_RULES,
    ha_context_block,
    language_note,
    our_context_block,
    swap_block,
)
from openai_assistant.request import build_payload, prefix_fingerprint

DYNAMIC = "You MUST use the provided tool to retrieve live context.\n"
YAML = "- names: Lamp\n  domain: light\n"


def _system(block: str) -> str:
    return f"Be nice.\n{block}\nWhen controlling Home Assistant always call the intent tools.\nYou are in area Living room."


def test_block_is_swapped_and_the_rest_kept():
    old = ha_context_block(DYNAMIC, YAML)
    new = our_context_block("POLICY", "COMPACT")
    out = swap_block(_system(old), old, new)
    assert out == _system(f"POLICY\n{VOICE_RULES}\nCOMPACT")
    assert "MUST" not in out


def test_voice_rules_cover_questions_unclear_commands_and_parallel_tools():
    assert "treba li" in VOICE_RULES
    assert "did not catch it" in VOICE_RULES
    assert "same step" in VOICE_RULES


def test_already_swapped_prompt_is_left_alone():
    new = our_context_block("POLICY", "COMPACT")
    prompt = _system(new)
    assert swap_block(prompt, ha_context_block(DYNAMIC, YAML), new) == prompt


def test_unknown_layout_gives_none():
    assert swap_block("something else", "old", "new") is None


def _payload(options, **kwargs):
    return build_payload(options, [{"type": "message"}], [], cache_key="entry", **kwargs)


def test_gpt6_without_reasoning():
    body = _payload({"chat_model": "gpt-6-luna", "reasoning_effort": "none"})
    assert body["reasoning"] == {"effort": "none"}
    assert "include" not in body
    assert body["text"] == {"verbosity": "low"}
    assert body["temperature"] == 0.65
    assert body["prompt_cache_options"] == {"ttl": "30m"}
    assert body["prompt_cache_key"] == "entry"
    assert "tools" not in body
    assert "stream" not in body


def test_gpt6_with_reasoning_drops_sampling_and_asks_for_encrypted_reasoning():
    body = _payload({"chat_model": "gpt-6-luna", "reasoning_effort": "low"})
    assert "temperature" not in body
    assert "top_p" not in body
    assert body["include"] == ["reasoning.encrypted_content"]


def test_older_models():
    body = _payload({"chat_model": "gpt-4.1"})
    assert "reasoning" not in body
    assert "text" not in body
    assert body["prompt_cache_retention"] == "24h"
    assert body["temperature"] == 0.65
    small = _payload({"chat_model": "gpt-4o-mini"})
    assert "prompt_cache_retention" not in small
    assert "prompt_cache_options" not in small


def test_tools_and_safety_identifier():
    body = build_payload({}, [], [{"type": "function", "name": "x"}], cache_key="k", safety_identifier="conv")
    assert body["tools"] == [{"type": "function", "name": "x"}]
    assert body["safety_identifier"] == "conv"
    assert body["max_output_tokens"] == 500
    assert body["store"] is False


def test_language_note():
    assert language_note(None) is None
    assert language_note("  ") is None
    assert language_note(" English ").startswith("Reply in English, whatever language the user speaks.")


def test_prefix_fingerprint_ignores_what_follows_the_first_item():
    tools = [{"type": "function", "name": "x"}]
    a = build_payload({}, [{"role": "developer", "content": "S"}, {"role": "user", "content": "one"}], tools, cache_key="k")
    b = build_payload({}, [{"role": "developer", "content": "S"}, {"role": "user", "content": "two"}], tools, cache_key="k")
    c = build_payload({}, [{"role": "developer", "content": "T"}], tools, cache_key="k")
    assert prefix_fingerprint(a) == prefix_fingerprint(b)
    assert prefix_fingerprint(a) != prefix_fingerprint(c)
    assert "(1)" in prefix_fingerprint(a)


def test_cache_breakpoint_marks_the_system_prompt_on_new_models():
    items = [
        {"type": "message", "role": "developer", "content": "SYSTEM"},
        {"type": "message", "role": "user", "content": "hi"},
    ]
    body = build_payload({"chat_model": "gpt-6-luna"}, items, [], cache_key="k", cache_breakpoint=True)
    first = body["input"][0]
    assert first["role"] == "developer"
    assert first["content"] == [
        {"type": "input_text", "text": "SYSTEM", "prompt_cache_breakpoint": {"mode": "explicit"}}
    ]
    assert body["input"][1] == items[1]
    # The caller's list is not changed: it is reused for every tool round.
    assert items[0]["content"] == "SYSTEM"


def test_no_cache_breakpoint_on_older_models_or_when_off():
    items = [{"type": "message", "role": "developer", "content": "SYSTEM"}]
    assert build_payload({"chat_model": "gpt-4.1"}, items, [], cache_key="k", cache_breakpoint=True)["input"] == items
    assert build_payload({"chat_model": "gpt-6-luna"}, items, [], cache_key="k")["input"] == items
