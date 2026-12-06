# Research notes

This page lists what is known about the Show Tree and how each fact was
established. Features are described as supported only once they've been seen
working on a tree.

Each fact has one of four labels:

- **Verified:** observed on a physical tree (WiiMu-A02, firmware
  `WiiMu.1.2.1246`) during the reverse-engineering sessions.
- **Source:** taken from a primary document or source code, but not yet
  observed on a tree.
- **Assumption:** a reasoned guess the code depends on, designed so a wrong
  guess fails safely.
- **Unknown:** not yet established.

## The product

| Fact | Status | Reference |
| --- | --- | --- |
| Holiday Living 7.5 ft Pre-Lit 12-Function Show Tree, Lowe's item 0476153, model W14L0244. Remote control with 12 functions, base with speaker, audio input. | Source | Manual: [williscorporation.com/…/0476153.pdf](https://www.williscorporation.com/images/support/tree/0476153.pdf), pages 1–2 and 7 |
| The manual's app instructions say to join a Wi-Fi network called "Show Tree". | Source | Manual, page 8 |
| The tested tree's setup network is `WiiMu_AP_XXXX` instead. | Verified | Hardware session |
| Function names 1–12 (Music Dancing … Fade-in & Fade-out). | Source | Manual, page 7 |
| Network module: WiiMu-A02. | Verified | Hardware session; FCC ID [2AAPP-A02](https://fccid.io/2AAPP-A02) |

It's an **open question** whether other Show Tree sizes or years use
another module, or a setup network named "Show Tree". The integration's
discovery only matches `WiiMu_AP_`, and manual entry works with any name.

## Module and firmware

| Fact | Status |
| --- | --- |
| Firmware `WiiMu.1.2.1246`, Ralink MIPS 24K, Linux 2.6.21, BusyBox 1.12.1 | Verified |
| Factory access point `WiiMu_AP_XXXX`, module address `10.10.10.254` | Verified |
| GoAhead web server on TCP 80, Telnet on TCP 23 | Verified |
| AirPlay (RAOP) and UPnP audio services | Verified |
| `m1transerver_nietech` relays UDP 48899 to `/dev/ttyS1`, 9600 8N1 | Verified |
| `/system/workdir/live.sh` reads `ApCli*` NVRAM keys (section 2860) at boot | Verified |
| `nvram_set 2860` values survive a power cycle | Verified |
| `live.sh` contains unsafe unquoted expansion of saved settings, including the passphrase; the SSID path uses a quoted command string | Source (startup script). The precise persistence behavior for spaces or symbols in SSIDs is **not yet verified on hardware**. |
| The stock web interface's site survey page is unreliable | Verified |
| Telnet login is `admin`/`admin` | Source (Ralink/WiiMu SDK default for the administrator account, which the SDK also uses for the shell). Show Tree Connect asks for the login when this fails. |
| The setup network has no password by default | Assumption (WiiMu SDK default; nothing on the tested tree contradicted it) |

## Lighting

| Fact | Status |
| --- | --- |
| `FFAA MODE START BB` / `STOP` turn the lights on and off, and the tree answers `OK` | Verified |
| `FFAA MODE CHOICE 07 BB` (warm white) and `08` (multicolor) | Verified, visually |
| `CHOICE 01`–`12` exist and are numbered as in the manual | Source (original Show Tree app), not visually checked except 07 and 08 |
| Ephemeral UDP source ports work (the app used 4567) | Verified |
| Some commands went unanswered in the hardware session log | Verified. This is why the integration retransmits, which is safe because every command is idempotent. |
| A command that reports the lights' state | **Unknown.** None has been found, and the project doesn't invent one. |
| Brightness, RGB colors, effect speed | **Unknown.** Not offered. |
| What happens when the remote and the network disagree | **Unknown.** The integration uses an assumed state and can resend the last effect when turning on. |

## Discovery

| Fact | Status |
| --- | --- |
| The module advertises `_raop._tcp` with an instance name `<12 hex>@<name>`, where the name contains `WiiMu_AP_XXXX` | Verified |
| The 12 hex digits equal the module's MAC address | **Unknown.** Commonly true for AirPlay receivers, but treated here as an opaque, stable identifier. |
| The identifier stays the same across reboots | Assumption. If it changes, discovery offers the tree as a new device, and the old entry can be reconfigured or removed. |
| Some WiiMu speakers advertise the same pattern | Assumption. This is why discovery always asks the user to confirm. |
| SSDP or DHCP fingerprints that identify a *tree* specifically | **Unknown.** Not used. |

Home Assistant loads a custom integration's zeroconf matchers at startup, so
discovery starts working after the restart that follows installation. This
is a limitation of how Home Assistant handles custom integrations, and
manual entry covers the gap.

## Wi-Fi setup

| Fact | Status |
| --- | --- |
| `iwpriv ra0 set SiteSurvey=1` then `get_site_survey` lists networks | Verified |
| The `iwpriv apcli0 set ApCli…` sequence (SSID set twice) joins WPA2-PSK/AES networks | Verified |
| Success visible via `iwconfig apcli0`, `ifconfig apcli0`, `route` | Verified |
| Reconnecting after a reboot can take more than a minute | Verified |
| Setting the SSID makes the driver re-derive the PMK from the current passphrase | Source (Ralink driver) |
| A 64-hex `ApCliWPAPSK` is used as a raw PMK | Source (Ralink driver). **Not yet verified on the A02.** It's tried live before saving, so a failure leaves the tree unchanged. |
| Some driver versions print SSIDs with spaces as hex, others with a `0x` prefix | Source (Ralink driver variants). Handled by the parser. |
| `;` separates values in the NVRAM profile | Source (Ralink SDK) |
| The AP and client share one radio and one channel. Changing channel drops the setup network. | Source (single-radio design). The 25 s channel fallback is **not yet verified on hardware**. |
| DHCP on `apcli0` starts by itself after association | Assumption based on the hardware session. If not, setup reports `dhcp_timeout` and rolls back. |
| WPA2/WPA3 transition-mode networks accept the tree | **Unknown** |

### Provisioning channel options

| Option | Result |
| --- | --- |
| GoAhead web forms (`/goform/…`) | The site survey was unreliable on the tested firmware. No form that sets the AP-client settings and survives a reboot has been verified. Not used. |
| Linkplay HTTP API (`httpapi.asp?command=wlanConnectAp…`) | Belongs to later Linkplay firmware. Its presence on the A02 is **unknown**, and it isn't assumed. |
| Telnet shell with `iwpriv` and `nvram_set` | Every step verified. **Used.** |
| WPS push-button | **Unknown** on this firmware. Not used. |
| The original phone app | Doesn't work on current phones. Not redistributed. |

## Desktop app technology

Show Tree Connect is a Python application with a local web UI:

- **Window.** The UI appears in a native window (pywebview: WKWebView on
  macOS, WebView2 on Windows). If that isn't available, it falls back to a
  Chromium "app mode" window, then to the default browser.
- **Packaging.** PyInstaller builds it into a self-contained app for each
  platform.
- **Why this stack.** Python matches the integration's language. The
  provisioning, validation and simulator code is shared with the tests. The
  app needs no runtime to be installed and is far smaller than an
  Electron app. A Tauri or Swift/C# rewrite would mean maintaining three
  native codebases.
- **Local network permission on macOS.** macOS 15+ asks for permission to
  use the local network. The app's `Info.plist` declares
  `NSLocalNetworkUsageDescription` and `NSBonjourServices` (`_raop._tcp`).

## Home Assistant Marketplace

Sources: [integration guide](https://contributors.home-assistant.io/marketplace/guides/integrations/),
[catalog guide](https://contributors.home-assistant.io/marketplace/guides/catalog/),
[repository structure](https://contributors.home-assistant.io/marketplace/reference/repository-structure/),
[how it works](https://contributors.home-assistant.io/marketplace/how-it-works/).

- One integration per repository, under `custom_components/<domain>/`.
- `manifest.json` needs `version`, `documentation`, `issue_tracker` and
  `codeowners`. The Marketplace also reads `categories` and `connectivity`.
  This project uses `["lighting"]` and `["network"]`.
- Brand images live in `custom_components/<domain>/brand/` (Home Assistant
  2026.3+).
- The version users install is the latest **published, non-prerelease**
  GitHub release. Its tag must match `manifest.json`.
- Catalog listing goes through a pull request to `hacs/default`, which also
  feeds older HACS installs. See [MARKETPLACE_SUBMISSION.md](MARKETPLACE_SUBMISSION.md).
- README sections between `<!-- ha-marketplace:exclude-start -->` and
  `<!-- ha-marketplace:exclude-end -->` are hidden in the Marketplace view.
- Minimum Home Assistant version: **2025.4**. The test suite passes on
  2025.4.3 and on the latest release. 2025.2 lacks APIs the integration uses,
  and the 2025.3 test environment can't be installed because a pinned
  dependency was yanked.
