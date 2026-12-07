"""Native entity, automatic recovery and Repairs regression tests."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.wiimu_tree.const import DOMAIN
from custom_components.wiimu_tree.discovery import RaopIdentity
from custom_components.wiimu_tree.recovery import (
    REDISCOVER_EVERY,
    REPAIR_AFTER,
    RecoveryMonitor,
    issue_id,
)
from custom_components.wiimu_tree.repairs import ReconnectTreeFlow
from homeassistant.const import CONF_HOST, STATE_OFF, STATE_ON, STATE_UNKNOWN, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from wiimu_simulator import SimTree

from .conftest import RAOP_ID, RAOP_ID_2, TREE_HOST, TREE_HOST_2


async def test_connectivity_diagnostic(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, mock_reachable: AsyncMock
) -> None:
    """Connectivity is observed rather than an assumed light state."""
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("binary_sensor", DOMAIN, f"{RAOP_ID}_connectivity")
    assert entity_id is not None
    assert registry.async_get(entity_id).entity_category is EntityCategory.DIAGNOSTIC
    assert hass.states.get(entity_id).state == STATE_ON
    mock_reachable.assert_called_once()

    device = loaded_entry.runtime_data
    mock_reachable.return_value = False
    for _ in range(3):
        await device.async_check_reachability()
    assert hass.states.get(entity_id).state == STATE_OFF
    mock_reachable.return_value = True
    await device.async_check_reachability()
    assert hass.states.get(entity_id).state == STATE_ON

    address_id = registry.async_get_entity_id("sensor", DOMAIN, f"{RAOP_ID}_address")
    assert address_id is not None
    assert registry.async_get(address_id).disabled_by is None
    assert hass.states.get(address_id).state == TREE_HOST


async def test_startup_with_offline_tree(
    hass: HomeAssistant, entry: MockConfigEntry, sims: dict[str, SimTree],
    mock_reachable: AsyncMock,
) -> None:
    """Report a failed initial probe without blocking setup or sending commands."""
    mock_reachable.return_value = False
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("binary_sensor", DOMAIN, f"{RAOP_ID}_connectivity")
    light_id = registry.async_get_entity_id("light", DOMAIN, f"{RAOP_ID}_light")
    assert hass.states.get(entity_id).state == STATE_OFF
    assert hass.states.get(light_id).state == STATE_UNKNOWN
    assert sims[TREE_HOST].udp_log == []
    mock_reachable.return_value = True
    await entry.runtime_data.async_check_reachability()
    assert hass.states.get(entity_id).state == STATE_ON


async def test_tcp_reachability_does_not_override_discovery_conflict(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, mock_recovery_discovery: AsyncMock
) -> None:
    """A conflicting device is not reported connected just because TCP opens."""
    device = loaded_entry.runtime_data
    mock_recovery_discovery.return_value = [
        (TREE_HOST, RaopIdentity(RAOP_ID_2, "WiiMu_AP_9F9F", "WiiMu_AP_9F9F"))
    ]
    for _ in range(REDISCOVER_EVERY + 2):
        await device.async_check_reachability()
    assert device.connectivity is False
    assert device.available is False
    assert loaded_entry.data[CONF_HOST] == TREE_HOST

    mock_recovery_discovery.return_value = []
    for _ in range(REDISCOVER_EVERY):
        await device.async_check_reachability()
    assert device.connectivity is True
    assert device.available is True


async def test_address_recovery_matches_only_known_tree(
    hass: HomeAssistant, entry: MockConfigEntry, mock_recovery_discovery: AsyncMock
) -> None:
    """A different WiiMu device must never replace the configured tree."""
    entry.add_to_hass(hass)
    monitor = RecoveryMonitor(hass, entry)
    mock_recovery_discovery.return_value = [
        (TREE_HOST_2, RaopIdentity(RAOP_ID_2, "WiiMu_AP_9F9F", "WiiMu_AP_9F9F"))
    ]
    with patch("custom_components.wiimu_tree.recovery.async_tcp_reachable", AsyncMock(return_value=True)) as reachable:
        await monitor.after_probe(False, 3)
        reachable.assert_not_called()
        assert entry.data[CONF_HOST] == TREE_HOST
        mock_recovery_discovery.return_value = [
            (TREE_HOST_2, RaopIdentity(RAOP_ID, "WiiMu_AP_1A2B", "WiiMu_AP_1A2B"))
        ]
        await monitor.after_probe(False, 5)
        assert entry.data[CONF_HOST] == TREE_HOST_2


async def test_periodic_recovery_reconciles_swapped_addresses(
    hass: HomeAssistant, entry: MockConfigEntry, mock_recovery_discovery: AsyncMock
) -> None:
    """Verify both moves before applying either; never issue a lighting command."""
    entry.add_to_hass(hass)
    other = MockConfigEntry(domain=DOMAIN, unique_id=RAOP_ID_2, data={CONF_HOST: TREE_HOST_2})
    other.add_to_hass(hass)
    monitor = RecoveryMonitor(hass, entry)
    mock_recovery_discovery.return_value = [
        (TREE_HOST_2, RaopIdentity(RAOP_ID, "WiiMu_AP_1A2B", "WiiMu_AP_1A2B")),
        (TREE_HOST, RaopIdentity(RAOP_ID_2, "WiiMu_AP_9F9F", "WiiMu_AP_9F9F")),
    ]
    with patch(
        "custom_components.wiimu_tree.recovery.async_tcp_reachable",
        AsyncMock(side_effect=[True, False, True, True]),
    ):
        await monitor.after_probe(False, 3)
        assert entry.data[CONF_HOST] == TREE_HOST
        assert other.data[CONF_HOST] == TREE_HOST_2
        await monitor.after_probe(False, 5)
    assert entry.data[CONF_HOST] == TREE_HOST_2
    assert other.data[CONF_HOST] == TREE_HOST
    assert entry.unique_id == RAOP_ID
    assert other.unique_id == RAOP_ID_2


async def test_hostname_reachability_uses_actual_peer(
    hass: HomeAssistant, entry: MockConfigEntry, mock_reachable: AsyncMock,
    mock_recovery_discovery: AsyncMock,
) -> None:
    """A reachable hostname remains configured when mDNS reports its IP."""
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, data={CONF_HOST: "tree.lan"})

    async def reachable(host, port, *, on_peer=None):
        assert host == "tree.lan"
        if on_peer is not None:
            on_peer(TREE_HOST)
        return True

    mock_reachable.side_effect = reachable
    mock_recovery_discovery.return_value = [
        (TREE_HOST, RaopIdentity(RAOP_ID, "WiiMu_AP_1A2B", "WiiMu_AP_1A2B"))
    ]
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    for _ in range(REDISCOVER_EVERY * 2):
        assert await entry.runtime_data.async_check_reachability()
    assert entry.runtime_data.connectivity is True
    assert entry.data[CONF_HOST] == "tree.lan"


async def test_repair_only_after_sustained_outage(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Transient outages are quiet, and a restored connection clears a repair."""
    entry.add_to_hass(hass)
    monitor = RecoveryMonitor(hass, entry)
    registry = ir.async_get(hass)
    await monitor.after_probe(False, 3)
    assert registry.async_get_issue(DOMAIN, issue_id(entry.entry_id)) is None
    await monitor.after_probe(False, REPAIR_AFTER)
    issue = registry.async_get_issue(DOMAIN, issue_id(entry.entry_id))
    assert issue is not None
    assert issue.is_fixable
    monitor.connected()
    assert registry.async_get_issue(DOMAIN, issue_id(entry.entry_id)) is None
    await monitor.after_probe(False, REPAIR_AFTER)
    monitor.stop()
    assert registry.async_get_issue(DOMAIN, issue_id(entry.entry_id)) is None


