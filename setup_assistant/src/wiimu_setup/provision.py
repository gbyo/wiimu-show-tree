"""Wi-Fi provisioning for a Show Tree over its factory access point.

Safety model
------------
* Nothing is written to NVRAM until the tree has actually joined the chosen
  network and received an address. Until then a power cycle restores the
  tree's previous behaviour.
* NVRAM is written in a crash-safe order: ``ApCliEnable`` is set to ``0``
  first and back to ``1`` last. If setup is interrupted half-way, the tree
  boots with its client disabled (factory access point only) rather than with
  a half-written configuration.
* The previous settings are read first and can be restored.
* The factory access point and Telnet are never disabled: they are the
  recovery path.
* Passwords are sent to the tree (unavoidable: the firmware has no other
  interface) but never logged, returned to the UI, or written to disk here.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import contextlib
from dataclasses import dataclass, field
import ipaddress
import logging
import re

from .lan import FACTORY_HOST
from .survey import Network, parse_site_survey
from .telnet import (
    TelnetAuthError,
    TelnetClosedError,
    TelnetConnectError,
    TelnetError,
    TelnetShell,
    TelnetTimeoutError,
)
from .validation import PskPlan, ValidationError, check_ssid, plan_psk, shell_quote

_LOGGER = logging.getLogger(__name__)

NVRAM_KEYS = (
    "ApCliSsid",
    "ApCliAuthMode",
    "ApCliEncrypType",
    "ApCliWPAPSK",
    "ApCliChannel",
    "ApCliEnable",
)
# Default administrator login of WiiMu/Ralink SDK firmware (NVRAM
# Login/Password); the SDK also uses it for the root shell. A changed login
# is asked for in the UI.
DEFAULT_LOGINS: list[tuple[str, str]] = [("admin", "admin")]

_INET = re.compile(r"inet addr:\s*(\d{1,3}(?:\.\d{1,3}){3})")
_MASK = re.compile(r"Mask:\s*(\d{1,3}(?:\.\d{1,3}){3})")
_HWADDR = re.compile(r"HWaddr\s+([0-9A-Fa-f:]{17})")
_AP = re.compile(r"Access Point:\s*([0-9A-Fa-f:]{17}|Not-Associated|Invalid)", re.IGNORECASE)
_ESSID = re.compile(r'ESSID:"([^"]*)"')
_CHANNEL = re.compile(r"Channel[=:]\s*(\d+)")
_FACTORY_SSID = re.compile(r'ESSID:"(WiiMu_AP_[0-9A-Za-z]+)"')


class ProvisionError(Exception):
    """A provisioning step failed; ``code`` selects the message in the UI."""

    def __init__(self, code: str, detail: str = "") -> None:
        """Initialize."""
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


@dataclass
class Timing:
    """Timeouts in seconds (tests shrink them)."""

    connect: float = 8.0
    command: float = 15.0
    survey_wait: float = 4.0
    association: float = 90.0
    channel_fallback_after: float = 25.0
    dhcp: float = 60.0
    dhcp_renew_after: float = 10.0
    poll: float = 2.0
    reconnect: float = 90.0


@dataclass
class DeviceInfo:
    """What we learned about the connected device."""

    compatible: bool
    is_show_tree: bool
    has_apcli: bool
    has_nvram: bool
    has_startup_script: bool
    kernel: str = ""
    busybox: str = ""
    factory_ssid: str = ""
    ap_channel: int | None = None
    saved_ssid: str = ""
    saved_enabled: bool = False
    previous_setup_incomplete: bool = False
    problems: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        """Serialize for the UI (no secrets)."""
        return dict(self.__dict__)


@dataclass
class Result:
    """Outcome of a successful setup."""

    ssid: str
    channel: int
    ip_address: str
    hw_address: str
    psk_mode: str
    gateway_route: bool

    def as_dict(self) -> dict[str, object]:
        """Serialize for the UI."""
        return dict(self.__dict__)


Progress = Callable[[str, str], None]
"""Callback(step_code, message) for the UI."""


class Provisioner:
    """Drive one tree through Wi-Fi setup."""

    def __init__(
        self,
        host: str = FACTORY_HOST,
        port: int = 23,
        *,
        timing: Timing | None = None,
    ) -> None:
        """Initialize."""
        self.host = host
        self.port = port
        self.timing = timing or Timing()
        self.shell = TelnetShell()
        self._login: tuple[str, str] | None = None
        self._logins: list[tuple[str, str]] = list(DEFAULT_LOGINS)
        self.backup: dict[str, str] | None = None
        self.networks: list[Network] = []
        self.info: DeviceInfo | None = None

    # -- session ------------------------------------------------------

    async def connect(self, login: tuple[str, str] | None = None) -> None:
        """Open a shell. ``login`` is a user-supplied login to try first."""
        logins = ([login] if login else []) + [
            item for item in self._logins if item != login
        ]
        try:
            used = await self.shell.connect(
                self.host, self.port, logins=logins, timeout=self.timing.connect
            )
        except TelnetConnectError as err:
            raise ProvisionError("not_reachable") from err
        except TelnetAuthError as err:
            raise ProvisionError("auth_failed") from err
        except TelnetError as err:
            raise ProvisionError("not_reachable", str(err)) from err
        self._login = used
        if used is not None:
            self._logins = [used]

    async def close(self) -> None:
        """Close the shell."""
        await self.shell.close()

    async def _reconnect(self, deadline: float) -> None:
        loop = asyncio.get_running_loop()
        while loop.time() < deadline:
            try:
                await self.shell.connect(
                    self.host,
                    self.port,
                    logins=[self._login] if self._login else [("", "")],
                    timeout=min(self.timing.connect, max(1.0, deadline - loop.time())),
                )
                return
            except TelnetError:
                await asyncio.sleep(min(self.timing.poll, 2.0))
        raise ProvisionError("lost_connection")

    async def _run(
        self, command: str, *, secrets_: list[str] | None = None, check: bool = False
    ) -> str:
        """Run a command, reconnecting once if the link dropped."""
        loop = asyncio.get_running_loop()
        for attempt in range(2):
            try:
                if not self.shell.connected:
                    await self._reconnect(loop.time() + self.timing.reconnect)
                out, rc = await self.shell.run(
                    command, timeout=self.timing.command, secrets_=secrets_
                )
            except (TelnetClosedError, TelnetTimeoutError):
                if attempt:
                    raise
                await self.shell.close()
                continue
            if check and rc != 0:
                raise ProvisionError("command_failed", command.split(" ", 1)[0])
            return out
        raise ProvisionError("lost_connection")  # pragma: no cover

    # -- identify -----------------------------------------------------

    async def identify(self) -> DeviceInfo:
        """Check that this is a Show Tree with the expected firmware tools."""
        ps = await self._run("ps")
        is_tree = "m1transerver_nietech" in ps
        apcli = await self._run("iwconfig apcli0")
        has_apcli = "apcli0" in apcli and "No such device" not in apcli
        ra0 = await self._run("iwconfig ra0")
        nvram_out = await self._run("nvram_get 2860 ApCliEnable")
        has_nvram = "not found" not in nvram_out
        live = await self._run("ls /system/workdir/live.sh")
        has_live = "No such file" not in live and "live.sh" in live
        kernel = (await self._run("cat /proc/version")).strip()
        busybox = (await self._run("busybox")).strip().splitlines()[:1]

        info = DeviceInfo(
            compatible=False,
            is_show_tree=is_tree,
            has_apcli=has_apcli,
            has_nvram=has_nvram,
            has_startup_script=has_live,
            kernel=kernel[:120],
            busybox=busybox[0][:80] if busybox else "",
        )
        if m := _FACTORY_SSID.search(ra0):
            info.factory_ssid = m.group(1)
        if m := _CHANNEL.search(ra0):
            info.ap_channel = int(m.group(1))
        if has_nvram:
            saved = await self._read_nvram()
            self.backup = saved
            info.saved_ssid = saved.get("ApCliSsid", "")
            info.saved_enabled = saved.get("ApCliEnable") == "1"
            info.previous_setup_incomplete = (
                not info.saved_enabled and bool(saved.get("ApCliSsid"))
            )
        if not is_tree:
            info.problems.append("not_show_tree")
        if not has_apcli:
            info.problems.append("no_apcli")
        if not has_nvram:
            info.problems.append("no_nvram")
        if not has_live:
            info.problems.append("no_startup_script")
        info.compatible = not info.problems
        self.info = info
        return info

    async def _read_nvram(self) -> dict[str, str]:
        values: dict[str, str] = {}
        for key in NVRAM_KEYS:
            out = await self._run(f"nvram_get 2860 {key}")
            values[key] = out.rstrip("\r\n")
        return values

    # -- scan ---------------------------------------------------------

    async def scan(self) -> list[Network]:
        """Run a site survey and return parsed networks."""
        await self._run("iwpriv ra0 set SiteSurvey=1")
        await asyncio.sleep(self.timing.survey_wait)
        text = await self._run("iwpriv ra0 get_site_survey")
        networks = parse_site_survey(text)
        if not networks:
            # The radio can need a second pass right after boot.
            await asyncio.sleep(self.timing.survey_wait)
            networks = parse_site_survey(await self._run("iwpriv ra0 get_site_survey"))
        self.networks = networks
        return networks

    # -- provisioning -------------------------------------------------

    def _select(self, ssid: str) -> Network:
        for net in self.networks:
            if net.ssid == ssid:
                return net
        raise ProvisionError("network_not_found")

    async def provision(
        self,
        ssid: str,
        password: str,
        *,
        progress: Progress | None = None,
        bssid: str | None = None,
    ) -> Result:
        """Join ``ssid``, verify, then save. Raises ``ProvisionError``."""
        report = progress or (lambda code, msg: None)
        net = self._select(ssid)
        if not net.supported:
            raise ProvisionError("network_unsupported", net.problem)
        try:
            check_ssid(ssid)
            plan = plan_psk(password, ssid)
        except ValidationError as err:
            raise ProvisionError(err.code, err.message) from err

        if self.backup is None:
            self.backup = await self._read_nvram()

        report("joining", f"Asking the tree to join {ssid}…")
        try:
            await self._apply_runtime(ssid, plan, bssid)
            ip, hw, route_ok, channel = await self._wait_for_network(net, report)
        except ProvisionError:
            report("rolling_back", "Undoing the temporary change…")
            await self._rollback_runtime()
            raise

        report("saving", "Saving the settings on the tree…")
        await self._persist(ssid, plan, channel)
        report("verifying", "Checking the saved settings…")
        await self.verify_saved(ssid, plan, channel)
        report("done", "Done")
        return Result(
            ssid=ssid,
            channel=channel,
            ip_address=ip,
            hw_address=hw,
            psk_mode=plan.mode,
            gateway_route=route_ok,
        )

    async def repair_wifi(self, *, progress: Progress | None = None) -> Result:
        """Reconnect to the saved network without changing its credentials."""
        if self.info is None or not self.info.compatible:
            raise ProvisionError("not_show_tree")
        report = progress or (lambda code, msg: None)
        saved = await self._read_nvram()
        ssid = saved["ApCliSsid"]
        if (
            saved["ApCliEnable"] != "1"
            or saved["ApCliAuthMode"] != "WPA2PSK"
            or saved["ApCliEncrypType"] != "AES"
            or not saved["ApCliWPAPSK"]
        ):
            raise ProvisionError("no_saved_network")
        try:
            check_ssid(ssid)
            plan = plan_psk(saved["ApCliWPAPSK"], ssid)
        except ValidationError as err:
            raise ProvisionError("no_saved_network") from err
        # Only repair existing supported settings. Do not substitute a new
        # key or join another SSID as a side effect of repair.
        if plan.value != saved["ApCliWPAPSK"] and not (
            plan.mode == "pmk" and plan.value == saved["ApCliWPAPSK"].lower()
        ):
            raise ProvisionError("no_saved_network")
        self.backup = saved
        report("joining", "Looking for the saved Wi-Fi network…")
        await self.scan()
        net = self._select(ssid)
        if not net.supported:
            raise ProvisionError("network_unsupported", net.problem)
        try:
            # Retune before enabling the client. The factory AP may briefly
            # disappear; _run reconnects the Telnet session automatically.
            await self._run("iwpriv apcli0 set ApCliEnable=0", check=True)
            report("channel", f"Moving the tree's radio to channel {net.channel}…")
            await self._move_channel(net.channel)
            await self._apply_runtime(ssid, plan, None)
            ip, hw, route_ok, channel = await self._wait_for_network(net, report)
        except (ProvisionError, TelnetError):
            report("rolling_back", "Restoring the previous settings…")
            await self._rollback_runtime()
            raise
        # Only the channel needs to change in persistent storage.
        report("saving", "Saving the updated Wi-Fi channel…")
        try:
            await self._nvram_set("ApCliChannel", str(channel))
        except (ProvisionError, TelnetError) as err:
            raise ProvisionError("save_failed") from err
        report("verifying", "Checking the saved settings…")
        if await self._read_nvram() != {**saved, "ApCliChannel": str(channel)}:
            raise ProvisionError("verify_failed", "channel")
        report("done", "Done")
        return Result(ssid, channel, ip, hw, plan.mode, route_ok)

    async def _move_channel(self, channel: int) -> None:
        """Retune the radio, then check it even if Telnet was disconnected."""
        before = _CHANNEL.search(await self._run("iwconfig ra0"))
        if before and int(before.group(1)) == channel:
            return
        try:
            await self._run(f"iwpriv ra0 set Channel={channel}", check=True)
        except (TelnetClosedError, TelnetTimeoutError):
            # The channel change itself can interrupt the acknowledgement.
            await self.shell.close()
        after = _CHANNEL.search(await self._run("iwconfig ra0"))
        if not after or int(after.group(1)) != channel:
            raise ProvisionError("command_failed", "iwpriv")

    async def _apply_runtime(self, ssid: str, plan: PskPlan, bssid: str | None) -> None:
        q_ssid = shell_quote(f"ApCliSsid={ssid}")
        q_psk = shell_quote(f"ApCliWPAPSK={plan.value}")
        secret = [plan.value]
        # Order follows the Ralink driver: the PSK is derived from the SSID
        # set at that moment, and setting the SSID again re-derives it.
        commands = [
            ("iwpriv apcli0 set ApCliEnable=0", None),
            ("iwpriv apcli0 set ApCliAuthMode=WPA2PSK", None),
            ("iwpriv apcli0 set ApCliEncrypType=AES", None),
            (f"iwpriv apcli0 set {q_ssid}", None),
            (f"iwpriv apcli0 set {q_psk}", secret),
            (f"iwpriv apcli0 set {q_ssid}", None),
        ]
        if bssid:
            if not re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", bssid):
                raise ProvisionError("invalid_bssid")
            commands.append((f"iwpriv apcli0 set ApCliBssid={bssid}", None))
        commands.append(("iwpriv apcli0 set ApCliEnable=1", None))
        for command, secrets_ in commands:
            await self._run(command, secrets_=secrets_)

    async def _wait_for_network(
        self, net: Network, report: Progress
    ) -> tuple[str, str, bool, int]:
        """Wait for association, then for a DHCP address.

        The tree has one radio: when it joins a network on another channel,
        its own access point moves too and this computer is briefly dropped.
        Reconnection is handled by ``_run``.
        """
        loop = asyncio.get_running_loop()
        start = loop.time()
        deadline = start + self.timing.association
        channel_set = False
        associated = False
        report(
            "associating",
            "Connecting… The tree's own Wi-Fi may blink off for a moment; "
            "your computer should reconnect to it automatically.",
        )
        while loop.time() < deadline:
            try:
                out = await self._run("iwconfig apcli0")
            except (TelnetError, ProvisionError):
                report("reconnecting", "Reconnecting to the tree…")
                await asyncio.sleep(self.timing.poll)
                continue
            ap = _AP.search(out)
            essid = _ESSID.search(out)
            if (
                ap
                and ":" in ap.group(1)
                and essid
                and essid.group(1) == net.ssid
            ):
                associated = True
                break
            if (
                not channel_set
                and loop.time() - start >= self.timing.channel_fallback_after
                and self.info is not None
                and self.info.ap_channel not in (None, net.channel)
            ):
                # Some driver builds only join networks on the radio's
                # current channel.
                channel_set = True
                report("channel", f"Moving the tree's radio to channel {net.channel}…")
                with contextlib.suppress(TelnetError, ProvisionError):
                    await self._run("iwpriv apcli0 set ApCliEnable=0")
                    await self._move_channel(net.channel)
                    await self._run("iwpriv apcli0 set ApCliEnable=1")
            await asyncio.sleep(self.timing.poll)
        if not associated:
            raise ProvisionError("association_timeout")

        report("dhcp", "Connected. Waiting for your router to give the tree an address…")
        start = loop.time()
        deadline = start + self.timing.dhcp
        renewed = False
        while loop.time() < deadline:
            try:
                out = await self._run("ifconfig apcli0")
                routes = await self._run("route -n")
                wireless = await self._run("iwconfig apcli0")
            except (TelnetError, ProvisionError):
                await asyncio.sleep(self.timing.poll)
                continue
            if (m := _INET.search(out)) and (mask := _MASK.search(out)):
                ip = m.group(1)
                try:
                    addr = ipaddress.IPv4Address(ip)
                    subnet = ipaddress.IPv4Network((ip, mask.group(1)), strict=False)
                except ValueError:
                    subnet = None
                else:
                    if (
                        addr.is_unspecified or addr.is_loopback or addr.is_link_local
                        or addr.is_multicast or ip == FACTORY_HOST
                    ):
                        subnet = None
                rows = [line.split() for line in routes.splitlines()]
                # A leftover IPv4 address alone is not proof of DHCP.
                # Require its directly connected subnet route on apcli0.
                local_route = subnet is not None and any(
                    len(row) >= 8 and row[-1] == "apcli0"
                    and row[0] == str(subnet.network_address)
                    and row[2] == str(subnet.netmask) and "U" in row[3]
                    for row in rows
                )
                ap, essid, ch = _AP.search(wireless), _ESSID.search(wireless), _CHANNEL.search(wireless)
                if (
                    local_route and ap and ":" in ap.group(1) and essid
                    and essid.group(1) == net.ssid and ch and 1 <= int(ch.group(1)) <= 14
                ):
                    hw = _HWADDR.search(out)
                    route_ok = any(
                        row[:1] in (["default"], ["0.0.0.0"]) and row[-1] == "apcli0"
                        for row in rows
                    )
                    return ip, hw.group(1).lower() if hw else "", route_ok, int(ch.group(1))
            if not renewed and loop.time() - start >= self.timing.dhcp_renew_after:
                renewed = True
                report("dhcp", "Requesting a fresh address from your router…")
                await self._renew_dhcp()
            await asyncio.sleep(self.timing.poll)
        raise ProvisionError("dhcp_timeout")

    async def _renew_dhcp(self) -> None:
        """Ask the existing uplink DHCP client to renew; do not start a duplicate."""
        with contextlib.suppress(TelnetError, ProvisionError):
            for line in (await self._run("ps")).splitlines():
                fields = line.split()
                if not fields or not fields[0].isdigit() or int(fields[0]) <= 1:
                    continue
                for i, field in enumerate(fields):
                    if field.rsplit("/", 1)[-1] == "udhcpc" and any(
                        fields[j:j + 2] == ["-i", "apcli0"] or fields[j] == "-iapcli0"
                        for j in range(i + 1, len(fields))
                    ):
                        await self._run(f"kill -USR1 {int(fields[0])}")
                        return

    async def _rollback_runtime(self) -> None:
        """Return the radio to its saved configuration (NVRAM untouched)."""
        try:
            await self._run("iwpriv apcli0 set ApCliEnable=0")
            if self.backup and self.backup.get("ApCliEnable") == "1":
                saved = self.backup
                psk = saved.get("ApCliWPAPSK", "")
                channel = saved.get("ApCliChannel", "")
                if channel.isdigit() and 1 <= int(channel) <= 14:
                    current = _CHANNEL.search(await self._run("iwconfig ra0"))
                    if current and int(current.group(1)) != int(channel):
                        await self._move_channel(int(channel))
                for command, secrets_ in (
                    (f"iwpriv apcli0 set ApCliAuthMode={shell_quote(saved.get('ApCliAuthMode', ''))}", None),
                    (f"iwpriv apcli0 set ApCliEncrypType={shell_quote(saved.get('ApCliEncrypType', ''))}", None),
                    (f"iwpriv apcli0 set {shell_quote('ApCliSsid=' + saved.get('ApCliSsid', ''))}", None),
                    (f"iwpriv apcli0 set {shell_quote('ApCliWPAPSK=' + psk)}", [psk]),
                    (f"iwpriv apcli0 set {shell_quote('ApCliSsid=' + saved.get('ApCliSsid', ''))}", None),
                    ("iwpriv apcli0 set ApCliEnable=1", None),
                ):
                    await self._run(command, secrets_=secrets_)
        except (TelnetError, ProvisionError, ValidationError):
            _LOGGER.warning("Could not roll back the radio; a power cycle restores it")

    async def _nvram_set(self, key: str, value: str, *, secret: bool = False) -> None:
        await self._run(
            f"nvram_set 2860 {key} {shell_quote(value)}",
            secrets_=[value] if secret else None,
            check=True,
        )

    async def _persist(self, ssid: str, plan: PskPlan, channel: int) -> None:
        try:
            await self._nvram_set("ApCliEnable", "0")
            await self._nvram_set("ApCliAuthMode", "WPA2PSK")
            await self._nvram_set("ApCliEncrypType", "AES")
            await self._nvram_set("ApCliSsid", ssid)
            await self._nvram_set("ApCliWPAPSK", plan.value, secret=True)
            await self._nvram_set("ApCliChannel", str(int(channel)))
            await self._nvram_set("ApCliEnable", "1")
        except (TelnetError, ProvisionError) as err:
            raise ProvisionError("save_failed", str(err)) from err

    async def verify_saved(self, ssid: str, plan: PskPlan, channel: int) -> dict[str, bool]:
        """Read NVRAM back and compare without revealing the password."""
        saved = await self._read_nvram()
        checks = {
            "ssid": saved["ApCliSsid"] == ssid,
            "auth": saved["ApCliAuthMode"] == "WPA2PSK",
            "cipher": saved["ApCliEncrypType"] == "AES",
            "password": saved["ApCliWPAPSK"] == plan.value,
            "channel": saved["ApCliChannel"] == str(channel),
            "enabled": saved["ApCliEnable"] == "1",
        }
        if not all(checks.values()):
            bad = ", ".join(k for k, ok in checks.items() if not ok)
            raise ProvisionError("verify_failed", bad)
        return checks

    async def saved_summary(self) -> dict[str, object]:
        """Saved client settings for display; the password is never returned."""
        saved = await self._read_nvram()
        return {
            "ssid": saved["ApCliSsid"],
            "security": f"{saved['ApCliAuthMode']}/{saved['ApCliEncrypType']}".strip("/"),
            "channel": saved["ApCliChannel"],
            "enabled": saved["ApCliEnable"] == "1",
            "password_saved": bool(saved["ApCliWPAPSK"]),
        }

    async def restore_backup(self) -> None:
        """Write back the settings read before setup started."""
        if self.backup is None:
            raise ProvisionError("no_backup")
        saved = self.backup
        await self._nvram_set("ApCliEnable", "0")
        for key in NVRAM_KEYS:
            if key == "ApCliEnable":
                continue
            await self._nvram_set(key, saved.get(key, ""), secret=key == "ApCliWPAPSK")
        await self._nvram_set("ApCliEnable", saved.get("ApCliEnable", "0") or "0")
        await self._rollback_runtime()
