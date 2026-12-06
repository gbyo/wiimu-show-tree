"""Fail if the repository contains addresses or secrets that look personal.

The project must never publish a contributor's home IP addresses, device MAC
addresses or Wi-Fi credentials. Examples in code, tests and docs use the
documentation ranges (RFC 5737 TEST-NET, locally administered MACs) or one of
the explicitly allowed example values below.
"""

from __future__ import annotations

import ipaddress
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
TEXT_SUFFIXES = {
    ".py", ".js", ".css", ".html", ".json", ".md", ".yml", ".yaml", ".toml",
    ".txt", ".spec", ".cfg", ".svg", "",
}
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache",
             "build", "dist", ".ruff_cache"}

# Example addresses that are deliberately used in docs, UI hints and tests.
ALLOWED_IPS = {
    "10.10.10.254",  # the tree's factory access point address
    "10.10.10.0",
    "192.168.1.20",  # generic example in tests
    "192.168.1.50",  # generic example in the UI and docs
}
ALLOWED_NETS = [
    ipaddress.ip_network(n)
    for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24",  # RFC 5737
              "127.0.0.0/8", "169.254.0.0/16", "192.168.50.0/24")  # simulator LAN
]
IP_RE = re.compile(r"(?<![\w.])(\d{1,3}(?:\.\d{1,3}){3})(?![\w.])")
MAC_RE = re.compile(r"(?<![\w:])((?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2})(?![\w:])")
SECRET_RE = re.compile(
    r"(ApCliWPAPSK=(?!\$|\{|\"\$|'|<)[^\s\"';]{8,})"
    r"|(-----BEGIN [A-Z ]*PRIVATE KEY-----)"
    r"|(ghp_[A-Za-z0-9]{30,})",
)


def files() -> list[Path]:
    try:
        out = subprocess.run(
            ["git", "ls-files", "-co", "--exclude-standard"],
            cwd=ROOT, capture_output=True, text=True, check=True,
        ).stdout.split("\n")
        paths = [ROOT / p for p in out if p]
    except (OSError, subprocess.CalledProcessError):
        paths = [p for p in ROOT.rglob("*") if p.is_file()]
    return [
        p for p in paths
        if p.is_file()
        and not SKIP_DIRS.intersection(p.relative_to(ROOT).parts)
        and p.suffix.lower() in TEXT_SUFFIXES
        and p.name != Path(__file__).name
    ]


def ip_problem(text: str) -> bool:
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return False
    if text in ALLOWED_IPS or any(ip in net for net in ALLOWED_NETS):
        return False
    rfc1918 = any(ip in ipaddress.ip_network(n)
                  for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
    return rfc1918 or (ip.is_global and not ip.is_multicast)


def mac_problem(text: str) -> bool:
    first = int(text[:2], 16)
    if first & 0x02:  # locally administered: never a real vendor address
        return False
    return text.lower() not in {
        "00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff", "00:11:22:33:44:55",
    }


def main() -> int:
    problems: list[str] = []
    for path in files():
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (UnicodeDecodeError, OSError):
            continue
        rel = path.relative_to(ROOT)
        for no, line in enumerate(lines, 1):
            for m in IP_RE.finditer(line):
                if ip_problem(m.group(1)):
                    problems.append(f"{rel}:{no}: IP address {m.group(1)}")
            for m in MAC_RE.finditer(line):
                if mac_problem(m.group(1)):
                    problems.append(f"{rel}:{no}: MAC address {m.group(1)}")
            if SECRET_RE.search(line):
                problems.append(f"{rel}:{no}: looks like a secret")
    for p in problems:
        print(p)
    if problems:
        print(f"\n{len(problems)} possible personal value(s). Use documentation "
              "addresses (192.0.2.x, 02:00:00:xx:xx:xx) instead.")
        return 1
    print("No personal addresses or secrets found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
