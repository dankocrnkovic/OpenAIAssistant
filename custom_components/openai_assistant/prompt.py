"""Swap Home Assistant's device context block for our own.

Home Assistant's Assist API prompt contains, from its ``homeassistant``
platform, an instruction that the model MUST call GetLiveContext for any
current state, followed by a YAML list of every exposed entity with its
area's names repeated each time. Other platforms add their own parts
(device control rules, the satellite's area, timers); those stay.
"""

LIVE_STATE_POLICY = (
    "You can see and control this home. Below is every device exposed to you,"
    " grouped by area. Each user message comes right after a live snapshot of"
    " the current state of all these devices: answer questions about the home"
    " straight from that snapshot, without calling tools. Call GetLiveContext"
    " only for something the snapshot does not show; the snapshot also gives"
    " the date and time. Questions that are not about the home: answer from"
    " your own knowledge, without tools."
)

# Rules for voice: speech recognition mishears, and a misheard question must
# not turn into an action (seen: "should I water the flowers" started the
# watering, "turn on the sauna" misheard became "turn on all the lights").
# Each tool round costs about a second, so changes go out together.
VOICE_RULES = (
    "Speech recognition sometimes mishears. A question about whether something"
    " should be done (for example treba li, je li, should I) is a question:"
    " answer it and change nothing. Act only when you are clearly asked to;"
    " polite requests such as can you turn on the light are requests. If a"
    " command is unclear or names something that is not in the device list,"
    " say you did not catch it instead of guessing. When several devices need"
    " changing, call all the tools in the same step, not one after another."
)

STATIC_HEADING = "Static Context: An overview of the areas and the devices in this smart home:"


def ha_context_block(dynamic_prompt: str, entities_yaml: str) -> str:
    """Rebuild Home Assistant's block exactly as its platform joins it."""
    return f"{dynamic_prompt}\n{STATIC_HEADING}\n{entities_yaml}"


def our_context_block(policy: str, static: str) -> str:
    """The block that takes its place: policy, voice rules, device list."""
    return "\n".join(part for part in (policy, VOICE_RULES, static) if part)


def swap_block(system_prompt: str, old: str, new: str) -> str | None:
    """Return the prompt with old replaced by new.

    Returns the prompt unchanged when it already carries new (a later turn
    of the same conversation), and None when neither is there, for example
    after Home Assistant changed how it writes its block.
    """
    if old and old in system_prompt:
        return system_prompt.replace(old, new, 1)
    if new and new in system_prompt:
        return system_prompt
    return None


def language_note(reply_language: str | None) -> str | None:
    """The instruction that follows the user's message, if a language is set."""
    if not reply_language or not reply_language.strip():
        return None
    return (
        f"Reply in {reply_language.strip()}, whatever language the user speaks."
        " Everything else in the instructions at the start still applies."
    )
