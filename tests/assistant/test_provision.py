"""End-to-end provisioning against the simulated tree."""

from __future__ import annotations

import asyncio
from dataclasses import replace
import logging

import pytest

from wiimu_setup.lan import say_hello, send_light_command, tcp_open
from wiimu_setup.provision import Provisioner, ProvisionError
from wiimu_setup.telnet import TelnetShell
from wiimu_simulator import SimTree, pmk_hex

from .conftest import FAST, HOME, IOT


async def test_login_and_identify(prov: Provisioner, tree: SimTree) -> None:
    """The tree is recognised as a compatible Show Tree."""
    info = await prov.identify()
    assert info.compatible
    assert info.is_show_tree
    assert info.factory_ssid == "WiiMu_AP_1A2B"
    assert info.ap_channel == 1
    assert "2.6.21" in info.kernel
    assert "1.12.1" in info.busybox
    assert prov.backup is not None


async def test_wiimu_speaker_rejected(tree: SimTree) -> None:
    """A WiiMu module without the tree's lighting service is not a tree."""
    tree.is_show_tree = False
    prov = Provisioner("127.0.0.1", tree.ports["telnet"], timing=FAST)
    await prov.connect()
    info = await prov.identify()
    assert not info.compatible
    assert info.problems == ["not_show_tree"]
    await prov.close()


async def test_failed_authentication(tree: SimTree) -> None:
    """A changed login is reported as auth_failed, then accepted when supplied."""
    tree.login = ("admin", "changed")
    prov = Provisioner("127.0.0.1", tree.ports["telnet"], timing=FAST)
    with pytest.raises(ProvisionError) as err:
        await prov.connect()
    assert err.value.code == "auth_failed"
    await prov.connect(("admin", "changed"))
    assert (await prov.identify()).compatible
    await prov.close()


async def test_no_login_shell(tree: SimTree) -> None:
    """Firmware that opens a shell without a login also works."""
    tree.login = None
    prov = Provisioner("127.0.0.1", tree.ports["telnet"], timing=FAST)
    await prov.connect()
    assert (await prov.identify()).compatible
    await prov.close()


async def test_not_reachable() -> None:
    """No tree at the address."""
    prov = Provisioner("127.0.0.1", 1, timing=FAST)
    with pytest.raises(ProvisionError) as err:
        await prov.connect()
    assert err.value.code == "not_reachable"


async def test_scan(prov: Provisioner) -> None:
    """Survey results are parsed with support flags."""
    nets = {n.ssid: n for n in await prov.scan()}
    assert nets["HomeNet"].supported
    assert nets["Tree-IoT"].supported
    assert not nets["Smith Family WiFi"].supported
    assert not nets["CoffeeShop"].supported


async def test_provision_success_and_persist(
    prov: Provisioner, tree: SimTree, caplog: pytest.LogCaptureFixture
) -> None:
    """Join, verify, save; settings survive a reboot; nothing secret is logged."""
    caplog.set_level(logging.DEBUG)
    await prov.identify()
    await prov.scan()
    events: list[str] = []
    result = await prov.provision(HOME.ssid, HOME.password, progress=lambda c, m: events.append(c))
    assert result.ip_address == "192.168.50.77"
    assert result.channel == 6
    assert result.psk_mode == "passphrase"
    assert result.gateway_route
    assert events[0] == "joining" and events[-1] == "done"
    assert tree.nvram == {
        "ApCliEnable": "1",
        "ApCliAuthMode": "WPA2PSK",
        "ApCliEncrypType": "AES",
        "ApCliSsid": "HomeNet",
        "ApCliWPAPSK": HOME.password,
        "ApCliChannel": "6",
    }
    # Persistence: power-cycle the simulated tree.
    await tree.reboot()
    await asyncio.sleep(0.4)
    assert tree.associated is not None and tree.associated.ssid == "HomeNet"
    assert tree.apcli_ip

    # Credentials never appear in logs or the support transcript.
    assert HOME.password not in caplog.text
    assert HOME.password not in "\n".join(prov.shell.transcript)
    summary = await prov.saved_summary()
    assert HOME.password not in repr(summary)
    assert summary["password_saved"] is True


async def test_provision_special_password_uses_pmk(prov: Provisioner, tree: SimTree) -> None:
    """A password full of shell metacharacters is stored as a hex PMK and still works after reboot."""
    await prov.identify()
    await prov.scan()
    result = await prov.provision(IOT.ssid, IOT.password)
    assert result.psk_mode == "pmk"
    assert tree.nvram["ApCliWPAPSK"] == pmk_hex(IOT.password, IOT.ssid)
    assert IOT.password not in "\n".join(tree.shell_log)  # never even sent
    await tree.reboot()
    await asyncio.sleep(0.4)
    assert tree.associated is not None and tree.associated.ssid == IOT.ssid


