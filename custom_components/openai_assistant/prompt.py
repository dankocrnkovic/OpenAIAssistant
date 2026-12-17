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
    " only for something the snapshot does not show. Questions that are not"
    " about the home: answer from your own knowledge, without tools."
)

STATIC_HEADING = "Static Context: An overview of the areas and the devices in this smart home:"


def ha_context_block(dynamic_prompt: str, entities_yaml: str) -> str:
    """Rebuild Home Assistant's block exactly as its platform joins it."""
    return f"{dynamic_prompt}\n{STATIC_HEADING}\n{entities_yaml}"


def our_context_block(policy: str, static: str) -> str:
    """The block that takes its place."""
    return "\n".join(part for part in (policy, static) if part)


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
