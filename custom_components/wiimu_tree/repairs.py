"""Native Repairs flow for a tree that has lost connectivity."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.repairs import RepairsFlow
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult

from .config_flow import async_test_tree, normalize_host
from .const import CONF_RAOP_NAME, DOMAIN, WEB_PORT
from .discovery import async_discover_trees, async_lookup_raop_identity
from .protocol import async_tcp_reachable


class ReconnectTreeFlow(RepairsFlow):
    """Find the same tree again or verify a replacement address."""

    def __init__(self, entry_id: str) -> None:
        self._entry_id = entry_id

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Try safe discovery first, then let the user enter an address."""
        entry = self.hass.config_entries.async_get_entry(self._entry_id)
        if entry is None:
            return self.async_create_entry(data={})
        if entry.unique_id:
            for host, identity in await async_discover_trees(self.hass):
                if identity.device_id == entry.unique_id and await async_tcp_reachable(
                    host, WEB_PORT
                ):
                    if any(
                        other.entry_id != entry.entry_id
                        and other.data.get(CONF_HOST) == host
                        for other in self.hass.config_entries.async_entries(DOMAIN)
                    ):
                        continue
                    self.hass.config_entries.async_update_entry(
                        entry, data={**entry.data, CONF_HOST: host}
                    )
                    return self.async_create_entry(data={})
        return await self.async_step_address()

    async def async_step_address(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Confirm the address with an explicit lighting test."""
        entry = self.hass.config_entries.async_get_entry(self._entry_id)
        if entry is None:
            return self.async_create_entry(data={})
        errors: dict[str, str] = {}
        if user_input is not None:
            host = normalize_host(user_input[CONF_HOST])
            if host is None:
                errors[CONF_HOST] = "invalid_host"
            elif any(
                other.entry_id != entry.entry_id and other.data.get(CONF_HOST) == host
                for other in self.hass.config_entries.async_entries(DOMAIN)
            ):
                errors[CONF_HOST] = "host_in_use"
            else:
                identity = await async_lookup_raop_identity(self.hass, host)
                if identity is not None and entry.unique_id not in (None, identity.device_id):
                    errors["base"] = "different_device"
                elif identity is not None and any(
                    other.entry_id != entry.entry_id and other.unique_id == identity.device_id
                    for other in self.hass.config_entries.async_entries(DOMAIN)
                ):
                    errors["base"] = "different_device"
                elif error := await async_test_tree(host):
                    errors["base"] = error
                else:
                    data = {**entry.data, CONF_HOST: host}
                    if identity is not None:
                        data[CONF_RAOP_NAME] = identity.friendly_name
                    self.hass.config_entries.async_update_entry(
                        entry, data=data, unique_id=entry.unique_id or (
                            identity.device_id if identity is not None else None
                        )
                    )
                    return self.async_create_entry(data={})
        return self.async_show_form(
            step_id="address",
            data_schema=vol.Schema({
                vol.Required(CONF_HOST, default=entry.data[CONF_HOST]): str,
            }),
            errors=errors,
        )


async def async_create_fix_flow(
    hass: HomeAssistant,
    issue_id: str,
    data: dict[str, str | int | float | None] | None,
) -> RepairsFlow:
    """Return the repair flow for this tree."""
    return ReconnectTreeFlow(str((data or {}).get("entry_id", "")))
