"""Async UDP client for the Show Tree lighting service.

Protocol (verified on WiiMu-A02, firmware WiiMu.1.2.1246):

* ASCII datagrams to UDP port 48899, with no newline or NUL terminator.
* ``FFAA MODE START BB`` turns the lights on.
* ``FFAA MODE STOP BB`` turns the lights off.
* ``FFAA MODE CHOICE NN BB`` (NN = 01..12) selects an effect.
* The firmware answers each accepted command with the ASCII datagram ``OK``.

There is no known state query. An acknowledgement means the module accepted
the command; it does not prove the LEDs changed.

All three commands are idempotent, so retransmitting after a lost datagram
is safe. Each command uses its own socket, which keeps a late ``OK`` for one
command from being mistaken for the acknowledgement of the next one.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import contextlib
from dataclasses import dataclass, field
import logging
import time

from .const import LIGHTING_PORT

_LOGGER = logging.getLogger(__name__)

CMD_START: bytes = b"FFAA MODE START BB"
CMD_STOP: bytes = b"FFAA MODE STOP BB"
ACK: bytes = b"OK"

DEFAULT_TIMEOUT = 2.0
DEFAULT_ATTEMPTS = 3
# Short pause between commands. The module relays each datagram to a
# 9600-baud serial controller; spacing commands keeps it from being flooded.
MIN_COMMAND_INTERVAL = 0.15


class TreeError(Exception):
    """Base error for tree communication."""


class TreeTimeoutError(TreeError):
    """No acknowledgement arrived."""


class TreeProtocolError(TreeError):
    """The tree answered with something other than ``OK``."""


class TreeConnectionError(TreeError):
    """The datagram could not be sent (for example, no route to host)."""


def choice_command(number: int) -> bytes:
    """Return the effect-selection datagram for effect ``number`` (1-12)."""
    if type(number) is not int or not 1 <= number <= 12:
        raise ValueError("Effect number must be an integer from 1 to 12")
    return f"FFAA MODE CHOICE {number:02d} BB".encode("ascii")


def is_ack(payload: bytes) -> bool:
    """Return True for an ``OK`` reply, tolerating trailing whitespace/NUL."""
    return payload.strip(b" \t\r\n\x00") == ACK


class _AckProtocol(asyncio.DatagramProtocol):
    """Collect replies for one command."""

    def __init__(self) -> None:
        self.ack = asyncio.Event()
        self.unexpected_length: int | None = None
        self.error: Exception | None = None

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        # The socket is connected, so the kernel only delivers datagrams from
        # the tree's address and port.
        if is_ack(data):
            self.ack.set()
        else:
            self.unexpected_length = len(data)

    def error_received(self, exc: Exception) -> None:
        # ICMP port/host unreachable on a connected UDP socket.
        self.error = exc
        self.ack.set()


@dataclass
class CommandStats:
    """Counters exposed through diagnostics. Contains no addresses."""

    sent: int = 0
    acknowledged: int = 0
    retransmissions: int = 0
    timeouts: int = 0
    protocol_errors: int = 0
    connection_errors: int = 0
    last_ack_latency_ms: float | None = None
    last_error: str | None = None
    unexpected_reply_lengths: list[int] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        """Return a JSON-friendly copy."""
        return {
            "sent": self.sent,
            "acknowledged": self.acknowledged,
            "retransmissions": self.retransmissions,
            "timeouts": self.timeouts,
            "protocol_errors": self.protocol_errors,
            "connection_errors": self.connection_errors,
            "last_ack_latency_ms": self.last_ack_latency_ms,
            "last_error": self.last_error,
            "unexpected_reply_lengths": list(self.unexpected_reply_lengths),
        }


class TreeClient:
    """Send serialized, acknowledged commands to one tree."""

    def __init__(
        self,
        host: str,
        port: int = LIGHTING_PORT,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        attempts: int = DEFAULT_ATTEMPTS,
        min_interval: float = MIN_COMMAND_INTERVAL,
    ) -> None:
        """Initialize the client."""
        if attempts < 1:
            raise ValueError("attempts must be at least 1")
        self.host = host
        self.port = port
        self.timeout = timeout
        self.attempts = attempts
        self.min_interval = min_interval
        self.stats = CommandStats()
        self._lock = asyncio.Lock()
        self._last_sent = 0.0

    async def async_send(self, command: bytes) -> None:
        """Send ``command`` and wait for ``OK``; raise ``TreeError`` on failure.

        Commands to the same tree are serialized: concurrent callers queue up
        and are sent one at a time in arrival order.
        """
        async with self._lock:
            await self._async_send_locked(command)

    async def _async_send_locked(self, command: bytes) -> None:
        loop = asyncio.get_running_loop()
        wait = self._last_sent + self.min_interval - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)

        try:
            transport, protocol = await loop.create_datagram_endpoint(
                _AckProtocol, remote_addr=(self.host, self.port)
            )
        except OSError as err:
            self.stats.connection_errors += 1
            self.stats.last_error = type(err).__name__
            raise TreeConnectionError(
                f"Cannot open a connection to the tree: {err.strerror or err}"
            ) from err

        try:
            started = time.monotonic()
            for attempt in range(self.attempts):
                if attempt:
                    self.stats.retransmissions += 1
                    _LOGGER.debug("Retransmitting %s (attempt %s)", command, attempt + 1)
                transport.sendto(command)
                self.stats.sent += 1
                self._last_sent = time.monotonic()
                try:
                    await asyncio.wait_for(protocol.ack.wait(), self.timeout)
                except TimeoutError:
                    continue
                if protocol.error is not None:
                    # ICMP error: the address answered but nothing listens, or
                    # the host is unreachable. Retrying immediately rarely helps
                    # but costs little, so clear and keep going.
                    err = protocol.error
                    protocol.error = None
                    protocol.ack.clear()
                    self.stats.last_error = type(err).__name__
                    if attempt == self.attempts - 1:
                        self.stats.connection_errors += 1
                        raise TreeConnectionError(
                            f"The tree refused the command: {err}"
                        ) from err
                    await asyncio.sleep(min(0.5, self.timeout))
                    continue
                self.stats.acknowledged += 1
                self.stats.last_ack_latency_ms = round(
                    (time.monotonic() - started) * 1000, 1
                )
                self.stats.last_error = None
                return
        finally:
            transport.close()

        if protocol.unexpected_length is not None:
            self.stats.protocol_errors += 1
            self.stats.last_error = "unexpected_reply"
            length = protocol.unexpected_length
            self.stats.unexpected_reply_lengths = (
                [*self.stats.unexpected_reply_lengths, length]
            )[-5:]
            raise TreeProtocolError(f"Unexpected reply from the tree ({length} bytes)")
        self.stats.timeouts += 1
        self.stats.last_error = "timeout"
        raise TreeTimeoutError(
            f"The tree did not acknowledge after {self.attempts} attempts"
        )

    async def async_turn_on(self) -> None:
        """Send START."""
        await self.async_send(CMD_START)

    async def async_turn_off(self) -> None:
        """Send STOP."""
        await self.async_send(CMD_STOP)

    async def async_select(self, number: int) -> None:
        """Send CHOICE ``number``."""
        await self.async_send(choice_command(number))


async def async_tcp_reachable(
    host: str, port: int, connect_seconds: float = 3.0,
    *, on_peer: Callable[[str], None] | None = None,
) -> bool:
    """Return True if a TCP connection to ``host:port`` opens.

    The connection is closed immediately without sending any data, so it
    does not change the tree's state.
    """
    try:
        _, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), connect_seconds
        )
    except (OSError, TimeoutError):
        return False
    peer = writer.get_extra_info("peername")
    writer.close()
    if on_peer is not None and peer:
        on_peer(peer[0])
    with contextlib.suppress(OSError, TimeoutError):
        await asyncio.wait_for(writer.wait_closed(), 1)
    return True
