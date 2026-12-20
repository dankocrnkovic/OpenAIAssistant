"""Tests for the Responses API client against the fake server."""

import aiohttp
from aiohttp.test_utils import TestServer
import pytest

from openai_assistant import client as client_module
from openai_assistant.client import (
    AuthError,
    BadRequestError,
    OpenAIClient,
    QuotaError,
    RateLimitError,
    ServerError,
    TimeoutError_,
    classify_http_error,
    redact,
)

from fake_openai import KEY, FakeOpenAI, completed_reply


@pytest.fixture
async def fake():
    """The fake server and a client pointed at it."""
    fake = FakeOpenAI()
    server = TestServer(fake.app())
    await server.start_server()
    session = aiohttp.ClientSession()
    fake.client = OpenAIClient(session, KEY, base_url=str(server.make_url("/v1")))
    yield fake
    await session.close()
    await server.close()


async def _collect(client: OpenAIClient, payload: dict) -> list[dict]:
    return [event async for event in client.stream_response(payload)]


async def test_validate_sends_key_only_in_header(fake):
    await fake.client.validate()
    request = fake.requests[0]
    assert request.headers["Authorization"] == f"Bearer {KEY}"
    assert KEY not in request.path


async def test_validate_401_keeps_no_part_of_the_key(fake):
    fake.models_status = 401
    fake.models_body = {
        "error": {
            "message": "Incorrect API key provided: sk-test-****cdef.",
            "type": "invalid_request_error",
            "code": "invalid_api_key",
        }
    }
    with pytest.raises(AuthError) as info:
        await fake.client.validate()
    assert "sk-" not in str(info.value)
    assert "cdef" not in str(info.value)


async def test_stream_yields_events_and_sets_stream(fake):
    fake.replies = [completed_reply("Bok svima")]
    events = await _collect(fake.client, {"model": "m", "input": []})
    assert [e["type"] for e in events][-1] == "response.completed"
    text = "".join(e["delta"] for e in events if e["type"] == "response.output_text.delta")
    assert text == "Bok svima"
    body = fake.requests[0].body
    assert body["stream"] is True
    assert body["model"] == "m"
    assert fake.requests[0].headers["Authorization"] == f"Bearer {KEY}"


async def test_quota_and_rate_limit_are_told_apart(fake):
    fake.replies = [
        (429, {"error": {"type": "insufficient_quota", "message": "No credit"}}),
        (429, {"error": {"type": "requests", "message": "Slow down"}}),
    ]
    with pytest.raises(QuotaError):
        await _collect(fake.client, {})
    with pytest.raises(RateLimitError):
        await _collect(fake.client, {})
    # Neither is retried.
    assert len(fake.requests) == 2


async def test_server_error_before_first_event_is_retried_once(fake):
    fake.replies = [(500, {"error": {"message": "boom"}}), completed_reply("ok")]
    events = await _collect(fake.client, {})
    assert events[-1]["type"] == "response.completed"
    assert len(fake.requests) == 2


async def test_server_error_twice_raises(fake):
    fake.replies = [(503, {"error": {"message": "a"}}), (503, {"error": {"message": "b"}})]
    with pytest.raises(ServerError):
        await _collect(fake.client, {})
    assert len(fake.requests) == 2


async def test_bad_request_message_is_redacted(fake):
    fake.replies = [(400, {"error": {"message": f"Bad thing with {KEY} inside"}})]
    with pytest.raises(BadRequestError) as info:
        await _collect(fake.client, {})
    assert KEY not in str(info.value)
    assert "SENTINEL" not in str(info.value)


async def test_silence_between_events_times_out(fake, monkeypatch):
    monkeypatch.setattr(client_module, "READ_TIMEOUT_SECONDS", 0.2)
    fake.replies = [completed_reply("ok")]
    fake.hang_after = 2
    with pytest.raises(TimeoutError_):
        await _collect(fake.client, {})


def test_classify_401_without_body():
    err = classify_http_error(401, "not json")
    assert isinstance(err, AuthError)


def test_redact_removes_key_patterns():
    assert redact(f"x {KEY} y", KEY) == "x *** y"
    assert "sk-" not in redact("key sk-abc_DEF-123 end").replace("sk-***", "")
