"""The conversation agent: Home Assistant's tools, our own context."""

import logging
from collections.abc import AsyncIterator, Callable
from typing import Any, Literal, override

import probatio
from homeassistant.components import conversation
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import llm
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.json import json_dumps
from homeassistant.util import dt as dt_util
from homeassistant.util import yaml as yaml_util

from . import OpenAIAssistantConfigEntry, entry_setting, entry_settings
from .client import AuthError, BadRequestError, OpenAIError
from .const import (
    CONF_CHAT_MODEL,
    CONF_COMPACT_CONTEXT,
    CONF_LIVE_STATE,
    CONF_LLM_HASS_API,
    CONF_PROMPT,
    CONF_REPLY_LANGUAGE,
    DEFAULT_CHAT_MODEL,
    DEFAULT_COMPACT_CONTEXT,
    DEFAULT_LIVE_STATE,
    DOMAIN,
    MAX_TOOL_ITERATIONS,
)
from .context import live_snapshot, static_context
from .events import Finished, NewMessage, Reasoning, TextDelta, ToolCall, transform
from .messages import convert, with_turn_context
from .prompt import (
    LIVE_STATE_POLICY,
    STATIC_HEADING,
    ha_context_block,
    language_note,
    our_context_block,
    swap_block,
)
from .request import build_payload, prefix_fingerprint

try:  # Home Assistant's own context block; its layout can change.
    from homeassistant.components.homeassistant.llm import (
        DYNAMIC_CONTEXT_PROMPT,
        async_get_exposed_entities,
    )
except ImportError:  # pragma: no cover - depends on the HA version
    DYNAMIC_CONTEXT_PROMPT = None
    async_get_exposed_entities = None

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0

