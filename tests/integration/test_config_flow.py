"""Config flow tests: manual, discovery, reconfigure and options."""

from __future__ import annotations

from ipaddress import ip_address
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.wiimu_tree.const import (
    CONF_CHECK_REACHABILITY,
    CONF_REAPPLY_EFFECT,
    DOMAIN,
)
from custom_components.wiimu_tree.discovery import RaopIdentity
from homeassistant.config_entries import SOURCE_USER, SOURCE_ZEROCONF
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo
from wiimu_simulator import SimTree

from .conftest import RAOP_ID, RAOP_ID_2, TREE_HOST, TREE_HOST_2


def _zc(name: str, host: str = TREE_HOST, extra_hosts: tuple[str, ...] = ()) -> ZeroconfServiceInfo:
    return ZeroconfServiceInfo(
        ip_address=ip_address(host),
        ip_addresses=[ip_address(address) for address in (host, *extra_hosts)],
        hostname="wiimu.local.",
        name=f"{name}._raop._tcp.local.",
        port=5000,
        type="_raop._tcp.local.",
        properties={"am": "WiiMu", "md": "0,1,2"},
    )


@pytest.fixture(autouse=True)
def mock_tree_discovery():
    """Do not browse the real network in config-flow tests."""
    with patch(
        "custom_components.wiimu_tree.config_flow.async_discover_trees",
        AsyncMock(return_value=[]),
    ) as mock:
        yield mock


async def _finish_search(hass: HomeAssistant, result):
    """Wait for the discovery task and follow the progress transition."""
    assert result["type"] is FlowResultType.SHOW_PROGRESS
    await hass.async_block_till_done()
    result = await hass.config_entries.flow.async_configure(result["flow_id"])
    if result["type"] is FlowResultType.SHOW_PROGRESS_DONE:
        result = await hass.config_entries.flow.async_configure(result["flow_id"])
    return result


async def _start_search(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    return await _finish_search(hass, result)


async def _start_manual(hass: HomeAssistant):
    """Choose manual entry from the discovery-first setup form."""
    result = await _start_search(hass)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "manual"}
    )
    assert result["step_id"] == "manual"
    return result


def _candidate(host: str = TREE_HOST, device_id: str = RAOP_ID):
    name = "WiiMu_AP_1A2B" if device_id == RAOP_ID else "WiiMu_AP_9F9F"
    return host, RaopIdentity(device_id, name, name)


async def test_user_discovery_single(
    hass: HomeAssistant, sim: SimTree, mock_tree_discovery: AsyncMock
) -> None:
    """A candidate can be added without entering its address."""
    mock_tree_discovery.return_value = [_candidate()]
    result = await _start_search(hass)
    assert result["step_id"] == "search_results"
    assert result["description_placeholders"]["count"] == "1"
    assert sim.udp_log == []
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"device": RAOP_ID}
    )
    assert result["step_id"] == "discovery_confirm"
    assert result["description_placeholders"]["host"] == TREE_HOST
    assert sim.udp_log == []
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"test_lights": True}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == RAOP_ID
    assert sim.lights_on


async def test_user_discovery_multiple(
    hass: HomeAssistant, sims: dict[str, SimTree], mock_tree_discovery: AsyncMock
) -> None:
    """Select one of several devices without changing the other."""
    mock_tree_discovery.return_value = [
        _candidate(), _candidate(TREE_HOST_2, RAOP_ID_2), _candidate()
    ]
    result = await _start_search(hass)
    assert result["description_placeholders"]["count"] == "2"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"device": RAOP_ID_2}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"test_lights": True}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == RAOP_ID_2
    assert sims[TREE_HOST_2].lights_on
    assert sims[TREE_HOST].udp_log == []


async def test_user_discovery_retry(
    hass: HomeAssistant, mock_tree_discovery: AsyncMock
) -> None:
    """Search again after an initially empty scan."""
    mock_tree_discovery.side_effect = [[], [_candidate()]]
    result = await _start_search(hass)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "search"}
    )
    result = await _finish_search(hass, result)
    assert result["description_placeholders"]["count"] == "1"


