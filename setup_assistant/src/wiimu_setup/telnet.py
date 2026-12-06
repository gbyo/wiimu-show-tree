"""Minimal asyncio Telnet client for the tree's BusyBox shell.

Python removed ``telnetlib`` in 3.13, and the tree needs only a small part of
Telnet: option negotiation (refuse everything except the server's ECHO and
SUPPRESS-GO-AHEAD), login, and line-oriented commands.

Every command is wrapped in unique start/end markers, so output is delimited
precisely and the exit status is captured. The raw stream (which echoes our
own typing, including Wi-Fi passwords) is never logged or stored.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import secrets

from .validation import redact

_LOGGER = logging.getLogger(__name__)

IAC, DONT, DO, WONT, WILL, SB, SE = 255, 254, 253, 252, 251, 250, 240
OPT_ECHO, OPT_SGA = 1, 3

_LOGIN_PROMPT = re.compile(r"(?:login|username)\s*:\s*$", re.IGNORECASE)
_PASSWORD_PROMPT = re.compile(r"password\s*:\s*$", re.IGNORECASE)
_LOGIN_FAILED = re.compile(r"login incorrect|authentication fail|access denied", re.IGNORECASE)


class TelnetError(Exception):
    """Base Telnet error."""


class TelnetConnectError(TelnetError):
    """The Telnet port could not be reached."""


class TelnetAuthError(TelnetError):
    """The login was refused."""


class TelnetClosedError(TelnetError):
    """The connection dropped (for example, during a Wi-Fi channel change)."""


class TelnetTimeoutError(TelnetError):
    """A command did not finish in time."""


class TelnetShell:
    """One logged-in shell session."""

    def __init__(self) -> None:
        """Initialize."""
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._buffer = ""
        self._iac_pending = bytearray()
        self._lock = asyncio.Lock()
        self.transcript: list[str] = []
        """Redacted command history, safe to show in support logs."""

    @property
    def connected(self) -> bool:
        """Return True while the TCP connection is open."""
        return self._writer is not None and not self._writer.is_closing()

    async def connect(
        self,
        host: str,
        port: int = 23,
        *,
        logins: list[tuple[str, str]],
        timeout: float = 8.0,
    ) -> tuple[str, str] | None:
        """Connect and log in, trying ``logins`` in order.

        Returns the login that worked, or ``None`` if the server opened a
        shell without asking. Raises ``TelnetAuthError`` if every login was
        refused.
        """
        last_error: TelnetError | None = None
        attempts = logins or [("", "")]
        for index, (user, password) in enumerate(attempts):
            await self._open(host, port, timeout)
            try:
                prompt = await self._read_until(
                    [_LOGIN_PROMPT, _PASSWORD_PROMPT, re.compile(r"[#$>]\s*$")], timeout
                )
                if prompt == 2:
                    await self._ready(timeout)
                    return None
                if prompt == 0:
                    self._send_raw(user + "\r\n")
                    await self._read_until([_PASSWORD_PROMPT], timeout)
                self._send_raw(password + "\r\n")
                result = await self._read_until(
                    [_LOGIN_FAILED, _LOGIN_PROMPT, re.compile(r"[#$>]\s*$")], timeout
                )
                if result == 2:
                    await self._ready(timeout)
                    return (user, password)
                last_error = TelnetAuthError("The tree refused the login.")
            except TelnetTimeoutError as err:
                last_error = TelnetAuthError(f"No response to login ({err}).")
            await self.close()
            if index < len(attempts) - 1:
                await asyncio.sleep(0.2)
        assert last_error is not None
        raise last_error

    async def _open(self, host: str, port: int, timeout: float) -> None:
        await self.close()
        self._buffer = ""
        try:
            self._reader, self._writer = await asyncio.wait_for(
                asyncio.open_connection(host, port), timeout
            )
        except (OSError, TimeoutError) as err:
            raise TelnetConnectError(f"Cannot reach {host}:{port}") from err

    async def _ready(self, timeout: float) -> None:
        """Confirm the shell executes commands."""
        _out, rc = await self.run("true", timeout=timeout)
        if rc != 0:
            raise TelnetError("The shell did not respond as expected.")

    async def close(self) -> None:
        """Close the connection."""
        if self._writer is not None:
            self._writer.close()
            with contextlib.suppress(OSError, TimeoutError):
                await asyncio.wait_for(self._writer.wait_closed(), 1)
        self._reader = self._writer = None

    # -- protocol -----------------------------------------------------

    def _send_raw(self, text: str) -> None:
        if not self.connected:
            raise TelnetClosedError("Connection closed")
        assert self._writer is not None
        self._writer.write(text.encode("utf-8").replace(b"\xff", b"\xff\xff"))

    def _process(self, data: bytes) -> str:
        """Strip and answer Telnet negotiation; return printable text."""
        out = bytearray()
        data = bytes(self._iac_pending) + data
        self._iac_pending.clear()
        i = 0
        while i < len(data):
            byte = data[i]
            if byte != IAC:
                out.append(byte)
                i += 1
                continue
            if i + 1 >= len(data):
                self._iac_pending += data[i:]
                break
            cmd = data[i + 1]
            if cmd == IAC:
                out.append(IAC)
                i += 2
            elif cmd in (DO, DONT, WILL, WONT):
                if i + 2 >= len(data):
                    self._iac_pending += data[i:]
                    break
                opt = data[i + 2]
                self._negotiate(cmd, opt)
                i += 3
            elif cmd == SB:
                end = data.find(bytes([IAC, SE]), i + 2)
                if end < 0:
                    self._iac_pending += data[i:]
                    break
                i = end + 2
            else:
                i += 2
        return out.decode("utf-8", "replace")

    def _negotiate(self, cmd: int, opt: int) -> None:
        assert self._writer is not None
        if cmd == DO:
            self._writer.write(bytes([IAC, WONT, opt]))
        elif cmd == WILL:
            reply = DO if opt in (OPT_ECHO, OPT_SGA) else DONT
            self._writer.write(bytes([IAC, reply, opt]))

    async def _fill(self, deadline: float) -> None:
        assert self._reader is not None
        loop = asyncio.get_running_loop()
        remaining = deadline - loop.time()
        if remaining <= 0:
            raise TelnetTimeoutError("timed out")
        try:
            chunk = await asyncio.wait_for(self._reader.read(4096), remaining)
        except TimeoutError as err:
            raise TelnetTimeoutError("timed out") from err
        except (ConnectionError, OSError) as err:
            await self.close()
            raise TelnetClosedError("Connection lost") from err
        if not chunk:
            await self.close()
            raise TelnetClosedError("Connection closed by the tree")
        self._buffer += self._process(chunk)
        # Keep memory bounded; markers are always near the end.
        if len(self._buffer) > 262144:
            self._buffer = self._buffer[-131072:]

    async def _read_until(self, patterns: list[re.Pattern[str]], timeout: float) -> int:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            tail = self._buffer.rstrip("\x00")
            for index, pattern in enumerate(patterns):
                if pattern.search(tail):
                    self._buffer = ""
                    return index
            if not self.connected:
                raise TelnetClosedError("Connection closed")
            await self._fill(deadline)

    # -- commands -----------------------------------------------------

    async def run(
        self, command: str, *, timeout: float = 15.0, secrets_: list[str] | None = None
    ) -> tuple[str, int]:
        """Run ``command`` and return (output, exit status).

        ``secrets_`` are redacted from the stored transcript. ``command`` must
        already be safely quoted (see ``validation.shell_quote``).
        """
        if "\r" in command or "\n" in command or "\x00" in command:
            raise ValueError("Command must be a single line")
        async with self._lock:
            if not self.connected:
                raise TelnetClosedError("Not connected")
            tag = "WMS" + secrets.token_hex(4)
            # Quotes split the marker in our echoed input so only the real
            # output matches: we type W""S, the shell prints WS.
            line = (
                f'echo {tag}_""S; {{ {command} ; }} 2>&1; echo {tag}_""E$?'
            )
            self.transcript.append("$ " + redact(command, secrets_ or []))
            self._send_raw(line + "\r\n")
            start = re.compile(rf"{tag}_S\r?\n")
            end = re.compile(rf"{tag}_E(\d+)")
            loop = asyncio.get_running_loop()
            deadline = loop.time() + timeout
            while not (end.search(self._buffer) and start.search(self._buffer)):
                if not self.connected:
                    raise TelnetClosedError("Connection closed")
                await self._fill(deadline)
            s = start.search(self._buffer)
            e = end.search(self._buffer, s.end() if s else 0)
            if s is None or e is None:  # pragma: no cover - guarded by loop
                raise TelnetError("Malformed shell output")
            output = self._buffer[s.end() : e.start()].replace("\r\n", "\n")
            status = int(e.group(1))
            self._buffer = self._buffer[e.end() :]
            return output, status
