"""Compact descriptions of the home for the model.

Both functions take the entity dictionaries that Home Assistant's Assist
API builds (``async_get_exposed_entities``): ``names`` (name, then aliases,
comma separated), ``domain``, optional ``areas`` (area name, then area
aliases), and with states also ``state`` and ``attributes``.

The static context lists each area's other names once instead of after
every entity, which is most of the size of Home Assistant's own list. The
live snapshot gives every entity's current state in one short line.
"""

from collections.abc import Iterable, Mapping
from typing import Any

NO_AREA = "No area"


def _split(value: Any) -> list[str]:
    if not value:
        return []
    return [part.strip() for part in str(value).split(",") if part.strip()]


def _area_of(entity: Mapping[str, Any]) -> tuple[str, list[str]]:
    parts = _split(entity.get("areas"))
    if not parts:
        return NO_AREA, []
    return parts[0], parts[1:]


def _group_by_area(
    entities: Iterable[Mapping[str, Any]],
) -> tuple[dict[str, list[str]], dict[str, list[Mapping[str, Any]]]]:
    """Return area aliases and the entities of each area, areas sorted."""
    aliases: dict[str, list[str]] = {}
    groups: dict[str, list[Mapping[str, Any]]] = {}
    for entity in entities:
        area, area_aliases = _area_of(entity)
        if area != NO_AREA:
            known = aliases.setdefault(area, [])
            known.extend(a for a in area_aliases if a not in known)
        groups.setdefault(area, []).append(entity)
    order = sorted(a for a in groups if a != NO_AREA)
    if NO_AREA in groups:
        order.append(NO_AREA)
    return aliases, {area: groups[area] for area in order}


def static_context(entities: Iterable[Mapping[str, Any]]) -> str:
    """Describe areas and devices without states (stable, so it caches)."""
    aliases, groups = _group_by_area(entities)
    if not groups:
        return ""
    lines: list[str] = []
    if aliases:
        lines.append("Areas, each with the other names people use for it:")
        for area in sorted(aliases):
            others = aliases[area]
            lines.append(f"- {area}: {', '.join(others)}" if others else f"- {area}")
    lines.append("Devices by area, as name (other names) [domain]:")
    for area, members in groups.items():
        lines.append(f"{area}:")
        for entity in members:
            names = _split(entity.get("names"))
            name = names[0] if names else "?"
            other = f" ({', '.join(names[1:])})" if len(names) > 1 else ""
            lines.append(f"- {name}{other} [{entity.get('domain', '?')}]")
    return "\n".join(lines)


def _number(value: Any) -> str:
    """Print 21.0 as 21 and leave everything else as it is."""
    try:
        number = float(value)
    except TypeError, ValueError:
        return str(value)
    if number.is_integer():
        return str(int(number))
    return str(value)


def describe_state(entity: Mapping[str, Any]) -> str:
    """One entity's state with the attributes that matter, in a few words."""
    state = str(entity.get("state", "unknown"))
    attrs: Mapping[str, Any] = entity.get("attributes") or {}
    domain = entity.get("domain")
    parts = [state]

    if domain == "sensor":
        unit = attrs.get("unit_of_measurement")
        return f"{state} {unit}" if unit else state

    if domain == "light" and state == "on" and attrs.get("brightness_pct"):
        parts.append(f"{attrs['brightness_pct']}%")
    elif domain == "climate":
        unit = attrs.get("temperature_unit") or ""
        if attrs.get("current_temperature") is not None:
            parts.append(f"now {_number(attrs['current_temperature'])}{unit}")
        if attrs.get("temperature") is not None:
            parts.append(f"set to {_number(attrs['temperature'])}{unit}")
    elif domain == "cover" and attrs.get("current_position") is not None:
        parts.append(f"position {attrs['current_position']}%")
    elif domain == "humidifier" and attrs.get("humidity") is not None:
        parts.append(f"target humidity {attrs['humidity']}%")
    elif domain == "fan" and attrs.get("percentage") is not None:
        parts.append(f"speed {attrs['percentage']}%")
    elif domain == "media_player":
        if (volume := attrs.get("volume_level")) is not None:
            try:
                parts.append(f"volume {round(float(volume) * 100)}%")
            except TypeError, ValueError:
                pass
        title = attrs.get("media_title")
        artist = attrs.get("media_artist")
        if title and artist:
            parts.append(f"playing {title} by {artist}")
        elif title:
            parts.append(f"playing {title}")
    elif domain == "weather":
        unit = attrs.get("temperature_unit") or ""
        if attrs.get("temperature") is not None:
            parts.append(f"{_number(attrs['temperature'])}{unit}")
        if attrs.get("humidity") is not None:
            parts.append(f"humidity {attrs['humidity']}%")
    return ", ".join(parts)


def live_snapshot(entities: Iterable[Mapping[str, Any]], time_text: str) -> str:
    """Every entity's current state, grouped by area."""
    _, groups = _group_by_area(entities)
    if not groups:
        return ""
    heading = (
        f"Live state of the home at {time_text}. These values are current;"
        " answer from them directly:"
    )
    lines = [heading]
    for area, members in groups.items():
        lines.append(f"{area}:")
        for entity in members:
            names = _split(entity.get("names"))
            name = names[0] if names else "?"
            lines.append(f"- {name}: {describe_state(entity)}")
    return "\n".join(lines)
