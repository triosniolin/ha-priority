"""A switch shown as another type of entity forwards to its switch and is released with it."""

from __future__ import annotations

import pytest
from homeassistant.core import Context
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.priority.const import (
    CONF_RELEASE_WHEN_UNDONE,
    CONF_SCOPE,
    CONF_TRACK_OUT_OF_BAND,
    CONF_USER_PRIORITIES,
    DOMAIN,
    PRI_DEFAULT,
    PRI_MANUAL,
    SCOPE_ALL,
)

SWITCH = "switch.one"

COMMANDS = {
    "fan": ("turn_on", "turn_off"),
    "light": ("turn_on", "turn_off"),
    "siren": ("turn_on", "turn_off"),
    "cover": ("open_cover", "close_cover"),
    "valve": ("open_valve", "close_valve"),
    "lock": ("unlock", "lock"),
}

SHOWN_AS = [
    ("fan", False),
    ("light", False),
    ("siren", False),
    ("cover", False),
    ("cover", True),
    ("valve", False),
    ("valve", True),
    ("lock", False),
    ("lock", True),
]


async def _show_as(hass, domain: str, invert: bool) -> str:
    entry = MockConfigEntry(
        domain="switch_as_x",
        title="Shown",
        options={"entity_id": SWITCH, "target_domain": domain, "invert": invert},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    return er.async_entries_for_config_entry(registry, entry.entry_id)[0].entity_id


async def _call(hass, domain, service, entity_id, context=None, **data):
    await hass.services.async_call(
        domain, service, {"entity_id": entity_id, **data}, blocking=True, context=context
    )
    await hass.async_block_till_done()


async def _held(hass, entity_id) -> int | None:
    response = await hass.services.async_call(
        DOMAIN, "get", {"entity_id": entity_id}, blocking=True, return_response=True
    )
    return response["arrays"][entity_id]["effective_priority"]


@pytest.mark.parametrize(("domain", "invert"), SHOWN_AS)
@pytest.mark.parametrize(
    ("release", "data"),
    [("relinquish", {"priority": PRI_MANUAL}), ("relinquish_all", {})],
)
async def test_releasing_the_shown_entity_releases_its_switch(
    demo_hass, priority_entry, domain, invert, release, data
) -> None:
    shown = await _show_as(demo_hass, domain, invert)
    on, off = COMMANDS[domain]
    await _call(demo_hass, domain, off, shown)
    resting = demo_hass.states.get(SWITCH).state

    await _call(demo_hass, domain, on, shown, priority=PRI_MANUAL)
    assert await _held(demo_hass, SWITCH) == PRI_MANUAL
    assert demo_hass.states.get(SWITCH).state != resting

    await _call(demo_hass, DOMAIN, release, shown, **data)
    assert await _held(demo_hass, shown) == PRI_DEFAULT
    assert await _held(demo_hass, SWITCH) == PRI_DEFAULT
    assert demo_hass.states.get(SWITCH).state == resting


@pytest.mark.parametrize(("domain", "invert"), SHOWN_AS)
async def test_undoing_on_the_shown_entity_releases_its_switch(
    demo_hass, hass_admin_user, domain, invert
) -> None:
    row = {"priority": PRI_MANUAL, CONF_RELEASE_WHEN_UNDONE: True}
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        options={
            CONF_SCOPE: SCOPE_ALL,
            CONF_TRACK_OUT_OF_BAND: True,
            CONF_USER_PRIORITIES: {hass_admin_user.id: row},
        },
    )
    entry.add_to_hass(demo_hass)
    assert await demo_hass.config_entries.async_setup(entry.entry_id)
    shown = await _show_as(demo_hass, domain, invert)
    on, off = COMMANDS[domain]
    await _call(demo_hass, domain, off, shown)
    resting = demo_hass.states.get(SWITCH).state

    await _call(demo_hass, domain, on, shown, Context(user_id=hass_admin_user.id))
    assert await _held(demo_hass, SWITCH) == PRI_MANUAL

    await _call(demo_hass, domain, off, shown, Context(user_id=hass_admin_user.id))
    assert await _held(demo_hass, shown) == PRI_DEFAULT
    assert await _held(demo_hass, SWITCH) == PRI_DEFAULT
    assert demo_hass.states.get(SWITCH).state == resting


async def test_releasing_the_switch_leaves_the_shown_entity_held(
    demo_hass, priority_entry
) -> None:
    fan = await _show_as(demo_hass, "fan", False)
    await _call(demo_hass, "fan", "turn_on", fan, priority=PRI_MANUAL)

    await _call(demo_hass, DOMAIN, "relinquish_all", SWITCH)

    assert await _held(demo_hass, fan) == PRI_MANUAL
