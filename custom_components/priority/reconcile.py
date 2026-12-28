"""One-shot re-drive of emergency holds (levels 1 and 2) after a restart.

Nothing observed a change made during downtime, so an emergency hold is re-issued once per start.
Levels 3 and up are not: commanding devices on every boot would be too surprising there. It is
unconditional because a wrong "it already agrees" would silently skip an emergency hold.
"""

from __future__ import annotations

import logging

from homeassistant.const import (
    EVENT_HOMEASSISTANT_STARTED,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later

from .const import PRI_AUTO_EMERGENCY, RECONCILE_DELAY_SECONDS
from .store import PriorityManager

_LOGGER = logging.getLogger(__name__)

_IGNORED_STATES = frozenset({STATE_UNAVAILABLE, STATE_UNKNOWN})


@callback
def async_schedule_startup_reconcile(
    hass: HomeAssistant, manager: PriorityManager
) -> CALLBACK_TYPE:
    """Arrange one pass after this start; none on a reload, which has no downtime. Returns a cancel."""
    if hass.is_running:
        _LOGGER.debug("Priority: not a restart, skipping startup reconciliation")
        return lambda: None

    cancel_delay: CALLBACK_TYPE | None = None
    fired = False

    async def _reconcile(_now) -> None:
        nonlocal cancel_delay
        cancel_delay = None
        await async_reconcile_emergency_holds(hass, manager)

    @callback
    def _on_started(_event: Event) -> None:
        # Platforms are set up by now, but a device can still be mid-handshake.
        nonlocal cancel_delay, fired
        fired = True
        cancel_delay = async_call_later(hass, RECONCILE_DELAY_SECONDS, _reconcile)

    cancel_listen = hass.bus.async_listen_once(
        EVENT_HOMEASSISTANT_STARTED, _on_started
    )

    @callback
    def _cancel() -> None:
        # Cancelling a listen_once that has already fired logs an "unknown job listener" error.
        if not fired:
            cancel_listen()
        if cancel_delay is not None:
            cancel_delay()

    return _cancel


async def async_reconcile_emergency_holds(
    hass: HomeAssistant, manager: PriorityManager
) -> int:
    """Re-drive every entity held at level 1 or 2. Returns how many were driven."""
    driven = 0
    for entity_id in sorted(manager.async_overridden()):
        array = manager.async_peek_array(entity_id)
        if array is None:
            continue
        held = array.effective_priority()
        if held is None or held > PRI_AUTO_EMERGENCY:
            continue

        state = hass.states.get(entity_id)
        if state is None or state.state in _IGNORED_STATES:
            # The observer re-drives it when it returns from unavailable.
            _LOGGER.debug(
                "Priority: %s held at %s but not available, leaving it to the "
                "observer",
                entity_id,
                held,
            )
            continue

        if not manager.async_may_resend(entity_id):
            continue

        await manager.async_drive_effective(entity_id)
        driven += 1

    if driven:
        _LOGGER.info(
            "Priority re-drove %s emergency override(s) after restart", driven
        )
    return driven
