"""LAN discovery address selection."""

from unittest.mock import AsyncMock, patch

from wiimu_setup.lan import select_lan_address


async def test_discover_ignores_setup_ip_and_unreachable_candidates() -> None:
    addresses = ["10.10.10.254", "192.0.2.10", "192.0.2.11", "fe80::1"]
    with patch("wiimu_setup.lan.tcp_open", AsyncMock(side_effect=[False, True])) as probe:
        assert await select_lan_address(addresses) == "192.0.2.11"
        assert [call.args[0] for call in probe.call_args_list] == ["192.0.2.10", "192.0.2.11"]


async def test_discover_setup_only_is_not_a_lan_device() -> None:
    with patch("wiimu_setup.lan.tcp_open", AsyncMock()) as probe:
        assert await select_lan_address(["10.10.10.254"]) is None
        probe.assert_not_called()