async def test_user_discovery_excludes_configured_and_ignored(
    hass: HomeAssistant, entry: MockConfigEntry, mock_tree_discovery: AsyncMock
) -> None:
    """Neither configured nor ignored devices appear in the picker."""
    entry.add_to_hass(hass)
    MockConfigEntry(domain=DOMAIN, source="ignore", unique_id=RAOP_ID_2).add_to_hass(hass)
    mock_tree_discovery.return_value = [
        _candidate(), _candidate(TREE_HOST_2, RAOP_ID_2)
    ]
    result = await _start_search(hass)
    assert result["type"] is FlowResultType.MENU


# -- manual -----------------------------------------------------------


async def test_user_flow_with_light_test(hass: HomeAssistant, sim: SimTree) -> None:
    """Lights are switched on to confirm, then the entry is created."""
    result = await _start_manual(hass)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: f"  {TREE_HOST} ", "test_lights": True}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Show Tree"
    assert result["data"] == {CONF_HOST: TREE_HOST}
    assert result["result"].unique_id is None
    assert sim.udp_log == [b"FFAA MODE START BB"]
    assert sim.lights_on


async def test_user_flow_without_test_sends_nothing(
    hass: HomeAssistant, sim: SimTree
) -> None:
    """Opting out of the test sends no datagram."""
    result = await _start_manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: TREE_HOST, "test_lights": False}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert sim.udp_log == []


async def test_user_flow_matches_mdns_identity(
    hass: HomeAssistant, sim: SimTree, mock_identity_lookup: AsyncMock
) -> None:
    """A tree added by IP gets the stable ID when mDNS can see it."""
    mock_identity_lookup.return_value = RaopIdentity(RAOP_ID, "WiiMu_AP_1A2B", "WiiMu_AP_1A2B")
    result = await _start_manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: TREE_HOST, "test_lights": True}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Show Tree (WiiMu_AP_1A2B)"
    assert result["result"].unique_id == RAOP_ID


@pytest.mark.parametrize(
    "bad", ["", "not a host!", "999.1.1.1", "127.0.0.1", "0.0.0.0", "224.0.0.1", "169.254.1.1"]
)
async def test_user_flow_invalid_host(hass: HomeAssistant, bad: str) -> None:
    """Invalid addresses are rejected before anything is sent."""
    result = await _start_manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: bad, "test_lights": True}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_HOST: "invalid_host"}


async def test_user_flow_hostname(hass: HomeAssistant, sim: SimTree) -> None:
    """Host names are accepted and normalized."""
    result = await _start_manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "Show-Tree.lan.", "test_lights": False}
    )
    assert result["data"] == {CONF_HOST: "show-tree.lan"}


async def test_user_flow_no_ack_then_recover(hass: HomeAssistant, sim: SimTree) -> None:
    """A silent address shows an error; the user can retry."""
    sim.udp_reply = None
    result = await _start_manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: TREE_HOST, "test_lights": True}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "no_acknowledgement"}
    assert len(sim.udp_log) == 3  # retransmitted

    sim.udp_reply = b"OK"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: TREE_HOST, "test_lights": True}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_wrong_device(hass: HomeAssistant, sim: SimTree) -> None:
    """A device that answers with something else is not accepted."""
    sim.udp_reply = b"HTTP/1.1 400 Bad Request"
    result = await _start_manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: TREE_HOST, "test_lights": True}
    )
    assert result["errors"] == {"base": "unexpected_reply"}


async def test_user_flow_duplicate_host(
    hass: HomeAssistant, entry: MockConfigEntry, sim: SimTree
) -> None:
    """The same address cannot be added twice."""
    entry.add_to_hass(hass)
    result = await _start_manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: TREE_HOST, "test_lights": True}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert sim.udp_log == []


async def test_manual_duplicate_identity_sends_no_command(
    hass: HomeAssistant, entry: MockConfigEntry, sims: dict[str, SimTree],
    mock_identity_lookup: AsyncMock,
) -> None:
    """Do not test or silently redirect an existing identity at a new address."""
    entry.add_to_hass(hass)
    mock_identity_lookup.return_value = _candidate()[1]
    result = await _start_manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: TREE_HOST_2, "test_lights": True}
    )
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == TREE_HOST
    assert sims[TREE_HOST_2].udp_log == []


