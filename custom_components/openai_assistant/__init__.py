"""OpenAI Assistant: a conversation agent built for fast voice replies."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .client import AuthError, OpenAIClient, OpenAIError
from .const import CONF_API_KEY, DOMAIN

PLATFORMS = (Platform.CONVERSATION,)
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass(slots=True)
class OpenAIAssistantRuntimeData:
    """What the entry's platforms share."""

    client: OpenAIClient


type OpenAIAssistantConfigEntry = ConfigEntry[OpenAIAssistantRuntimeData]


def entry_setting(entry: ConfigEntry, key: str, default: Any = None) -> Any:
    """Read a setting: options override data."""
    if key in entry.options:
        return entry.options[key]
    return entry.data.get(key, default)


def entry_settings(entry: ConfigEntry) -> Mapping[str, Any]:
    """All settings of the entry, options over data."""
    return {**entry.data, **entry.options}


async def async_setup_entry(
    hass: HomeAssistant, entry: OpenAIAssistantConfigEntry
) -> None:
    """Set up OpenAI Assistant from a config entry."""
    client = OpenAIClient(async_get_clientsession(hass), entry.data[CONF_API_KEY])
    try:
        await client.validate()
    except AuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except OpenAIError as err:
        raise ConfigEntryNotReady(str(err)) from err

    entry.runtime_data = OpenAIAssistantRuntimeData(client=client)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(
    hass: HomeAssistant, entry: OpenAIAssistantConfigEntry
) -> None:
    """Unload a config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
