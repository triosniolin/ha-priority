"""Default levels for particular users: what they apply to, and how the form edits them."""

from __future__ import annotations

import pytest
from homeassistant.auth.const import GROUP_ID_ADMIN
from homeassistant.core import Context
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.priority.const import (
    ATTR_PRIORITY,
    CONF_DEFAULT_AUTOMATION_PRIORITY,
    CONF_DEFAULT_USER_PRIORITY,
    CONF_PRIORITY_NAMES,
    CONF_SCOPE,
    CONF_USER_PRIORITIES,
    CONFIG_MINOR_VERSION,
    DOMAIN,
    PRI_AUTO,
    PRI_DEFAULT,
    PRI_MANUAL,
    PRI_SCHEDULED,
    PRIORITY_NAMES,
    SCOPE_ALL,
)

LIGHT = "light.one"


async def _setup(hass, **options) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        options={CONF_SCOPE: SCOPE_ALL, **options},
        unique_id=DOMAIN,
        minor_version=CONFIG_MINOR_VERSION,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _form(rows: list[dict[str, str]]) -> dict:
    return {
        CONF_SCOPE: SCOPE_ALL,
        CONF_DEFAULT_USER_PRIORITY: str(PRI_DEFAULT),
        CONF_DEFAULT_AUTOMATION_PRIORITY: str(PRI_DEFAULT),
        CONF_USER_PRIORITIES: rows,
        "track_out_of_band": True,
        CONF_PRIORITY_NAMES: {f"level_{p}": n for p, n in PRIORITY_NAMES.items()},
    }


def _shown_rows(result) -> list[dict[str, str]]:
    key = next(k for k in result["data_schema"].schema if k == CONF_USER_PRIORITIES)
    return key.default()


async def _level_written(hass, context: Context, **data) -> int:
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": LIGHT, **data}, blocking=True, context=context
    )
    resp = await hass.services.async_call(
        DOMAIN, "get", {"entity_id": LIGHT}, blocking=True, return_response=True
    )
    return resp["arrays"][LIGHT]["effective_priority"]


# ---- Arbitration ----


async def test_a_listed_user_writes_at_their_own_level(demo_hass) -> None:
    voice = await demo_hass.auth.async_create_system_user(
        "Voice", group_ids=[GROUP_ID_ADMIN]
    )
    await _setup(demo_hass, **{CONF_USER_PRIORITIES: {voice.id: {"priority": PRI_MANUAL}}})

    assert await _level_written(demo_hass, Context(user_id=voice.id)) == PRI_MANUAL


async def test_an_explicit_priority_beats_the_users_level(demo_hass) -> None:
    voice = await demo_hass.auth.async_create_system_user(
        "Voice", group_ids=[GROUP_ID_ADMIN]
    )
    await _setup(demo_hass, **{CONF_USER_PRIORITIES: {voice.id: {"priority": PRI_MANUAL}}})

    level = await _level_written(
        demo_hass, Context(user_id=voice.id), **{ATTR_PRIORITY: PRI_SCHEDULED}
    )
    assert level == PRI_SCHEDULED


async def test_unlisted_users_and_automations_keep_the_general_defaults(demo_hass) -> None:
    entry = await _setup(
        demo_hass,
        **{
            CONF_DEFAULT_USER_PRIORITY: PRI_MANUAL,
            CONF_DEFAULT_AUTOMATION_PRIORITY: PRI_AUTO,
            CONF_USER_PRIORITIES: {"flows": {"priority": PRI_DEFAULT}},
        },
    )
    default = entry.runtime_data.async_default_priority

    assert default(Context(user_id="flows")) == PRI_DEFAULT
    assert default(Context(user_id="ada")) == PRI_MANUAL
    assert default(Context()) == PRI_AUTO


# ---- The form ----


