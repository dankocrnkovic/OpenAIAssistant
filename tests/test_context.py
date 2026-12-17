"""Tests for the compact device list and the live snapshot."""

from openai_assistant.context import (
    describe_state,
    live_snapshot,
    static_context,
)

LIVING = "Living room, dnevna soba, dnevni boravak, dnevnoj sobi, dnevnom boravku"

ENTITIES = [
    {"names": "Living Room Table Light, stolna lampa, stolnu lampu", "domain": "light", "areas": LIVING},
    {"names": "Living room air quality monitor Carbon dioxide", "domain": "sensor", "areas": LIVING},
    {"names": "Balcony light", "domain": "light", "areas": "Balcony, balkon, balkonu"},
    {"names": "Alex", "domain": "person"},
]


def _ha_like_yaml(entities):
    """Roughly what Home Assistant's YAML dump of the same list looks like."""
    lines = []
    for e in entities:
        lines.append(f"- names: {e['names']}")
        lines.append(f"  domain: {e['domain']}")
        if "areas" in e:
            lines.append(f"  areas: {e['areas']}")
    return "\n".join(lines)


def test_area_names_are_listed_once():
    text = static_context(ENTITIES)
    assert text.count("dnevnom boravku") == 1
    assert "- Living room: dnevna soba, dnevni boravak, dnevnoj sobi, dnevnom boravku" in text
    assert "- Living Room Table Light (stolna lampa, stolnu lampu) [light]" in text


def test_areas_sorted_and_no_area_last():
    text = static_context(ENTITIES)
    lines = text.splitlines()
    headings = [line for line in lines if line.endswith(":") and not line.startswith("-")]
    assert headings[-3:] == ["Balcony:", "Living room:", "No area:"]
    assert lines[-1] == "- Alex [person]"


def test_compact_list_is_shorter_than_home_assistants():
    many = [
        {"names": f"Lamp {i}, lampa {i}", "domain": "light", "areas": LIVING}
        for i in range(30)
    ]
    assert len(static_context(many)) < 0.6 * len(_ha_like_yaml(many))


def test_empty_list_gives_empty_text():
    assert static_context([]) == ""
    assert live_snapshot([], "12:00:00") == ""


def test_describe_states():
    assert describe_state({"domain": "sensor", "state": "1112.0", "attributes": {"unit_of_measurement": "ppm"}}) == "1112.0 ppm"
    assert describe_state({"domain": "light", "state": "on", "attributes": {"brightness_pct": "75"}}) == "on, 75%"
    assert describe_state({"domain": "light", "state": "off", "attributes": {}}) == "off"
    assert (
        describe_state(
            {
                "domain": "climate",
                "state": "heat",
                "attributes": {"current_temperature": 21.0, "temperature": "20.5", "temperature_unit": "°C"},
            }
        )
        == "heat, now 21°C, set to 20.5°C"
    )
    assert describe_state({"domain": "cover", "state": "open", "attributes": {"current_position": "100"}}) == "open, position 100%"
    assert (
        describe_state({"domain": "media_player", "state": "playing", "attributes": {"volume_level": 0.26, "media_title": "Song", "media_artist": "Band"}})
        == "playing, volume 26%, playing Song by Band"
    )
    assert describe_state({"domain": "person", "state": "not_home"}) == "not_home"


def test_snapshot_groups_by_area_with_primary_names():
    states = [
        {**ENTITIES[0], "state": "on", "attributes": {"brightness_pct": "100"}},
        {**ENTITIES[1], "state": "795.0", "attributes": {"unit_of_measurement": "ppm"}},
        {**ENTITIES[3], "state": "home"},
    ]
    text = live_snapshot(states, "21:45:03")
    lines = text.splitlines()
    assert "21:45:03" in lines[0]
    assert lines[1:] == [
        "Living room:",
        "- Living Room Table Light: on, 100%",
        "- Living room air quality monitor Carbon dioxide: 795.0 ppm",
        "No area:",
        "- Alex: home",
    ]
    assert "stolna lampa" not in text
