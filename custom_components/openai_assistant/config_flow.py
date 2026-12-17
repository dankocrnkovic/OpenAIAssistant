"""Config flow for OpenAI Assistant: API key, options, reauth."""

import logging
from collections.abc import Mapping
from typing import Any, override

import probatio
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import llm
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TemplateSelector,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .client import AuthError, NetworkError, OpenAIClient, OpenAIError, QuotaError
from .const import (
    CONF_API_KEY,
    CONF_CHAT_MODEL,
    CONF_COMPACT_CONTEXT,
    CONF_LIVE_STATE,
    CONF_LLM_HASS_API,
    CONF_MAX_TOKENS,
    CONF_PROMPT,
    CONF_REASONING_EFFORT,
    CONF_REPLY_LANGUAGE,
    CONF_SERVICE_TIER,
    CONF_STORE_RESPONSES,
    CONF_TEMPERATURE,
    CONF_TOP_P,
    CONF_VERBOSITY,
    DEFAULT_CHAT_MODEL,
    DEFAULT_COMPACT_CONTEXT,
    DEFAULT_LIVE_STATE,
    DEFAULT_LLM_HASS_API,
    DEFAULT_MAX_TOKENS,
    DEFAULT_REASONING_EFFORT,
    DEFAULT_REPLY_LANGUAGE,
    DEFAULT_SERVICE_TIER,
    DEFAULT_STORE_RESPONSES,
    DEFAULT_TEMPERATURE,
    DEFAULT_TITLE,
    DEFAULT_TOP_P,
    DEFAULT_VERBOSITY,
    DOMAIN,
    REASONING_EFFORTS,
    SERVICE_TIERS,
    VERBOSITIES,
)

_LOGGER = logging.getLogger(__name__)

KEY_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def default_options() -> dict[str, Any]:
    """Options of a new entry."""
    return {
        CONF_PROMPT: llm.DEFAULT_INSTRUCTIONS_PROMPT,
        CONF_LLM_HASS_API: list(DEFAULT_LLM_HASS_API),
        CONF_CHAT_MODEL: DEFAULT_CHAT_MODEL,
        CONF_MAX_TOKENS: DEFAULT_MAX_TOKENS,
        CONF_TEMPERATURE: DEFAULT_TEMPERATURE,
        CONF_TOP_P: DEFAULT_TOP_P,
        CONF_REASONING_EFFORT: DEFAULT_REASONING_EFFORT,
        CONF_VERBOSITY: DEFAULT_VERBOSITY,
        CONF_SERVICE_TIER: DEFAULT_SERVICE_TIER,
        CONF_STORE_RESPONSES: DEFAULT_STORE_RESPONSES,
        CONF_LIVE_STATE: DEFAULT_LIVE_STATE,
        CONF_COMPACT_CONTEXT: DEFAULT_COMPACT_CONTEXT,
        CONF_REPLY_LANGUAGE: DEFAULT_REPLY_LANGUAGE,
    }


async def _validate(hass: HomeAssistant, api_key: str) -> dict[str, str]:
    """Check the key against OpenAI. Return form errors."""
    client = OpenAIClient(async_get_clientsession(hass), api_key)
    try:
        await client.validate()
    except AuthError:
        return {"base": "invalid_auth"}
    except QuotaError:
        return {"base": "quota_exceeded"}
    except NetworkError:
        return {"base": "cannot_connect"}
    except OpenAIError as err:
        _LOGGER.warning("OpenAI key check failed: %s", err.code)
        return {"base": "cannot_connect"}
    except Exception:
        _LOGGER.exception("Unexpected error while checking the OpenAI key")
        return {"base": "unknown"}
    return {}


class OpenAIAssistantConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up OpenAI Assistant."""

    VERSION = 1

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the API key."""
        errors: dict[str, str] = {}
        if user_input is not None:
            api_key = user_input[CONF_API_KEY].strip()
            self._async_abort_entries_match({CONF_API_KEY: api_key})
            errors = await _validate(self.hass, api_key)
            if not errors:
                return self.async_create_entry(
                    title=DEFAULT_TITLE,
                    data={CONF_API_KEY: api_key},
                    options=default_options(),
                )
        return self.async_show_form(
            step_id="user",
            data_schema=probatio.Schema({probatio.Required(CONF_API_KEY): KEY_SELECTOR}),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """OpenAI rejected the key."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new key."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            api_key = user_input[CONF_API_KEY].strip()
            errors = await _validate(self.hass, api_key)
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_API_KEY: api_key}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=probatio.Schema({probatio.Required(CONF_API_KEY): KEY_SELECTOR}),
            errors=errors,
        )

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: ConfigEntry) -> "OpenAIAssistantOptionsFlow":
        """Return the options flow."""
        return OpenAIAssistantOptionsFlow()


def _select(options: list[str], key: str) -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=options, mode=SelectSelectorMode.DROPDOWN, translation_key=key
        )
    )


class OpenAIAssistantOptionsFlow(OptionsFlowWithReload):
    """Change prompt, model and context settings."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show all options on one form."""
        if user_input is not None:
            if not user_input.get(CONF_LLM_HASS_API):
                user_input[CONF_LLM_HASS_API] = []
            return self.async_create_entry(data=user_input)

        current = {**default_options(), **self.config_entry.options}
        apis = llm.async_get_apis(self.hass)
        valid = {api.id for api in apis}
        selected = current.get(CONF_LLM_HASS_API) or []
        if isinstance(selected, str):
            selected = [selected]
        current[CONF_LLM_HASS_API] = [api for api in selected if api in valid]

        schema = probatio.Schema(
            {
                probatio.Optional(CONF_PROMPT): TemplateSelector(),
                probatio.Optional(CONF_LLM_HASS_API): SelectSelector(
                    SelectSelectorConfig(
                        options=[
                            SelectOptionDict(label=api.name, value=api.id)
                            for api in apis
                        ],
                        multiple=True,
                        mode=SelectSelectorMode.LIST,
                    )
                ),
                probatio.Optional(CONF_REPLY_LANGUAGE): TextSelector(),
                probatio.Required(CONF_LIVE_STATE): BooleanSelector(),
                probatio.Required(CONF_COMPACT_CONTEXT): BooleanSelector(),
                probatio.Required(CONF_CHAT_MODEL): TextSelector(),
                probatio.Required(CONF_REASONING_EFFORT): _select(
                    REASONING_EFFORTS, CONF_REASONING_EFFORT
                ),
                probatio.Required(CONF_VERBOSITY): _select(VERBOSITIES, CONF_VERBOSITY),
                probatio.Required(CONF_SERVICE_TIER): _select(
                    SERVICE_TIERS, CONF_SERVICE_TIER
                ),
                probatio.Required(CONF_MAX_TOKENS): NumberSelector(
                    NumberSelectorConfig(
                        min=50, max=4000, step=1, mode=NumberSelectorMode.BOX
                    )
                ),
                probatio.Required(CONF_TEMPERATURE): NumberSelector(
                    NumberSelectorConfig(
                        min=0, max=2, step=0.05, mode=NumberSelectorMode.SLIDER
                    )
                ),
                probatio.Required(CONF_TOP_P): NumberSelector(
                    NumberSelectorConfig(
                        min=0, max=1, step=0.05, mode=NumberSelectorMode.SLIDER
                    )
                ),
                probatio.Required(CONF_STORE_RESPONSES): BooleanSelector(),
            }
        )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(schema, current),
        )
