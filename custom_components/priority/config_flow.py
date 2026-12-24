"""Config flow for priority command arbitration."""

from __future__ import annotations

from collections import Counter
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryBaseFlow,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector

from .const import (
    ARBITRATED_SERVICES,
    CONF_DEFAULT_AUTOMATION_PRIORITY,
    CONF_DEFAULT_USER_PRIORITY,
    CONF_EXCLUDED_ENTITIES,
    CONF_MANAGED_AREAS,
    CONF_MANAGED_ENTITIES,
    CONF_MANAGED_LABELS,
    CONF_MERGE_DOWN,
    CONF_MERGE_ENABLED,
    CONF_PRIORITY_NAMES,
    CONF_RELEASE_WHEN_UNDONE,
    CONF_SCOPE,
    CONF_TRACK_OUT_OF_BAND,
    CONF_USER_PRIORITIES,
    CONFIG_MINOR_VERSION,
    DEFAULT_AUTOMATION_PRIORITY,
    DEFAULT_MERGE_DOWN,
    DEFAULT_MERGE_ENABLED,
    DEFAULT_SCOPE,
    DEFAULT_TRACK_OUT_OF_BAND,
    DEFAULT_USER_PRIORITY,
    DOMAIN,
    MAX_PRIORITY,
    MIN_PRIORITY,
    PRI_DEFAULT,
    PRIORITY_NAMES,
    SCOPE_ALL,
    SCOPE_SELECTED,
    priority_names,
)

_ROW_USER = "user"
_ROW_LEVEL = "priority"
_ROW_RELEASE = CONF_RELEASE_WHEN_UNDONE


def _level_key(priority: int) -> str:
    return f"level_{priority}"


def _level_label(names: dict[int, str], priority: int) -> str:
    return f"{priority} - {names[priority]}"


def _row_level(row: dict[str, Any]) -> int:
    """The number alone, since a rename in the same save changes the rest of the label."""
    return int(row[_ROW_LEVEL].split(" ", 1)[0])


def _priority_selector(names: dict[int, str]) -> selector.SelectSelector:
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[
                selector.SelectOptionDict(
                    value=str(priority), label=_level_label(names, priority)
                )
                for priority in range(MIN_PRIORITY, MAX_PRIORITY + 1)
            ],
            mode=selector.SelectSelectorMode.DROPDOWN,
        )
    )


_ENTITY_SELECTOR = selector.EntitySelector(
    selector.EntitySelectorConfig(domain=sorted(ARBITRATED_SERVICES), multiple=True)
)


def _user_selector(users: dict[str, str], names: dict[int, str]) -> selector.ObjectSelector:
    # The frontend prints a row's raw values, so they are labels here and ids only once stored.
    levels = [_level_label(names, p) for p in range(MIN_PRIORITY, MAX_PRIORITY + 1)]
    return selector.ObjectSelector(
        selector.ObjectSelectorConfig(
            multiple=True,
            translation_key=CONF_USER_PRIORITIES,
            label_field=_ROW_USER,
            description_field=_ROW_LEVEL,
            fields={
                key: {
                    "required": True,
                    "selector": selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=options, mode=selector.SelectSelectorMode.DROPDOWN
                        )
                    ),
                }
                for key, options in (
                    (_ROW_USER, list(users.values())),
                    (_ROW_LEVEL, levels),
                )
            }
            | {_ROW_RELEASE: {"required": False, "selector": selector.BooleanSelector()}},
        )
    )


def _options_schema(
    current: dict[str, Any], users: dict[str, str], rows: list[dict[str, Any]]
) -> vol.Schema:
    names = priority_names(current)
    priority_selector = _priority_selector(names)
    return vol.Schema(
        {
            vol.Required(
                CONF_SCOPE, default=current.get(CONF_SCOPE, DEFAULT_SCOPE)
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        selector.SelectOptionDict(
                            value=SCOPE_ALL, label="All supported entities"
                        ),
                        selector.SelectOptionDict(
                            value=SCOPE_SELECTED, label="Only entities I choose"
                        ),
                    ],
                    mode=selector.SelectSelectorMode.LIST,
                )
            ),
            vol.Optional(
                CONF_EXCLUDED_ENTITIES,
                default=current.get(CONF_EXCLUDED_ENTITIES, []),
            ): _ENTITY_SELECTOR,
            vol.Optional(
                CONF_MANAGED_ENTITIES,
                default=current.get(CONF_MANAGED_ENTITIES, []),
            ): _ENTITY_SELECTOR,
            vol.Optional(
                CONF_MANAGED_AREAS, default=current.get(CONF_MANAGED_AREAS, [])
            ): selector.AreaSelector(selector.AreaSelectorConfig(multiple=True)),
            vol.Optional(
                CONF_MANAGED_LABELS, default=current.get(CONF_MANAGED_LABELS, [])
            ): selector.LabelSelector(selector.LabelSelectorConfig(multiple=True)),
            vol.Required(
                CONF_DEFAULT_USER_PRIORITY,
                default=str(
                    current.get(CONF_DEFAULT_USER_PRIORITY, DEFAULT_USER_PRIORITY)
                ),
            ): priority_selector,
            vol.Optional(
                CONF_USER_PRIORITIES,
                default=[
                    {**row, _ROW_LEVEL: _level_label(names, _row_level(row))} for row in rows
                ],
            ): _user_selector(users, names),
            vol.Required(
                CONF_DEFAULT_AUTOMATION_PRIORITY,
                default=str(
                    current.get(
                        CONF_DEFAULT_AUTOMATION_PRIORITY, DEFAULT_AUTOMATION_PRIORITY
                    )
                ),
            ): priority_selector,
            vol.Required(
                CONF_TRACK_OUT_OF_BAND,
                default=current.get(
                    CONF_TRACK_OUT_OF_BAND, DEFAULT_TRACK_OUT_OF_BAND
                ),
            ): selector.BooleanSelector(),
            vol.Required(
                CONF_MERGE_ENABLED,
                default=current.get(CONF_MERGE_ENABLED, DEFAULT_MERGE_ENABLED),
            ): selector.BooleanSelector(),
            vol.Required(
                CONF_MERGE_DOWN,
                default=current.get(CONF_MERGE_DOWN, DEFAULT_MERGE_DOWN),
            ): selector.BooleanSelector(),
            vol.Required(CONF_PRIORITY_NAMES): section(
                vol.Schema(
                    {
                        # Suggested, not default: a cleared field is omitted, and a default
                        # would put the old name straight back instead of the shipped one.
                        vol.Optional(
                            _level_key(priority),
                            description={"suggested_value": names[priority]},
                        ): selector.TextSelector()
                        for priority in range(MIN_PRIORITY, MAX_PRIORITY + 1)
                    }
                ),
                {"collapsed": True},
            ),
        }
    )


