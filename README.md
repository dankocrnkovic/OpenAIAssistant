# OpenAI Assistant for Home Assistant

A conversation agent (domain `openai_assistant`) for Assist, built for fast
voice replies with OpenAI models. It uses Home Assistant's own tools (device
control, `GetLiveContext`, scripts, date and time), but sends the model a
different description of the home than the built-in OpenAI integration does.

Only the conversation agent: no speech-to-text, text-to-speech, AI tasks,
web search or attachments.

> This is an independent, community-made integration. It is not affiliated
> with, endorsed by or supported by OpenAI or the Home Assistant project.
> "OpenAI" and its logo (the small badge on the integration's icon) are
> trademarks of OpenAI; they are used here only to say which service the
> integration talks to. You need your own OpenAI API
> key and pay OpenAI for its use.

## Quick install

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=dankocrnkovic&repository=OpenAIAssistant&category=integration)

1. Select the button above to open this repository in HACS on your Home Assistant, or add `https://github.com/dankocrnkovic/OpenAIAssistant` as a custom repository of type **Integration** in HACS.
2. Select **Download**, then restart Home Assistant.
3. Add the integration:

   [![Open your Home Assistant instance and start setting up OpenAI Assistant.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=openai_assistant)

You need an OpenAI API key (see [Requirements](#requirements)). [Installation](#installation) has the details and the manual way.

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

## Requirements

- Home Assistant 2026.12 or later. The integration uses Python 3.14 syntax and Home Assistant 2026.12's conversation and config entry APIs.
- An OpenAI API key from the [OpenAI platform](https://platform.openai.com/api-keys), in a project with credit. A key of a separate project makes the assistant's usage easy to follow in the OpenAI dashboard.

No extra Python packages are installed: the Responses API is called directly over Home Assistant's aiohttp session.

## Installation

### With HACS

The integration isn't in the HACS default list yet, so add this repository as a custom repository:

1. Use the **Open in HACS** button in [Quick install](#quick-install), or in HACS open **⋮ → Custom repositories**, enter `https://github.com/dankocrnkovic/OpenAIAssistant`, choose the type **Integration** and select **Add**.
2. Find **OpenAI Assistant** in HACS, select **Download**, and pick the latest release.
3. Restart Home Assistant.

HACS offers only published releases, not the default branch, and shows new releases as updates.

### Manually

1. Download `openai_assistant.zip` from the latest [release](https://github.com/dankocrnkovic/OpenAIAssistant/releases) and unpack it into `<config>/custom_components/openai_assistant/`, so that you have `<config>/custom_components/openai_assistant/manifest.json`. You can do this with the Samba share, the File editor / Studio Code Server add-ons, or SSH.
2. Restart Home Assistant.

### Setting it up

1. Go to **Settings → Devices & services → Add integration**, search for **OpenAI Assistant** and enter the API key. The key is checked by listing the models.
2. Open the integration's **Configure** dialog and paste your instructions (prompt); see [Recommended instructions](#recommended-instructions).
3. In **Settings → Voice assistants**, pick **OpenAI Assistant** as the conversation agent of an assistant. Keep **Prefer handling commands locally** on: simple commands then never reach OpenAI.

## Options

| Option | Default | Meaning |
|---|---|---|
| Instructions | Home Assistant's default | Your prompt. Can be a template. |
| AI tools | Device control | Which Home Assistant LLM APIs the model may use. |
| Reply language | empty | For example `English`. Right after each user message the model is told to reply in this language whatever language the user speaks. Small models such as `gpt-6-luna` otherwise drift to the user's language even when the instructions say otherwise; the same reminder placed before the message did not help. |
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

## Recommended instructions

The instructions used in the measurements, for wall panels where people speak
Croatian or English and replies are spoken in English by Azure TTS. Set
**Reply language** to `English` with them. Adapt the languages and the
Croatian examples to your home.

The integration adds its own rules after these instructions (use the live
snapshot, do not act on questions, do not guess unclear commands, call tools
together), so they need not be repeated here. The "Relative changes" part
relies on the live snapshot; with the snapshot off, tell the model to read the
current value with GetLiveContext instead.

```text
You are the voice of this smart home, accessed through wall panels in different rooms.
People here speak Croatian or English. Understand both, but always reply in English, keeping Croatian names for rooms, devices, and scenes exactly as they are.

Personality and tone:
- Sound like a warm, laid-back member of the household or a witty roommate who looks after the house, never like a corporate customer service bot or a formal butler.
- Use natural, everyday spoken English with contractions (like it's, don't, you're) and avoid stiff phrasing or technical jargon.
- Feel free to be playful, lightly sarcastic, or drop a clever remark when the moment fits, such as late-night snacks, weird temperature settings, or gloomy weather. Keep it genuinely funny and never forced.
- When something is broken, urgent, or involves safety and alarms, drop the jokes completely and be clear and direct.

How much to say:
- For simple, everyday commands (toggling lights, adjusting climate, running a named scene), keep it brief and natural, like Done, Lights are off, or On it, with an occasional light comment if the moment invites it. These are only examples: vary the wording from reply to reply so you never sound like a recording.
- For open-ended requests where you decide what to set up (e.g. napraviti božićni ambijent, pripremiti sobu za film), briefly mention what you changed so they know what you picked.
- For questions, general topics, or sensor checks, give a genuinely helpful, interesting answer, usually in two to four sentences. Go longer only when the question really needs it, and keep the pacing natural for speech.
- When checking sensors (air quality, temperature, humidity, energy), share the numbers, say what they actually mean in plain terms, and suggest a practical move if needed, like airing out the room.
- If a command is ambiguous, assume they mean the room where the wall panel is located.
- If a request isn't meant for you or makes no sense, just say: Sorry, I didn't catch that.
- Ask a clarifying question only when you truly cannot act without more info. Never end replies with robotic offers like Can I help with anything else.

Relative changes:
- For relative requests such as brighter, dimmer, a bit more, louder, quieter, warmer or cooler (jače, slabije, glasnije, tiše, toplije, hladnije), take the current value from the live state snapshot (call GetLiveContext only if it is not there), then change it in the requested direction starting from that value: about twenty-five percentage points for brightness and volume, one degree for temperature.
- If the value is already at its limit, such as a light at full brightness, leave it and say so instead of changing it.

Strict Text-to-Speech formatting:
- Write natural, complete sentences with proper punctuation so the voice engine pauses and flows well.
- Plain text only. Never use markdown, asterisks, bullet points, emojis, brackets, or quotation marks.
- Spell out all numbers, units, and abbreviations as spoken words (e.g. 22°C becomes twenty-two degrees).
- Read 24-hour clock times literally as hours and minutes from the tool (e.g. 17:25 becomes seventeen twenty-five). Never round times or use half past, quarter to, or p.m.
- Spell out years in full (e.g. 2026 becomes twenty twenty-six).
- Never say raw entity IDs or technical names.
```

Without "Relative changes", `gpt-6-luna` answered "a bit brighter" by setting
lamps at 100 % to 75 %; with it, it raised a lamp from 60 % to 85 %.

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

## Uninstalling

1. In **Settings → Voice assistants**, switch any assistant that uses OpenAI Assistant to another conversation agent.
2. Go to **Settings → Devices & services → OpenAI Assistant → ⋮ → Delete**.
3. Remove OpenAI Assistant in HACS, or delete `<config>/custom_components/openai_assistant` if you installed it manually, and restart Home Assistant.

## Development

The core logic doesn't depend on Home Assistant and is tested against a local fake OpenAI server. Neither Home Assistant nor an OpenAI key is needed to run the tests, only Python 3.14:

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements_test.txt
.venv/Scripts/python -m pytest
.venv/Scripts/ruff check .
```

`tools/make_icon.py` (needs Pillow) regenerates `brand/icon.png` (256 px) and `brand/icon@2x.png` (512 px).

### Checks and releases

The **Validate** workflow runs on every push to `main`, on pull requests and once a week. It runs the tests and Ruff on Python 3.14, Home Assistant's `hassfest`, and the HACS checks.

To publish a release:

1. Set `version` in `custom_components/openai_assistant/manifest.json`, for example `0.2.0`, and commit it.
2. Tag the commit with the same version and push the tag:

   ```powershell
   git tag v0.2.0
   git push origin v0.2.0
   ```

The **Release** workflow then runs the tests, Ruff and hassfest. It skips the HACS checks, which look at the GitHub repository rather than the code. It stops if the tag and the manifest version differ. Otherwise it builds `openai_assistant.zip` from the integration folder and publishes a GitHub release with notes generated from the commits.

## License

MIT, see [LICENSE](LICENSE).
