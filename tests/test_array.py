"""Unit tests for the priority array itself - no Home Assistant needed."""

from __future__ import annotations

import pytest
from homeassistant.util import dt as dt_util

from custom_components.priority.array import PriorityArray, Slot
from custom_components.priority.const import (
    PRI_AUTO,
    PRI_AUTO_EMERGENCY,
    PRI_DEFAULT,
    PRI_MANUAL,
    PRI_MANUAL_EMERGENCY,
    PRI_SCHEDULED,
    PRIORITY_NAMES,
)


def _slot(service: str = "turn_on", **data) -> Slot:
    return Slot(
        domain="light",
        service=service,
        data=dict(data),
        written_at=dt_util.utcnow(),
    )


def test_empty_array_has_no_winner() -> None:
    array = PriorityArray("light.test")
    assert array.is_empty()
    assert array.effective() is None
    assert array.effective_priority() is None


def test_lowest_number_wins() -> None:
    array = PriorityArray("light.test")
    array.write(PRI_AUTO, _slot("turn_off"))
    array.write(PRI_MANUAL, _slot("turn_on"))
    priority, slot = array.effective()
    assert priority == PRI_MANUAL
    assert slot.service == "turn_on"


def test_wins_allows_equal_priority_rewrite() -> None:
    """An automation must be able to update its own command in place."""
    array = PriorityArray("light.test")
    array.write(PRI_AUTO, _slot())
    assert array.wins(PRI_AUTO)
    assert array.wins(PRI_AUTO_EMERGENCY)
    assert not array.wins(PRI_DEFAULT)


def test_clear_hands_control_down() -> None:
    array = PriorityArray("light.test")
    array.write(PRI_AUTO, _slot("turn_off"))
    array.write(PRI_AUTO_EMERGENCY, _slot("turn_on", brightness=255))
    assert array.effective_priority() == PRI_AUTO_EMERGENCY

    assert array.clear(PRI_AUTO_EMERGENCY)
    assert array.effective_priority() == PRI_AUTO
    assert array.effective()[1].service == "turn_off"


def test_clear_empty_slot_reports_false() -> None:
    array = PriorityArray("light.test")
    assert not array.clear(PRI_MANUAL_EMERGENCY)


def test_invalid_priority_rejected() -> None:
    array = PriorityArray("light.test")
    with pytest.raises(ValueError):
        array.write(0, _slot())
    with pytest.raises(ValueError):
        array.write(PRI_DEFAULT + 1, _slot())


def test_storage_round_trip_persists_every_override_level() -> None:
    array = PriorityArray("light.test")
    array.write(PRI_MANUAL, _slot("turn_on", brightness=120))
    array.write(PRI_AUTO, _slot("turn_off"))
    array.write(PRI_SCHEDULED, _slot("turn_on", brightness=40))

    stored = array.to_storage()
    assert set(stored["slots"]) == {str(PRI_MANUAL), str(PRI_AUTO), str(PRI_SCHEDULED)}

    restored = PriorityArray.from_storage("light.test", stored)
    assert restored.get(PRI_MANUAL).data == {"brightness": 120}
    assert restored.get(PRI_AUTO).service == "turn_off"
    assert restored.get(PRI_SCHEDULED).data == {"brightness": 40}


def test_storage_keeps_default_under_a_held_override() -> None:
    """The device will come up showing the hold, so Default cannot be re-derived."""
    array = PriorityArray("light.test")
    array.write(PRI_AUTO, _slot("turn_on"))
    array.write(PRI_DEFAULT, _slot("turn_off", transition=2))

    restored = PriorityArray.from_storage("light.test", array.to_storage())
    assert restored.get(PRI_DEFAULT).service == "turn_off"
    assert restored.get(PRI_DEFAULT).data == {"transition": 2}


def test_storage_drops_default_with_nothing_held_over_it() -> None:
    """Alone, Default is re-derived from the device's come-online report instead."""
    array = PriorityArray("light.test")
    array.write(PRI_DEFAULT, _slot("turn_on"))

    assert array.to_storage() == {"slots": {}}


def test_from_storage_drops_malformed_slots() -> None:
    restored = PriorityArray.from_storage(
        "light.test",
        {"slots": {"3": {"domain": "light"}, "notanint": {}, "1": None}},
    )
    assert restored.is_empty()


def test_as_dict_reports_the_winner() -> None:
    array = PriorityArray("light.test")
    array.write(PRI_AUTO, _slot("turn_off"))
    snapshot = array.as_dict({**PRIORITY_NAMES, PRI_AUTO: "Peak shaving"})
    assert snapshot["effective_priority"] == PRI_AUTO
    assert snapshot["effective_priority_name"] == "Peak shaving"
    assert snapshot["effective_command"]["service"] == "turn_off"
    assert snapshot["slots"][str(PRI_DEFAULT)] is None


def test_restore_drops_a_command_from_another_domain_and_keeps_the_rest() -> None:
    def stored(domain: str, service: str) -> dict:
        return {
            "domain": domain,
            "service": service,
            "data": {},
            "written_at": "2026-01-01T00:00:00+00:00",
        }

    array = PriorityArray.from_storage(
        "lock.front_door",
        {
            "slots": {
                "4": stored("light", "turn_on"),
                "6": stored("lock", "lock"),
            }
        },
    )

    assert array.get(4) is None
    assert array.effective_priority() == 6
