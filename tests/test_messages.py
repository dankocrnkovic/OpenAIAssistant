"""Tests for turning chat log content into input items."""

import json
from types import SimpleNamespace as NS

from openai_assistant.messages import convert, with_turn_context


def system(text):
    return NS(role="system", content=text)


def user(text):
    return NS(role="user", content=text)


def assistant(text=None, tool_calls=None, native=None):
    return NS(role="assistant", content=text, tool_calls=tool_calls, native=native)


def call(call_id, name, args, external=False):
    return NS(id=call_id, tool_name=name, tool_args=args, external=external)


def result(call_id, data, error=False):
    return NS(
        role="tool_result",
        content=None,
        tool_call_id=call_id,
        tool_name="x",
        result=NS(data=data, error=error),
    )


def test_roles_and_tool_round_trip():
    items = convert(
        [
            system("rules"),
            user("upali lampu"),
            assistant(tool_calls=[call("c1", "HassTurnOn", {"name": "Lamp"})]),
            result("c1", {"success": True}),
            assistant("Done."),
        ]
    )
    assert items[0] == {"type": "message", "role": "developer", "content": "rules"}
    assert items[1] == {"type": "message", "role": "user", "content": "upali lampu"}
    assert items[2] == {
        "type": "function_call",
        "call_id": "c1",
        "name": "HassTurnOn",
        "arguments": json.dumps({"name": "Lamp"}),
    }
    assert items[3]["type"] == "function_call_output"
    assert json.loads(items[3]["output"]) == {"data": {"success": True}, "error": False}
    assert items[4] == {"type": "message", "role": "assistant", "content": "Done."}


def test_external_calls_are_skipped():
    items = convert([assistant(tool_calls=[call("w1", "web_search_call", {}, external=True)])])
    assert items == []


def test_reasoning_goes_before_what_follows():
    native = {"type": "reasoning", "id": "r1", "summary": [], "encrypted_content": "e"}
    items = convert([assistant("Hi", native=native)])
    assert items[0] is native
    assert items[1]["role"] == "assistant"


def test_foreign_native_objects_are_ignored():
    items = convert([assistant("Hi", native=object())])
    assert items == [{"type": "message", "role": "assistant", "content": "Hi"}]


def test_turn_context_wraps_the_last_user_message():
    items = convert([system("s"), user("one"), assistant("a"), user("two")])
    out = with_turn_context(items, "STATE", "LANG")
    assert [i.get("content") for i in out] == ["s", "one", "a", "STATE", "two", "LANG"]
    assert out[3]["role"] == "developer"
    assert out[5]["role"] == "developer"
    # The original list is untouched, so earlier turns stay as they were.
    assert len(items) == 4


def test_turn_context_keeps_what_follows_the_user_message():
    items = convert([user("one"), assistant(tool_calls=[call("c1", "X", {})])])
    out = with_turn_context(items, None, "LANG")
    assert [i.get("content") or i.get("type") for i in out] == ["one", "LANG", "function_call"]


def test_nothing_to_add_changes_nothing():
    items = convert([user("x")])
    assert with_turn_context(items, None, None) is items
