"""Validation, quoting, PSK derivation and site-survey parsing."""

from __future__ import annotations

import shlex

import pytest

from wiimu_setup.survey import parse_site_survey
from wiimu_setup.validation import (
    ValidationError,
    check_ssid,
    derive_pmk,
    plan_psk,
    redact,
    security_support,
    shell_quote,
)

# ---------------------------------------------------------------- quoting


@pytest.mark.parametrize(
    "value",
    [
        "plain",
        "with space",
        "it's",
        "'''",
        '"$(reboot)"',
        "`reboot`",
        "$HOME;reboot",
        "a\\b",
        "*?[x]",
        "~root",
        "#comment",
        "!history",
        "",
    ],
)
def test_shell_quote_roundtrip(value: str) -> None:
    """A POSIX shell parses the quoted text back to exactly one word."""
    assert shlex.split(shell_quote(value)) == [value]


@pytest.mark.parametrize("bad", ["a\nreboot", "a\rb", "a\x00b", "\x1b[2J", "a\x7f"])
def test_shell_quote_rejects_control(bad: str) -> None:
    """Control characters could end the Telnet line; refuse them."""
    with pytest.raises(ValidationError):
        shell_quote(bad)


# ---------------------------------------------------------------- SSIDs


@pytest.mark.parametrize("ssid", ["HomeNet", "Tree-IoT", "my_net.2G", "a", "x" * 32, "Net@Home"])
def test_ssid_ok(ssid: str) -> None:
    """Conservative names are accepted."""
    check_ssid(ssid)


@pytest.mark.parametrize(
    ("ssid", "code"),
    [
        ("", "ssid_empty"),
        ("Smith Family WiFi", "ssid_space"),
        ("tab\there", "ssid_space"),
        ("x" * 33, "ssid_too_long"),
        ("Café", "ssid_non_ascii"),
        ("🎄tree", "ssid_non_ascii"),
        ("net;reboot", "ssid_symbol"),
        ("it's", "ssid_symbol"),
        ("$(id)", "ssid_symbol"),
        ("star*", "ssid_symbol"),
        ("-flag", "ssid_symbol"),
    ],
)
def test_ssid_rejected(ssid: str, code: str) -> None:
    """Names the startup script would mangle are refused with a reason."""
    with pytest.raises(ValidationError) as err:
        check_ssid(ssid)
    assert err.value.code == code
    assert err.value.message


# ---------------------------------------------------------------- PSK


def test_pmk_ieee_vector() -> None:
    """IEEE 802.11i-2004 Annex H.4 test vector."""
    assert derive_pmk("password", "IEEE") == (
        "f42c6fc52df0ebef9ebb4b90b38a5f902e83fe1b135a70e23aed762e9710a12e"
    )


def test_plan_safe_passphrase() -> None:
    """Safe passwords are stored as typed (the hardware-verified path)."""
    plan = plan_psk("correct-horse-9", "HomeNet")
    assert plan.mode == "passphrase"
    assert plan.value == "correct-horse-9"


@pytest.mark.parametrize("password", ["p@ss w0rd'\"$`\\!*;", "space here", "日本語のパスワード"])
def test_plan_unsafe_becomes_pmk(password: str) -> None:
    """Anything the startup script could mangle is stored as a hex PMK."""
    plan = plan_psk(password, "Tree-IoT")
    assert plan.mode == "pmk"
    assert plan.value == derive_pmk(password, "Tree-IoT")
    assert len(plan.value) == 64
    assert set(plan.value) <= set("0123456789abcdef")


def test_plan_hex_key_passthrough() -> None:
    """A 64-hex key is already a PMK."""
    key = "AB" * 32
    assert plan_psk(key, "x").value == key.lower()


@pytest.mark.parametrize("bad", ["short", "x" * 65, "z" * 64, "has\nnewline1"])
def test_plan_rejects(bad: str) -> None:
    """Invalid WPA2 passwords are refused."""
    with pytest.raises(ValidationError):
        plan_psk(bad, "Net")


def test_redact() -> None:
    """Secrets and their quoted forms are removed."""
    secret = "it's-secret"
    line = f"iwpriv apcli0 set {shell_quote('ApCliWPAPSK=' + secret)} {secret}"
    out = redact(line, [secret])
    assert "secret" not in out
    assert "ApCliWPAPSK=" in out


