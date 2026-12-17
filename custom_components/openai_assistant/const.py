"""Constants for the OpenAI Assistant integration.

This module must not import Home Assistant so the core logic can be unit
tested without it.
"""

from typing import Final

DOMAIN: Final = "openai_assistant"
DEFAULT_TITLE: Final = "OpenAI Assistant"

CONF_API_KEY: Final = "api_key"
CONF_PROMPT: Final = "prompt"
CONF_LLM_HASS_API: Final = "llm_hass_api"
CONF_CHAT_MODEL: Final = "chat_model"
CONF_MAX_TOKENS: Final = "max_tokens"
CONF_TEMPERATURE: Final = "temperature"
CONF_TOP_P: Final = "top_p"
CONF_REASONING_EFFORT: Final = "reasoning_effort"
CONF_VERBOSITY: Final = "verbosity"
CONF_SERVICE_TIER: Final = "service_tier"
CONF_STORE_RESPONSES: Final = "store_responses"
CONF_LIVE_STATE: Final = "live_state"
CONF_COMPACT_CONTEXT: Final = "compact_context"
CONF_REPLY_LANGUAGE: Final = "reply_language"

DEFAULT_CHAT_MODEL: Final = "gpt-6-luna"
DEFAULT_MAX_TOKENS: Final = 500
DEFAULT_TEMPERATURE: Final = 0.65
DEFAULT_TOP_P: Final = 1.0
DEFAULT_REASONING_EFFORT: Final = "none"
DEFAULT_VERBOSITY: Final = "low"
DEFAULT_SERVICE_TIER: Final = "auto"
DEFAULT_STORE_RESPONSES: Final = False
DEFAULT_LIVE_STATE: Final = True
DEFAULT_COMPACT_CONTEXT: Final = True
DEFAULT_REPLY_LANGUAGE: Final = ""
DEFAULT_LLM_HASS_API: Final = ["assist"]

REASONING_EFFORTS: Final = ["none", "low", "medium", "high"]
VERBOSITIES: Final = ["low", "medium", "high"]
SERVICE_TIERS: Final = ["auto", "default", "flex", "priority"]

API_BASE: Final = "https://api.openai.com/v1"

# Seconds to wait for the connection and for the first byte of a response.
CONNECT_TIMEOUT_SECONDS: Final = 10.0
FIRST_BYTE_TIMEOUT_SECONDS: Final = 30.0
# Seconds of silence allowed between two events of a streaming response.
READ_TIMEOUT_SECONDS: Final = 30.0

# Rounds of model call -> tool results before the agent gives up.
MAX_TOOL_ITERATIONS: Final = 10

# How long OpenAI keeps the cached prompt prefix (extended retention).
PROMPT_CACHE_TTL: Final = "30m"
