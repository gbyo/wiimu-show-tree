"""Light, select, availability, restore and diagnostics tests."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    mock_restore_cache,
)

from custom_components.wiimu_tree.const import DOMAIN, EFFECTS
from homeassistant.components.light import ATTR_EFFECT, ATTR_EFFECT_LIST, DOMAIN as LIGHT_DOMAIN
from homeassistant.components.select import ATTR_OPTION, DOMAIN as SELECT_DOMAIN
from homeassistant.const import (
    ATTR_ASSUMED_STATE,
    CONF_HOST,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
import homeassistant.util.dt as dt_util
from wiimu_simulator import SimTree

try:
    from pytest_homeassistant_custom_component.components.diagnostics import (
        get_diagnostics_for_config_entry,
    )
except ImportError:  # harness for HA < 2025.x has no diagnostics helper
    get_diagnostics_for_config_entry = None

from .conftest import RAOP_ID, TREE_HOST, TREE_HOST_2

LIGHT = "light.show_tree_wiimu_ap_1a2b"
SELECT = "select.show_tree_wiimu_ap_1a2b_effect"


async def _call(hass: HomeAssistant, domain: str, service: str, **data) -> None:
    await hass.services.async_call(domain, service, data, blocking=True)


async def test_setup_sends_nothing(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, sim: SimTree
) -> None:
    """Loading the integration must not change the lights."""
    state = hass.states.get(LIGHT)
    assert state is not None
    assert state.state == STATE_UNKNOWN
    assert state.attributes[ATTR_ASSUMED_STATE] is True
    assert state.attributes[ATTR_EFFECT_LIST] == list(EFFECTS)
    assert state.attributes["supported_color_modes"] == ["onoff"]
    assert sim.udp_log == []


async def test_on_off(hass: HomeAssistant, loaded_entry: MockConfigEntry, sim: SimTree) -> None:
    """Power commands are sent exactly and reflected after acknowledgement."""
    await _call(hass, LIGHT_DOMAIN, "turn_on", entity_id=LIGHT)
    assert sim.udp_log == [b"FFAA MODE START BB"]
    assert hass.states.get(LIGHT).state == STATE_ON
    assert hass.states.get(LIGHT).attributes[ATTR_EFFECT] is None

    await _call(hass, LIGHT_DOMAIN, "turn_off", entity_id=LIGHT)
    assert sim.udp_log[-1] == b"FFAA MODE STOP BB"
    assert hass.states.get(LIGHT).state == STATE_OFF
    assert not sim.lights_on


@pytest.mark.parametrize(("number", "effect"), list(enumerate(EFFECTS, start=1)))
async def test_all_effects(
    hass: HomeAssistant,
    loaded_entry: MockConfigEntry,
    sim: SimTree,
    number: int,
    effect: str,
) -> None:
    """Each of the twelve effects maps to the right CHOICE number."""
    await _call(hass, LIGHT_DOMAIN, "turn_on", entity_id=LIGHT, effect=effect)
    assert sim.udp_log == [
        b"FFAA MODE START BB",
        f"FFAA MODE CHOICE {number:02d} BB".encode(),
    ]
    assert sim.effect == number
    state = hass.states.get(LIGHT)
    assert state.state == STATE_ON
    assert state.attributes[ATTR_EFFECT] == effect
    assert hass.states.get(SELECT).state == effect


async def test_unknown_effect_rejected(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, sim: SimTree
) -> None:
    """Effects outside the list are refused by Home Assistant."""
    with pytest.raises(Exception):
        await _call(hass, LIGHT_DOMAIN, "turn_on", entity_id=LIGHT, effect="Rainbow")
    assert sim.udp_log == []


async def test_reapply_last_effect(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, sim: SimTree
) -> None:
    """Turning on again re-sends the last effect so the state stays accurate."""
    await _call(hass, LIGHT_DOMAIN, "turn_on", entity_id=LIGHT, effect="multicolor")
    await _call(hass, LIGHT_DOMAIN, "turn_off", entity_id=LIGHT)
    assert hass.states.get(SELECT).state == STATE_UNKNOWN
    sim.udp_log.clear()
    await _call(hass, LIGHT_DOMAIN, "turn_on", entity_id=LIGHT)
    assert sim.udp_log == [b"FFAA MODE START BB", b"FFAA MODE CHOICE 08 BB"]
    assert hass.states.get(LIGHT).attributes[ATTR_EFFECT] == "multicolor"


async def test_no_reapply_option(
    hass: HomeAssistant, entry: MockConfigEntry, sims: dict[str, SimTree], sim: SimTree
) -> None:
    """With re-apply off, a plain turn-on leaves the effect unknown."""
    entry = MockConfigEntry(
        domain=DOMAIN, title=entry.title, unique_id=entry.unique_id,
        data=dict(entry.data), options={"reapply_effect": False},
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await _call(hass, LIGHT_DOMAIN, "turn_on", entity_id=LIGHT, effect="multicolor")
    sim.udp_log.clear()
    await _call(hass, LIGHT_DOMAIN, "turn_on", entity_id=LIGHT)
    assert sim.udp_log == [b"FFAA MODE START BB"]
    assert hass.states.get(LIGHT).attributes[ATTR_EFFECT] is None


async def test_select_entity(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, sim: SimTree
) -> None:
    """The effect selector turns the lights on with that effect."""
    await _call(
        hass, SELECT_DOMAIN, "select_option", entity_id=SELECT, **{ATTR_OPTION: "warm_white"}
    )
    assert sim.udp_log == [b"FFAA MODE START BB", b"FFAA MODE CHOICE 07 BB"]
    assert hass.states.get(LIGHT).state == STATE_ON
    assert hass.states.get(SELECT).state == "warm_white"


async def test_timeout_marks_unknown(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, sim: SimTree
) -> None:
    """Without an acknowledgement the state becomes unknown and an error shows."""
    await _call(hass, LIGHT_DOMAIN, "turn_on", entity_id=LIGHT)
    sim.udp_reply = None
    with pytest.raises(HomeAssistantError) as err:
        await _call(hass, LIGHT_DOMAIN, "turn_off", entity_id=LIGHT)
    assert err.value.translation_key == "no_acknowledgement"
    assert hass.states.get(LIGHT).state == STATE_UNKNOWN
    assert sim.udp_log.count(b"FFAA MODE STOP BB") == 3  # retransmitted


async def test_malformed_reply(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, sim: SimTree
) -> None:
    """A non-OK reply is a protocol error, not success."""
    sim.udp_reply = b"ERROR"
    with pytest.raises(HomeAssistantError) as err:
        await _call(hass, LIGHT_DOMAIN, "turn_on", entity_id=LIGHT)
    assert err.value.translation_key == "unexpected_reply"
    assert hass.states.get(LIGHT).state == STATE_UNKNOWN


async def test_lost_first_datagram_recovers(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, sim: SimTree
) -> None:
    """A dropped first datagram is retransmitted (seen on real hardware)."""
    sim.udp_drop_first = 1
    await _call(hass, LIGHT_DOMAIN, "turn_on", entity_id=LIGHT)
    assert sim.udp_log == [b"FFAA MODE START BB", b"FFAA MODE START BB"]
    assert hass.states.get(LIGHT).state == STATE_ON


async def test_effect_failure_keeps_power_state(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, sim: SimTree
) -> None:
    """START acknowledged but CHOICE lost: on, with an unknown effect."""
    original = sim._apply_light

    def drop_choice(data: bytes) -> None:
        original(data)
        if b"CHOICE" in data:
            sim.udp_reply = None

    sim._apply_light = drop_choice
    with pytest.raises(HomeAssistantError):
        await _call(hass, LIGHT_DOMAIN, "turn_on", entity_id=LIGHT, effect="fade")
    state = hass.states.get(LIGHT)
    assert state.state == STATE_ON
    assert state.attributes[ATTR_EFFECT] is None


async def test_concurrent_commands_serialized(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, sim: SimTree
) -> None:
    """Concurrent calls never interleave START/CHOICE pairs."""
    sim.udp_delay = 0.01
    await asyncio.gather(
        *(
            _call(hass, LIGHT_DOMAIN, "turn_on", entity_id=LIGHT, effect=effect)
            for effect in EFFECTS
        ),
        _call(hass, LIGHT_DOMAIN, "turn_off", entity_id=LIGHT),
    )
    log = sim.udp_log
    assert len(log) == 25
    # Every CHOICE immediately follows a START.
    for index, datagram in enumerate(log):
        if b"CHOICE" in datagram:
            assert log[index - 1] == b"FFAA MODE START BB"
    # Final assumed state equals the simulator's real state.
    state = hass.states.get(LIGHT)
    assert (state.state == STATE_ON) == sim.lights_on


async def test_two_trees_independent(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, sims: dict[str, SimTree]
) -> None:
    """Commands go only to the targeted tree."""
    second = MockConfigEntry(
        domain=DOMAIN,
        title="Show Tree (WiiMu_AP_9F9F)",
        unique_id="0022a1b2c3d5",
        data={CONF_HOST: TREE_HOST_2},
    )
    second.add_to_hass(hass)
    await hass.config_entries.async_setup(second.entry_id)
    await hass.async_block_till_done()

    await _call(hass, LIGHT_DOMAIN, "turn_on", entity_id="light.show_tree_wiimu_ap_9f9f")
    assert sims[TREE_HOST_2].lights_on
    assert sims[TREE_HOST].udp_log == []
    await asyncio.gather(
        _call(hass, LIGHT_DOMAIN, "turn_on", entity_id=LIGHT, effect="fade"),
        _call(hass, LIGHT_DOMAIN, "turn_off", entity_id="light.show_tree_wiimu_ap_9f9f"),
    )
    assert sims[TREE_HOST].effect == 12
    assert not sims[TREE_HOST_2].lights_on


async def test_device_registry(hass: HomeAssistant, loaded_entry: MockConfigEntry) -> None:
    """The device uses the stable identifier and honest model information."""
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), loaded_entry.entry_id)
    assert len(devices) == 1
    device = devices[0]
    assert device.identifiers == {(DOMAIN, RAOP_ID)}
    assert device.manufacturer == "Holiday Living"
    assert device.model == "Show Tree (WiiMu-A02)"
    # The RAOP prefix is not claimed to be a MAC address.
    assert device.connections == set()
    ent = er.async_get(hass).async_get(LIGHT)
    assert ent.unique_id == f"{RAOP_ID}_light"


async def test_restore_state(
    hass: HomeAssistant, entry: MockConfigEntry, sims: dict[str, SimTree], sim: SimTree
) -> None:
    """The last assumed state survives a restart without sending commands."""
    mock_restore_cache(hass, [State(LIGHT, STATE_ON, {ATTR_EFFECT: "fade"})])
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    state = hass.states.get(LIGHT)
    assert state.state == STATE_ON
    assert state.attributes[ATTR_EFFECT] == "fade"
    assert hass.states.get(SELECT).state == "fade"
    assert sim.udp_log == []


async def test_restore_ignores_bad_effect(
    hass: HomeAssistant, entry: MockConfigEntry, sims: dict[str, SimTree]
) -> None:
    """A stale or unknown effect name from storage is dropped."""
    mock_restore_cache(hass, [State(LIGHT, STATE_OFF, {ATTR_EFFECT: "07 - Steady white"})])
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    state = hass.states.get(LIGHT)
    assert state.state == STATE_OFF
    assert state.attributes.get(ATTR_EFFECT) is None


async def test_unavailable_after_missed_checks(
    hass: HomeAssistant, loaded_entry: MockConfigEntry, mock_reachable: AsyncMock
) -> None:
    """Three missed reachability checks mark the tree unavailable; one success restores it."""
    mock_reachable.return_value = False
    for minutes in (1, 2):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=minutes))
        await hass.async_block_till_done()
        assert hass.states.get(LIGHT).state != STATE_UNAVAILABLE
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=3))
    await hass.async_block_till_done()
    assert hass.states.get(LIGHT).state == STATE_UNAVAILABLE
    assert hass.states.get(SELECT).state == STATE_UNAVAILABLE

    mock_reachable.return_value = True
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=4))
    await hass.async_block_till_done()
    assert hass.states.get(LIGHT).state != STATE_UNAVAILABLE


async def test_reachability_disabled(
    hass: HomeAssistant, entry: MockConfigEntry, sims: dict[str, SimTree], mock_reachable: AsyncMock
) -> None:
    """With the check off, nothing is probed."""
    entry = MockConfigEntry(
        domain=DOMAIN, title=entry.title, unique_id=entry.unique_id,
        data=dict(entry.data), options={"check_reachability": False},
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=5))
    await hass.async_block_till_done()
    mock_reachable.assert_not_called()


async def test_unload(hass: HomeAssistant, loaded_entry: MockConfigEntry) -> None:
    """The entry unloads cleanly."""
    assert await hass.config_entries.async_unload(loaded_entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(LIGHT).state == STATE_UNAVAILABLE


async def test_identifier_migration(hass: HomeAssistant, sims: dict[str, SimTree]) -> None:
    """Adopting a stable ID keeps the existing entities."""
    entry = MockConfigEntry(domain=DOMAIN, title="Show Tree", data={CONF_HOST: TREE_HOST})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    ent_reg = er.async_get(hass)
    entity_id = ent_reg.async_get_entity_id(LIGHT_DOMAIN, DOMAIN, f"{entry.entry_id}_light")
    assert entity_id
    registry = dr.async_get(hass)
    device = dr.async_entries_for_config_entry(registry, entry.entry_id)[0]
    # Newer HA versions no longer merge registry records across entries.
    # Always seed the unrelated identifier on the actual record under test.
    registry.async_update_device(
        device.id, new_identifiers=device.identifiers | {("other_test", "shared")}
    )
    other = None
    if not hasattr(registry, "async_get_devices"):
        # Legacy HA supports shared ownership of the same record.
        other = MockConfigEntry(domain="other_test", title="Shared device")
        other.add_to_hass(hass)
        registry.async_get_or_create(
            config_entry_id=other.entry_id,
            identifiers={(DOMAIN, entry.entry_id), ("other_test", "shared")},
        )

    hass.config_entries.async_update_entry(entry, unique_id=RAOP_ID)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert ent_reg.async_get(entity_id).unique_id == f"{RAOP_ID}_light"
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert len(devices) == 1
    assert devices[0].id == device.id
    assert devices[0].identifiers == {(DOMAIN, RAOP_ID), ("other_test", "shared")}
    if other is not None:
        assert other.entry_id in devices[0].config_entries


async def test_identifier_collision_keeps_existing_entity(
    hass: HomeAssistant, sims: dict[str, SimTree]
) -> None:
    """Do not migrate only part of an entry or steal a colliding registry ID."""
    entry = MockConfigEntry(domain=DOMAIN, title="Show Tree", data={CONF_HOST: TREE_HOST})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    old_id = registry.async_get_entity_id(LIGHT_DOMAIN, DOMAIN, f"{entry.entry_id}_light")
    assert old_id is not None
    other = MockConfigEntry(domain=DOMAIN, title="Other tree", data={CONF_HOST: TREE_HOST_2})
    other.add_to_hass(hass)
    collision = registry.async_get_or_create(
        LIGHT_DOMAIN, DOMAIN, f"{RAOP_ID}_light", config_entry=other
    )

    hass.config_entries.async_update_entry(entry, unique_id=RAOP_ID)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(old_id).unique_id == f"{entry.entry_id}_light"
    assert registry.async_get(collision.entity_id).config_entry_id == other.entry_id
    assert hass.states.get(old_id) is not None
    assert len(dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)) == 1


async def test_diagnostics_redacted(
    hass: HomeAssistant, hass_client, loaded_entry: MockConfigEntry, sim: SimTree
) -> None:
    """Diagnostics contain counters but no addresses or identifiers."""
    await _call(hass, LIGHT_DOMAIN, "turn_on", entity_id=LIGHT, effect="warm_white")
    if get_diagnostics_for_config_entry is not None:
        diag = await get_diagnostics_for_config_entry(hass, hass_client, loaded_entry)
    else:
        from custom_components.wiimu_tree.diagnostics import (
            async_get_config_entry_diagnostics,
        )

        diag = await async_get_config_entry_diagnostics(hass, loaded_entry)
    text = repr(diag)
    assert TREE_HOST not in text
    assert RAOP_ID not in text
    assert "WiiMu_AP_1A2B" not in text
    assert diag["entry"]["data"][CONF_HOST] == "**REDACTED**"
    assert diag["device"]["commands"]["acknowledged"] == 2
    assert diag["device"]["assumed_effect"] == "warm_white"
    assert diag["integration_version"] == "1.1.1"
