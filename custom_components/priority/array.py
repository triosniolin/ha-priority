"""The priority array: one slot per level, lowest-numbered occupied slot drives the device.

A slot holds a whole service call, not a BACnet value, because HA entities are multi-property
(`light.turn_on` carries brightness and colour together). Lights can opt into per-attribute
blending on top of that; see merge.py.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Self

from homeassistant.core import Context
from homeassistant.util import dt as dt_util

from .const import (
    MAX_PRIORITY,
    MIN_PRIORITY,
    NUM_SLOTS,
    PERSISTED_PRIORITIES,
    PRI_DEFAULT,
)


@dataclass(slots=True)
class Slot:
    """A single commanded value in the array."""

    domain: str
    # Already resolved away from `toggle`.
    service: str
    # Target and priority fields already stripped.
    data: dict[str, Any]
    written_at: datetime
    # Best-effort: "user:<name>", or an automation/script entity id.
    written_by: str | None = None
    # None holds until relinquished.
    expires_at: datetime | None = None
    # None defers to the option; stored only when set, so older versions read it as unset.
    merge_down: bool | None = None
    # Neither is stored, so a hold restored after a restart just counts every Default as genuine.
    context: Context | None = field(default=None, compare=False, repr=False)
    # At Default only: (level of the hold that caused this write, the command it replaced).
    echo: tuple[int, Slot] | None = field(default=None, compare=False, repr=False)

    def is_expired(self, now: datetime | None = None) -> bool:
        if self.expires_at is None:
            return False
        return (now or dt_util.utcnow()) >= self.expires_at

    def as_dict(self) -> dict[str, Any]:
        raw = {
            "domain": self.domain,
            "service": self.service,
            "data": self.data,
            "written_at": self.written_at.isoformat(),
            "written_by": self.written_by,
            "expires_at": (
                None if self.expires_at is None else self.expires_at.isoformat()
            ),
        }
        if self.merge_down is not None:
            raw["merge_down"] = self.merge_down
        return raw

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> Self | None:
        """Rebuild from storage, tolerating anything malformed."""
        try:
            written_at = dt_util.parse_datetime(raw["written_at"])
            if written_at is None:
                return None
            expires_raw = raw.get("expires_at")
            expires_at = (
                dt_util.parse_datetime(expires_raw) if expires_raw else None
            )
            return cls(
                domain=raw["domain"],
                service=raw["service"],
                data=dict(raw["data"]),
                written_at=written_at,
                written_by=raw.get("written_by"),
                expires_at=expires_at,
                merge_down=(
                    merge_down
                    if isinstance(merge_down := raw.get("merge_down"), bool)
                    else None
                ),
            )
        except (KeyError, TypeError, ValueError):
            return None


def _slot_index(priority: int) -> int:
    if not MIN_PRIORITY <= priority <= MAX_PRIORITY:
        raise ValueError(
            f"priority must be between {MIN_PRIORITY} and {MAX_PRIORITY}, got {priority}"
        )
    return priority - MIN_PRIORITY


@dataclass(slots=True)
class PriorityArray:
    """The command slots for one entity."""

    entity_id: str
    slots: list[Slot | None] = field(
        default_factory=lambda: [None] * NUM_SLOTS
    )

    def get(self, priority: int) -> Slot | None:
        return self.slots[_slot_index(priority)]

    def write(self, priority: int, slot: Slot) -> None:
        if priority == PRI_DEFAULT:
            slot.echo = self._echo_of(slot)
        self.slots[_slot_index(priority)] = slot

    def _echo_of(self, slot: Slot) -> tuple[int, Slot] | None:
        """An automation's context names the one that triggered it, which is how a mirror shows."""
        previous = self.get(PRI_DEFAULT)
        if previous is None or slot.context is None or slot.context.parent_id is None:
            return None
        for priority in range(MIN_PRIORITY, PRI_DEFAULT):
            held = self.get(priority)
            if held is None or held.context is None or held.context.id != slot.context.parent_id:
                continue
            if previous.echo is not None and previous.echo[0] == priority:
                return previous.echo
            return priority, previous
        return None

    def drop_echo(self, priority: int) -> None:
        """Put back the Default that a mirror of the hold at ``priority`` replaced."""
        default = self.get(PRI_DEFAULT)
        if default is not None and default.echo is not None and default.echo[0] == priority:
            self.slots[_slot_index(PRI_DEFAULT)] = default.echo[1]

    def clear(self, priority: int) -> bool:
        """Empty a slot. Returns True if it held anything."""
        index = _slot_index(priority)
        had_value = self.slots[index] is not None
        self.slots[index] = None
        default = self.get(PRI_DEFAULT)
        if default is not None and default.echo is not None and default.echo[0] == priority:
            default.echo = None
        return had_value

    def effective(self, now: datetime | None = None) -> tuple[int, Slot] | None:
        """Winning (priority, slot); skips expired slots so a late timer cannot hold control."""
        for index, slot in enumerate(self.slots):
            if slot is not None and not slot.is_expired(now):
                return index + MIN_PRIORITY, slot
        return None

    def lowest_occupied(self) -> int | None:
        """Ignores expiry: a firing lease is already expired, so effective() would skip it."""
        for index, slot in enumerate(self.slots):
            if slot is not None:
                return index + MIN_PRIORITY
        return None

    def purge_expired(self, now: datetime | None = None) -> list[int]:
        """Drop every lapsed slot. Returns the priorities that were cleared."""
        cleared: list[int] = []
        for index, slot in enumerate(self.slots):
            if slot is not None and slot.is_expired(now):
                self.clear(index + MIN_PRIORITY)
                cleared.append(index + MIN_PRIORITY)
        return cleared

    def below(self, priority: int, now: datetime | None = None) -> list[Slot]:
        """Live slots under ``priority``, highest first."""
        return [
            slot
            for slot in self.slots[_slot_index(priority) + 1 :]
            if slot is not None and not slot.is_expired(now)
        ]

    def already_wanted_below(self, priority: int, service: str, data: dict[str, Any]) -> bool:
        """Whether releasing ``priority`` would fall to this command, or one that includes it."""
        if not (below := self.below(priority)):
            return False
        slot = below[0]
        if slot.echo is not None and slot.echo[0] == priority:
            slot = slot.echo[1]
        wanted = {key: value for key, value in data.items() if key != "transition"}
        return slot.service == service and wanted.items() <= slot.data.items()

    def effective_priority(self) -> int | None:
        winner = self.effective()
        return None if winner is None else winner[0]

    def wins(self, priority: int) -> bool:
        """Ties win, so a writer can update its own command without relinquishing first."""
        current = self.effective_priority()
        return current is None or priority <= current

    def is_empty(self) -> bool:
        return all(slot is None for slot in self.slots)

    def as_dict(self, names: Mapping[int, str]) -> dict[str, Any]:
        """Full snapshot for the `get` service."""
        winner = self.effective()
        return {
            "entity_id": self.entity_id,
            "effective_priority": None if winner is None else winner[0],
            "effective_priority_name": (
                None if winner is None else names[winner[0]]
            ),
            "effective_command": None if winner is None else winner[1].as_dict(),
            "slots": {
                str(index + MIN_PRIORITY): (None if slot is None else slot.as_dict())
                for index, slot in enumerate(self.slots)
            },
        }

    def to_storage(self) -> dict[str, Any]:
        """Every override level, and Default only under one.

        Alone, Default is re-derived from the device's come-online report; under a hold the
        device comes up showing the hold, so Default has to be remembered.
        """
        slots = {
            str(priority): slot.as_dict()
            for priority in PERSISTED_PRIORITIES
            if (slot := self.get(priority)) is not None
        }
        if slots and (default := self.get(PRI_DEFAULT)) is not None:
            slots[str(PRI_DEFAULT)] = default.as_dict()
        return {"slots": slots}

    @classmethod
    def from_storage(cls, entity_id: str, raw: dict[str, Any]) -> Self:
        """Drops anything that no longer parses, or that this entity's domain could not obey."""
        array = cls(entity_id=entity_id)
        entity_domain = entity_id.split(".", 1)[0]
        for key, value in (raw.get("slots") or {}).items():
            try:
                priority = int(key)
            except (TypeError, ValueError):
                continue
            if priority not in PERSISTED_PRIORITIES and priority != PRI_DEFAULT:
                continue
            slot = Slot.from_dict(value)
            if slot is not None and slot.domain == entity_domain:
                array.write(priority, slot)
        return array
