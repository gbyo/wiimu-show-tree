# WiiMu Show Tree

Home Assistant integration for legacy **Holiday Living Show Tree** Christmas trees sold at Lowe's. Controls power and the 12 built-in lighting effects over the local network.

The repository also includes **Show Tree Connect**, a desktop utility for configuring the tree's Wi-Fi without using the discontinued Show Tree app or a terminal.

<!-- ha-marketplace:exclude-start -->
[![Open in the Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=gbyo&repository=wiimu-show-tree&category=integration)
[![Open in HACS (Home Assistant 2026.10 and earlier)](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=gbyo&repository=wiimu-show-tree&category=integration)

[![Tests](https://github.com/gbyo/wiimu-show-tree/actions/workflows/tests.yml/badge.svg)](https://github.com/gbyo/wiimu-show-tree/actions/workflows/tests.yml)
[![Validate](https://github.com/gbyo/wiimu-show-tree/actions/workflows/validate.yml/badge.svg)](https://github.com/gbyo/wiimu-show-tree/actions/workflows/validate.yml)
<!-- ha-marketplace:exclude-end -->

## Supported hardware

Developed against a WiiMu-A02 module with firmware `WiiMu.1.2.1246`. Compatible units typically broadcast an SSID matching `WiiMu_AP_XXXX` when powered on.

The lighting modes match the manual for the Holiday Living 7.5 ft 12-Function Show Tree (Lowe's item 0476153, model W14L0244). Other models and firmware versions have not been qualified.

If you have a different unit, submit a [hardware report](https://github.com/gbyo/wiimu-show-tree/issues/new?template=hardware_report.yml).

## Installation

**Requirements:** Home Assistant 2025.4 or newer; tree connected to a 2.4 GHz WPA2-Personal network.

### 1. Connect the tree to Wi-Fi

Skip this section if the tree is already on your LAN.

1. Download [Show Tree Connect](https://github.com/gbyo/wiimu-show-tree/releases) for macOS (Apple silicon or Intel), Windows, or Linux.
2. Extract the archive and launch the application.
3. Power on the tree. When prompted, connect your computer to its `WiiMu_AP_XXXX` network.
4. Select a 2.4 GHz WPA2-Personal network and enter its password. The utility applies the configuration, reconnects, and verifies the tree is reachable.

The desktop builds are currently unsigned. See the [setup guide](docs/SETUP_ASSISTANT.md) for OS-specific opening instructions, recovery steps, and troubleshooting.

WPA3-only, 5 GHz-only and open networks are not supported. WPA2/WPA3 transition mode has not been hardware-tested. An isolated IoT network is recommended; see [Security](#security).

### 2. Install the Home Assistant integration

- **Home Assistant 2026.11+:** Search for **WiiMu Show Tree** in Marketplace once the catalog submission is accepted. Until then, or if it isn't listed, [open the repository directly in Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=gbyo&repository=wiimu-show-tree&category=integration).
- **Home Assistant 2025.4–2026.10:** Search for **WiiMu Show Tree** in [HACS](https://hacs.xyz) once listed, or [open the repository directly in HACS](https://my.home-assistant.io/redirect/hacs_repository/?owner=gbyo&repository=wiimu-show-tree&category=integration).

Select **Download** and restart Home Assistant.

<details>
<summary>Manual installation</summary>

Download `wiimu_tree-<version>.zip` from [Releases](https://github.com/gbyo/wiimu-show-tree/releases). Extract it into your Home Assistant configuration directory:

```text
config/
└── custom_components/
    └── wiimu_tree/
        └── manifest.json
```

Restart Home Assistant.

</details>

### 3. Add the tree

Check **Settings → Devices & services → Discovered**. Discovery uses the module's AirPlay announcement and requires confirmation because the same modules were used in other devices.

If the tree isn't discovered automatically, select **Add integration → WiiMu Show Tree** to search your network. Select your tree and confirm the lighting test. If no device appears, search again or enter the address provided by Show Tree Connect manually.

[![Add to Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=wiimu_tree)

Multiple trees are supported. If an address changes, use **Reconfigure**, or let discovery update it. A DHCP reservation is recommended.

## Entities

| Entity | Features |
| --- | --- |
| `light` | Power and effect selection |
| `select` | Effect selector; selecting a mode turns on the tree |
| `binary_sensor` | Connectivity diagnostic |
| `sensor` | Network address |

The effect selector can be used separately in Home Assistant automations and dashboards.

### Lighting effects

| # | Effect | Effect name in automations | Checked on a real tree |
|---|---|---|---|
| 1 | Music reactive | `music_reactive` | Not yet |
| 2 | Automatic cycle | `automatic_cycle` | Not yet |
| 3 | Steady white, cascading colors | `white_steady_color_cascade` | Not yet |
| 4 | Steady white, fading colors | `white_steady_color_fade` | Not yet |
| 5 | Fading white, steady colors | `white_fade_color_steady` | Not yet |
| 6 | Steady white and colors | `white_and_color_steady` | Not yet |
| 7 | Steady warm white | `warm_white` | Yes |
| 8 | Steady multicolor | `multicolor` | Yes |
| 9 | Steady white, twinkling colors | `white_steady_color_twinkle` | Not yet |
| 10 | Twinkling white, steady colors | `white_twinkle_color_steady` | Not yet |
| 11 | Steady white, randomly twinkling colors | `white_steady_color_random_twinkle` | Not yet |
| 12 | Fade | `fade` | Not yet |

Modes 7 and 8 have been visually verified on the original hardware. The other commands have been identified in the original app, but their behavior still needs hardware confirmation. See [Hardware qualification](docs/HARDWARE_QUALIFICATION.md) for the test matrix.

Example automation action:

```yaml
action: light.turn_on
target:
  entity_id: light.show_tree_wiimu_ap_1a2b
data:
  effect: warm_white
```

Replace the example entity ID with the one assigned to your tree.

### Limitations

- The controller has no verified command for reading its current power state or effect. Home Assistant uses assumed state; commands sent from the physical remote will not update the entity.
- Brightness adjustment, arbitrary RGB colors, and audio playback controls are not supported.
- The integration can restore the last effect when turning on the tree, and optionally checks reachability every minute. Both options are configurable.
- The Home Assistant light can be exposed to Apple Home through [HomeKit Bridge](https://www.home-assistant.io/integrations/homekit/). HomeKit does not expose the preset effects; create Home Assistant scenes or scripts for individual modes and expose those through HomeKit Bridge instead.

For timers, audio compatibility, automatic address recovery and native Repairs, see [Home Assistant integration behavior](docs/NATIVE_HOME_ASSISTANT.md).

## Troubleshooting

| Problem | Check |
| --- | --- |
| Tree does not respond | Wait roughly a minute after power-on. Confirm its IP address and Wi-Fi connection. |
| Tree is unavailable in Home Assistant | Check whether the address changed; use **Reconfigure**. |
| Automatic discovery fails | mDNS may be blocked between VLANs. Add the tree by IP address. |
| Light effect differs from its label | Submit a [hardware report](https://github.com/gbyo/wiimu-show-tree/issues/new?template=hardware_report.yml). |

For setup utility issues, see [Show Tree Connect documentation](docs/SETUP_ASSISTANT.md). The Home Assistant integration supports downloadable diagnostics with identifying fields removed. Review Support Info copied from the desktop utility before sharing it; it can include local network details.

## Security

The original firmware remains unchanged and has several limitations:

- Lighting commands are unauthenticated.
- The module normally keeps its setup access point enabled.
- Wi-Fi provisioning uses an unencrypted legacy Telnet connection.

Use a separate IoT network with appropriate firewall rules and **do not forward the device's ports to the internet**. The integration and setup utility do not require cloud accounts or send telemetry. Show Tree Connect does not retain the Wi-Fi password on the host; the device retains the credentials needed to reconnect.

See [SECURITY.md](SECURITY.md) and the [firmware security notes](docs/SECURITY_INVESTIGATION.md).

## Protocol and development

The WiiMu module receives plain-text commands over UDP port `48899`, forwards them to the lighting controller over serial, and returns an acknowledgement. Show Tree Connect uses the module's existing Telnet interface for provisioning.

- [Protocol reference](docs/PROTOCOL.md)
- [Reverse-engineering notes](docs/RESEARCH.md)
- [Hardware qualification](docs/HARDWARE_QUALIFICATION.md)
- [Setup and recovery](docs/SETUP_ASSISTANT.md)

Run tests:

```bash
python3.14 -m venv .venv
.venv/bin/pip install -r requirements_test.txt pywebview
.venv/bin/python -m pytest tests/integration
.venv/bin/python -m pytest tests/assistant -p no:homeassistant
```

A simulated WiiMu device is included for development without hardware:

```bash
PYTHONPATH=setup_assistant/src:tools .venv/bin/python -m wiimu_setup --simulate
```

See the [pull request template](.github/pull_request_template.md) for contribution guidelines. Please distinguish verified hardware behavior from simulator-only results.

## Removal

Delete the tree's config entry under Settings → Devices & services. This removes its entities and device from Home Assistant without changing the tree's Wi-Fi settings. Uninstall the integration through Marketplace or HACS if no longer needed.

## License

[MIT](LICENSE). This project is not affiliated with Holiday Living, Lowe's, LF, LLC, Nietech, or WiiMu/Linkplay. No manufacturer firmware or applications are distributed here.
