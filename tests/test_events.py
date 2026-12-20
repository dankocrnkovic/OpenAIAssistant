"""Tests for turning streamed events into pieces."""

import pytest

from openai_assistant.client import ResponseError
from openai_assistant.events import (
    Finished,
    NewMessage,
    Reasoning,
    TextDelta,
    ToolCall,
    transform,
)

from fake_openai import KEY, completed_event, text_events, tool_events


async def _aiter(items):
    for item in items:
        yield item


class FakeClock:
    """Advances 10 ms per call."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        value = self.now
        self.now += 0.01
        return value


async def _pieces(events):
    return [piece async for piece in transform(_aiter(events), clock=FakeClock())]


async def test_text_reply():
    pieces = await _pieces([*text_events("Hello there"), completed_event()])
    assert pieces[0] == NewMessage()
    assert "".join(p.text for p in pieces if isinstance(p, TextDelta)) == "Hello there"
    finished = pieces[-1]
    assert isinstance(finished, Finished)
    assert finished.usage.input_tokens == 100
    assert finished.usage.cached_tokens == 80
    assert finished.usage.output_tokens == 5
    assert finished.timing["first_text"] < finished.timing["completed"]


async def test_tool_call_arrives_with_parsed_arguments():
    pieces = await _pieces(
        [*tool_events("HassTurnOn", {"name": "Lamp", "domain": ["light"]}), completed_event()]
    )
    assert pieces[0] == NewMessage()
    call = pieces[1]
    assert isinstance(call, ToolCall)
    assert call.call_id == "call_1"
    assert call.name == "HassTurnOn"
    assert call.arguments == {"name": "Lamp", "domain": ["light"]}
    assert pieces[-1].timing["last_tool_call"] == call.at_ms


async def test_parallel_tool_calls_keep_their_own_arguments():
    first = tool_events("A", {"x": 1}, call_id="c1", item_id="i1")
    second = tool_events("B", {"y": 2}, call_id="c2", item_id="i2")
    # Interleave: both added, then the argument events of each.
    events = [first[0], second[0], *first[1:], *second[1:], completed_event()]
    calls = [p for p in await _pieces(events) if isinstance(p, ToolCall)]
    assert [(c.call_id, c.name, c.arguments) for c in calls] == [
        ("c1", "A", {"x": 1}),
        ("c2", "B", {"y": 2}),
    ]


async def test_arguments_from_deltas_when_done_has_none():
    events = tool_events("A", {"x": 1})
    del events[3]["arguments"]
    calls = [p for p in await _pieces([*events, completed_event()]) if isinstance(p, ToolCall)]
    assert calls[0].arguments == {"x": 1}


async def test_bad_arguments_become_empty():
    events = tool_events("A", {"x": 1})
    events[3]["arguments"] = "{not json"
    calls = [p for p in await _pieces([*events, completed_event()]) if isinstance(p, ToolCall)]
    assert calls[0].arguments == {}


async def test_reasoning_with_encrypted_content_is_kept():
    events = [
        {"type": "response.output_item.added", "item": {"type": "reasoning", "id": "rs_1"}},
        {
            "type": "response.output_item.done",
            "item": {"type": "reasoning", "id": "rs_1", "encrypted_content": "abc", "summary": [{"text": "x"}]},
        },
        completed_event(),
    ]
    pieces = await _pieces(events)
    assert Reasoning(
        {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "abc"}
    ) in pieces


async def test_reasoning_without_encrypted_content_is_dropped():
    events = [
        {"type": "response.output_item.added", "item": {"type": "reasoning", "id": "rs_1"}},
        {"type": "response.output_item.done", "item": {"type": "reasoning", "id": "rs_1"}},
        completed_event(),
    ]
    assert not any(isinstance(p, Reasoning) for p in await _pieces(events))


async def test_explicitly_empty_reply_is_kept():
    output = [
        {
            "type": "message",
            "status": "completed",
            "content": [{"type": "output_text", "text": ""}],
        }
    ]
    pieces = await _pieces([completed_event(output=output)])
    assert TextDelta("") in pieces


async def test_incomplete_raises_with_reason():
    event = {
        "type": "response.incomplete",
        "response": {"incomplete_details": {"reason": "max_output_tokens"}},
    }
    with pytest.raises(ResponseError, match="max output tokens"):
        await _pieces([event])


async def test_failed_and_error_events_are_redacted():
    failed = {"type": "response.failed", "response": {"error": {"message": f"bad {KEY}"}}}
    with pytest.raises(ResponseError) as info:
        await _pieces([failed])
    assert "SENTINEL" not in str(info.value)
    with pytest.raises(ResponseError) as info:
        await _pieces([{"type": "error", "message": f"oops {KEY}"}])
    assert "SENTINEL" not in str(info.value)


async def test_error_event_with_nested_error_keeps_message_and_code():
    event = {
        "type": "error",
        "sequence_number": 2,
        "error": {
            "type": "invalid_request_error",
            "code": "invalid_value",
            "message": f"No tool call found {KEY}",
            "param": "input",
        },
    }
    with pytest.raises(ResponseError) as info:
        await _pieces([event])
    text = str(info.value)
    assert "No tool call found" in text
    assert "[invalid_value]" in text
    assert "SENTINEL" not in text


async def test_error_event_with_top_level_fields_keeps_message_and_code():
    event = {"type": "error", "code": "server_error", "message": "Something went wrong"}
    with pytest.raises(ResponseError, match=r"Something went wrong \[server_error\]"):
        await _pieces([event])


async def test_error_event_without_details_says_unknown():
    with pytest.raises(ResponseError, match="unknown error"):
        await _pieces([{"type": "error"}])


async def test_failed_response_keeps_code():
    failed = {
        "type": "response.failed",
        "response": {"error": {"code": "server_error", "message": "boom"}},
    }
    with pytest.raises(ResponseError, match=r"boom \[server_error\]"):
        await _pieces([failed])


async def test_stream_that_stops_early_raises():
    with pytest.raises(ResponseError, match="without completing"):
        await _pieces(text_events("half"))
