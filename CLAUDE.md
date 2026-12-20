# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A Home Assistant custom integration, domain `openai_assistant`, in `custom_components/openai_assistant/`: one conversation agent that calls the OpenAI Responses API. It keeps Home Assistant's Assist tools but swaps Home Assistant's device context (the "you MUST use GetLiveContext" instruction plus a YAML list of every exposed entity) for a compact device list, and adds a live snapshot of every exposed entity's state right before the user's message. Goal: fewer tool rounds and fewer input tokens for voice. Deployed by copying the folder to `/config/custom_components/openai_assistant/` on the HA host (for example over its Samba share), then restarting HA. Targets HA 2026.12 (schemas use `probatio`, not voluptuous; `async_setup_entry`/`async_unload_entry` return `None`). The README (English) is the user guide; keep it in step when behavior or options change.

## Commands

The venv is Python 3.14 (the code uses 3.14-only syntax such as `except TypeError, ValueError:`). Home Assistant is **not** installed in it.

```powershell
.venv/Scripts/python -m pytest                                 # all tests (no HA, no OpenAI)
.venv/Scripts/python -m pytest tests/test_events.py -k name    # one test
.venv/Scripts/ruff check .                                      # ruff.toml: HA import order, RUF012 off
```

`pytest.ini` sets `asyncio_mode = auto`, so async tests need no marker. To check HA APIs, read the source of the matching `homeassistant` wheel from PyPI (key files: `components/conversation/chat_log.py`, `components/openai_conversation/entity.py`, `components/homeassistant/llm.py`, `components/llm/__init__.py`).

## Architecture

**HA / non-HA split.** Only `__init__.py`, `config_flow.py` and `conversation.py` import Home Assistant. `client.py`, `events.py`, `messages.py`, `context.py`, `prompt.py`, `request.py` and `const.py` must stay HA-free so they can be tested. `tests/conftest.py` registers a stub package named `openai_assistant` pointing at the component folder, so the package `__init__.py` (which imports HA) never runs; tests import `openai_assistant.<module>`. The HA files are thin adapters and have no tests.

**Turn flow (`conversation.py`).** `chat_log.async_provide_llm_data` builds HA's system prompt and sets `chat_log.llm_api` (tools). `_apply_context` rebuilds HA's `homeassistant` platform block exactly (`prompt.ha_context_block` from `DYNAMIC_CONTEXT_PROMPT` and `yaml_util.dump` of `async_get_exposed_entities(..., include_state=False)`) and replaces it in `chat_log.content[0]` with our policy, `prompt.VOICE_RULES` (questions are not commands, unclear commands are not guessed, parallel tool calls) and `context.static_context`; other platforms' prompt parts stay. HA keeps the system prompt between turns of a conversation, so on later turns the swapped prompt is found and left alone; if neither is found (HA changed its layout) the prompt goes as HA wrote it, with one warning. The snapshot (`context.live_snapshot`, with weekday, date and time) goes as a developer message right before the last user message, and the "reply in <language>" line (`prompt.language_note`, when the `reply_language` option is set) as one right after it (`messages.with_turn_context`); both are in the request only, never in the chat log, so earlier turns stay byte-identical for OpenAI's prompt cache. The language line must come after the user message: `gpt-6-luna` drifts to the user's language, and the same reminder placed before the message did not help. `_async_run` loops up to `MAX_TOOL_ITERATIONS`: build the body (`request.build_payload`; on gpt-5.6/gpt-6 the first item, the system prompt, carries `prompt_cache_breakpoint`, because without it OpenAI caches only whole requests and new conversations always missed; measured 0 → ~5-6k cached tokens; `_async_request` drops the breakpoint for the rest of the run if OpenAI answers 400 about it), stream it (`client.stream_response`), turn events into pieces (`events.transform`), and hand them to `chat_log.async_add_delta_content_stream` as HA deltas. HA starts a tool as soon as its `tool_calls` delta arrives, but yields the result only at the next message or the end of the stream, i.e. after OpenAI closes the response.

**Client (`client.py`).** Raw HTTP over HA's aiohttp session, no `openai` package (no version clash with HA's pin). SSE parsing in `iter_sse` with a per-line read timeout. `classify_http_error` maps responses to `OpenAIError` subclasses with a `code`; a retryable error (5xx, network) before the first event is retried once. A 401 keeps none of OpenAI's message (it quotes part of the key); other messages go through `redact`.

**Events (`events.py`).** Every output item added starts a new HA assistant message (`NewMessage`); function call arguments are collected per item id and emitted as `ToolCall` on `function_call_arguments.done`; reasoning items are kept only with `encrypted_content` (requested via `include` when reasoning effort is not `none`); `Finished` carries usage (with cached tokens) and timings, which `conversation.py` writes to the conversation trace as `stats`.

**Secrets.** The API key goes only into the Authorization header. It must never appear in logs, URLs or exception messages; tests assert this with a sentinel key (`tests/fake_openai.KEY`).

## Tests

`tests/fake_openai.py` is a local aiohttp server for `/v1/models` and `/v1/responses`: scripted SSE replies or HTTP errors, recorded requests, delays, hangs and dropped connections. Helpers build text, tool call and completed events.

## Other

- Icons: `brand/icon.png` (256 px) and `brand/icon@2x.png` (512 px), drawn by `tools/make_icon.py` (needs Pillow, e.g. `../AzureSpeech/.venv/Scripts/python tools/make_icon.py`): a white house with sound bars on a violet rounded square, with the OpenAI glyph (`tools/icon_source.png`) only as a small badge in the corner, so the icon does not pass for OpenAI's own. One icon serves both themes (HA falls back from `dark_icon.png` to `icon.png`). HA 2026.12 serves `brand/` images of custom integrations itself.
- User-visible strings live in `strings.json` with `translations/en.json` and `translations/hr.json`; keep all three in sync.
- Published at https://github.com/dankocrnkovic/OpenAIAssistant and installed through HACS (`hacs.json`, releases only, needs HA 2026.12). `.github/workflows/validate.yml` runs tests, ruff (versions pinned in `requirements_test.txt`), hassfest and the HACS action on pushes to `main`, pull requests and weekly; `release.yml` runs on a `v*` tag, reuses validate.yml without the HACS job (`skip_hacs: true`), requires the tag to equal `version` in `manifest.json`, and publishes `openai_assistant.zip` (the integration folder's contents) as a GitHub release. Same setup as `../AzureSpeech`.
- The companion speech integration is in `../AzureSpeech` (domain `azure_speech`, STT/TTS); this repo follows its conventions.
