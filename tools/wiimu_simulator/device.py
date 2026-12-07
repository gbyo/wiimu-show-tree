"""Simulated WiiMu-A02 tree."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import hashlib
import shlex

LIVE_SH_KEYS = (
    "ApCliSsid",
    "ApCliAuthMode",
    "ApCliEncrypType",
    "ApCliWPAPSK",
    "ApCliChannel",
    "ApCliEnable",
)

DEVICE_MAC = "02:00:00:1a:2b:3c"  # locally administered (fictional) address


def pmk_hex(passphrase: str, ssid: str) -> str:
    """WPA2 PSK derivation (IEEE 802.11i): PBKDF2-HMAC-SHA1, 4096 rounds."""
    return hashlib.pbkdf2_hmac(
        "sha1", passphrase.encode(), ssid.encode(), 4096, 32
    ).hex()


@dataclass
class SimNetwork:
    """A Wi-Fi network visible to the simulated tree."""

    ssid: str
    password: str
    channel: int = 6
    bssid: str = "02:00:00:00:00:01"
    security: str = "WPA2PSK/AES"
    signal: int = 80
    dhcp: bool = True
    hidden: bool = False
    subnet: str = "192.168.50"


@dataclass
class SimTree:
    """State of one simulated tree."""

    networks: list[SimNetwork] = field(default_factory=list)
    login: tuple[str, str] | None = ("admin", "admin")
    ssid_suffix: str = "1A2B"
    is_show_tree: bool = True

    # Timings (seconds); tests shrink these.
    survey_time: float = 0.3
    assoc_delay: float = 0.3
    dhcp_delay: float = 0.3
    boot_delay: float = 0.5
    # Close every Telnet session when the radio changes channel, like a
    # computer that is dropped from the tree's access point.
    drop_sessions_on_channel_change: bool = True
    # The real radio follows the uplink channel; set False to model a driver
    # that needs ``iwpriv ra0 set Channel=N`` first.
    auto_channel_follow: bool = True
    dhcp_needs_renewal: bool = False
    missing_subnet_route: bool = False

    # Lighting service behaviour.
    udp_drop_first: int = 0
    udp_reply: bytes | None = b"OK"
    udp_delay: float = 0.0

    # Persistent and runtime state.
    nvram: dict[str, str] = field(default_factory=dict)
    lights_on: bool = False
    effect: int | None = None
    udp_log: list[bytes] = field(default_factory=list)
    shell_log: list[str] = field(default_factory=list)
    reboots: int = 0

    def __post_init__(self) -> None:
        """Initialize runtime state."""
        self.ap_channel = 1
        self.apcli: dict[str, str] = {}
        self.associated: SimNetwork | None = None
        self.apcli_ip: str | None = None
        self.survey_ready = False
        self.booting = False
        self._tasks: set[asyncio.Task] = set()
        self._sessions: set[asyncio.StreamWriter] = set()
        self._udp_seen = 0
        self.nvram.setdefault("ApCliEnable", "0")

    # ------------------------------------------------------------------
    # Wi-Fi model

    def _spawn(self, coro) -> None:
        task = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _find(self, ssid: str, bssid: str | None = None) -> SimNetwork | None:
        for net in self.networks:
            if net.ssid == ssid and (not bssid or bssid.lower() == net.bssid.lower()):
                return net
        return None

    def _psk_ok(self, net: SimNetwork, psk: str) -> bool:
        if len(psk) == 64 and all(c in "0123456789abcdefABCDEF" for c in psk):
            return psk.lower() == pmk_hex(net.password, net.ssid)
        return psk == net.password

    def _apcli_disable(self) -> None:
        self.associated = None
        self.apcli_ip = None

    def _apcli_enable(self) -> None:
        self._apcli_disable()
        cfg = dict(self.apcli)
        self._spawn(self._associate(cfg))

    async def _associate(self, cfg: dict[str, str]) -> None:
        # Like the driver, keep retrying while the client stays enabled.
        while True:
            await asyncio.sleep(self.assoc_delay)
            if self.apcli.get("ApCliEnable") != "1" or cfg != self.apcli:
                return
            net = self._find(cfg.get("ApCliSsid", ""), cfg.get("ApCliBssid"))
            if (
                net is not None
                and (self.auto_channel_follow or net.channel == self.ap_channel)
                and cfg.get("ApCliAuthMode") == "WPA2PSK"
                and cfg.get("ApCliEncrypType") == "AES"
                and "WPA2" in net.security
                and self._psk_ok(net, cfg.get("ApCliWPAPSK", ""))
            ):
                break
        if net.channel != self.ap_channel:
            self.ap_channel = net.channel
            if self.drop_sessions_on_channel_change:
                for writer in list(self._sessions):
                    writer.close()
        self.associated = net
        if net.dhcp and not self.dhcp_needs_renewal:
            await asyncio.sleep(self.dhcp_delay)
            if self.associated is net:
                self.apcli_ip = f"{net.subnet}.77"

    async def _site_survey(self) -> None:
        self.survey_ready = False
        await asyncio.sleep(self.survey_time)
        self.survey_ready = True

    def survey_text(self) -> str:
        """Ralink-style ``get_site_survey`` output."""
        lines = [
            "ra0       get_site_survey:",
            "Ch  SSID                             BSSID               Security"
            "               Siganl(%)W-Mode  ExtCH  NT WPS DPID",
        ]
        if self.survey_ready:
            for net in self.networks:
                ssid = "" if net.hidden else net.ssid
                lines.append(
                    f"{net.channel:<4}{ssid:<33}{net.bssid:<20}{net.security:<23}"
                    f"{net.signal:<9}{'11b/g/n':<8}{'NONE':<7}{'In':<3}{'NO':<4}"
                )
        return "\n".join(lines) + "\n"

    # ------------------------------------------------------------------
    # Reboot / startup script

    async def reboot(self) -> None:
        """Power-cycle: runtime state is lost, NVRAM is kept."""
        self.reboots += 1
        self.booting = True
        for writer in list(self._sessions):
            writer.close()
        self.apcli = {}
        self._apcli_disable()
        self.lights_on = False
        self.survey_ready = False
        await asyncio.sleep(self.boot_delay)
        self.booting = False
        self._live_sh()

    def _live_sh(self) -> None:
        """Model /system/workdir/live.sh: unquoted ``$(nvram_get ...)``.

        The real script expands saved values without quotes, so a value with
        whitespace is split into several words and only the first survives.
        """
        if self.nvram.get("ApCliEnable") != "1":
            return
        for key in LIVE_SH_KEYS:
            if key == "ApCliEnable":
                continue
            value = self.nvram.get(key, "")
            words = value.split()
            self.apcli[key] = words[0] if words else ""
        if self.nvram.get("ApCliChannel", "").isdigit():
            self.ap_channel = int(self.nvram["ApCliChannel"])
        self.apcli["ApCliEnable"] = "1"
        self._apcli_enable()

    # ------------------------------------------------------------------
    # Shell

    def run(self, argv: list[str], last_rc: int) -> tuple[str, int]:
        """Execute one simple command."""
        if not argv:
            return "", 0
        cmd, *args = argv
        handler = getattr(self, f"_cmd_{cmd.replace('-', '_')}", None)
        if handler is None:
            return f"-sh: {cmd}: not found\n", 127
        return handler(args, last_rc)

    def _cmd_echo(self, args, last_rc):
        return " ".join(a.replace("$?", str(last_rc)) for a in args) + "\n", 0

    def _cmd_true(self, args, last_rc):
        return "", 0

    def _cmd_cat(self, args, last_rc):
        if args == ["/proc/version"]:
            return (
                "Linux version 2.6.21 (wiimu@build) (gcc version 3.4.2) "
                "#1 Mon Jan 1 00:00:00 CST 2014\n",
                0,
            )
        return f"cat: can't open '{args[0] if args else ''}': No such file or directory\n", 1

    def _cmd_busybox(self, args, last_rc):
        return "BusyBox v1.12.1 (2014-01-01 00:00:00 CST) multi-call binary\n", 0

    def _cmd_ls(self, args, last_rc):
        if args == ["/system/workdir/live.sh"]:
            return "/system/workdir/live.sh\n", 0
        return f"ls: {args[0] if args else ''}: No such file or directory\n", 1

    def _cmd_ps(self, args, last_rc):
        rows = ["  PID USER       VSZ STAT COMMAND", "    1 admin     1404 S    init"]
        rows.append("   88 admin     2012 S    /system/workdir/bin/goahead")
        if self.is_show_tree:
            rows.append("  120 admin     1720 S    m1transerver_nietech")
        rows.append("  131 admin     3500 S    telnetd")
        if self.associated:
            rows.append("  138 admin     1600 S    udhcpc -i apcli0 -s /sbin/udhcpc_wl.sh")

        return "\n".join(rows) + "\n", 0

    def _cmd_kill(self, args, last_rc):
        if args == ["-USR1", "138"] and self.associated and self.associated.dhcp:
            self.dhcp_needs_renewal = False
            self.apcli_ip = f"{self.associated.subnet}.77"
            return "", 0
        return "", 1

    def _cmd_reboot(self, args, last_rc):
        self._spawn(self.reboot())
        return "", 0

    def _cmd_nvram_get(self, args, last_rc):
        if len(args) != 2 or args[0] != "2860":
            return "usage: nvram_get [2860] key\n", 1
        return self.nvram.get(args[1], "") + "\n", 0

    def _cmd_nvram_set(self, args, last_rc):
        if len(args) not in (2, 3) or args[0] != "2860":
            return "usage: nvram_set [2860] key value\n", 1
        self.nvram[args[1]] = args[2] if len(args) == 3 else ""
        return "", 0

    def _cmd_iwpriv(self, args, last_rc):
        if len(args) < 2:
            return "", 1
        iface, op, *rest = args
        if iface == "ra0" and op == "get_site_survey":
            return self.survey_text(), 0
        if op != "set" or len(rest) != 1 or "=" not in rest[0]:
            return "Invalid command\n", 1
        key, value = rest[0].split("=", 1)
        if iface == "ra0" and key == "SiteSurvey":
            self._spawn(self._site_survey())
            return "", 0
        if iface == "ra0" and key == "Channel":
            if not value.isdigit():
                return "", 1
            self.ap_channel = int(value)
            if self.drop_sessions_on_channel_change:
                for writer in list(self._sessions):
                    writer.close()
            return "", 0
        if iface == "apcli0":
            self.apcli[key] = value
            if key == "ApCliEnable":
                if value == "1":
                    self._apcli_enable()
                else:
                    self._apcli_disable()
            return "", 0
        return "Invalid command\n", 1

    def _cmd_iwconfig(self, args, last_rc):
        iface = args[0] if args else ""
        if iface == "ra0":
            return (
                f'ra0       RT2860 Wireless  ESSID:"WiiMu_AP_{self.ssid_suffix}"\n'
                f"          Mode:Managed  Channel={self.ap_channel}  "
                f"Access Point: {DEVICE_MAC.upper()}\n"
                "          Bit Rate=150 Mb/s\n",
                0,
            )
        if iface == "apcli0":
            if self.associated:
                return (
                    f'apcli0    RT2860 Wireless  ESSID:"{self.associated.ssid}"\n'
                    f"          Mode:Managed  Channel={self.associated.channel}  "
                    f"Access Point: {self.associated.bssid.upper()}\n"
                    "          Bit Rate=72 Mb/s\n",
                    0,
                )
            return (
                'apcli0    RT2860 Wireless  ESSID:""\n'
                f"          Mode:Managed  Channel={self.ap_channel}  "
                "Access Point: Not-Associated\n",
                0,
            )
        return f"{iface}     no wireless extensions.\n", 0

    def _cmd_ifconfig(self, args, last_rc):
        if args != ["apcli0"]:
            return "", 1
        lines = [f"apcli0    Link encap:Ethernet  HWaddr {DEVICE_MAC.upper()}"]
        if self.apcli_ip:
            lines.append(
                f"          inet addr:{self.apcli_ip}  Bcast:"
                f"{self.apcli_ip.rsplit('.', 1)[0]}.255  Mask:255.255.255.0"
            )
        lines.append("          UP BROADCAST RUNNING MULTICAST  MTU:1500  Metric:1")
        return "\n".join(lines) + "\n", 0

    def _cmd_route(self, args, last_rc):
        lines = [
            "Kernel IP routing table",
            "Destination     Gateway         Genmask         Flags Metric Ref    Use Iface",
            "10.10.10.0      *               255.255.255.0   U     0      0        0 br0",
        ]
        if self.apcli_ip and not self.missing_subnet_route:
            net = self.apcli_ip.rsplit(".", 1)[0]
            lines.append(
                f"{net + '.0':<16}*               255.255.255.0   U     0      0        0 apcli0"
            )
            lines.append(
                f"default         {net + '.1':<16}0.0.0.0         UG    0      0        0 apcli0"
            )
        return "\n".join(lines) + "\n", 0

    # ------------------------------------------------------------------
    # Servers

    async def start(
        self,
        host: str = "127.0.0.1",
        *,
        udp_port: int = 0,
        telnet_port: int = 0,
        web_port: int = 0,
    ) -> dict[str, int]:
        """Start UDP, Telnet and web listeners (port 0 picks a free port)."""
        loop = asyncio.get_running_loop()
        tree = self

        class _Udp(asyncio.DatagramProtocol):
            def connection_made(self, transport):
                self.transport = transport

            def datagram_received(self, data, addr):
                tree.udp_log.append(data)
                tree._udp_seen += 1
                if tree.booting or tree._udp_seen <= tree.udp_drop_first:
                    return
                tree._apply_light(data)
                if tree.udp_reply is None:
                    return
                if tree.udp_delay:
                    loop.call_later(tree.udp_delay, self.transport.sendto, tree.udp_reply, addr)
                else:
                    self.transport.sendto(tree.udp_reply, addr)

        self._udp_transport, _ = await loop.create_datagram_endpoint(
            _Udp, local_addr=(host, udp_port)
        )
        self._telnet = await asyncio.start_server(self._telnet_session, host, telnet_port)
        self._web = await asyncio.start_server(self._web_session, host, web_port)
        self.ports = {
            "udp": self._udp_transport.get_extra_info("sockname")[1],
            "telnet": self._telnet.sockets[0].getsockname()[1],
            "web": self._web.sockets[0].getsockname()[1],
        }
        return self.ports

    async def stop(self) -> None:
        """Stop listeners and background tasks."""
        self._udp_transport.close()
        for writer in list(self._sessions):
            writer.close()
        for server in (self._telnet, self._web):
            server.close()
        for task in list(self._tasks):
            task.cancel()

    def _apply_light(self, data: bytes) -> None:
        text = data.decode("ascii", "replace")
        if text == "FFAA MODE START BB":
            self.lights_on = True
        elif text == "FFAA MODE STOP BB":
            self.lights_on = False
        elif text.startswith("FFAA MODE CHOICE ") and text.endswith(" BB"):
            num = text[len("FFAA MODE CHOICE ") : -3]
            if num.isdigit() and 1 <= int(num) <= 12:
                self.effect = int(num)

    async def _web_session(self, reader, writer):
        writer.close()

    async def _telnet_session(self, reader: asyncio.StreamReader, writer):
        if self.booting:
            writer.close()
            return
        self._sessions.add(writer)
        IAC, WILL, DO = 255, 251, 253
        try:
            # Negotiate like BusyBox telnetd: server echoes, suppress go-ahead.
            writer.write(bytes([IAC, DO, 24, IAC, WILL, 1, IAC, WILL, 3]))
            if self.login is not None:
                for _ in range(3):
                    writer.write(b"\r\nWiiMu login: ")
                    user = await self._read_line(reader, writer, echo=True)
                    writer.write(b"Password: ")
                    password = await self._read_line(reader, writer, echo=False)
                    writer.write(b"\r\n")
                    if (user, password) == self.login:
                        break
                    await asyncio.sleep(0.05)
                    writer.write(b"Login incorrect\r\n")
                else:
                    writer.close()
                    return
            writer.write(b"\r\n\r\nBusyBox v1.12.1 built-in shell (ash)\r\n")
            last_rc = 0
            while True:
                writer.write(b"# ")
                line = await self._read_line(reader, writer, echo=True)
                self.shell_log.append(line)
                try:
                    lexer = shlex.shlex(line, posix=True, punctuation_chars=";")
                    lexer.whitespace_split = True
                    tokens = list(lexer)
                except ValueError:
                    writer.write(b"-sh: syntax error: unterminated quoted string\r\n")
                    last_rc = 2
                    continue
                if tokens[:1] == ["exit"]:
                    break
                command: list[str] = []
                # Grouping and stderr redirection are no-ops here.
                tokens = [t for t in tokens if t not in ("{", "}", "2>&1")]
                for token in [*tokens, ";"]:
                    if token == ";":
                        if not command:
                            continue
                        out, last_rc = self.run(command, last_rc)
                        writer.write(out.replace("\n", "\r\n").encode())
                        command = []
                    else:
                        command.append(token)
                await writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            self._sessions.discard(writer)
            writer.close()

    async def _read_line(self, reader, writer, *, echo: bool) -> str:
        buf = bytearray()
        while True:
            byte = await reader.readexactly(1)
            if byte == b"\xff":
                cmd = await reader.readexactly(1)
                if cmd[0] in (251, 252, 253, 254):
                    await reader.readexactly(1)
                elif cmd[0] == 250:  # subnegotiation: skip to IAC SE
                    while (await reader.readexactly(1)) != b"\xff":
                        pass
                    await reader.readexactly(1)
                continue
            if byte in (b"\r", b"\n"):
                if byte == b"\r":
                    # Telnet ends lines with CR LF or CR NUL.
                    await reader.read(1)
                if echo:
                    writer.write(b"\r\n")
                return buf.decode("utf-8", "replace")
            buf += byte
            if echo:
                writer.write(byte)