_UNSUPPORTED_SCHEMA_KEYS = {"oneOf", "anyOf", "allOf", "enum", "not"}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OpenAIAssistantConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the conversation entity."""
    async_add_entities([OpenAIAssistantConversationEntity(entry)])


def _format_tool(
    tool: llm.Tool, custom_serializer: Callable[[Any], Any] | None
) -> dict[str, Any]:
    """Describe a Home Assistant tool as a Responses API function."""
    schema = probatio.to_openapi(
        tool.parameters, custom_serializer=custom_serializer, openapi_version="3.1.0"
    )
    if _UNSUPPORTED_SCHEMA_KEYS.intersection(schema):
        schema = {k: v for k, v in schema.items() if k not in _UNSUPPORTED_SCHEMA_KEYS}
    return {
        "type": "function",
        "name": tool.name,
        "description": tool.description,
        "parameters": schema,
        "strict": False,
    }


class OpenAIAssistantConversationEntity(
    conversation.ConversationEntity,
    conversation.AbstractConversationAgent,
):
    """OpenAI conversation agent with a compact context and live state."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_supports_streaming = True

    def __init__(self, entry: OpenAIAssistantConfigEntry) -> None:
        """Initialize the agent."""
        self.entry = entry
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = dr.DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="OpenAI",
            model=str(entry_setting(entry, CONF_CHAT_MODEL, DEFAULT_CHAT_MODEL)),
            entry_type=dr.DeviceEntryType.SERVICE,
        )
        if entry_setting(entry, CONF_LLM_HASS_API):
            self._attr_supported_features = (
                conversation.ConversationEntityFeature.CONTROL
            )
        self._warned_block_missing = False
        # Cleared if OpenAI refuses prompt_cache_breakpoint.
        self._cache_breakpoint = True

    @property
    @override
    def supported_languages(self) -> list[str] | Literal["*"]:
        """Return a list of supported languages."""
        return MATCH_ALL

    @override
    async def async_added_to_hass(self) -> None:
        """Register as an agent."""
        await super().async_added_to_hass()
        conversation.async_set_agent(self.hass, self.entry, self)

    @override
    async def async_will_remove_from_hass(self) -> None:
        """Unregister as an agent."""
        conversation.async_unset_agent(self.hass, self.entry)
        await super().async_will_remove_from_hass()

    @override
    async def _async_handle_message(
        self,
        user_input: conversation.ConversationInput,
        chat_log: conversation.ChatLog,
    ) -> conversation.ConversationResult:
        """Answer one message."""
        settings = entry_settings(self.entry)
        llm_context = user_input.as_llm_context(DOMAIN)
        try:
            await chat_log.async_provide_llm_data(
                llm_context,
                settings.get(CONF_LLM_HASS_API) or None,
                settings.get(CONF_PROMPT),
                user_input.extra_system_prompt,
            )
        except conversation.ConverseError as err:
            return err.as_conversation_result()

        snapshot = None
        if chat_log.llm_api is not None:
            snapshot = self._apply_context(chat_log, llm_context.assistant, settings)

        await self._async_run(
            chat_log, settings, snapshot, language_note(settings.get(CONF_REPLY_LANGUAGE))
        )
        return conversation.async_get_result_from_chat_log(user_input, chat_log)

    def _apply_context(
        self,
        chat_log: conversation.ChatLog,
        assistant: str,
        settings: dict[str, Any],
    ) -> str | None:
        """Swap in the compact context; return the live snapshot, if wanted."""
        live = bool(settings.get(CONF_LIVE_STATE, DEFAULT_LIVE_STATE))
        compact = bool(settings.get(CONF_COMPACT_CONTEXT, DEFAULT_COMPACT_CONTEXT))
        if not (live or compact) or async_get_exposed_entities is None:
            return None

        entities = list(
            async_get_exposed_entities(self.hass, assistant, include_state=False).values()
        )
        if not entities:
            return None

        entities_yaml = yaml_util.dump(entities)
        old = ha_context_block(DYNAMIC_CONTEXT_PROMPT, entities_yaml)
        new = our_context_block(
            LIVE_STATE_POLICY if live else DYNAMIC_CONTEXT_PROMPT,
            static_context(entities)
            if compact
            else f"{STATIC_HEADING}\n{entities_yaml}",
        )
        system = chat_log.content[0]
        swapped = swap_block(system.content, old, new)
        if swapped is None:
            if not self._warned_block_missing:
                _LOGGER.warning(
                    "Home Assistant's device context was not found in the prompt;"
                    " it is sent as Home Assistant wrote it"
                )
                self._warned_block_missing = True
        elif swapped != system.content:
            chat_log.content[0] = conversation.SystemContent(content=swapped)

        if not live:
            return None
        states = async_get_exposed_entities(self.hass, assistant, include_state=True)
        # Date and weekday too, so "what day is it" needs no tool round.
        now = dt_util.now().strftime("%A %Y-%m-%d, %H:%M:%S")
        return live_snapshot(states.values(), now) or None

    async def _async_run(
        self,
        chat_log: conversation.ChatLog,
        settings: dict[str, Any],
        snapshot: str | None,
        language: str | None,
    ) -> None:
        """Call the model until it stops asking for tools."""
        client = self.entry.runtime_data.client
        tools = (
            [
                _format_tool(tool, chat_log.llm_api.custom_serializer)
                for tool in chat_log.llm_api.tools
            ]
            if chat_log.llm_api
            else []
        )
        items = with_turn_context(convert(chat_log.content, json_dumps), snapshot, language)

        for _iteration in range(MAX_TOOL_ITERATIONS):
            try:
                new_content = await self._async_request(
                    chat_log, client, settings, items, tools, log_prefix=_iteration == 0
                )
            except AuthError as err:
                self.entry.async_start_reauth(self.hass)
                raise HomeAssistantError("OpenAI rejected the API key") from err
            except OpenAIError as err:
                _LOGGER.error("OpenAI request failed (%s): %s", err.code, err)
                raise HomeAssistantError(f"Error talking to OpenAI: {err.code}") from err

            items.extend(convert(new_content, json_dumps))
            if not chat_log.unresponded_tool_results:
                break

    async def _async_request(
        self,
        chat_log: conversation.ChatLog,
        client: Any,
        settings: dict[str, Any],
        items: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        log_prefix: bool,
    ) -> list[conversation.AssistantContent | conversation.ToolResultContent]:
        """One model call, streamed into the chat log."""
        while True:
            payload = build_payload(
                settings,
                items,
                tools,
                cache_key=self.entry.entry_id,
                cache_breakpoint=self._cache_breakpoint,
            )
            if log_prefix and _LOGGER.isEnabledFor(logging.DEBUG):
                _LOGGER.debug("Request prefix: %s", prefix_fingerprint(payload))
            try:
                return [
                    content
                    async for content in chat_log.async_add_delta_content_stream(
                        self.entity_id,
                        self._deltas(chat_log, client.stream_response(payload)),
                    )
                ]
            except BadRequestError as err:
                # Refused before any output, so the chat log is untouched.
                if not self._cache_breakpoint or "breakpoint" not in str(err):
                    raise
                _LOGGER.warning(
                    "OpenAI refused the prompt cache breakpoint; continuing without it"
                )
                self._cache_breakpoint = False

    async def _deltas(
        self,
        chat_log: conversation.ChatLog,
        events: AsyncIterator[dict[str, Any]],
    ) -> AsyncIterator[
        conversation.AssistantContentDeltaDict | conversation.ToolResultContentDeltaDict
    ]:
        """Hand the response to the chat log piece by piece."""
        async for piece in transform(events):
            if isinstance(piece, NewMessage):
                yield {"role": "assistant"}
            elif isinstance(piece, TextDelta):
                yield {"content": piece.text}
            elif isinstance(piece, ToolCall):
                yield {
                    "tool_calls": [
                        llm.ToolInput(
                            id=piece.call_id,
                            tool_name=piece.name,
                            tool_args=piece.arguments,
                        )
                    ]
                }
            elif isinstance(piece, Reasoning):
                yield {"native": piece.item}
            elif isinstance(piece, Finished):
                # Times in ms. Token counts as "input"/"cached"/"output":
                # HA's log viewer masks values of keys that contain "token".
                stats: dict[str, Any] = {f"{k}_ms": v for k, v in piece.timing.items()}
                if piece.usage is not None:
                    stats.update(
                        input=piece.usage.input_tokens,
                        cached=piece.usage.cached_tokens,
                        output=piece.usage.output_tokens,
                    )
                chat_log.async_trace({"stats": stats})
                _LOGGER.debug("OpenAI response: %s", stats)
