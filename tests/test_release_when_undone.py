"""A listed user can let their own hold go by asking for what the levels below already want."""

from __future__ import annotations

import pytest
from homeassistant.auth.const import GROUP_ID_ADMIN
from homeassistant.core import Context
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.priority.const import (
    CONF_EXCLUDED_ENTITIES,
    CONF_MERGE_DOWN,
    CONF_MERGE_ENABLED,
    CONF_SCOPE,
    CONF_USER_PRIORITIES,
    CONFIG_MINOR_VERSION,
    DOMAIN,
    PRI_AUTO,
    PRI_AUTO_EMERGENCY,
    PRI_DEFAULT,
    PRI_MANUAL,
    SCOPE_ALL,
)

from . import mocks

ONE = "light.one"
TWO = "light.two"
GROUP = "light.room"
SWITCH = "switch.one"


class House:
    """Commands from a voice user, and from an automation with no user."""

    def __init__(self, hass, entry, user_id: str) -> None:
        self.hass = hass
        self.entry = entry
        self.user_id = user_id

    async def _call(self, context: Context, service: str, entity_id, **data) -> None:
        await self.hass.services.async_call(
            "light", service, {"entity_id": entity_id, **data}, blocking=True, context=context
        )
        await self.hass.async_block_till_done()

    async def voice(self, service: str, entity_id=ONE, **data) -> None:
        await self._call(Context(user_id=self.user_id), service, entity_id, **data)

    async def automation(self, service: str, entity_id=ONE, **data) -> None:
        await self._call(Context(), service, entity_id, **data)

    def held(self, priority: int = PRI_MANUAL, entity_id: str = ONE) -> str | None:
        array = self.entry.runtime_data.async_peek_array(entity_id)
        slot = array.get(priority) if array is not None else None
        return slot.service if slot is not None else None

    def state(self, entity_id: str = ONE) -> str:
        return self.hass.states.get(entity_id).state