async def test_user_flow_second_tree(
    hass: HomeAssistant, entry: MockConfigEntry, sims: dict[str, SimTree]
) -> None:
    """A second tree can be added."""
    entry.add_to_hass(hass)
    result = await _start_manual(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: TREE_HOST_2, "test_lights": True}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert sims[TREE_HOST_2].lights_on
    assert sims[TREE_HOST].udp_log == []


# -- discovery --------------------------------------------------------


async def test_zeroconf_confirm_with_test(hass: HomeAssistant, sim: SimTree) -> None:
    """A WiiMu advertisement asks for confirmation before adding."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_ZEROCONF}, data=_zc("0022A1B2C3D4@WiiMu_AP_1A2B")
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "discovery_confirm"
    assert result["description_placeholders"]["name"] == "WiiMu_AP_1A2B"
    assert sim.udp_log == []  # nothing sent before the user confirms

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"test_lights": True}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == RAOP_ID
    assert result["title"] == "Show Tree (WiiMu_AP_1A2B)"
    assert sim.lights_on


async def test_discovery_confirm_checks_current_identity(
    hass: HomeAssistant, sim: SimTree, mock_identity_lookup: AsyncMock
) -> None:
    """Do not test a candidate whose address now advertises another identity."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_ZEROCONF},
        data=_zc("0022A1B2C3D4@WiiMu_AP_1A2B"),
    )
    mock_identity_lookup.return_value = _candidate(TREE_HOST, RAOP_ID_2)[1]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"test_lights": True}
    )
    assert result["reason"] == "different_device"
    assert sim.udp_log == []


async def test_zeroconf_confirm_failure(hass: HomeAssistant, sim: SimTree) -> None:
    """A WiiMu speaker that does not answer the lighting port is not added."""
    sim.udp_reply = None
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_ZEROCONF}, data=_zc("0022A1B2C3D4@WiiMu_AP_1A2B")
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"test_lights": True}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "no_acknowledgement"}


