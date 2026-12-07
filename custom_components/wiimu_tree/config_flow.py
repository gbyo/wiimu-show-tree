"""Config flow for the WiiMu Show Tree integration."""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_HOST
from homeassistant.core import callback
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from .const import (
    CONF_CHECK_REACHABILITY,
    CONF_RAOP_NAME,
    CONF_REAPPLY_EFFECT,
    DEFAULT_CHECK_REACHABILITY,
    DEFAULT_REAPPLY_EFFECT,
    DOMAIN,
    SETUP_APP_URL,
    WEB_PORT,
)
from .discovery import (
    RaopIdentity,
    async_discover_trees,
    async_lookup_raop_identity,
    discovery_ipv4,
    parse_raop_name,
    usable_ipv4,
)
from .protocol import (
    TreeClient,
    TreeConnectionError,
    TreeError,
    TreeProtocolError,
    async_tcp_reachable,
)
from .recovery import async_reconcile_address

_LOGGER = logging.getLogger(__name__)

CONF_TEST_LIGHTS = "test_lights"
DEFAULT_TITLE = "Show Tree"

_HOSTNAME = re.compile(
    r"^(?=.{1,253}$)(?!-)[A-Za-z0-9-]{1,63}(?<!-)(\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))*\.?$"
)


def normalize_host(value: str) -> str | None:
    """Return a cleaned IPv4 address or host name, or None if invalid."""
    host = value.strip()
    if usable_ipv4(host):
        return host
    # Reject anything that looks like a dotted quad but is not usable.
    if re.fullmatch(r"[0-9.]+", host):
        return None
    if _HOSTNAME.match(host):
        return host.rstrip(".").lower()
    return None


async def async_test_tree(host: str) -> str | None:
    """Turn the lights on and require an acknowledgement.

    An ``OK`` reply confirms only that a device acknowledged the datagram.
    The user must visually confirm that the intended tree responds.
    Returns an error key, or ``None`` on success.
    """
    client = TreeClient(host)
    try:
        await client.async_turn_on()
    except TreeProtocolError:
        return "unexpected_reply"
    except TreeConnectionError:
        return "cannot_connect"
    except TreeError:
        return "no_acknowledgement"
    return None


def _title(identity: RaopIdentity | None) -> str:
    if identity and identity.wiimu_ssid:
        return f"{DEFAULT_TITLE} ({identity.wiimu_ssid})"
    return DEFAULT_TITLE


class TreeConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle setup of a Show Tree."""

    VERSION = 1
    MINOR_VERSION = 1

    def __init__(self) -> None:
        """Initialize."""
        self._host: str | None = None
        self._identity: RaopIdentity | None = None
        self._candidates: dict[str, tuple[str, RaopIdentity]] = {}
        self._search_task: asyncio.Task[list[tuple[str, RaopIdentity]]] | None = None

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return TreeOptionsFlow()

    # -- user-initiated discovery -----------------------------------------

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Start searching when the user adds the integration."""
        return await self.async_step_search()

    async def async_step_search(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Use Home Assistant's native progress dialog while browsing."""
        if self._search_task is None:
            self._search_task = self.hass.async_create_task(
                async_discover_trees(self.hass), eager_start=False
            )
        if not self._search_task.done():
            return self.async_show_progress(
                step_id="search",
                progress_action="searching",
                progress_task=self._search_task,
            )
        entries = self._async_current_entries(include_ignore=True)
        configured_ids = {entry.unique_id for entry in entries}
        configured_hosts = {entry.data.get(CONF_HOST) for entry in entries}
        self._candidates = {}
        for host, identity in self._search_task.result():
            if (
                discovery_ipv4(host)
                and identity.device_id not in configured_ids
                and host not in configured_hosts
            ):
                self._candidates.setdefault(identity.device_id, (host, identity))
        return self.async_show_progress_done(next_step_id="search_results")

    async def async_step_search_results(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose a discovered candidate or another setup method."""
        self._search_task = None
        if user_input is not None:
            choice = user_input["device"]
            if choice == "other":
                return await self.async_step_no_devices()
            host, identity = self._candidates[choice]
            self._async_abort_entries_match({CONF_HOST: host})
            await self.async_set_unique_id(identity.device_id, raise_on_progress=False)
            self._abort_if_unique_id_configured(updates={CONF_HOST: host})
            self._host = host
            self._identity = identity
            return await self.async_step_discovery_confirm()

        if not self._candidates:
            return await self.async_step_no_devices()

        options = {
            device_id: f"{identity.friendly_name} ({host})"
            for device_id, (host, identity) in self._candidates.items()
        }
        options["other"] = "Other setup options"
        default = next(iter(self._candidates)) if len(self._candidates) == 1 else vol.UNDEFINED
        return self.async_show_form(
            step_id="search_results",
            data_schema=vol.Schema(
                {vol.Required("device", default=default): vol.In(options)}
            ),
            description_placeholders={"count": str(len(self._candidates))},
        )

    async def async_step_no_devices(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Offer native setup alternatives, including Wi-Fi setup."""
        return self.async_show_menu(
            step_id="no_devices",
            menu_options=["search", "manual", "wifi_setup"],
        )

    async def async_step_wifi_setup(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Link to the external Wi-Fi provisioner without collecting secrets."""
        if user_input is not None:
            return await self.async_step_search()
        return self.async_show_form(
            step_id="wifi_setup",
            data_schema=vol.Schema({}),
            description_placeholders={"setup_url": SETUP_APP_URL},
        )

    # -- manual ----------------------------------------------------------

    async def async_step_manual(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a tree by address."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = normalize_host(user_input[CONF_HOST])
            if host is None:
                errors[CONF_HOST] = "invalid_host"
            else:
                self._async_abort_entries_match({CONF_HOST: host})
                identity = await async_lookup_raop_identity(self.hass, host)
                if identity is not None and any(
                    entry.unique_id == identity.device_id
                    for entry in self._async_current_entries(include_ignore=True)
                ):
                    return self.async_abort(reason="already_configured")
                if user_input.get(CONF_TEST_LIGHTS, True) and (
                    error := await async_test_tree(host)
                ):
                    errors["base"] = error
                else:
                    if identity is not None:
                        await self.async_set_unique_id(
                            identity.device_id, raise_on_progress=False
                        )
                        self._abort_if_unique_id_configured()
                    return self._async_create(host, identity)

        return self.async_show_form(
            step_id="manual",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Required(CONF_HOST): str,
                        vol.Required(CONF_TEST_LIGHTS, default=True): bool,
                    }
                ),
                user_input,
            ),
            errors=errors,
            description_placeholders={"setup_url": SETUP_APP_URL},
        )

    # -- discovery -------------------------------------------------------

    async def async_step_zeroconf(
        self, discovery_info: ZeroconfServiceInfo
    ) -> ConfigFlowResult:
        """Handle a WiiMu AirPlay advertisement."""
        identity = parse_raop_name(discovery_info.name)
        if identity is None or not identity.is_wiimu:
            return self.async_abort(reason="not_wiimu_device")
        # The module can advertise its always-on factory AP alongside its LAN
        # address. Prefer the primary address only if it is a LAN address.
        addresses = list(dict.fromkeys(
            str(address) for address in (
                discovery_info.ip_address, *discovery_info.ip_addresses
            ) if discovery_ipv4(str(address))
        ))
        if not addresses:
            return self.async_abort(reason="not_ipv4")
        host = addresses[0]

        await self.async_set_unique_id(identity.device_id)
        entries = self._async_current_entries(include_ignore=False)
        existing = next(
            (entry for entry in entries if entry.unique_id == identity.device_id),
            None,
        )
        if existing is not None:
            saved_host = existing.data[CONF_HOST]
            if saved_host in addresses:
                return self.async_abort(reason="already_configured")
            if not usable_ipv4(saved_host):
                peers: list[str] = []
                if await async_tcp_reachable(
                    saved_host, WEB_PORT, on_peer=peers.append
                ) and any(peer in addresses for peer in peers):
                    return self.async_abort(reason="already_configured")
            # A single advertisement is insufficient to move an existing
            # entry. Reconcile only a unique, reachable LAN address, including
            # confirmed swaps, and leave ambiguous or stale records alone.
            candidates = await async_discover_trees(self.hass)
            for candidate, candidate_identity in candidates:
                if (
                    candidate_identity.device_id == existing.unique_id
                    and candidate in addresses
                    and await async_reconcile_address(self.hass, existing, candidate, candidates)
                ):
                    break
            return self.async_abort(reason="already_configured")
        self._abort_if_unique_id_configured()

        # A tree added by address before it was discovered: adopt the stable
        # identifier instead of offering it again.
        for entry in self._async_current_entries(include_ignore=False):
            if entry.unique_id is None and entry.data.get(CONF_HOST) == host:
                self.hass.config_entries.async_update_entry(
                    entry, unique_id=identity.device_id
                )
                self.hass.config_entries.async_schedule_reload(entry.entry_id)
                return self.async_abort(reason="already_configured")

        self._host = host
        self._identity = identity
        self.context["title_placeholders"] = {"name": _title(identity)}
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask the user to confirm that the WiiMu device is a Show Tree."""
        assert self._host is not None
        errors: dict[str, str] = {}
        if user_input is not None:
            self._async_abort_entries_match({CONF_HOST: self._host})
            self._abort_if_unique_id_configured()
            current_identity = await async_lookup_raop_identity(self.hass, self._host)
            if (
                current_identity is not None
                and self._identity is not None
                and current_identity.device_id != self._identity.device_id
            ):
                return self.async_abort(reason="different_device")
            if user_input.get(CONF_TEST_LIGHTS, True) and (
                error := await async_test_tree(self._host)
            ):
                errors["base"] = error
            else:
                return self._async_create(self._host, self._identity)

        return self.async_show_form(
            step_id="discovery_confirm",
            data_schema=vol.Schema(
                {vol.Required(CONF_TEST_LIGHTS, default=True): bool}
            ),
            description_placeholders={
                "name": self._identity.friendly_name if self._identity else "",
                "host": self._host,
            },
            errors=errors,
        )

    # -- reconfigure -----------------------------------------------------

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address of an existing tree."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = normalize_host(user_input[CONF_HOST])
            if host is None:
                errors[CONF_HOST] = "invalid_host"
            elif any(
                other.data.get(CONF_HOST) == host
                for other in self._async_current_entries(include_ignore=False)
                if other.entry_id != entry.entry_id
            ):
                errors[CONF_HOST] = "host_in_use"
            else:
                identity = await async_lookup_raop_identity(self.hass, host)
                if identity is not None and (
                    entry.unique_id not in (None, identity.device_id)
                    or any(
                        other.entry_id != entry.entry_id
                        and other.unique_id == identity.device_id
                        for other in self._async_current_entries(include_ignore=True)
                    )
                ):
                    return self.async_abort(reason="different_device")
                if user_input.get(CONF_TEST_LIGHTS, True) and (
                    error := await async_test_tree(host)
                ):
                    errors["base"] = error
                else:
                    data = {**entry.data, CONF_HOST: host}
                    if identity is not None:
                        data[CONF_RAOP_NAME] = identity.friendly_name
                    if identity is not None and entry.unique_id is None:
                        return self.async_update_reload_and_abort(
                            entry, data=data, unique_id=identity.device_id
                        )
                    return self.async_update_reload_and_abort(entry, data=data)

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Required(CONF_HOST): str,
                        vol.Required(CONF_TEST_LIGHTS, default=True): bool,
                    }
                ),
                user_input or {CONF_HOST: entry.data[CONF_HOST]},
            ),
            errors=errors,
        )

    # -- helpers ---------------------------------------------------------

    @callback
    def _async_create(
        self, host: str, identity: RaopIdentity | None
    ) -> ConfigFlowResult:
        data: dict[str, Any] = {CONF_HOST: host}
        if identity is not None:
            data[CONF_RAOP_NAME] = identity.friendly_name
        return self.async_create_entry(title=_title(identity), data=data)


class TreeOptionsFlow(OptionsFlow):
    """Behaviour options."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options form."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        options = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_REAPPLY_EFFECT,
                        default=options.get(CONF_REAPPLY_EFFECT, DEFAULT_REAPPLY_EFFECT),
                    ): bool,
                    vol.Required(
                        CONF_CHECK_REACHABILITY,
                        default=options.get(
                            CONF_CHECK_REACHABILITY, DEFAULT_CHECK_REACHABILITY
                        ),
                    ): bool,
                }
            ),
        )

