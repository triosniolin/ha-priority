"""The pip requirements the test rig needs, derived from installed core.

`async_get_all_descriptions` imports every base component, and pip ignores core's own pins, so
both are read from the manifests rather than listed by hand. Run after core is installed:

    python tests/shim_requirements.py | xargs -r pip install
"""

from __future__ import annotations

import json
import pathlib

import homeassistant

# Copied from core's `_base_components`, which cannot be called until these are installed.
# test_core_contract.py asserts the two stay equal.
BASE_COMPONENTS = [
    "ai_task",
    "alarm_control_panel",
    "assist_satellite",
    "calendar",
    "camera",
    "climate",
    "cover",
    "fan",
    "humidifier",
    "light",
    "lock",
    "media_player",
    "notify",
    "remote",
    "siren",
    "todo",
    "update",
    "vacuum",
    "water_heater",
]

# The pytest rig patches habluetooth internals, so an unpinned newer release breaks every test.
RIG_COMPONENTS = ["bluetooth"]


def shim_requirements() -> set[str]:
    """Requirements of the base and rig components, and of everything they depend on."""
    components = pathlib.Path(homeassistant.__file__).parent / "components"
    seen: set[str] = set()
    requirements: set[str] = set()
    pending = BASE_COMPONENTS + RIG_COMPONENTS
    while pending:
        component = pending.pop()
        if component in seen:
            continue
        seen.add(component)
        manifest = components / component / "manifest.json"
        if not manifest.exists():
            continue
        data = json.loads(manifest.read_text())
        requirements.update(data.get("requirements", []))
        pending.extend(data.get("dependencies", []))
    return requirements


if __name__ == "__main__":
    print("\n".join(sorted(shim_requirements())))
