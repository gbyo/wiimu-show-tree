"""Runtime model for one Show Tree.

The tree cannot report its state, so this object holds the *assumed* state:
the result of the last acknowledged command. Every entity for the tree reads
from it, so the light and the effect selector always agree.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import timedelta
import logging

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval

from .const import EFFECT_NUMBERS, WEB_PORT
from .discovery import usable_ipv4
from .protocol import TreeClient, TreeError, async_tcp_reachable

_LOGGER = logging.getLogger(__name__)

REACHABILITY_INTERVAL = timedelta(seconds=60)
# Consecutive failed reachability checks before the tree is shown as
# unavailable. The module can take over a minute to rejoin Wi-Fi after power
# returns, so a single miss is not treated as an outage.
UNAVAILABLE_AFTER = 3


class TreeDevice:
    """Assumed state and command handling for one tree."""

    def __init__(
        self,
        hass: HomeAssistant,
        host: str,
        *,
        reapply_effect: bool,
        check_reachability: bool,
        client: TreeClient | None = None,
        registry_key: str | None = None,
        identity_matches: Callable[[str | None], Awaitable[bool]] | None = None,
        after_probe: Callable[[bool, int], Awaitable[None]] | None = None,
        on_connected: Callable[[], None] | None = None,
    ) -> None:
        """Initialize."""
        self.hass = hass
        self.host = host
        self.reapply_effect = reapply_effect
        self.check_reachability = check_reachability
        self.client = client or TreeClient(host)
        self.is_on: bool | None = None
        self.effect: str | None = None
        self.available = True
        self.connectivity: bool | None = None
        self.registry_key = registry_key
        self._identity_matches = identity_matches
        self._after_probe = after_probe
        self._on_connected = on_connected
        self._missed_checks = 0
        self._listeners: list[Callable[[], None]] = []
        # Serializes whole operations (START + CHOICE), not just datagrams,
        # so a concurrent turn-off cannot land between them.
        self._operation_lock = asyncio.Lock()
        self._unsub_interval: CALLBACK_TYPE | None = None

    # -- listeners -----------------------------------------------------

    @callback
    def async_add_listener(self, update: Callable[[], None]) -> CALLBACK_TYPE:
        """Register an entity update callback."""
        self._listeners.append(update)

        @callback
        def _remove() -> None:
            self._listeners.remove(update)

        return _remove

    @callback
    def _notify(self) -> None:
        for update in list(self._listeners):
            update()

    # -- lifecycle -----------------------------------------------------

    @callback
    def async_start(self) -> None:
        """Start the optional reachability check."""
        if self.check_reachability and self._unsub_interval is None:
            self._unsub_interval = async_track_time_interval(
                self.hass,
                self._async_interval_check,
                REACHABILITY_INTERVAL,
                name="WiiMu Show Tree reachability",
                cancel_on_shutdown=True,
            )

    @callback
    def async_stop(self) -> None:
        """Stop background work."""
        if self._unsub_interval is not None:
            self._unsub_interval()
            self._unsub_interval = None

    async def _async_interval_check(self, _now: object = None) -> None:
        await self.async_check_reachability()

    async def async_check_reachability(self) -> bool:
        """Open and close a TCP connection to the web server port.

        This does not send any data and cannot change the lights.
        """
        # A command acknowledgement is newer evidence than an in-flight
        # probe. Serialize the reachability observation with commands.
        async with self._operation_lock:
            peer = self.host if usable_ipv4(self.host) else None
            if peer is None and self._identity_matches is not None:
                def capture_peer(address: str) -> None:
                    nonlocal peer
                    peer = address

                reachable = await async_tcp_reachable(
                    self.host, WEB_PORT, on_peer=capture_peer
                )
            else:
                reachable = await async_tcp_reachable(self.host, WEB_PORT)
            if reachable and self._identity_matches is not None:
                reachable = await self._identity_matches(peer)
            old_connectivity = self.connectivity
            old_available = self.available
            if reachable:
                self._missed_checks = 0
                self.connectivity = True
                self._set_available(True)
                if self._on_connected is not None:
                    self._on_connected()
            else:
                self._missed_checks += 1
                if self.connectivity is None or self._missed_checks >= UNAVAILABLE_AFTER:
                    self.connectivity = False
                if self._missed_checks >= UNAVAILABLE_AFTER:
                    self._set_available(False)
            if self.connectivity != old_connectivity and self.available == old_available:
                self._notify()
            missed = self._missed_checks
        if self._after_probe is not None:
            await self._after_probe(reachable, missed)
        return reachable

    @callback
    def _set_available(self, available: bool) -> None:
        if available != self.available:
            if available:
                _LOGGER.info("Show Tree is reachable again")
            else:
                _LOGGER.warning("Show Tree is not reachable")
            self.available = available
            self._notify()

    # -- restore -------------------------------------------------------

    @callback
    def async_restore(self, is_on: bool | None, effect: str | None) -> None:
        """Seed assumed state from Home Assistant's last saved state."""
        if self.is_on is None and is_on is not None:
            self.is_on = is_on
        if self.effect is None and effect in EFFECT_NUMBERS:
            self.effect = effect
        self._notify()

    # -- commands ------------------------------------------------------

    async def async_turn_on(self, effect: str | None = None) -> None:
        """Turn the lights on, optionally selecting an effect.

        Without an explicit effect, the last known effect is sent again when
        ``reapply_effect`` is set, so the reported effect matches the tree
        even if the firmware does not remember it across power-off.
        """
        if effect is not None and effect not in EFFECT_NUMBERS:
            raise ValueError(f"Unknown effect: {effect}")
        async with self._operation_lock:
            await self._async_turn_on_locked(effect)

    async def _async_turn_on_locked(self, effect: str | None) -> None:
        target = effect
        if target is None and self.reapply_effect:
            target = self.effect
        try:
            try:
                await self.client.async_turn_on()
            except TreeError:
                self._mark_unknown()
                raise
            self.is_on = True
            self._command_succeeded()
            if target is None:
                # START alone leaves the firmware in a mode we cannot read.
                self.effect = None
                return
            try:
                await self.client.async_select(EFFECT_NUMBERS[target])
            except TreeError:
                # The lights are on (START was acknowledged) but the effect
                # is now unknown.
                self.effect = None
                raise
            self.effect = target
        finally:
            self._notify()

    async def async_turn_off(self) -> None:
        """Turn the lights off. The Wi-Fi module itself stays powered."""
        async with self._operation_lock:
            await self._async_turn_off_locked()

    async def _async_turn_off_locked(self) -> None:
        try:
            await self.client.async_turn_off()
            self.is_on = False
        except TreeError:
            self._mark_unknown()
            raise
        else:
            self._command_succeeded()
        finally:
            self._notify()

    @callback
    def _mark_unknown(self) -> None:
        # A missing acknowledgement does not tell us whether the command ran.
        self.is_on = None

    @callback
    def _command_succeeded(self) -> None:
        self._missed_checks = 0
        self.connectivity = True
        self._set_available(True)
        if self._on_connected is not None:
            self._on_connected()

    # -- diagnostics ---------------------------------------------------

    def diagnostics(self) -> dict[str, object]:
        """Return non-sensitive runtime information."""
        return {
            "assumed_is_on": self.is_on,
            "assumed_effect": self.effect,
            "available": self.available,
            "missed_reachability_checks": self._missed_checks,
            "reapply_effect": self.reapply_effect,
            "check_reachability": self.check_reachability,
            "commands": self.client.stats.as_dict(),
        }
