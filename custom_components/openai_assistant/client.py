"""Minimal client for the OpenAI Responses API, streamed over aiohttp.

Docs: https://platform.openai.com/docs/api-reference/responses
The API key is only ever put in the Authorization header; it is never
logged, never part of a URL and never part of an exception message. OpenAI
quotes part of a rejected key in its 401 message, so error texts from the
API are redacted before they are kept.
"""

import asyncio
from collections.abc import AsyncIterator
import json
import logging
import re
from typing import Any

import aiohttp

from .const import (
    API_BASE,
    CONNECT_TIMEOUT_SECONDS,
    FIRST_BYTE_TIMEOUT_SECONDS,
    READ_TIMEOUT_SECONDS,
)

_LOGGER = logging.getLogger(__name__)

_KEY_PATTERN = re.compile(r"sk-[A-Za-z0-9_\-*.]+")
_MAX_MESSAGE = 300


class OpenAIError(Exception):
    """Base error. ``code`` is a short machine-readable reason."""

    code = "unknown"
    retryable = False

    def __init__(self, message: str, *, status: int | None = None) -> None:
        """Initialize the error."""
        super().__init__(message)
        self.status = status


class AuthError(OpenAIError):
    """The key was rejected."""

    code = "auth"


class QuotaError(OpenAIError):
    """The account has no credit left."""

    code = "quota"


class RateLimitError(OpenAIError):
    """Too many requests or tokens per minute."""

    code = "rate_limited"


class BadRequestError(OpenAIError):
    """OpenAI refused the request itself (unknown model, bad parameter)."""

    code = "bad_request"


class ServerError(OpenAIError):
    """OpenAI answered with a 5xx."""

    code = "server"
    retryable = True


class NetworkError(OpenAIError):
    """No connection, or the connection broke."""

    code = "network"
    retryable = True


class TimeoutError_(NetworkError):
    """OpenAI did not answer in time."""

    code = "timeout"


class ResponseError(OpenAIError):
    """The streamed response ended with an error, a failure or incomplete."""

    code = "response"


def redact(text: str, api_key: str | None = None) -> str:
    """Remove anything that looks like an API key, and shorten."""
    if api_key:
        text = text.replace(api_key, "***")
    text = _KEY_PATTERN.sub("sk-***", text)
    if len(text) > _MAX_MESSAGE:
        text = text[:_MAX_MESSAGE] + "..."
    return text


def _error_details(body: str) -> tuple[str, str, str]:
    """Return (type, code, message) from an OpenAI error body."""
    try:
        error = json.loads(body).get("error") or {}
    except (ValueError, AttributeError):
        return "", "", body
    if not isinstance(error, dict):
        return "", "", body
    return (
        str(error.get("type") or ""),
        str(error.get("code") or ""),
        str(error.get("message") or ""),
    )


def classify_http_error(status: int, body: str, api_key: str | None = None) -> OpenAIError:
    """Map an HTTP error response to an error class."""
    err_type, err_code, message = _error_details(body)
    if status == 401:
        # The message quotes part of the key: keep none of it.
        return AuthError("OpenAI rejected the API key", status=status)
    safe = redact(message, api_key) or f"HTTP {status}"
    if status == 429:
        if "insufficient_quota" in (err_type, err_code):
            return QuotaError(f"Insufficient quota: {safe}", status=status)
        return RateLimitError(f"Rate limited: {safe}", status=status)
    if status == 403:
        return AuthError(f"Access denied: {safe}", status=status)
    if status >= 500:
        return ServerError(f"Server error {status}: {safe}", status=status)
    return BadRequestError(f"Request refused ({status}): {safe}", status=status)


async def iter_sse(content: aiohttp.StreamReader) -> AsyncIterator[dict[str, Any]]:
    """Yield the JSON payload of each server-sent event.

    Waits at most READ_TIMEOUT_SECONDS for each line.
    """
    data_lines: list[str] = []
    while True:
        try:
            async with asyncio.timeout(READ_TIMEOUT_SECONDS):
                raw = await content.readline()
        except TimeoutError as err:
            raise TimeoutError_("OpenAI stopped sending events") from err
        if not raw:
            break
        line = raw.decode("utf-8").rstrip("\r\n")
        if line:
            if line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
            # "event:", "id:" and comments carry nothing the payload lacks.
            continue
        if not data_lines:
            continue
        data = "\n".join(data_lines)
        data_lines = []
        if data == "[DONE]":
            break
        try:
            event = json.loads(data)
        except ValueError:
            _LOGGER.debug("Skipping an event that is not JSON")
            continue
        if isinstance(event, dict):
            yield event
    if data_lines:
        try:
            event = json.loads("\n".join(data_lines))
        except ValueError:
            return
        if isinstance(event, dict):
            yield event


class OpenAIClient:
    """Calls the Responses API with one API key."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        api_key: str,
        base_url: str = API_BASE,
    ) -> None:
        """Initialize the client."""
        self._session = session
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }

    async def validate(self) -> None:
        """Check the key by listing the models."""
        timeout = aiohttp.ClientTimeout(
            total=CONNECT_TIMEOUT_SECONDS, sock_connect=CONNECT_TIMEOUT_SECONDS
        )
        try:
            async with self._session.get(
                f"{self._base_url}/models", headers=self._headers(), timeout=timeout
            ) as resp:
                if resp.status >= 400:
                    raise classify_http_error(
                        resp.status, await resp.text(), self._api_key
                    )
                await resp.read()
        except OpenAIError:
            raise
        except TimeoutError as err:
            raise TimeoutError_("OpenAI did not answer in time") from err
        except aiohttp.ClientError as err:
            raise NetworkError(
                f"Cannot reach OpenAI: {type(err).__name__}"
            ) from err

    async def stream_response(
        self, payload: dict[str, Any]
    ) -> AsyncIterator[dict[str, Any]]:
        """POST a streaming response request and yield its events.

        A connection or server error before the first event is retried once.
        """
        body = json.dumps({**payload, "stream": True})
        attempt = 0
        while True:
            attempt += 1
            started = False
            try:
                async for event in self._stream_once(body):
                    started = True
                    yield event
                return
            except OpenAIError as err:
                if started or not err.retryable or attempt > 1:
                    raise
                _LOGGER.debug("Retrying after %s before the first event", err.code)

    async def _stream_once(self, body: str) -> AsyncIterator[dict[str, Any]]:
        timeout = aiohttp.ClientTimeout(
            total=None,
            sock_connect=CONNECT_TIMEOUT_SECONDS,
        )
        try:
            async with asyncio.timeout(FIRST_BYTE_TIMEOUT_SECONDS):
                resp = await self._session.post(
                    f"{self._base_url}/responses",
                    data=body,
                    headers=self._headers(),
                    timeout=timeout,
                )
        except TimeoutError as err:
            raise TimeoutError_("OpenAI did not answer in time") from err
        except aiohttp.ClientError as err:
            raise NetworkError(f"Cannot reach OpenAI: {type(err).__name__}") from err

        try:
            if resp.status >= 400:
                raise classify_http_error(resp.status, await resp.text(), self._api_key)
            try:
                async for event in iter_sse(resp.content):
                    yield event
            except aiohttp.ClientError as err:
                raise NetworkError(
                    f"Connection to OpenAI broke: {type(err).__name__}"
                ) from err
        finally:
            resp.release()
