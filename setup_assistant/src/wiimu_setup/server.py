"""Local web server for the Setup Assistant UI.

The app is a small local web server plus a page in the user's browser. That
keeps it dependency-light and lets the page keep working while the computer
switches between the tree's Wi-Fi and the home Wi-Fi (it only ever talks to
127.0.0.1).

Hardening:
* Listens on 127.0.0.1 only, on a random port.
* Every API call needs the per-launch secret token (sent in a header, which
  also forces a CORS preflight that is never granted to other origins).
* The Host header must be the loopback address, defeating DNS rebinding.
* Request bodies are never logged; passwords are dropped after use.
* No data is sent anywhere except the tree; there is no telemetry.
* The server exits after the page is closed (missed heartbeats) or on Quit.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import Future
import contextlib
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
import json
import logging
import os
import platform
import secrets
import subprocess
import sys
import threading
import time
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import __version__
from .lan import TELNET_PORT, WEB_PORT, discover, say_hello, tcp_open
from .provision import FACTORY_HOST, Provisioner, ProvisionError, Timing

_LOGGER = logging.getLogger(__name__)

HEARTBEAT_TIMEOUT = 180.0
MARKETPLACE_URL = (
    "https://my.home-assistant.io/redirect/marketplace_repository/"
    "?owner=gbyo&repository=wiimu-show-tree&category=integration"
)
HACS_URL = (
    "https://my.home-assistant.io/redirect/hacs_repository/"
    "?owner=gbyo&repository=wiimu-show-tree&category=integration"
)
CONFIG_FLOW_URL = "https://my.home-assistant.io/redirect/config_flow_start/?domain=wiimu_tree"

STATIC = {
    "/static/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/static/style.css": ("style.css", "text/css; charset=utf-8"),
    "/static/icon.png": ("icon.png", "image/png"),
    "/static/icon.svg": ("icon.svg", "image/svg+xml"),
}


@dataclass
class Target:
    """Where the tree is reached during setup."""

    host: str = FACTORY_HOST
    telnet_port: int = TELNET_PORT
    udp_port: int = 48899
    web_port: int = WEB_PORT
    simulated: bool = False

    @classmethod
    def from_env(cls) -> Target:
        """``WIIMU_SETUP_TARGET=host:telnet:udp:web`` points at a simulator."""
        value = os.environ.get("WIIMU_SETUP_TARGET")
        if not value or is_production():
            return cls()
        host, telnet, udp, web = value.split(":")
        return cls(host, int(telnet), int(udp), int(web), simulated=True)


def is_production() -> bool:
    """True in packaged release builds, where developer hooks are disabled."""
    return bool(getattr(sys, "frozen", False))


class Job:
    """A long-running operation with progress messages."""

    def __init__(self) -> None:
        """Initialize."""
        self.id = secrets.token_hex(6)
        self.events: list[dict[str, str]] = []
        self.done = False
        self.result: dict[str, Any] | None = None
        self.error: dict[str, str] | None = None

    def progress(self, code: str, message: str) -> None:
        """Record a progress step."""
        self.events.append({"code": code, "message": message, "t": f"{time.time():.0f}"})

    def as_dict(self) -> dict[str, Any]:
        """Serialize."""
        return {
            "id": self.id,
            "events": self.events,
            "done": self.done,
            "result": self.result,
            "error": self.error,
        }


class App:
    """Application state shared by HTTP handler threads."""

    def __init__(self, target: Target, timing: Timing | None = None) -> None:
        """Initialize and start the asyncio worker thread."""
        self.target = target
        self.timing = timing
        self.token = secrets.token_urlsafe(24)
        self.loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self._thread.start()
        self.provisioner: Provisioner | None = None
        self.jobs: dict[str, Job] = {}
        self.last_seen = time.monotonic()
        self.stopping = threading.Event()
        self.last_result: dict[str, Any] | None = None

    def run(self, coro, timeout: float = 120.0) -> Any:
        """Run a coroutine on the worker loop and wait for it."""
        future: Future = asyncio.run_coroutine_threadsafe(coro, self.loop)
        return future.result(timeout)

    def start_job(self, factory) -> Job:
        """Run ``factory(job)`` in the background."""
        job = Job()
        self.jobs[job.id] = job

        async def runner() -> None:
            try:
                job.result = await factory(job)
            except ProvisionError as err:
                job.error = {"code": err.code, "detail": err.detail}
            except Exception as err:
                _LOGGER.exception("Unexpected error")
                job.error = {"code": "unexpected", "detail": type(err).__name__}
            finally:
                job.done = True

        asyncio.run_coroutine_threadsafe(runner(), self.loop)
        return job

    @property
    def busy(self) -> bool:
        """Return True while a job runs."""
        return any(not job.done for job in self.jobs.values())

    # -- API ----------------------------------------------------------

    def api(self, name: str, body: dict[str, Any]) -> dict[str, Any]:
        """Dispatch an API call."""
        handler = getattr(self, f"api_{name.replace('-', '_')}", None)
        if handler is None:
            raise KeyError(name)
        return handler(body)

    def api_heartbeat(self, body: dict[str, Any]) -> dict[str, Any]:
        self.last_seen = time.monotonic()
        return {"ok": True}

    def api_state(self, body: dict[str, Any]) -> dict[str, Any]:
        return {
            "version": __version__,
            "platform": sys.platform,
            "simulated": self.target.simulated and not is_production(),
            "factory_host": self.target.host,
            "marketplace_url": MARKETPLACE_URL,
            "hacs_url": HACS_URL,
            "config_flow_url": CONFIG_FLOW_URL,
        }

    def api_probe(self, body: dict[str, Any]) -> dict[str, Any]:
        """Is this computer on the tree's Wi-Fi? Are trees already online?"""

        async def probe() -> dict[str, Any]:
            factory_task = asyncio.create_task(
                tcp_open(self.target.host, self.target.telnet_port, 2.0)
            )
            trees = [] if body.get("skip_mdns") else await discover(3.5)
            return {
                "on_tree_wifi": await factory_task,
                "trees": [t.as_dict() for t in trees],
            }

        return self.run(probe(), 30)

    def api_connect(self, body: dict[str, Any]) -> dict[str, Any]:
        """Log in to the tree and check compatibility."""
        login = None
        if body.get("username") is not None:
            login = (str(body.get("username", "")), str(body.get("password", "")))

        async def connect() -> dict[str, Any]:
            if self.provisioner is not None:
                await self.provisioner.close()
            prov = Provisioner(
                self.target.host, self.target.telnet_port, timing=self.timing
            )
            await prov.connect(login)
            info = await prov.identify()
            self.provisioner = prov
            return {"device": info.as_dict()}

        try:
            return self.run(connect(), 60)
        except ProvisionError as err:
            return {"error": {"code": err.code, "detail": err.detail}}

    def api_scan(self, body: dict[str, Any]) -> dict[str, Any]:
        prov = self._require()

        async def scan() -> dict[str, Any]:
            nets = await prov.scan()
            return {"networks": [n.as_dict() for n in nets]}

        try:
            return self.run(scan(), 90)
        except ProvisionError as err:
            return {"error": {"code": err.code, "detail": err.detail}}

    def api_provision(self, body: dict[str, Any]) -> dict[str, Any]:
        prov = self._require()
        ssid = str(body.get("ssid", ""))
        password = str(body.get("password", ""))
        body.clear()  # drop our reference to the password as soon as possible

        async def work(job: Job) -> dict[str, Any]:
            nonlocal password
            try:
                result = await prov.provision(ssid, password, progress=job.progress)
            finally:
                password = ""
            self.last_result = result.as_dict()
            summary = await prov.saved_summary()
            return {"result": result.as_dict(), "saved": summary}

        job = self.start_job(work)
        return {"job": job.id}

    def api_repair_wifi(self, body: dict[str, Any]) -> dict[str, Any]:
        """Repair the saved network using the existing credentials."""
        prov = self._require()
        if self.busy:
            raise ProvisionError("busy")

        async def work(job: Job) -> dict[str, Any]:
            result = await prov.repair_wifi(progress=job.progress)
            self.last_result = result.as_dict()
            return {"result": result.as_dict(), "saved": await prov.saved_summary()}

        return {"job": self.start_job(work).id}

    def api_job(self, body: dict[str, Any]) -> dict[str, Any]:
        job = self.jobs.get(str(body.get("id")))
        if job is None:
            return {"error": {"code": "unknown_job"}}
        return job.as_dict()

    def api_restore(self, body: dict[str, Any]) -> dict[str, Any]:
        prov = self._require()

        async def work(job: Job) -> dict[str, Any]:
            job.progress("restoring", "Restoring the previous settings…")
            await prov.restore_backup()
            return {"saved": await prov.saved_summary()}

        return {"job": self.start_job(work).id}

    def api_saved(self, body: dict[str, Any]) -> dict[str, Any]:
        prov = self._require()
        try:
            return {"saved": self.run(prov.saved_summary(), 60)}
        except ProvisionError as err:
            return {"error": {"code": err.code, "detail": err.detail}}

    def api_find(self, body: dict[str, Any]) -> dict[str, Any]:
        """Look for the tree on the home network (no lighting command)."""
        address = self._home_address(body)

        async def find() -> dict[str, Any]:
            web_task = asyncio.create_task(
                tcp_open(address, self.target.web_port, 2.0) if address else _false()
            )
            trees = await discover(3.5)
            reachable = await web_task
            return {
                "address": address,
                "reachable": reachable,
                "trees": [t.as_dict() for t in trees],
            }

        return self.run(find(), 30)

    def api_hello(self, body: dict[str, Any]) -> dict[str, Any]:
        """Turn the lights on at the given address (user-initiated)."""
        address = self._home_address(body)
        if not address:
            return {"ok": False}
        return {"ok": self.run(say_hello(address, port=self.target.udp_port), 20)}

    def api_open_wifi_settings(self, body: dict[str, Any]) -> dict[str, Any]:
        return {"ok": open_wifi_settings()}

    def api_support_log(self, body: dict[str, Any]) -> dict[str, Any]:
        """Redacted information for a bug report (shown, never uploaded)."""
        prov = self.provisioner
        return {
            "log": {
                "app_version": __version__,
                "os": f"{platform.system()} {platform.release()}",
                "device": prov.info.as_dict() if prov and prov.info else None,
                "commands": prov.shell.transcript[-60:] if prov else [],
                "errors": [job.error for job in self.jobs.values() if job.error],
            }
        }

    def api_quit(self, body: dict[str, Any]) -> dict[str, Any]:
        self.stopping.set()
        return {"ok": True}

    # -- helpers ------------------------------------------------------

    def _require(self) -> Provisioner:
        if self.provisioner is None:
            raise ProvisionError("not_connected")
        return self.provisioner

    def _home_address(self, body: dict[str, Any]) -> str:
        if self.target.simulated:
            return self.target.host
        address = str(body.get("address") or "")
        if not address and self.last_result:
            address = str(self.last_result.get("ip_address", ""))
        return address

    def close(self) -> None:
        """Stop the worker loop."""
        if self.provisioner is not None:
            with contextlib.suppress(Exception):
                self.run(self.provisioner.close(), 5)
        self.loop.call_soon_threadsafe(self.loop.stop)


