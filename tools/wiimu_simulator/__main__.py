"""Run a simulated Show Tree for manual testing.

Example (unprivileged ports on localhost)::

    python -m wiimu_simulator --network "HomeNet:correct-horse:6"

Then point the Setup Assistant at it with
``WIIMU_SETUP_SIMULATOR=127.0.0.1:2323:48899:8080`` or add it to Home
Assistant (UDP port must be 48899 for the integration, so run with
``--udp-port 48899`` on a spare address).
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib

from .device import SimNetwork, SimTree


def _network(value: str) -> SimNetwork:
    try:
        ssid, password, channel = value.rsplit(":", 2)
        return SimNetwork(ssid=ssid, password=password, channel=int(channel))
    except ValueError as err:
        raise argparse.ArgumentTypeError("use SSID:PASSWORD:CHANNEL") from err


async def _main(args: argparse.Namespace) -> None:
    networks = args.network or [
        SimNetwork("HomeNet", "correct-horse", channel=6, bssid="02:00:00:00:00:01"),
        SimNetwork("Neighbor 5G", "x" * 12, channel=11, bssid="02:00:00:00:00:02", signal=30),
    ]
    tree = SimTree(networks=networks, assoc_delay=2, dhcp_delay=2, survey_time=2)
    ports = await tree.start(
        args.host,
        udp_port=args.udp_port,
        telnet_port=args.telnet_port,
        web_port=args.web_port,
    )
    print(f"Simulated Show Tree on {args.host}: {ports}")
    print("Telnet login: admin / admin. Ctrl+C to stop.")
    try:
        await asyncio.Event().wait()
    finally:
        await tree.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--udp-port", type=int, default=48899)
    parser.add_argument("--telnet-port", type=int, default=2323)
    parser.add_argument("--web-port", type=int, default=8080)
    parser.add_argument("--network", type=_network, action="append")
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(_main(parser.parse_args()))


if __name__ == "__main__":
    main()
