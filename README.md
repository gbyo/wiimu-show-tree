# WiiMu Show Tree

Local control for **Holiday Living Show Tree** Christmas trees (sold at Lowe's,
around 2014–2016) in Home Assistant. You can turn the lights on and off and
pick any of the tree's 12 light effects from dashboards, automations, voice
assistants and Apple Home (through HomeKit Bridge). Everything stays on your
network: no cloud, no app and no account.

The original Show Tree phone app no longer works on current phones, so this
project also includes **Show Tree Connect**, a small desktop app that puts
the tree on your Wi-Fi without any technical steps.

<!-- ha-marketplace:exclude-start -->
[![Open in the Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=gbyo&repository=wiimu-show-tree&category=integration)
[![Open in HACS (Home Assistant 2026.10 and earlier)](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=gbyo&repository=wiimu-show-tree&category=integration)

[![Tests](https://github.com/gbyo/wiimu-show-tree/actions/workflows/tests.yml/badge.svg)](https://github.com/gbyo/wiimu-show-tree/actions/workflows/tests.yml)
[![Validate](https://github.com/gbyo/wiimu-show-tree/actions/workflows/validate.yml/badge.svg)](https://github.com/gbyo/wiimu-show-tree/actions/workflows/validate.yml)
<!-- ha-marketplace:exclude-end -->

> This is an independent community project. It is not affiliated with or
> endorsed by Holiday Living, LF, LLC, Lowe's, Nietech or WiiMu/Linkplay.

## Which trees work?

Trees whose network module is a **WiiMu-A02**. When you plug in a compatible
tree, it creates a Wi-Fi network named `WiiMu_AP_` followed by four letters
or digits. The tree this project was developed on is the 7.5 ft "12-Function
Show Tree" (Lowe's item 0476153, model W14L0244), firmware
`WiiMu.1.2.1246`.

If your tree's setup network has a different name (the printed manual
mentions one called "Show Tree"), please
[send a hardware report](https://github.com/gbyo/wiimu-show-tree/issues/new?template=hardware_report.yml).

## Set up the tree's Wi-Fi

Skip this step if the tree is already on your Wi-Fi.

1. Download **Show Tree Connect** for your computer from the
   [latest release](https://github.com/gbyo/wiimu-show-tree/releases/latest):
   - **Mac:** `ShowTreeConnect-…-macOS-arm64.zip` (Apple silicon) or
     `…-macOS-x86_64.zip` (Intel). Unzip it and open **Show Tree Connect**.
   - **Windows:** `ShowTreeConnect-…-Windows-x64.zip`. Unzip it and run
     **Show Tree Connect.exe**.
   - **Linux:** `show-tree-connect-…-linux-x86_64.tar.gz`. Extract it and run
     `show-tree-connect`.

   The builds are not code-signed yet, so your computer will warn you the
   first time. [How to open it](docs/SETUP_ASSISTANT.md#opening-an-unsigned-build).
2. Plug in the tree and wait about a minute.
3. Follow the steps in the app. It asks you to join the tree's `WiiMu_AP_…`
   network, shows the Wi-Fi networks the tree can see, and asks for your
   network's password. Then it moves the tree onto your network and finds it
   there again.

You'll need a **2.4 GHz** network with **WPA2-Personal** security. The tree
can't join 5 GHz-only, WPA3-only or open networks. WPA2/WPA3 "transition"
networks should work but haven't been tested yet. We recommend a separate
IoT or guest network: see [Security](#security-and-privacy).

[Full guide and troubleshooting](docs/SETUP_ASSISTANT.md)

## Install the integration

Requires Home Assistant **2025.4** or later.

**Home Assistant 2026.11 and later:** open the
[Marketplace page](https://my.home-assistant.io/redirect/marketplace_repository/?owner=gbyo&repository=wiimu-show-tree&category=integration),
select **Download**, then restart Home Assistant.

**Earlier versions:** install [HACS](https://hacs.xyz), open
[this repository in HACS](https://my.home-assistant.io/redirect/hacs_repository/?owner=gbyo&repository=wiimu-show-tree&category=integration),
select **Download**, then restart Home Assistant.

<details>
<summary>Manual installation</summary>

Download `wiimu_tree-<version>.zip` from the
[latest release](https://github.com/gbyo/wiimu-show-tree/releases/latest) and
extract it into your Home Assistant configuration folder, so the result is
`config/custom_components/wiimu_tree/manifest.json`. Restart Home Assistant.
</details>

## Add your tree

After the restart, Home Assistant usually finds the tree on its own. Look for
it under **Settings → Devices & services → Discovered**. Discovery looks for
the AirPlay name that contains `WiiMu_AP_`. Because WiiMu modules were also
used in some speakers, Home Assistant asks you to confirm, and can turn the
tree's lights on so you know it's the right device.

To add a tree by hand:
[![Add the integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=wiimu_tree)
or go to **Settings → Devices & services → Add integration → WiiMu Show
Tree**, then enter the address that Show Tree Connect showed you.

**Tip:** reserve the tree's address in your router (a "DHCP reservation") so
it doesn't change. If it does change, Home Assistant updates it automatically
when it rediscovers the tree. You can also open the tree's entry and select
**Reconfigure**.

You can add as many trees as you like.

## What you get

Each tree becomes one device with:

| Entity | What it does |
| --- | --- |
| **Light** (`light.show_tree_…`) | On/off, with the 12 effects in the light's effect list. |
| **Effect** (`select.show_tree_…_effect`) | The same effects as a drop-down. Useful for HomeKit Bridge, voice assistants and dashboards. Shows nothing while the tree is off. |

### Effects

| # | Effect | Effect name in automations | Checked on a real tree |
|---|---|---|---|
| 1 | Music reactive | `music_reactive` | Not yet |
| 2 | Automatic cycle | `automatic_cycle` | Not yet |
| 3 | Steady white, cascading colors | `white_steady_color_cascade` | Not yet |
| 4 | Steady white, fading colors | `white_steady_color_fade` | Not yet |
| 5 | Fading white, steady colors | `white_fade_color_steady` | Not yet |
| 6 | Steady white and colors | `white_and_color_steady` | Not yet |
| 7 | Steady warm white | `warm_white` | ✅ |
| 8 | Steady multicolor | `multicolor` | ✅ |
| 9 | Steady white, twinkling colors | `white_steady_color_twinkle` | Not yet |
| 10 | Twinkling white, steady colors | `white_twinkle_color_steady` | Not yet |
| 11 | Steady white, randomly twinkling colors | `white_steady_color_random_twinkle` | Not yet |
| 12 | Fade | `fade` | Not yet |

All 12 commands come from the original Show Tree app, and their names come
from the tree's printed manual. The tree answers every one with `OK`, but only
7 and 8 have been visually confirmed so far. "Music reactive" uses the
tree's audio input. If an effect looks different on your tree,
[tell us](https://github.com/gbyo/wiimu-show-tree/issues/new?template=hardware_report.yml).

Example automation action:

```yaml
action: light.turn_on
target:
  entity_id: light.show_tree_wiimu_ap_1a2b
data:
  effect: warm_white
```

### What the tree can't do

The tree has no brightness control or custom colors, and **it can't report
whether it is on or which effect is showing**. Home Assistant shows the last
command it sent (an "assumed state"), and keeps it across restarts. If someone
uses the tree's remote, Home Assistant won't know. Sending on, off or an
effect again brings them back in step.

### Apple Home (HomeKit Bridge)

Add the tree's **light** entity to a HomeKit Bridge to switch it on and off
from Apple Home and Siri. Apple Home lights have no effect list, so to choose
effects add the **Effect** select entity as well: HomeKit Bridge shows each
effect as a switch. Or bridge scripts or scenes for the effects you use most.

### Options

Open the tree's entry and select **Configure**:

- **Restore the last effect when turning on** (on by default). The tree may
  come back on in a different effect than the one Home Assistant last chose,
  for example after someone uses the remote. This option resends the last
  effect so the two match.
- **Check every minute whether the tree is reachable** (on by default).
  Briefly connects to the tree's web port without touching the lights, and
  marks the tree unavailable after three missed checks.

## Troubleshooting

- **"The address did not answer like a Show Tree"**: check the address. The
  tree needs about a minute after being plugged in before it answers.
- **The tree is unavailable**: it's unplugged, lost Wi-Fi, or its address
  changed. Use **Reconfigure** to enter the new address.
- **The tree isn't discovered**: discovery uses mDNS, which doesn't cross
  VLANs unless your router repeats it. Add the tree by address instead.
- **Effects look different from the table**: please send a
  [hardware report](https://github.com/gbyo/wiimu-show-tree/issues/new?template=hardware_report.yml).

Download diagnostics from the tree's device page (⋮ → **Download
diagnostics**) when you report a problem. The tree's address, identifier and
name are removed from that file.

## Security and privacy

The tree's 2014 firmware has no security of its own:

- Anyone on the same network can control the lights.
- The tree's setup network stays on and normally has no password.
- Its legacy setup service sends your Wi-Fi password unencrypted while
  setup runs.

This project doesn't modify the firmware, so these limits remain. We
recommend:

- Put the tree on a **separate IoT or guest Wi-Fi network** with its own
  password.
- **Never forward the tree's ports** to the internet.
- Unplug the tree when the season is over.

Neither the integration nor Show Tree Connect uses the cloud, analytics or
accounts, and neither stores or logs your Wi-Fi password. Details are in
[SECURITY.md](SECURITY.md).

## How it works

The tree's network module passes plain-text UDP commands on port 48899 to the
light controller over a serial line, and answers each one with `OK`. Show
Tree Connect configures the module's Wi-Fi client through its legacy Telnet
service, using the same commands a technician would. It checks the tree joins
your network before saving anything, and backs up the previous settings.

- [Protocol reference](docs/PROTOCOL.md)
- [Research notes: what's verified and what isn't](docs/RESEARCH.md)
- [Hardware qualification checklist](docs/HARDWARE_QUALIFICATION.md)
- [Security investigation of the setup network and admin login](docs/SECURITY_INVESTIGATION.md)

## Development

```bash
python3.14 -m venv .venv && .venv/bin/pip install -r requirements_test.txt pywebview
.venv/bin/python -m pytest tests/integration                       # integration
.venv/bin/python -m pytest tests/assistant -p no:homeassistant     # setup app
```

A simulated tree (lights, Telnet shell, NVRAM, Wi-Fi scan, joining and
reboots) lives in `tools/wiimu_simulator`, so you can develop without
hardware. To run Show Tree Connect against it:

```bash
PYTHONPATH=setup_assistant/src:tools .venv/bin/python -m wiimu_setup --simulate
```

Contributions are welcome. Please read the
[pull request checklist](.github/pull_request_template.md) first. The project
only describes behavior as supported after someone has checked it on a real
tree.

## License

[MIT](LICENSE). This repository contains no firmware, binaries or apps from
the tree's manufacturers. "Show Tree" and "Holiday Living" are trademarks of
their owners and are used only to describe compatibility.