async def test_live_sh_space_hazard_is_real(tree: SimTree) -> None:
    """Why spaces are refused: the startup script splits saved values."""
    tree.nvram.update(
        ApCliSsid="Smith Family WiFi",
        ApCliAuthMode="WPA2PSK",
        ApCliEncrypType="AES",
        ApCliWPAPSK="password123",
        ApCliChannel="1",
        ApCliEnable="1",
    )
    await tree.reboot()
    await asyncio.sleep(0.4)
    assert tree.associated is None


async def test_spaces_refused_before_any_change(prov: Provisioner, tree: SimTree) -> None:
    """Unsupported names fail validation without touching the tree."""
    await prov.identify()
    await prov.scan()
    before = dict(tree.nvram)
    log_len = len(tree.shell_log)
    with pytest.raises(ProvisionError) as err:
        await prov.provision("Smith Family WiFi", "password123")
    assert err.value.code == "network_unsupported"
    assert tree.nvram == before
    assert not any("apcli0 set" in c for c in tree.shell_log[log_len:])


async def test_wrong_password_rolls_back(prov: Provisioner, tree: SimTree) -> None:
    """Association timeout: nothing saved, radio returned to its previous state."""
    await prov.identify()
    await prov.scan()
    before = dict(tree.nvram)
    events: list[str] = []
    with pytest.raises(ProvisionError) as err:
        await prov.provision(HOME.ssid, "wrong-password", progress=lambda c, m: events.append(c))
    assert err.value.code == "association_timeout"
    assert "rolling_back" in events
    assert tree.nvram == before
    assert tree.apcli.get("ApCliEnable") == "0"


async def test_dhcp_timeout(prov: Provisioner, tree: SimTree) -> None:
    """Joined but no address: reported distinctly, nothing saved."""
    HOME.dhcp = False
    try:
        await prov.identify()
        await prov.scan()
        with pytest.raises(ProvisionError) as err:
            await prov.provision(HOME.ssid, HOME.password)
        assert err.value.code == "dhcp_timeout"
        assert tree.nvram.get("ApCliSsid") is None
    finally:
        HOME.dhcp = True


async def test_channel_change_drops_and_reconnects(prov: Provisioner, tree: SimTree) -> None:
    """The radio moves channel (dropping Telnet); provisioning reconnects and finishes."""
    tree.drop_sessions_on_channel_change = True
    await prov.identify()
    await prov.scan()
    assert tree.ap_channel != HOME.channel
    result = await prov.provision(HOME.ssid, HOME.password)
    assert tree.ap_channel == HOME.channel
    assert result.ip_address


async def test_channel_fallback(prov: Provisioner, tree: SimTree) -> None:
    """Drivers that need the AP channel set first are handled."""
    tree.auto_channel_follow = False
    await prov.identify()
    await prov.scan()
    events: list[str] = []
    result = await prov.provision(HOME.ssid, HOME.password, progress=lambda c, m: events.append(c))
    assert "channel" in events
    assert result.channel == 6
    assert any("ra0 set Channel=6" in c for c in tree.shell_log)


async def test_interrupted_during_save_leaves_safe_state(prov: Provisioner, tree: SimTree) -> None:
    """If the link dies mid-save the client is disabled, not half-configured."""
    await prov.identify()
    await prov.scan()
    original = tree._cmd_nvram_set
    calls = {"n": 0}

    def flaky(args, rc):
        calls["n"] += 1
        if calls["n"] == 4:  # after ApCliEnable=0, AuthMode, EncrypType
            tree.login = ("nobody", "nope")  # block reconnection
            for writer in list(tree._sessions):
                writer.close()
            return "", 1
        return original(args, rc)

    tree._cmd_nvram_set = flaky
    with pytest.raises(ProvisionError) as err:
        await prov.provision(HOME.ssid, HOME.password)
    assert err.value.code in {"save_failed", "lost_connection"}
    assert tree.nvram["ApCliEnable"] == "0"
    # Boot falls back to the factory access point; the tree is recoverable.
    await tree.reboot()
    await asyncio.sleep(0.3)
    assert tree.associated is None


async def test_verify_detects_mismatch(prov: Provisioner, tree: SimTree) -> None:
    """A value that does not read back correctly is reported."""
    await prov.identify()
    await prov.scan()
    original = tree._cmd_nvram_set

    def truncating(args, rc):
        if len(args) == 3 and args[1] == "ApCliSsid":
            args = [args[0], args[1], args[2][:3]]
        return original(args, rc)

    tree._cmd_nvram_set = truncating
    with pytest.raises(ProvisionError) as err:
        await prov.provision(HOME.ssid, HOME.password)
    assert err.value.code == "verify_failed"
    assert "ssid" in err.value.detail
    assert HOME.password not in err.value.detail


