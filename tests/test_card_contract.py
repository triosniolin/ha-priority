"""What the card relies on: the same service table, and the caller's own level."""

from __future__ import annotations

import re
from pathlib import Path

from homeassistant.core import Context

from custom_components.priority.const import (
    ARBITRATED_SERVICES,
    CONF_USER_PRIORITIES,
    DOMAIN,
    PRI_DEFAULT,
    PRI_MANUAL,
)

CARD = (
    Path(__file__).parent.parent
    / "custom_components/priority/frontend/priority-card.js"
).read_text()


def test_the_card_lists_the_same_domains_and_services() -> None:
    domains = re.search(r"const ARBITRATED_DOMAINS = new Set\(\[(.*?)\]\)", CARD, re.DOTALL)
    table = re.search(r"const ARBITRATED_SERVICES = \{(.*?)\n\};", CARD, re.DOTALL)
    services = {
        domain: frozenset(re.findall(r'"(\w+)"', names))
        for domain, names in re.findall(r"(\w+): \[(.*?)\]", table[1], re.DOTALL)
    }

    assert services == ARBITRATED_SERVICES
    assert set(re.findall(r'"(\w+)"', domains[1])) == set(ARBITRATED_SERVICES)


async def test_get_reports_the_level_the_caller_commands_at(
    demo_hass, priority_entry, hass_admin_user
) -> None:
    async def default_for(context: Context) -> int:
        response = await demo_hass.services.async_call(
            DOMAIN,
            "get",
            {"entity_id": "light.one"},
            blocking=True,
            context=context,
            return_response=True,
        )
        return response["default_priority"]

    user = Context(user_id=hass_admin_user.id)
    assert await default_for(user) == PRI_DEFAULT

    priority_entry.runtime_data.async_update_options(
        {
            **priority_entry.options,
            CONF_USER_PRIORITIES: {hass_admin_user.id: {"priority": PRI_MANUAL}},
        }
    )
    assert await default_for(user) == PRI_MANUAL
    assert await default_for(Context()) == PRI_DEFAULT