async def _false() -> bool:
    return False


def open_wifi_settings() -> bool:
    """Open the operating system's Wi-Fi settings."""
    try:
        if sys.platform == "darwin":
            for url in (
                "x-apple.systempreferences:com.apple.wifi-settings-extension",
                "x-apple.systempreferences:com.apple.preference.network",
            ):
                if subprocess.run(["/usr/bin/open", url], check=False).returncode == 0:  # noqa: S603
                    return True
            return False
        if sys.platform == "win32":
            os.startfile("ms-settings:network-wifi")  # type: ignore[attr-defined]  # noqa: S606, S607
            return True
        for cmd in (["nm-connection-editor"], ["gnome-control-center", "wifi"]):
            try:
                subprocess.Popen(cmd)  # noqa: S603
                return True
            except FileNotFoundError:
                continue
    except OSError:
        return False
    return False


def _page(app: App) -> bytes:
    html = resources.files("wiimu_setup.web").joinpath("index.html").read_text("utf-8")
    return html.replace("__TOKEN__", app.token).encode("utf-8")


def make_handler(app: App, port_ref: list[int]):
    """Create the request handler class bound to ``app``."""

    class Handler(BaseHTTPRequestHandler):
        server_version = "WiiMuSetup"
        sys_version = ""

        def log_message(self, format: str, *args: Any) -> None:
            # Never log request lines or bodies.
            return

        def _host_ok(self) -> bool:
            host = self.headers.get("Host", "")
            return host in (f"127.0.0.1:{port_ref[0]}", f"localhost:{port_ref[0]}")

        def _send(self, status: int, body: bytes, ctype: str, extra: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if not self._host_ok():
                self._send(HTTPStatus.FORBIDDEN, b"Forbidden", "text/plain")
                return
            url = urlparse(self.path)
            if url.path == "/":
                key = parse_qs(url.query).get("k", [""])[0]
                if not secrets.compare_digest(key, app.token):
                    self._send(
                        HTTPStatus.FORBIDDEN,
                        b"Open Show Tree Connect from its app icon.",
                        "text/plain; charset=utf-8",
                    )
                    return
                self._send(
                    HTTPStatus.OK,
                    _page(app),
                    "text/html; charset=utf-8",
                    {
                        "Content-Security-Policy": (
                            "default-src 'none'; script-src 'self'; style-src 'self'; "
                            "img-src 'self'; connect-src 'self'; base-uri 'none'; "
                            "form-action 'none'; frame-ancestors 'none'"
                        )
                    },
                )
                return
            if url.path in STATIC:
                name, ctype = STATIC[url.path]
                data = resources.files("wiimu_setup.web").joinpath(name).read_bytes()
                self._send(HTTPStatus.OK, data, ctype)
                return
            self._send(HTTPStatus.NOT_FOUND, b"Not found", "text/plain")

        def do_POST(self) -> None:
            if not self._host_ok():
                self._send(HTTPStatus.FORBIDDEN, b"{}", "application/json")
                return
            token = self.headers.get("X-WMS-Token", "")
            if not secrets.compare_digest(token, app.token):
                self._send(HTTPStatus.FORBIDDEN, b"{}", "application/json")
                return
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                self._send(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, b"{}", "application/json")
                return
            url = urlparse(self.path)
            if not url.path.startswith("/api/"):
                self._send(HTTPStatus.NOT_FOUND, b"{}", "application/json")
                return
            length = min(int(self.headers.get("Content-Length", "0") or 0), 65536)
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                self._send(HTTPStatus.BAD_REQUEST, b"{}", "application/json")
                return
            app.last_seen = time.monotonic()
            try:
                result = app.api(url.path[len("/api/") :], body)
            except KeyError:
                self._send(HTTPStatus.NOT_FOUND, b"{}", "application/json")
                return
            except ProvisionError as err:
                result = {"error": {"code": err.code, "detail": err.detail}}
            except TimeoutError:
                result = {"error": {"code": "timeout"}}
            except Exception:
                _LOGGER.exception("API failure")
                result = {"error": {"code": "unexpected"}}
            self._send(HTTPStatus.OK, json.dumps(result).encode(), "application/json")

    return Handler


def serve(app: App, port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    """Start the HTTP server; return it and the URL to open."""
    port_ref = [0]
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app, port_ref))
    server.daemon_threads = True
    port_ref[0] = server.server_address[1]
    url = f"http://127.0.0.1:{port_ref[0]}/?k={app.token}"
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def watchdog() -> None:
        while not app.stopping.wait(5):
            if not app.busy and time.monotonic() - app.last_seen > HEARTBEAT_TIMEOUT:
                _LOGGER.info("Setup page closed; exiting")
                app.stopping.set()

    threading.Thread(target=watchdog, daemon=True).start()
    return server, url