async def test_restore_backup(prov: Provisioner, tree: SimTree) -> None:
    """Previous settings can be put back."""
    tree.nvram.update(ApCliSsid="OldNet", ApCliAuthMode="WPA2PSK", ApCliEncrypType="AES",
                      ApCliWPAPSK="oldpassword", ApCliChannel="3", ApCliEnable="1")
    await prov.identify()
    await prov.scan()
    await prov.provision(HOME.ssid, HOME.password)
    assert tree.nvram["ApCliSsid"] == "HomeNet"
    await prov.restore_backup()
    assert tree.nvram["ApCliSsid"] == "OldNet"
    assert tree.nvram["ApCliWPAPSK"] == "oldpassword"
    assert tree.nvram["ApCliEnable"] == "1"


async def test_incomplete_previous_setup_detected(tree: SimTree) -> None:
    """A half-finished earlier run is reported to the user."""
    tree.nvram.update(ApCliSsid="HomeNet", ApCliEnable="0")
    prov = Provisioner("127.0.0.1", tree.ports["telnet"], timing=FAST)
    await prov.connect()
    info = await prov.identify()
    assert info.previous_setup_incomplete
    await prov.close()


async def test_reconnect_after_reboot(prov: Provisioner, tree: SimTree) -> None:
    """After a power cycle the tree answers lighting commands and Telnet again."""
    await prov.identify()
    await prov.scan()
    await prov.provision(HOME.ssid, HOME.password)
    await tree.reboot()
    await asyncio.sleep(0.3)
    assert await send_light_command("127.0.0.1", b"FFAA MODE STOP BB", port=tree.ports["udp"], timeout=0.3)
    assert await say_hello("127.0.0.1", port=tree.ports["udp"])
    assert tree.lights_on
    assert await tcp_open("127.0.0.1", tree.ports["web"])
    out = await prov._run("nvram_get 2860 ApCliSsid")
    assert out.strip() == "HomeNet"


async def test_udp_during_boot_is_silent(tree: SimTree) -> None:
    """While booting the tree does not answer; the client reports failure, not success."""
    tree.booting = True
    assert not await send_light_command(
        "127.0.0.1", b"FFAA MODE START BB", port=tree.ports["udp"], attempts=2, timeout=0.1
    )


async def test_telnet_markers_not_confused_by_echo(tree: SimTree) -> None:
    """Command output is delimited exactly, even with server echo on."""
    shell = TelnetShell()
    await shell.connect("127.0.0.1", tree.ports["telnet"], logins=[("admin", "admin")])
    out, rc = await shell.run("echo hello")
    assert out == "hello\n" and rc == 0
    out, rc = await shell.run("nosuchcommand")
    assert rc == 127
    with pytest.raises(ValueError):
        await shell.run("echo a\nreboot")
    await shell.close()


async def test_repair_wifi_after_router_channel_change(
    prov: Provisioner, tree: SimTree, caplog: pytest.LogCaptureFixture
) -> None:
    """Repair the saved network after a real channel mismatch and DHCP stall."""
    await prov.identify()
    await prov.scan()
    await prov.provision(HOME.ssid, HOME.password)
    before = dict(tree.nvram)
    tree.networks[0] = replace(HOME, channel=11)
    tree.auto_channel_follow = False
    await tree.reboot()
    await asyncio.sleep(0.3)
    assert tree.associated is None
    tree.dhcp_needs_renewal = True
    await prov.identify()
    result = await prov.repair_wifi()
    assert result.channel == 11
    assert result.ip_address
    assert tree.associated is not None
    assert tree.nvram == {**before, "ApCliChannel": "11"}
    assert any("kill -USR1 138" in line for line in tree.shell_log)
    assert HOME.password not in caplog.text
    assert HOME.password not in "\n".join(prov.shell.transcript)
    await tree.reboot()
    await asyncio.sleep(0.4)
    assert tree.associated is not None and tree.apcli_ip


async def test_repair_does_not_save_without_subnet_route(prov: Provisioner, tree: SimTree) -> None:
    await prov.identify()
    await prov.scan()
    await prov.provision(HOME.ssid, HOME.password)
    before = dict(tree.nvram)
    tree.networks[0] = replace(HOME, channel=11)
    tree.missing_subnet_route = True
    with pytest.raises(ProvisionError) as err:
        await prov.repair_wifi()
    assert err.value.code == "dhcp_timeout"
    assert tree.nvram == before


async def test_repair_without_saved_network(prov: Provisioner, tree: SimTree) -> None:
    await prov.identify()
    before = dict(tree.nvram)
    with pytest.raises(ProvisionError) as err:
        await prov.repair_wifi()
    assert err.value.code == "no_saved_network"
    assert tree.nvram == before
