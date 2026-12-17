# OpenAI Assistant for Home Assistant

A conversation agent (domain `openai_assistant`) for Assist, built for fast
voice replies with OpenAI models. It uses Home Assistant's own tools (device
control, `GetLiveContext`, scripts, date and time), but sends the model a
different description of the home than the built-in OpenAI integration does.

Only the conversation agent: no speech-to-text, text-to-speech, AI tasks,
web search or attachments.

## Why

With the built-in integration, Home Assistant's prompt tells the model that it
**must** call `GetLiveContext` for every current state, and lists every exposed
entity with all the names of its area repeated after each one. Each tool call
is another round trip to OpenAI (about a second with `gpt-6-luna`, plus half a
second until OpenAI closes the response), and the device list is most of the
input tokens.

This integration:

- **Sends the live state with every message.** Right before the user's message
  it adds a short developer message with the current state of every exposed
  entity, grouped by area (for example `- Living Room Table Light: on, 100%`).
  The model answers state questions from it, without tools.
- **Replaces the "MUST use the tool" instruction** with one that says to use
  the snapshot and call `GetLiveContext` only for what it lacks.
- **Adds rules for voice.** A question such as "should I water the flowers"
  is answered, not carried out; an unclear command or one that names a
  device that does not exist gets "did not catch that" instead of a guess;
  several changes go out as tool calls in one step. The snapshot also carries
  the date and weekday, so date questions need no tool.
- **Writes a compact device list.** Each area's other names appear once, and
  the devices are listed under their area.
- **Keeps the cache warm.** The instructions and the device list do not change
  between messages, and the snapshot is never stored in the conversation, so
  earlier turns stay identical and OpenAI's prompt cache keeps applying. On
  GPT-5.6 and GPT-6 models the end of the system prompt is marked as a cache
  breakpoint (`prompt_cache_breakpoint`): without it OpenAI caches only whole
  requests, so every new conversation (nearly every voice question) started
  uncached. If OpenAI refuses the field, a warning is logged and requests go
  on without it.

Everything else of Home Assistant's prompt stays: your instructions, device
control rules, the area of the satellite, timer support. If a Home Assistant
update changes how its block is written and it cannot be found, the prompt is
sent as Home Assistant wrote it (a warning is logged once) and the snapshot is
still added.

## Installation

1. Copy `custom_components/openai_assistant` to
   `/config/custom_components/openai_assistant` on the Home Assistant host.
2. Restart Home Assistant.
3. Settings → Devices & services → Add integration → **OpenAI Assistant**, and
   enter an OpenAI API key. The key is checked by listing the models.
4. Open the integration's **Configure** dialog and paste your instructions
   (prompt).
5. In Settings → Voice assistants, pick **OpenAI Assistant** as the
   conversation agent of a pipeline. Keep "Prefer handling commands locally"
   on: simple commands then never reach OpenAI.

Requires Home Assistant 2026.12 or newer. No extra Python packages: the
Responses API is called directly over Home Assistant's aiohttp session.

## Options

| Option | Default | Meaning |
|---|---|---|
| Instructions | Home Assistant's default | Your prompt. Can be a template. |
| AI tools | Device control | Which Home Assistant LLM APIs the model may use. |
| Reply language | empty | For example `English`. Right before each user message the model is told to reply in this language whatever language the user speaks. Small models such as `gpt-6-luna` otherwise drift to the user's language even when the instructions say otherwise. |
| Send the live state with every message | on | The snapshot described above. Off, together with the next option off, gives the built-in integration's behavior, useful for comparing. |
| Compact device list | on | Areas' other names once instead of after each device. |
| Model | `gpt-6-luna` | Any Responses API model. |
| Reasoning effort | none | Fastest. Only models that reason use it. |
| Verbosity | low | GPT-5 and GPT-6 models. |
| Service tier | auto | `priority` is faster and more expensive, `flex` slower and cheaper. |
| Maximum tokens in a reply | 500 | |
| Temperature, Top P | 0.65, 1 | Only sent when reasoning is off or the model does not reason. |
| Store requests and responses in OpenAI | off | Makes requests visible in the OpenAI dashboard logs. |

Saving the options reloads the integration.

## Measuring

Each model response adds a `stats` entry to the conversation trace (Settings →
Voice assistants → the pipeline → Debug, or the conversation agent's trace):
`input`, `cached` and `output` tokens, and the milliseconds from the request to
the first event (`first_event_ms`), the first text (`first_text_ms`), the last
tool call (`last_tool_call_ms`) and the end of the response (`completed_ms`).
The token keys avoid the word "token" because Home Assistant's log viewer masks
such values. With debug logging the same line is logged:

```yaml
logger:
  logs:
    custom_components.openai_assistant: debug
```

## Token use and cost

Measured on one home (about 80 exposed entities, 49 tools, `gpt-6-luna`,
reasoning off) in December 2026, against the built-in OpenAI integration with
the same model and instructions.

| | Built-in integration | OpenAI Assistant |
|---|---|---|
| Input tokens per request | about 7,300 | about 6,100–6,700, including the live snapshot (400–500) |
| Cached input tokens, new conversation | 0 | about 5,300–5,700 |
| Requests for a question about the home | 2–4 (one per tool round) | 1 |
| Example: "are all windows closed and how warm is it" | 4 tool calls, 3 rounds, 7.8 s | no tool, 1 round, first text after 1.7 s |

Where the savings come from:

- **Fewer requests.** Every tool round sends the whole prompt again. With the
  live state in the request, questions about the home are answered in one
  request instead of two to four.
- **The cache works across conversations.** Most voice questions start a new
  conversation. Without a cache breakpoint OpenAI cached only whole requests,
  so the built-in integration paid full price for the whole prompt on almost
  every question. With the breakpoint, about 90 % of the input comes from the
  cache.
- **A shorter device list.** Listing each area's other names once and the
  devices under their area takes about 1,500–2,000 fewer tokens than Home
  Assistant's YAML list, which pays for the live snapshot with room to spare.

Rough cost of one question about the home, counted in full-price input
tokens (cached tokens cost 0.1× on GPT-5.6 and later models; writing to the
cache costs 1.25×, once per prompt and cache lifetime of 30 minutes):

- built-in integration: about 15,000–30,000;
- OpenAI Assistant: about 1,000–1,500.

That is roughly ten times cheaper. A command that changes something still
needs two rounds (the tool call and the reply), but the second round comes
almost entirely from the cache. Output stays small either way (10–70 tokens
per reply). These figures are estimates from the `stats` of a test session;
the cache prices are from OpenAI's announcement of the 12-hour cache as
reported by third parties, so check the current pricing page.

## Errors

A rejected key starts Home Assistant's re-authentication. A connection or
server error before the first event of a response is retried once. Other
errors end the turn with "Error talking to OpenAI" and a short code (`quota`,
`rate_limited`, `bad_request`, `server`, `network`, `timeout`, `response`) in
the log. The API key is only sent in the Authorization header and never logged;
OpenAI's error texts are redacted before they are kept.