def _coerce(
    user_input: dict[str, Any], users: dict[str, str]
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Options to store, and the per-user rows as entered; defaults and shipped names are left out.

    Leaving them out keeps a rollback to 0.1.x safe: it reads its own default instead of a level 8
    it has no slot for.
    """
    options = dict(user_input)
    rows = options.pop(CONF_USER_PRIORITIES, None) or []
    if rows:
        ids = {label: user_id for user_id, label in users.items()}
        options[CONF_USER_PRIORITIES] = {
            ids[row[_ROW_USER]]: {
                _ROW_LEVEL: _row_level(row),
                **({_ROW_RELEASE: True} if row.get(_ROW_RELEASE) else {}),
            }
            for row in rows
        }
    for key in (CONF_DEFAULT_USER_PRIORITY, CONF_DEFAULT_AUTOMATION_PRIORITY):
        if key in options:
            options[key] = int(options[key])
            if options[key] == PRI_DEFAULT:
                del options[key]
    for key, default in (
        (CONF_MERGE_ENABLED, DEFAULT_MERGE_ENABLED),
        (CONF_MERGE_DOWN, DEFAULT_MERGE_DOWN),
    ):
        if options.get(key, default) == default:
            options.pop(key, None)

    raw_names = options.pop(CONF_PRIORITY_NAMES, None) or {}
    custom: dict[str, str] = {}
    for priority, shipped in PRIORITY_NAMES.items():
        name = str(raw_names.get(_level_key(priority)) or "").strip()
        if name and name != shipped:
            custom[str(priority)] = name
    if custom:
        options[CONF_PRIORITY_NAMES] = custom
    return options, rows


def _duplicate_names(options: dict[str, Any]) -> bool:
    names = [name.casefold() for name in priority_names(options).values()]
    return len(set(names)) != len(names)


def _error(options: dict[str, Any], rows: list[dict[str, Any]]) -> str | None:
    if _duplicate_names(options):
        return "duplicate_names"
    if len({row[_ROW_USER] for row in rows}) != len(rows):
        return "duplicate_users"
    return None


class _UserLabels(ConfigEntryBaseFlow):
    """Names for the user picker, fixed for the life of one flow so labels map back to ids."""

    _users: dict[str, str] | None = None

    async def async_user_labels(self, current: dict[str, Any]) -> dict[str, str]:
        if self._users is not None:
            return self._users
        listed = current.get(CONF_USER_PRIORITIES) or {}
        names = {
            user.id: user.name or "Unnamed user"
            for user in await self.hass.auth.async_get_users()
            if user.is_active or user.id in listed
        }
        for user_id in listed:
            names.setdefault(user_id, "Deleted user")
        counts = Counter(names.values())
        labels = {
            user_id: name if counts[name] == 1 else f"{name} ({user_id[:8]})"
            for user_id, name in names.items()
        }
        self._users = dict(sorted(labels.items(), key=lambda item: item[1].casefold()))
        return self._users


class PriorityConfigFlow(_UserLabels, ConfigFlow, domain=DOMAIN):
    """Handle the initial setup."""

    VERSION = 1
    MINOR_VERSION = CONFIG_MINOR_VERSION

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Scope defaults to everything: installing is the decision, not a per-entity chore."""
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()

        errors: dict[str, str] = {}
        current: dict[str, Any] = {}
        rows: list[dict[str, Any]] = []
        users = await self.async_user_labels(current)
        if user_input is not None:
            current, rows = _coerce(user_input, users)
            if (error := _error(current, rows)) is None:
                return self.async_create_entry(
                    title="Priority Command Arbitration", data={}, options=current
                )
            errors["base"] = error

        return self.async_show_form(
            step_id="user", data_schema=_options_schema(current, users, rows), errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> PriorityOptionsFlow:
        """Return the options flow."""
        return PriorityOptionsFlow()


class PriorityOptionsFlow(_UserLabels, OptionsFlow):
    """Handle reconfiguration."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        current = dict(self.config_entry.options)
        users = await self.async_user_labels(current)
        rows = [
            {
                _ROW_USER: users[user_id],
                _ROW_LEVEL: str(row[_ROW_LEVEL]),
                _ROW_RELEASE: bool(row.get(_ROW_RELEASE)),
            }
            for user_id, row in (current.get(CONF_USER_PRIORITIES) or {}).items()
        ]
        if user_input is not None:
            current, rows = _coerce(user_input, users)
            if (error := _error(current, rows)) is None:
                return self.async_create_entry(data=current)
            errors["base"] = error

        return self.async_show_form(
            step_id="init", data_schema=_options_schema(current, users, rows), errors=errors
        )