async def test_the_form_saves_names_as_user_ids_and_shows_them_as_names(demo_hass) -> None:
    flows = await demo_hass.auth.async_create_user("Flows")
    voice = await demo_hass.auth.async_create_system_user("Voice")
    entry = await _setup(demo_hass)
    options = demo_hass.config_entries.options

    result = await options.async_init(entry.entry_id)
    assert _shown_rows(result) == []
    rows = [
        {"user": "Flows", "priority": "8 - Default", "release_when_undone": False},
        {"user": "Voice", "priority": "3 - Manual", "release_when_undone": True},
    ]
    result = await options.async_configure(result["flow_id"], _form(rows))

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_USER_PRIORITIES] == {
        flows.id: {"priority": PRI_DEFAULT},
        voice.id: {"priority": PRI_MANUAL, "release_when_undone": True},
    }
    assert _shown_rows(await options.async_init(entry.entry_id)) == rows


async def test_an_empty_list_is_not_stored(demo_hass) -> None:
    ada = await demo_hass.auth.async_create_user("Ada")
    entry = await _setup(demo_hass, **{CONF_USER_PRIORITIES: {ada.id: {"priority": PRI_MANUAL}}})
    options = demo_hass.config_entries.options

    result = await options.async_init(entry.entry_id)
    await options.async_configure(result["flow_id"], _form([]))

    assert CONF_USER_PRIORITIES not in entry.options


async def test_the_same_user_twice_is_refused_and_the_rows_are_kept(demo_hass) -> None:
    await demo_hass.auth.async_create_user("Ada")
    entry = await _setup(demo_hass)
    options = demo_hass.config_entries.options
    rows = [
        {"user": "Ada", "priority": "3 - Manual"},
        {"user": "Ada", "priority": "7 - Scheduled"},
    ]

    result = await options.async_init(entry.entry_id)
    result = await options.async_configure(result["flow_id"], _form(rows))

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "duplicate_users"}
    assert [row["priority"] for row in _shown_rows(result)] == ["3 - Manual", "7 - Scheduled"]


async def test_users_who_share_a_name_can_be_told_apart(demo_hass) -> None:
    users = [await demo_hass.auth.async_create_user("Ada") for _ in range(2)]
    entry = await _setup(
        demo_hass, **{CONF_USER_PRIORITIES: {user.id: {"priority": PRI_MANUAL} for user in users}}
    )
    options = demo_hass.config_entries.options

    result = await options.async_init(entry.entry_id)
    rows = _shown_rows(result)
    assert len({row["user"] for row in rows}) == 2
    await options.async_configure(result["flow_id"], _form(rows))

    assert entry.options[CONF_USER_PRIORITIES] == {
        user.id: {"priority": PRI_MANUAL} for user in users
    }


async def test_a_deleted_user_survives_an_unrelated_edit(demo_hass) -> None:
    entry = await _setup(demo_hass, **{CONF_USER_PRIORITIES: {"gone": {"priority": PRI_MANUAL}}})
    options = demo_hass.config_entries.options

    result = await options.async_init(entry.entry_id)
    await options.async_configure(result["flow_id"], _form(_shown_rows(result)))

    assert entry.options[CONF_USER_PRIORITIES] == {"gone": {"priority": PRI_MANUAL}}


async def test_renaming_a_level_in_the_same_save_keeps_the_users_level(demo_hass) -> None:
    """The rows carry the level's old name, because the form was drawn before the rename."""
    ada = await demo_hass.auth.async_create_user("Ada")
    entry = await _setup(demo_hass)
    options = demo_hass.config_entries.options

    result = await options.async_init(entry.entry_id)
    form = _form([{"user": "Ada", "priority": "3 - Manual"}])
    form[CONF_PRIORITY_NAMES]["level_3"] = "Hands on"
    await options.async_configure(result["flow_id"], form)

    assert entry.options[CONF_USER_PRIORITIES] == {ada.id: {"priority": PRI_MANUAL}}
    shown = _shown_rows(await options.async_init(entry.entry_id))
    assert [row["priority"] for row in shown] == ["3 - Hands on"]


@pytest.mark.parametrize("bad", [{"user": "Nobody", "priority": "3 - Manual"}, {"user": "Ada"}])
async def test_an_incomplete_or_unknown_row_is_rejected(demo_hass, bad) -> None:
    await demo_hass.auth.async_create_user("Ada")
    entry = await _setup(demo_hass)
    options = demo_hass.config_entries.options

    result = await options.async_init(entry.entry_id)
    assert _shown_rows(result) == []
    with pytest.raises(InvalidData):
        await options.async_configure(result["flow_id"], _form([bad]))
