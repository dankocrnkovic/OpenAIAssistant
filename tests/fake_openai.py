"""A local aiohttp server that mimics the parts of the OpenAI API we use.

Each POST /v1/responses takes the next scripted reply: either a list of
events (sent as server-sent events) or an (HTTP status, JSON body) error.
Headers and bodies of all requests are recorded.
"""

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

from aiohttp import web

KEY = "sk-test-SENTINEL-0123456789abcdef"


@dataclass
class Recorded:
    """One request the server received."""

    path: str
    headers: dict[str, str]
    body: dict[str, Any] | None


@dataclass
class FakeOpenAI:
    """Scripted fake of /v1/models and /v1/responses."""

    replies: list[Any] = field(default_factory=list)
    models_status: int = 200
    models_body: dict[str, Any] = field(default_factory=lambda: {"data": []})
    requests: list[Recorded] = field(default_factory=list)
    # Seconds to sleep before each event, and before the headers.
    event_delay: float = 0.0
    header_delay: float = 0.0
    # Stop sending after this many events and hang (to test read timeouts).
    hang_after: int | None = None
    # Drop the connection after this many events.
    drop_after: int | None = None

    def app(self) -> web.Application:
        """The aiohttp application."""
        app = web.Application()
        app.router.add_get("/v1/models", self._models)
        app.router.add_post("/v1/responses", self._responses)
        return app

    async def _models(self, request: web.Request) -> web.Response:
        self.requests.append(Recorded("/v1/models", dict(request.headers), None))
        return web.json_response(self.models_body, status=self.models_status)

    async def _responses(self, request: web.Request) -> web.StreamResponse:
        body = await request.json()
        self.requests.append(Recorded("/v1/responses", dict(request.headers), body))
        if self.header_delay:
            await asyncio.sleep(self.header_delay)
        reply = self.replies.pop(0) if self.replies else completed_reply("ok")
        if isinstance(reply, tuple):
            status, payload = reply
            return web.json_response(payload, status=status)

        resp = web.StreamResponse(
            status=200, headers={"Content-Type": "text/event-stream"}
        )
        await resp.prepare(request)
        for index, event in enumerate(reply):
            if self.drop_after is not None and index >= self.drop_after:
                request.transport.close()
                return resp
            if self.hang_after is not None and index >= self.hang_after:
                await asyncio.sleep(3600)
            if self.event_delay:
                await asyncio.sleep(self.event_delay)
            data = json.dumps(event)
            await resp.write(f"event: {event['type']}\ndata: {data}\n\n".encode())
        await resp.write_eof()
        return resp


def completed_event(output: list[dict[str, Any]] | None = None, usage: dict[str, Any] | None = None) -> dict[str, Any]:
    """A response.completed event."""
    return {
        "type": "response.completed",
        "response": {
            "status": "completed",
            "output": output or [],
            "usage": usage
            or {
                "input_tokens": 100,
                "input_tokens_details": {"cached_tokens": 80},
                "output_tokens": 5,
            },
        },
    }


def _pieces(text: str) -> list[str]:
    """Split text into word-sized deltas that join back to the text."""
    words = text.split(" ")
    return [word + " " for word in words[:-1]] + [words[-1]]


def text_events(text: str, item_id: str = "msg_1") -> list[dict[str, Any]]:
    """The events of one output message."""
    return [
        {
            "type": "response.output_item.added",
            "item": {"type": "message", "id": item_id, "role": "assistant", "content": []},
        },
        *(
            {"type": "response.output_text.delta", "item_id": item_id, "delta": piece}
            for piece in _pieces(text)
        ),
        {
            "type": "response.output_item.done",
            "item": {"type": "message", "id": item_id, "status": "completed"},
        },
    ]


def tool_events(
    name: str, arguments: dict[str, Any], call_id: str = "call_1", item_id: str = "fc_1"
) -> list[dict[str, Any]]:
    """The events of one function call, arguments streamed in two pieces."""
    raw = json.dumps(arguments)
    half = len(raw) // 2
    return [
        {
            "type": "response.output_item.added",
            "item": {
                "type": "function_call",
                "id": item_id,
                "call_id": call_id,
                "name": name,
                "arguments": "",
            },
        },
        {"type": "response.function_call_arguments.delta", "item_id": item_id, "delta": raw[:half]},
        {"type": "response.function_call_arguments.delta", "item_id": item_id, "delta": raw[half:]},
        {"type": "response.function_call_arguments.done", "item_id": item_id, "arguments": raw},
        {
            "type": "response.output_item.done",
            "item": {"type": "function_call", "id": item_id, "status": "completed"},
        },
    ]


def completed_reply(text: str) -> list[dict[str, Any]]:
    """A whole streamed reply with one text message."""
    return [
        {"type": "response.created", "response": {"status": "in_progress"}},
        *text_events(text),
        completed_event(),
    ]