async def _house(hass, release: bool = True, **options) -> House:
    user = await hass.auth.async_create_system_user("Voice", group_ids=[GROUP_ID_ADMIN])
    row = {"priority": PRI_MANUAL, "release_when_undone": release}
    entry = MockConfigEntry(
        domain=DOMAIN,
        options={CONF_SCOPE: SCOPE_ALL, CONF_USER_PRIORITIES: {user.id: row}, **options},
        unique_id=DOMAIN,
        minor_version=CONFIG_MINOR_VERSION,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return House(hass, entry, user.id)


@pytest.fixture
async def group(demo_hass) -> str:
    assert await async_setup_component(demo_hass, "group", {})
    entry = MockConfigEntry(
        domain="group",
        options={
            "group_type": "light",
            "name": "Room",
            "entities": [ONE, TWO],
            "hide_members": False,
            "all": False,
        },
        title="Room",
    )
    entry.add_to_hass(demo_hass)
    assert await demo_hass.config_entries.async_setup(entry.entry_id)
    await demo_hass.async_block_till_done()
    return GROUP


# ---- One light ----


async def test_undoing_a_hold_releases_it_and_automations_take_over(demo_hass) -> None:
    house = await _house(demo_hass)
    await house.automation("turn_off")
    await house.voice("turn_on")
    assert house.held() == "turn_on"

    await house.voice("turn_off")

    assert house.held() is None
    assert house.state() == "off"
    await house.automation("turn_on")
    assert house.state() == "on"


async def test_a_command_the_levels_below_disagree_with_still_holds(demo_hass) -> None:
    house = await _house(demo_hass)
    await house.automation("turn_off")
    await house.voice("turn_on")
    await house.automation("turn_on")

    await house.voice("turn_off")

    assert house.held() == "turn_off"
    await house.automation("turn_on")
    assert house.state() == "off"


async def test_a_command_that_changes_nothing_reaches_the_device_without_a_hold(
    demo_hass,
) -> None:
    house = await _house(demo_hass)
    await house.automation("turn_off")
    sent = len(mocks.ENTITIES["light"][0].turn_off_calls)

    await house.voice("turn_off")

    assert house.held() is None
    assert len(mocks.ENTITIES["light"][0].turn_off_calls) == sent + 1


async def test_nothing_recorded_below_means_the_command_holds(demo_hass) -> None:
    house = await _house(demo_hass, track_out_of_band=False)

    await house.voice("turn_off")

    assert house.held() == "turn_off"


async def test_the_release_falls_to_the_next_level_not_past_it(demo_hass) -> None:
    house = await _house(demo_hass)
    await house.automation("turn_on")
    await house.automation("turn_off", priority=PRI_AUTO)
    await house.voice("turn_on")

    await house.voice("turn_off")

    assert house.held() is None
    assert house.held(PRI_AUTO) == "turn_off"
    assert house.state() == "off"


async def test_a_higher_hold_keeps_control_through_the_release(demo_hass) -> None:
    house = await _house(demo_hass)
    await house.automation("turn_off")
    await house.voice("turn_on")
    await house.automation("turn_on", priority=PRI_AUTO_EMERGENCY)

    await house.voice("turn_off")

    assert house.held() is None
    assert house.held(PRI_AUTO_EMERGENCY) == "turn_on"
    assert house.state() == "on"


@pytest.mark.parametrize(
    ("said", "held"),
    [
        ({}, None),
        ({"brightness": 80}, None),
        ({"brightness": 80, "transition": 2}, None),
        ({"brightness": 200}, "turn_on"),
    ],
)
async def test_only_what_the_command_names_has_to_match(demo_hass, said, held) -> None:
    house = await _house(demo_hass)
    await house.automation("turn_on", brightness=80)
    await house.voice("turn_off")

    await house.voice("turn_on", **said)

    assert house.held() == held
    expected = said.get("brightness", 80)
    assert demo_hass.states.get(ONE).attributes["brightness"] == expected


async def test_a_merging_hold_above_picks_up_what_the_release_uncovers(demo_hass) -> None:
    house = await _house(demo_hass, **{CONF_MERGE_ENABLED: True, CONF_MERGE_DOWN: True})
    await house.automation("turn_on", brightness=80)
    await house.voice("turn_on", brightness=200)
    await house.automation("turn_on", priority=PRI_AUTO_EMERGENCY)
    assert demo_hass.states.get(ONE).attributes["brightness"] == 200

    await house.voice("turn_on", brightness=80)

    assert house.held() is None
    assert demo_hass.states.get(ONE).attributes["brightness"] == 80


# ---- Automations that mirror the command ----


@pytest.fixture
async def mirror(demo_hass) -> None:
    """The light follows a switch, the way a sync automation would do it."""
    assert await async_setup_component(
        demo_hass,
        "automation",
        {
            "automation": [
                {
                    "alias": f"Mirror {state}",
                    "trigger": {"platform": "state", "entity_id": SWITCH, "to": state},
                    "action": {"action": f"light.turn_{state}", "target": {"entity_id": ONE}},
                }
                for state in ("on", "off")
            ]
        },
    )
    await demo_hass.async_block_till_done()


async def _voice_both(house: House, service: str) -> None:
    """One spoken command: the light first, then the switch, on the same context."""
    context = Context(user_id=house.user_id)
    for entity_id in (ONE, SWITCH):
        await house.hass.services.async_call(
            entity_id.split(".")[0], service, {"entity_id": entity_id}, blocking=True, context=context
        )
    await house.hass.async_block_till_done()


async def _both_off(hass) -> House:
    house = await _house(hass)
    await house.automation("turn_off")
    await hass.services.async_call("switch", "turn_off", {"entity_id": SWITCH}, blocking=True)
    await hass.async_block_till_done()
    return house


async def test_a_mirror_of_the_users_own_command_does_not_stop_the_release(
    mirror, demo_hass
) -> None:
    house = await _both_off(demo_hass)
    await _voice_both(house, "turn_on")
    assert house.held() == "turn_on"
    assert house.held(PRI_DEFAULT) == "turn_on", "the mirror should have written Default"

    await _voice_both(house, "turn_off")

    assert house.held() is None
    assert house.held(PRI_DEFAULT) == "turn_off"
    assert house.state() == "off"


async def test_a_mirror_does_not_count_as_agreeing_either(mirror, demo_hass) -> None:
    """Asking twice must not drop the hold just because the first time was echoed."""
    house = await _both_off(demo_hass)
    await _voice_both(house, "turn_on")

    await house.voice("turn_on")
    assert house.held() == "turn_on"
    await house.voice("turn_on", brightness=200)
    assert house.held() == "turn_on"

    await house.voice("turn_off")
    assert house.held() is None
    assert house.state() == "off"


async def test_an_independent_command_after_the_mirror_is_a_real_request(
    mirror, demo_hass
) -> None:
    house = await _both_off(demo_hass)
    await _voice_both(house, "turn_on")
    await house.automation("turn_on")

    await house.voice("turn_off")

    assert house.held() == "turn_off"


async def test_once_the_hold_is_gone_its_mirror_is_an_ordinary_default(
    mirror, demo_hass
) -> None:
    house = await _both_off(demo_hass)
    await _voice_both(house, "turn_on")
    await demo_hass.services.async_call(
        DOMAIN, "relinquish", {"entity_id": ONE, "priority": PRI_MANUAL}, blocking=True
    )
    assert house.state() == "on"

    await house.voice("turn_off")

    assert house.held() == "turn_off"
    assert house.state() == "off"


# ---- Whose hold it is ----


@pytest.mark.parametrize("command", ["turn_on", "turn_off"])
async def test_a_hold_someone_else_set_is_not_released(demo_hass, command) -> None:
    house = await _house(demo_hass)
    await house.automation("turn_off")
    await house.automation(command, priority=PRI_MANUAL)

    await house.voice("turn_off")

    assert house.held() == "turn_off"


async def test_a_member_someone_else_holds_stays_held_when_its_group_lets_go(
    group, demo_hass
) -> None:
    house = await _house(demo_hass)
    await house.automation("turn_off", GROUP)
    await house.automation("turn_off", TWO, priority=PRI_MANUAL)

    await house.voice("turn_off", GROUP)

    assert house.held(entity_id=ONE) is None
    assert house.held(entity_id=TWO) == "turn_off"


async def test_a_hold_restored_from_storage_is_still_its_users(demo_hass) -> None:
    house = await _house(demo_hass)
    await house.automation("turn_off")
    await house.voice("turn_on")
    array = house.entry.runtime_data.async_peek_array(ONE)
    house.entry.runtime_data._arrays[ONE] = type(array).from_storage(ONE, array.to_storage())

    await house.voice("turn_off")

    assert house.held() is None


async def test_a_user_added_after_startup_can_release_their_first_hold(demo_hass) -> None:
    """Their name is not cached yet, so the first write is attributed by id and the next by name."""
    house = await _house(demo_hass)
    late = await demo_hass.auth.async_create_system_user("Late", group_ids=[GROUP_ID_ADMIN])
    demo_hass.config_entries.async_update_entry(
        house.entry,
        options={
            **house.entry.options,
            CONF_USER_PRIORITIES: {
                late.id: {"priority": PRI_MANUAL, "release_when_undone": True}
            },
        },
    )
    await demo_hass.async_block_till_done()
    house.user_id = late.id
    await house.automation("turn_off")

    await house.voice("turn_on")
    await house.voice("turn_off")

    assert house.held() is None


# ---- When it does not apply ----


async def test_without_the_option_undoing_a_hold_keeps_holding(demo_hass) -> None:
    house = await _house(demo_hass, release=False)
    await house.automation("turn_off")
    await house.voice("turn_on")
    await house.voice("turn_off")

    assert house.held() == "turn_off"


@pytest.mark.parametrize("fields", [{"priority": PRI_MANUAL}, {"priority_ttl": 600}])
async def test_a_command_that_asks_for_a_hold_gets_one(demo_hass, fields) -> None:
    house = await _house(demo_hass)
    await house.automation("turn_off")

    await house.voice("turn_off", **fields)

    assert house.held() == "turn_off"


# ---- Groups ----


async def test_undoing_a_group_hold_releases_the_group_and_its_members(
    group, demo_hass
) -> None:
    house = await _house(demo_hass)
    await house.automation("turn_off", GROUP)
    await house.voice("turn_on", GROUP)
    assert [house.held(entity_id=e) for e in (GROUP, ONE, TWO)] == ["turn_on"] * 3

    await house.voice("turn_off", GROUP)

    assert [house.held(entity_id=e) for e in (GROUP, ONE, TWO)] == [None] * 3
    assert [house.state(e) for e in (ONE, TWO)] == ["off", "off"]


async def test_a_member_something_wants_on_is_held_off_when_its_group_lets_go(
    group, demo_hass
) -> None:
    house = await _house(demo_hass)
    await house.automation("turn_off", GROUP)
    await house.voice("turn_on", GROUP)
    await house.automation("turn_on", TWO)

    await house.voice("turn_off", GROUP)

    assert house.held(entity_id=ONE) is None
    assert house.held(entity_id=TWO) == "turn_off"
    assert [house.state(e) for e in (ONE, TWO)] == ["off", "off"]


async def test_a_group_lets_go_when_every_member_agrees(group, demo_hass) -> None:
    """Members commanded one at a time leave the group's own Default out of date."""
    house = await _house(demo_hass)
    await house.automation("turn_on", GROUP)
    await house.automation("turn_off", [ONE, TWO])
    await house.voice("turn_on", GROUP)

    await house.voice("turn_off", GROUP)

    assert [house.held(entity_id=e) for e in (GROUP, ONE, TWO)] == [None] * 3
    assert [house.state(e) for e in (ONE, TWO)] == ["off", "off"]


async def test_members_of_an_excluded_group_still_let_go(group, demo_hass) -> None:
    house = await _house(demo_hass, **{CONF_EXCLUDED_ENTITIES: [GROUP]})
    await house.automation("turn_off", [ONE, TWO])
    await house.voice("turn_on", GROUP)
    assert house.held() == "turn_on"

    await house.voice("turn_off", GROUP)

    assert [house.held(entity_id=e) for e in (ONE, TWO)] == [None, None]


async def test_an_automation_never_releases_someone_elses_hold(demo_hass) -> None:
    house = await _house(demo_hass)
    await house.automation("turn_off")
    await house.voice("turn_on")

    await house.automation("turn_off")

    assert house.held() == "turn_on"
    assert house.held(PRI_DEFAULT) == "turn_off"
