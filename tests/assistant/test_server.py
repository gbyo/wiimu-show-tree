"""Setup Assistant HTTP server: security checks and a full API run."""

from __future__ import annotations

from collections.abc import Generator
from dataclasses import replace
import http.client
import json
import logging
import time
from unittest.mock import patch

import pytest

from wiimu_setup import server as srv
from wiimu_simulator import SimTree

from .conftest import FAST, HOME, IOT, OPEN


@pytest.fixture
def running() -> Generator[tuple[srv.App, int, SimTree]]:
    """App + HTTP server + simulator sharing the app's event loop."""
    tree = SimTree(networks=[HOME, IOT, OPEN], survey_time=0.05, assoc_delay=0.1, dhcp_delay=0.1)
    app = srv.App(srv.Target(simulated=True), timing=FAST)
    ports = app.run(tree.start())
    app.target = srv.Target("127.0.0.1", ports["telnet"], ports["udp"], ports["web"], simulated=True)
    httpd, _url = srv.serve(app)
    port = httpd.server_address[1]
    with patch.object(srv, "discover", side_effect=_no_mdns):
        yield app, port, tree
    httpd.shutdown()
    app.run(tree.stop())
    app.close()


async def _no_mdns(timeout: float = 0) -> list:
    return []


def _request(
    port: int,
    method: str,
    path: str,
    body: dict | None = None,
    *,
    token: str | None,
    host: str | None = None,
) -> tuple[int, dict | bytes, dict[str, str]]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    headers = {"Host": host or f"127.0.0.1:{port}"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if token is not None:
        headers["X-WMS-Token"] = token
    conn.request(method, path, body=data, headers=headers)
    res = conn.getresponse()
    raw = res.read()
    conn.close()
    try:
        payload: dict | bytes = json.loads(raw)
    except ValueError:
        payload = raw
    return res.status, payload, dict(res.getheaders())


def call(app: srv.App, port: int, name: str, body: dict | None = None) -> dict:
    status, payload, _ = _request(port, "POST", f"/api/{name}", body or {}, token=app.token)
    assert status == 200, payload
    assert isinstance(payload, dict)
    return payload


def test_page_requires_token(running) -> None:
    app, port, _ = running
    status, _, _ = _request(port, "GET", "/", token=None)
    assert status == 403
    status, body, headers = _request(port, "GET", f"/?k={app.token}", token=None)
    assert status == 200
    assert app.token.encode() in body
    assert "script-src 'self'" in headers["Content-Security-Policy"]
    assert headers["X-Frame-Options"] == "DENY"


def test_api_requires_token(running) -> None:
    app, port, _ = running
    assert _request(port, "POST", "/api/state", {}, token=None)[0] == 403
    assert _request(port, "POST", "/api/state", {}, token="wrong")[0] == 403
    assert _request(port, "POST", "/api/state", {}, token=app.token)[0] == 200


def test_dns_rebinding_blocked(running) -> None:
    """A foreign Host header is refused even with the token."""
    app, port, _ = running
    status, _, _ = _request(port, "POST", "/api/state", {}, token=app.token, host=f"evil.example:{port}")
    assert status == 403
    status, _, _ = _request(port, "GET", f"/?k={app.token}", token=None, host="evil.example")
    assert status == 403


def test_requires_json(running) -> None:
    app, port, _ = running
    conn = http.client.HTTPConnection("127.0.0.1", port)
    conn.request(
        "POST", "/api/state", body="a=b",
        headers={"X-WMS-Token": app.token, "Content-Type": "application/x-www-form-urlencoded"},
    )
    assert conn.getresponse().status == 415
    conn.close()


def test_static_assets(running) -> None:
    _, port, _ = running
    for path in ("/static/app.js", "/static/style.css", "/static/icon.png"):
        status, _, headers = _request(port, "GET", path, token=None)
        assert status == 200
        assert headers["X-Content-Type-Options"] == "nosniff"
    assert _request(port, "GET", "/static/../server.py", token=None)[0] == 404


def test_full_flow(running, caplog: pytest.LogCaptureFixture) -> None:
    """Probe → connect → scan → provision → find → hello, with no secret leakage."""
    caplog.set_level(logging.DEBUG)
    app, port, tree = running
    state = call(app, port, "state")
    assert state["simulated"] is True
    assert "marketplace_repository" in state["marketplace_url"]

    probe = call(app, port, "probe", {"skip_mdns": True})
    assert probe["on_tree_wifi"] is True

    device = call(app, port, "connect")["device"]
    assert device["compatible"] is True

    networks = call(app, port, "scan")["networks"]
    by_name = {n["ssid"]: n for n in networks}
    assert by_name["HomeNet"]["supported"]
    assert not by_name["CoffeeShop"]["supported"]

    job_id = call(app, port, "provision", {"ssid": "HomeNet", "password": HOME.password})["job"]
    for _ in range(200):
        job = call(app, port, "job", {"id": job_id})
        if job["done"]:
            break
        time.sleep(0.05)
    assert job["error"] is None, job["error"]
    assert job["result"]["result"]["ip_address"] == "192.168.50.77"
    assert job["result"]["saved"]["password_saved"] is True
    assert HOME.password not in json.dumps(job)

    found = call(app, port, "find", {})
    assert found["reachable"] is True
    assert call(app, port, "hello", {})["ok"] is True
    assert tree.lights_on

    log = call(app, port, "support-log")["log"]
    dumped = json.dumps(log)
    assert HOME.password not in dumped
    assert any("ApCliWPAPSK" in c for c in log["commands"])
    assert HOME.password not in caplog.text


def test_provision_error_reported(running) -> None:
    app, port, _ = running
    call(app, port, "connect")
    call(app, port, "scan")
    job_id = call(app, port, "provision", {"ssid": "HomeNet", "password": "not-the-password"})["job"]
    for _ in range(200):
        job = call(app, port, "job", {"id": job_id})
        if job["done"]:
            break
        time.sleep(0.05)
    assert job["error"]["code"] == "association_timeout"


def test_scan_before_connect(running) -> None:
    app, port, _ = running
    assert call(app, port, "scan")["error"]["code"] == "not_connected"


def test_quit(running) -> None:
    app, port, _ = running
    call(app, port, "quit")
    assert app.stopping.is_set()


def test_repair_wifi_api(running) -> None:
    app, port, tree = running
    call(app, port, "connect")
    call(app, port, "scan")
    job_id = call(app, port, "provision", {"ssid": HOME.ssid, "password": HOME.password})["job"]
    for _ in range(200):
        job = call(app, port, "job", {"id": job_id})
        if job["done"]:
            break
        time.sleep(0.05)
    assert job["error"] is None
    tree.networks[0] = replace(HOME, channel=11)
    tree.auto_channel_follow = False
    job_id = call(app, port, "repair-wifi")["job"]
    for _ in range(200):
        job = call(app, port, "job", {"id": job_id})
        if job["done"]:
            break
        time.sleep(0.05)
    assert job["error"] is None, job["error"]
    assert job["result"]["result"]["channel"] == 11
    assert tree.nvram["ApCliChannel"] == "11"
    assert HOME.password not in json.dumps(job)
