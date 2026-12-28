"""Sirens are arbitrated, but a held one is never set off again by a resend."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.components.siren import SirenEntity, SirenEntityFeature
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockModule,
    MockPlatform,
    mock_integration,
    mock_platform,
)

from custom_components.priority.const import PRI_AUTO_EMERGENCY, PRI_MANUAL
from custom_components.priority.reconcile import async_reconcile_emergency_holds

ALARM = "siren.alarm"


class MockSiren(SirenEntity):
    _attr_should_poll = False
    _attr_name = "Alarm"
    _attr_unique_id = "mock_siren"
    _attr_is_on = False
    _attr_supported_features = (
        SirenEntityFeature.TURN_ON
        | SirenEntityFeature.TURN_OFF
        | SirenEntityFeature.DURATION
    )

    def __init__(self) -> None:
        self.commands: list[tuple[str, dict[str, Any]]] = []

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.commands.append(("on", kwargs))
        self._attr_is_on = True

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.commands.append(("off", kwargs))
        self._attr_is_on = False


@pytest.fixture
async def siren(demo_hass, priority_entry) -> MockSiren:
    entity = MockSiren()

    async def _setup_platform(hass, config, async_add_entities, discovery_info=None):
        async_add_entities([entity])

    mock_integration(demo_hass, MockModule("mocksiren"), built_in=False)
    mock_platform(
        demo_hass, "mocksiren.siren", MockPlatform(async_setup_platform=_setup_platform)
    )
    assert await async_setup_component(
        demo_hass, "siren", {"siren": {"platform": "mocksiren"}}
    )
    await demo_hass.async_block_till_done()
    return entity


async def _call(hass, service, **data):
    await hass.services.async_call(
        "siren", service, {"entity_id": ALARM, **data}, blocking=True
    )
    await hass.async_block_till_done()


async def _reconnect(hass, entity) -> None:
    for available in (False, True):
        entity._attr_available = available
        entity.async_write_ha_state()
        await hass.async_block_till_done()


async def test_a_held_siren_ignores_a_default_command(demo_hass, siren) -> None:
    await _call(demo_hass, "turn_on", priority=PRI_MANUAL, duration=15)
    await _call(demo_hass, "turn_off")

    assert siren.commands == [("on", {"duration": 15})]


async def test_a_siren_toggle_is_held_as_the_command_it_resolved_to(
    demo_hass, siren, priority_entry
) -> None:
    await _call(demo_hass, "toggle", priority=PRI_MANUAL)

    array = priority_entry.runtime_data.async_peek_array(ALARM)
    assert array.get(PRI_MANUAL).service == "turn_on"


async def test_a_held_on_siren_does_not_sound_again_when_it_reconnects(
    demo_hass, siren, priority_entry
) -> None:
    await _call(demo_hass, "turn_on", priority=PRI_MANUAL, duration=15)
    await _reconnect(demo_hass, siren)

    assert [name for name, _ in siren.commands] == ["on"]
    array = priority_entry.runtime_data.async_peek_array(ALARM)
    assert array.effective_priority() == PRI_MANUAL


async def test_a_siren_held_off_is_silenced_again_when_it_reconnects(
    demo_hass, siren
) -> None:
    await _call(demo_hass, "turn_off", priority=PRI_MANUAL)
    await _reconnect(demo_hass, siren)

    assert [name for name, _ in siren.commands] == ["off", "off"]


async def test_the_startup_pass_does_not_sound_a_held_on_siren(
    demo_hass, siren, priority_entry
) -> None:
    await _call(demo_hass, "turn_on", priority=PRI_AUTO_EMERGENCY)

    driven = await async_reconcile_emergency_holds(
        demo_hass, priority_entry.runtime_data
    )

    assert driven == 0
    assert [name for name, _ in siren.commands] == ["on"]