@pytest.mark.parametrize(
    "name",
    [
        "0022A1B2C3D4@Living Room Speaker",  # AirPlay speaker, not WiiMu
        "Kitchen@WiiMu_AP_1A2B",  # no hex identifier
        "WiiMu_AP_1A2B",  # not a RAOP instance name
        "0022A1B2C3D4@Apple TV",
    ],
)
async def test_zeroconf_rejects_non_trees(
    hass: HomeAssistant, sim: SimTree, name: str
) -> None:
    """Only names carrying a WiiMu factory SSID are offered."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_ZEROCONF}, data=_zc(name)
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_wiimu_device"
    assert sim.udp_log == []


async def test_zeroconf_updates_changed_address(
    hass: HomeAssistant, entry: MockConfigEntry, mock_tree_discovery: AsyncMock
) -> None:
    """A known tree with a verified new LAN address is updated in place."""
    entry.add_to_hass(hass)
    mock_tree_discovery.return_value = [_candidate("192.0.2.99"), _candidate("10.10.10.254")]
    with patch("custom_components.wiimu_tree.recovery.async_tcp_reachable", AsyncMock(return_value=True)):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_ZEROCONF},
            data=_zc("0022A1B2C3D4@WiiMu_AP_1A2B", host="192.0.2.99"),
        )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == "192.0.2.99"


async def test_setup_ap_advertisement_never_replaces_lan(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_ZEROCONF},
        data=_zc("0022A1B2C3D4@WiiMu_AP_1A2B", host="10.10.10.254"),
    )
    assert result["type"] is FlowResultType.ABORT
    assert entry.data[CONF_HOST] == TREE_HOST


async def test_zeroconf_uses_lan_when_setup_ip_is_primary(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_ZEROCONF},
        data=_zc("0022A1B2C3D4@WiiMu_AP_1A2B", host="10.10.10.254", extra_hosts=(TREE_HOST,)),
    )
    assert result["step_id"] == "discovery_confirm"
    assert result["description_placeholders"]["host"] == TREE_HOST


async def test_zeroconf_repairs_entry_previously_moved_to_factory_ip(
    hass: HomeAssistant, entry: MockConfigEntry, mock_tree_discovery: AsyncMock,
) -> None:
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, data={CONF_HOST: "10.10.10.254"})
    mock_tree_discovery.return_value = [_candidate("10.10.10.254"), _candidate()]
    with patch("custom_components.wiimu_tree.recovery.async_tcp_reachable", AsyncMock(return_value=True)):
        await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_ZEROCONF},
            data=_zc("0022A1B2C3D4@WiiMu_AP_1A2B", host="10.10.10.254", extra_hosts=(TREE_HOST,)),
        )
    assert entry.data[CONF_HOST] == TREE_HOST
    assert entry.unique_id == RAOP_ID


@pytest.mark.parametrize("ambiguous", [False, True])
async def test_zeroconf_does_not_replace_working_address_with_unverified_candidate(
    hass: HomeAssistant, entry: MockConfigEntry, mock_tree_discovery: AsyncMock, ambiguous: bool,
) -> None:
    entry.add_to_hass(hass)
    mock_tree_discovery.return_value = [_candidate(TREE_HOST_2)]
    if ambiguous:
        mock_tree_discovery.return_value.append(_candidate(TREE_HOST))
    with patch("custom_components.wiimu_tree.recovery.async_tcp_reachable", AsyncMock(return_value=ambiguous)):
        await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_ZEROCONF},
            data=_zc("0022A1B2C3D4@WiiMu_AP_1A2B", host=TREE_HOST_2),
        )
    assert entry.data[CONF_HOST] == TREE_HOST


async def test_zeroconf_does_not_claim_another_entries_address(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """A discovery update cannot assign one address to two entries."""
    entry.add_to_hass(hass)
    other = MockConfigEntry(domain=DOMAIN, unique_id=RAOP_ID_2, data={CONF_HOST: TREE_HOST_2})
    other.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_ZEROCONF},
        data=_zc("0022A1B2C3D4@WiiMu_AP_1A2B", host=TREE_HOST_2),
    )
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == TREE_HOST
    assert other.data[CONF_HOST] == TREE_HOST_2


async def test_zeroconf_reconciles_confirmed_swap(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, sims: dict[str, SimTree],
    mock_tree_discovery: AsyncMock,
) -> None:
    """Both trees retain their registry entities when their DHCP addresses swap."""
    from homeassistant.helpers import entity_registry as er

    other = MockConfigEntry(
        domain=DOMAIN, title="Other tree", unique_id=RAOP_ID_2,
        data={CONF_HOST: TREE_HOST_2},
    )
    other.add_to_hass(hass)
    assert await hass.config_entries.async_setup(other.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    first_id = registry.async_get_entity_id("light", DOMAIN, f"{RAOP_ID}_light")
    second_id = registry.async_get_entity_id("light", DOMAIN, f"{RAOP_ID_2}_light")
    assert first_id and second_id
    mock_tree_discovery.return_value = [
        _candidate(TREE_HOST_2), _candidate(TREE_HOST, RAOP_ID_2)
    ]
    with patch(
        "custom_components.wiimu_tree.recovery.async_tcp_reachable",
        AsyncMock(return_value=True),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_ZEROCONF},
            data=_zc("0022A1B2C3D4@WiiMu_AP_1A2B", host=TREE_HOST_2),
        )
    await hass.async_block_till_done()
    assert result["reason"] == "already_configured"
    assert loaded_entry.data[CONF_HOST] == TREE_HOST_2
    assert other.data[CONF_HOST] == TREE_HOST
    assert registry.async_get_entity_id("light", DOMAIN, f"{RAOP_ID}_light") == first_id
    assert registry.async_get_entity_id("light", DOMAIN, f"{RAOP_ID_2}_light") == second_id
    assert sims[TREE_HOST].udp_log == sims[TREE_HOST_2].udp_log == []


async def test_zeroconf_preserves_working_hostname(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Do not replace a hostname with the IP used by its connection."""
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, data={CONF_HOST: "tree.lan"})

    async def reachable(host, port, *, on_peer):
        assert host == "tree.lan"
        on_peer(TREE_HOST)
        return True

    with patch(
        "custom_components.wiimu_tree.config_flow.async_tcp_reachable", reachable
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_ZEROCONF},
            data=_zc("0022A1B2C3D4@WiiMu_AP_1A2B"),
        )
    assert result["reason"] == "already_configured"
    assert entry.data[CONF_HOST] == "tree.lan"