@pytest.mark.parametrize(
    ("security", "ok"),
    [
        ("WPA2PSK/AES", True),
        ("WPA1PSKWPA2PSK/TKIPAES", True),
        ("WPA1PSKWPA2PSK/AES", True),
        ("WPA2PSK/TKIP", False),
        ("WPAPSK/TKIP", False),
        ("NONE", False),
        ("OPEN/NONE", False),
        ("WEP", False),
        ("WPA2/AES", False),
        ("WPA3SAE/AES", False),
    ],
)
def test_security_support(security: str, ok: bool) -> None:
    """Only WPA2-Personal with AES is offered."""
    assert security_support(security)[0] is ok


# ---------------------------------------------------------------- survey

REAL_FORMAT = """\
ra0       get_site_survey:
Ch  SSID                             BSSID               Security               Siganl(%)W-Mode  ExtCH  NT WPS DPID
1   ssid2                            02:00:00:bb:12:cc   WPA2/TKIPAES           42       11b/g/n NONE   In  NO
4   HomeNet                          02:00:00:dd:06:32   WPA2PSK/AES            60       11b/g/n NONE   In YES
11                                   02:00:00:8b:f1:f1   WPA1PSKWPA2PSK/TKIPAES 86       11b/g/n NONE   In
6   HomeNet                          02:00:00:dd:06:33   WPA2PSK/AES            90       11b/g/n ABOVE  In  NO
7   536D6974682046616D696C79         02:00:00:59:fe:39   WPA1PSKWPA2PSK/TKIPAES 10       11b/g/n ABOVE  In
9   Guest Net                        02:00:00:59:fe:3a   WPA2PSK/AES            55       11b/g/n NONE   In
3   CAFE                             02:00:00:59:fe:3b   WPA2PSK/AES            33       11b/g/n NONE   In
2   Coffee                           02:00:00:59:fe:3c   NONE                   20       11b/g   NONE   In
"""

COLLAPSED = """\
6 WoLFStationLVLm 4e:66:41:56:b3:53 WPA2PSK/AES 100 11b/g/n NONE In
7 AgaKa-2 02:00:00:59:fe:39 WPA1PSKWPA2PSK/TKIPAES 10 11b/g/n ABOVE In
"""


def test_survey_fixed_width() -> None:
    """Driver output is parsed; duplicates merge; hidden networks skipped."""
    nets = {n.ssid: n for n in parse_site_survey(REAL_FORMAT)}
    assert "" not in nets
    home = nets["HomeNet"]
    assert home.channel == 6  # strongest access point wins
    assert home.signal == 90
    assert home.bssid == "02:00:00:dd:06:33"
    assert home.duplicates == ["02:00:00:dd:06:32"]
    assert home.supported

    assert not nets["ssid2"].supported  # enterprise
    assert nets["ssid2"].problem_code == "security"
    assert not nets["Coffee"].supported  # open

    # Older drivers print names containing spaces as hex.
    smith = nets["Smith Family"]
    assert not smith.supported
    assert smith.problem_code == "ssid_space"
    # Hex-looking names without spaces are left alone.
    assert nets["CAFE"].supported
    # Newer drivers print the space.
    assert nets["Guest Net"].problem_code == "ssid_space"


def test_survey_collapsed_whitespace() -> None:
    """Output copied through a terminal that collapsed spaces still parses."""
    nets = parse_site_survey(COLLAPSED)
    assert [(n.ssid, n.channel, n.signal) for n in nets] == [
        ("WoLFStationLVLm", 6, 100),
        ("AgaKa-2", 7, 10),
    ]


@pytest.mark.parametrize(
    "garbage",
    [
        "",
        "iwpriv: Invalid argument",
        "ra0       get_site_survey:\nCh  SSID  BSSID\n",
        "99  Bad 00:11:22:33:44:55 WPA2PSK/AES 50",
        "x" * 5000,
    ],
)
def test_survey_garbage(garbage: str) -> None:
    """Errors and malformed output give an empty list, not an exception."""
    assert parse_site_survey(garbage) == []


def test_survey_as_dict_has_no_extra() -> None:
    """The UI payload contains only display fields."""
    net = parse_site_survey(COLLAPSED)[0].as_dict()
    assert set(net) == {
        "ssid", "bssid", "channel", "security", "signal",
        "supported", "problem", "problem_code", "access_points",
    }
