# Security policy

## Reporting a vulnerability

Please report security problems privately through GitHub:
**Security → Report a vulnerability** on
[gbyo/wiimu-show-tree](https://github.com/gbyo/wiimu-show-tree/security/advisories/new).
Do not open a public issue for a vulnerability, and do not include Wi-Fi
passwords, IP addresses or device identifiers from your home in a report.

You can expect a first reply within a week. Fixes are released as a new
version of both the integration and Show Tree Connect.

Supported versions: the latest release only.

## What this project does and does not protect

The Show Tree's network module is a 2014-era WiiMu-A02 running its original
firmware (Linux 2.6.21, BusyBox 1.12.1). This project deliberately does **not**
replace or patch that firmware, so the tree's own weaknesses remain. You should
know what they are before you put the tree on your network.

### The tree's built-in weaknesses

| Weakness | Effect | What to do |
| --- | --- | --- |
| Lighting commands (UDP 48899) have no authentication. | Anyone on the same network can turn the lights on and off or change effects. | Put the tree on an isolated IoT network or VLAN. |
| The setup network `WiiMu_AP_XXXX` stays on after setup and normally has no password. | Anyone in Wi-Fi range can join it and reach the tree's services. | Keep the tree unplugged when you aren't using it. See the [security investigation](docs/SECURITY_INVESTIGATION.md). |
| Telnet (TCP 23) is enabled and gives a root shell. In the Ralink/WiiMu SDK the login comes from the administrator account, which defaults to `admin`/`admin` (not yet confirmed on every tree). | Anyone who can reach the tree can control it completely, including reading the saved Wi-Fi password. | Isolate the tree. Never forward its ports. |
| The web interface (TCP 80) and Telnet use plain HTTP and plain Telnet. | Anyone who can observe the traffic can read what is sent. | Run setup at home, not on shared networks. |
| The saved Wi-Fi password, or the key derived from it, is stored readable on the tree. | Someone with access to the tree can recover your Wi-Fi key. | Use a separate IoT Wi-Fi network with its own password. |

### Plaintext legacy setup

The firmware has no secure way to receive Wi-Fi settings. Show Tree Connect
uses the tree's Telnet service, which is the only setup channel verified on
this firmware. Specifically:

- Your Wi-Fi password is sent **unencrypted** over the tree's own setup
  network (`WiiMu_AP_XXXX`), between your computer and the tree. Anyone within
  Wi-Fi range of the tree during the few minutes of setup could capture it.
- For passwords that the tree's startup script cannot store safely, Show Tree
  Connect sends a derived WPA2 key (PMK) instead of the password. That key is
  just as sensitive as the password for that network.

To reduce the risk:

1. **Use a dedicated IoT Wi-Fi network** (2.4 GHz, WPA2) with its own
   password, separate from the network your computers and phones use. Many
   routers call this a "guest" or "IoT" network.
2. Do the setup at home with the tree close to your computer.
3. Block the IoT network's internet access for the tree if your router allows
   it. The tree needs no internet connection for this project.
4. **Never** forward any of the tree's ports (23, 80, 48899 or others) from
   your router to the internet.

### What this project guarantees

- **No cloud, no accounts, no telemetry.** Neither the integration nor Show
  Tree Connect sends anything to a server. The only traffic goes between your
  computer or Home Assistant and the tree, plus mDNS discovery on your local
  network.
- **Credentials are never logged or stored.** Show Tree Connect redacts
  passwords and keys from its support log. It doesn't write them to disk, and
  it never shows a saved password back to you.
- **Show Tree Connect only runs while it is open.** Its local web interface
  listens on `127.0.0.1` only, on a random port, behind a token that changes
  every launch. It also checks the Host header to block DNS rebinding.
- **Safe command construction.** Network names and passwords are validated
  and shell-quoted, and network names outside the setup utility's conservative compatibility rules are refused.
- **Reversible, explicit changes.** Show Tree Connect backs up the tree's
  previous Wi-Fi settings and can restore them. It never turns off the
  factory access point or Telnet, because they are the tree's only recovery
  path.
- **No firmware changes.** Nothing is flashed, and no proprietary firmware,
  binaries or apps are redistributed.

The integration's diagnostics download redacts the tree's address, identifier
and name. Unexpected UDP responses are recorded only as byte lengths, never
as response contents.

## Scope

In scope: the `wiimu_tree` integration, Show Tree Connect, the simulator and
this repository's build and release workflows.

Out of scope: weaknesses of the tree's original firmware that this project
does not make worse. Please still tell us about them so we can document them.
