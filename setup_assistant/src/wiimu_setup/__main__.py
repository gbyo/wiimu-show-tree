"""Start Show Tree Connect, the Wi-Fi setup utility for Show Trees."""

from __future__ import annotations

import argparse
import logging
import sys

from . import __version__
from .server import App, Target, is_production, serve
from .window import open_app_mode, open_browser, run_native_window


def main(argv: list[str] | None = None) -> int:
    """Run until the window is closed or Done is pressed."""
    parser = argparse.ArgumentParser(
        prog="show-tree-connect", description="Connect a Holiday Living Show Tree to Wi-Fi."
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--port", type=int, default=0, help="local port (default: random)")
    parser.add_argument(
        "--browser",
        action="store_true",
        help="use the web browser instead of a native window",
    )
    parser.add_argument(
        "--no-browser", action="store_true", help="only print the address to open"
    )
    parser.add_argument("--debug", action="store_true", help="verbose logging (no secrets)")
    # Developer-only: run against the bundled simulator. Not offered in
    # packaged release builds.
    parser.add_argument("--simulate", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )
    app = App(Target.from_env())
    if args.simulate:
        if is_production():
            parser.error("unrecognized arguments: --simulate")
        _start_simulator(app)
    server, url = serve(app, args.port)
    print("Show Tree Connect", __version__)
    try:
        if args.no_browser:
            print("Open:", url)
            app.stopping.wait()
        elif not args.browser and run_native_window(url, app.stopping):
            pass  # returns when the window closes
        else:
            if not open_app_mode(url):
                open_browser(url)
            print("If no window opened, visit:", url)
            app.stopping.wait()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        app.close()
    return 0


def _start_simulator(app: App) -> None:
    try:
        from wiimu_simulator import SimNetwork, SimTree
    except ImportError:
        raise SystemExit("--simulate needs the repository's tools/ folder on PYTHONPATH") from None
    tree = SimTree(
        networks=[
            SimNetwork("HomeNet", "correct-horse-9", channel=6, signal=82),
            SimNetwork("Tree-IoT", "festive-lights", channel=11, bssid="02:00:00:00:00:02", signal=64),
            SimNetwork("Smith Family WiFi", "password123", channel=1, bssid="02:00:00:00:00:03", signal=48),
            SimNetwork("CoffeeShop", "", channel=6, bssid="02:00:00:00:00:04", security="NONE", signal=25),
            SimNetwork("Office", "x" * 12, channel=3, bssid="02:00:00:00:00:05", security="WPA2/AES", signal=15),
        ],
        survey_time=1.5,
        assoc_delay=2.5,
        dhcp_delay=2.0,
        drop_sessions_on_channel_change=True,
    )
    ports = app.run(tree.start())
    app.target = Target("127.0.0.1", ports["telnet"], ports["udp"], ports["web"], simulated=True)
    app.simulator = tree  # keep a reference
    print("Simulated passwords: HomeNet=correct-horse-9, Tree-IoT=festive-lights")


if __name__ == "__main__":
    sys.exit(main())
