"""Parse ``iwpriv ra0 get_site_survey`` output.

Format (rt2860v2 ``cmm_info.c``): fixed-width columns
``Ch`` (4), ``SSID`` (33), ``BSSID`` (20), ``Security`` (23), ``Signal(%)`` (9),
``W-Mode``, ``ExtCH``, ``NT`` and optionally ``WPS``/``DPID``. Driver versions
differ: some spell the header ``Siganl(%)``, and older ones print SSIDs that
contain a space (any byte below 0x21) as uppercase hex of the first 16
bytes, newer ones as ``0x``-prefixed hex. Hidden networks have a blank SSID.

The parser anchors on the BSSID (a MAC address) rather than trusting column
widths, which also copes with whitespace collapsed by terminals.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re

from .validation import ValidationError, check_ssid, security_support

_BSSID = re.compile(r"(?<![0-9A-Fa-f:])((?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2})(?![0-9A-Fa-f:])")
_LEAD_CH = re.compile(r"^\s*(\d{1,3})\s")
_HEXISH = re.compile(r"^(?:0x)?([0-9A-Fa-f]{2})+$")


@dataclass
class Network:
    """One row of a site survey."""

    ssid: str
    bssid: str
    channel: int
    security: str
    signal: int | None
    ssid_was_hex: bool = False
    supported: bool = True
    problem: str = ""
    problem_code: str = ""
    duplicates: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        """Serialize for the UI."""
        return {
            "ssid": self.ssid,
            "bssid": self.bssid,
            "channel": self.channel,
            "security": self.security,
            "signal": self.signal,
            "supported": self.supported,
            "problem": self.problem,
            "problem_code": self.problem_code,
            "access_points": 1 + len(self.duplicates),
        }


def _decode_hex_ssid(raw: str) -> str | None:
    """Return the text of a hex-printed SSID, or None if it is not one.

    Only treated as hex when the decoded bytes contain a character the driver
    refuses to print (a space or non-printable byte); otherwise an SSID such
    as ``CAFE`` would be mangled.
    """
    if not _HEXISH.match(raw):
        return None
    prefixed = raw.lower().startswith("0x")
    digits = raw[2:] if prefixed else raw
    try:
        data = bytes.fromhex(digits)
        decoded = data.decode("utf-8")
    except ValueError:
        return None
    if prefixed:
        return decoded
    # Unprefixed hex is only used by older drivers for names with a space or
    # control character; require one so real names like "CAFE" stay as-is.
    if not any(b < 0x21 for b in data) or any(b == 0x7F for b in data):
        return None
    return decoded


def parse_site_survey(text: str) -> list[Network]:
    """Parse survey text into networks (strongest first, de-duplicated by SSID)."""
    rows: list[Network] = []
    for line in text.splitlines():
        match = _BSSID.search(line)
        if not match:
            continue
        ch_match = _LEAD_CH.match(line)
        if not ch_match:
            continue
        channel = int(ch_match.group(1))
        if not 1 <= channel <= 14:
            continue
        raw_ssid = line[ch_match.end() : match.start()].strip()
        rest = line[match.end() :].split()
        security = rest[0] if rest else ""
        signal = None
        if len(rest) > 1 and rest[1].isdigit():
            signal = max(0, min(100, int(rest[1])))
        ssid, was_hex = raw_ssid, False
        if (decoded := _decode_hex_ssid(raw_ssid)) is not None:
            ssid, was_hex = decoded, True
        rows.append(
            Network(
                ssid=ssid,
                bssid=match.group(1).lower(),
                channel=channel,
                security=security,
                signal=signal,
                ssid_was_hex=was_hex,
            )
        )

    for net in rows:
        supported, reason = security_support(net.security)
        net.supported, net.problem = supported, reason
        if not supported:
            net.problem_code = "security"
            continue
        if net.ssid_was_hex and len(net.ssid) >= 16:
            net.supported = False
            net.problem_code = "ssid_truncated"
            net.problem = "This network's name could not be read completely."
            continue
        try:
            check_ssid(net.ssid)
        except ValidationError as err:
            net.supported, net.problem, net.problem_code = False, err.message, err.code

    # Collapse access points broadcasting the same name; keep the strongest.
    # Hidden networks (blank SSID) are left out; the UI explains why.
    best: dict[str, Network] = {}
    for net in sorted(rows, key=lambda n: -(n.signal or 0)):
        if not net.ssid:
            continue
        if net.ssid in best:
            best[net.ssid].duplicates.append(net.bssid)
        else:
            best[net.ssid] = net
    return list(best.values())