async def test_zeroconf_adopts_manual_entry(hass: HomeAssistant) -> None:
    """A tree added by IP gets its stable identifier when discovered."""
    manual = MockConfigEntry(domain=DOMAIN, title="Show Tree", data={CONF_HOST: TREE_HOST})
    manual.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_ZEROCONF}, data=_zc("0022A1B2C3D4@WiiMu_AP_1A2B")
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert manual.unique_id == RAOP_ID


async def test_zeroconf_ipv6_only(hass: HomeAssistant) -> None:
    """The tree's UDP service is IPv4 only."""
    info = _zc("0022A1B2C3D4@WiiMu_AP_1A2B", host="fe80::1")
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_ZEROCONF}, data=info
    )
    assert result["reason"] == "not_ipv4"


async def test_zeroconf_ignored(hass: HomeAssistant) -> None:
    """An ignored tree is not offered again."""
    MockConfigEntry(domain=DOMAIN, source="ignore", unique_id=RAOP_ID).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_ZEROCONF}, data=_zc("0022A1B2C3D4@WiiMu_AP_1A2B")
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


# -- reconfigure ------------------------------------------------------


async def test_reconfigure_new_address(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, sims: dict[str, SimTree]
) -> None:
    """The address can be changed from the UI."""
    result = await loaded_entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "192.0.2.50", "test_lights": False}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert loaded_entry.data[CONF_HOST] == "192.0.2.50"


async def test_reconfigure_rejects_other_tree(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    sims: dict[str, SimTree],
    mock_identity_lookup: AsyncMock,
) -> None:
    """Pointing an entry at a different tree's address is refused."""
    mock_identity_lookup.return_value = RaopIdentity("0022a1b2c3d5", "WiiMu_AP_9F9F", "WiiMu_AP_9F9F")
    result = await loaded_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: TREE_HOST_2, "test_lights": True}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "different_device"
    assert loaded_entry.data[CONF_HOST] == TREE_HOST
    assert sims[TREE_HOST_2].udp_log == []


async def test_reconfigure_host_in_use(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, sims: dict[str, SimTree]
) -> None:
    """Two entries cannot share one address."""
    MockConfigEntry(domain=DOMAIN, data={CONF_HOST: TREE_HOST_2}).add_to_hass(hass)
    result = await loaded_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: TREE_HOST_2, "test_lights": False}
    )
    assert result["errors"] == {CONF_HOST: "host_in_use"}


async def test_reconfigure_unreachable(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, sims: dict[str, SimTree]
) -> None:
    """A test against a silent address keeps the old address."""
    result = await loaded_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: "192.0.2.200", "test_lights": True}
    )
    assert result["errors"]["base"] in {"no_acknowledgement", "cannot_connect"}
    assert loaded_entry.data[CONF_HOST] == TREE_HOST


async def test_reconfigure_adopts_identity(
    hass: HomeAssistant, sims: dict[str, SimTree], mock_identity_lookup: AsyncMock
) -> None:
    """Reconfiguring a manual entry can attach the stable identifier."""
    manual = MockConfigEntry(domain=DOMAIN, title="Show Tree", data={CONF_HOST: "192.0.2.1"})
    manual.add_to_hass(hass)
    assert await hass.config_entries.async_setup(manual.entry_id)
    await hass.async_block_till_done()
    mock_identity_lookup.return_value = RaopIdentity(RAOP_ID, "WiiMu_AP_1A2B", "WiiMu_AP_1A2B")
    result = await manual.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_HOST: TREE_HOST, "test_lights": True}
    )
    assert result["reason"] == "reconfigure_successful"
    assert manual.unique_id == RAOP_ID


# -- options ----------------------------------------------------------


async def test_options(hass: HomeAssistant, loaded_entry: MockConfigEntry) -> None:
    """Options are stored and the entry reloads."""
    result = await hass.config_entries.options.async_init(loaded_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_REAPPLY_EFFECT: False, CONF_CHECK_REACHABILITY: False},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert loaded_entry.options == {
        CONF_REAPPLY_EFFECT: False,
        CONF_CHECK_REACHABILITY: False,
    }
    assert loaded_entry.runtime_data.reapply_effect is False