async def test_repair_manual_address(
    hass: HomeAssistant, entry: MockConfigEntry, sims: dict[str, SimTree]
) -> None:
    """The native repair can reconnect manually with a lighting acknowledgement."""
    entry.add_to_hass(hass)
    flow = ReconnectTreeFlow(entry.entry_id)
    flow.hass = hass
    flow.handler = DOMAIN
    flow.flow_id = "test_reconnect"
    flow.context = {}
    with (
        patch("custom_components.wiimu_tree.repairs.async_discover_trees", AsyncMock(return_value=[])),
        patch("custom_components.wiimu_tree.repairs.async_lookup_raop_identity", AsyncMock(return_value=None)),
    ):
        result = await flow.async_step_init()
        assert result["step_id"] == "address"
        result = await flow.async_step_address({CONF_HOST: TREE_HOST_2})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.data[CONF_HOST] == TREE_HOST_2
    assert sims[TREE_HOST_2].lights_on
    assert sims[TREE_HOST].udp_log == []


async def test_periodic_recovery_excludes_factory_address(
    hass: HomeAssistant, entry: MockConfigEntry, mock_recovery_discovery: AsyncMock
) -> None:
    entry.add_to_hass(hass)
    monitor = RecoveryMonitor(hass, entry)
    identity = RaopIdentity(RAOP_ID, "WiiMu_AP_1A2B", "WiiMu_AP_1A2B")
    mock_recovery_discovery.return_value = [("10.10.10.254", identity)]
    with patch("custom_components.wiimu_tree.recovery.async_tcp_reachable", AsyncMock(return_value=True)) as reachable:
        await monitor.after_probe(False, 3)
        reachable.assert_not_called()
        assert entry.data[CONF_HOST] == TREE_HOST
        mock_recovery_discovery.return_value.append((TREE_HOST_2, identity))
        await monitor.after_probe(False, 5)
        assert entry.data[CONF_HOST] == TREE_HOST_2
