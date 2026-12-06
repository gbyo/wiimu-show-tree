"""Diagnostics for the WiiMu Show Tree integration.

Addresses and device identifiers are redacted so the download can be shared
in a public issue.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from . import TreeConfigEntry
from .const import CONF_RAOP_NAME, DOMAIN, HARDWARE_VERIFIED_EFFECTS

TO_REDACT = {CONF_HOST, CONF_RAOP_NAME, "unique_id", "title"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: TreeConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    integration = await async_get_integration(hass, DOMAIN)
    return {
        "integration_version": str(integration.version),
        "entry": async_redact_data(
            {
                "title": entry.title,
                "unique_id": entry.unique_id,
                "has_stable_identifier": entry.unique_id is not None,
                "source": entry.source,
                "data": dict(entry.data),
                "options": dict(entry.options),
            },
            TO_REDACT,
        ),
        "device": entry.runtime_data.diagnostics(),
        "hardware_verified_effects": sorted(HARDWARE_VERIFIED_EFFECTS),
    }
