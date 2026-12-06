# WiiMu Show Tree

My family got a Holiday Living Show Tree from Lowe's sometime around 2015. The
lights still worked, but I couldn't get the original phone app working anymore.
I wanted to control the tree from Home Assistant, so I spent some time figuring
out how it worked.

This project lets you turn the tree on and off and choose its lighting modes
from Home Assistant. It also includes **Show Tree Connect**, a desktop app for
getting the tree onto your Wi-Fi in the first place.

You can keep the original controller. Neither app needs an account or a cloud
service.

<!-- ha-marketplace:exclude-start -->
[![Open in the Home Assistant Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=gbyo&repository=wiimu-show-tree&category=integration)
[![Open in HACS (Home Assistant 2026.10 and earlier)](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=gbyo&repository=wiimu-show-tree&category=integration)

[![Tests](https://github.com/gbyo/wiimu-show-tree/actions/workflows/tests.yml/badge.svg)](https://github.com/gbyo/wiimu-show-tree/actions/workflows/tests.yml)
[![Validate](https://github.com/gbyo/wiimu-show-tree/actions/workflows/validate.yml/badge.svg)](https://github.com/gbyo/wiimu-show-tree/actions/workflows/validate.yml)
<!-- ha-marketplace:exclude-end -->

## Will this work with my tree?

I've tested the WiiMu-A02 network module running firmware
`WiiMu.1.2.1246`. When you plug in the tree, look for a Wi-Fi network beginning
with `WiiMu_AP_` and ending in four characters.

The manual for the 7.5-foot, 12-function Show Tree (Lowe's item 0476153,
model W14L0244) matches the lighting modes used here. Other models with the
same controller may work too, but I haven't tested them.

If you have a different model, or your setup network is called something else,
I'd love to hear about it. You can
[report your hardware](https://github.com/gbyo/wiimu-show-tree/issues/new?template=hardware_report.yml)
here.

## Get your tree on Wi-Fi

If the tree is already connected to your home network, skip to the next
section.

1. Download **Show Tree Connect** from the
   [releases page](https://github.com/gbyo/wiimu-show-tree/releases).
   Choose the version for your computer: Mac (Apple silicon or Intel),
   Windows, or Linux.
2. Extract the download and open Show Tree Connect. On Linux, run
   `show-tree-connect`. The downloads are unsigned, so your operating system
   may ask you to confirm that you want to open the app.
3. Plug in the tree and give it about a minute to start. Follow the app's
   instructions to join the tree's own Wi-Fi network.
4. Choose your home or IoT network, enter its password, and wait for the app
   to find the tree on that network.

The tree needs a 2.4 GHz network with WPA2-Personal security. It won't join a
5 GHz-only, WPA3-only or open network. Mixed WPA2/WPA3 networks haven't been
tested. I recommend using a separate IoT network for this older hardware.

For more help, see the [setup guide](docs/SETUP_ASSISTANT.md), including
[how to open the unsigned app](docs/SETUP_ASSISTANT.md#opening-an-unsigned-build).

## Install in Home Assistant

You need Home Assistant 2025.4 or later.

- **2026.11 and later:** [Open this repository in Marketplace](https://my.home-assistant.io/redirect/marketplace_repository/?owner=gbyo&repository=wiimu-show-tree&category=integration).
- **2025.4–2026.10:** Install [HACS](https://hacs.xyz) if you haven't already,
  then [open this repository in HACS](https://my.home-assistant.io/redirect/hacs_repository/?owner=gbyo&repository=wiimu-show-tree&category=integration).

Select **Download**, then restart Home Assistant.

<details>
<summary>Manual installation</summary>

Download `wiimu_tree-<version>.zip` from the
[releases page](https://github.com/gbyo/wiimu-show-tree/releases).
Extract it into your Home Assistant configuration folder. You should end up
with `config/custom_components/wiimu_tree/manifest.json`.
Restart Home Assistant.

</details>

### Add your tree

Go to **Settings → Devices & services**. If Home Assistant discovers the tree,
it will appear under **Discovered**. Since some speakers use the same Wi-Fi
module, you'll be asked to confirm that you've found a tree. You can test
the lights during setup.

If nothing appears, use **Add integration**, search for **WiiMu Show Tree**
and enter the IP address shown in Show Tree Connect.

[![Add the integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=wiimu_tree)

You can add more than one tree. If your router assigns a new address to one
of them, Home Assistant can update it when it discovers the tree again.
You can also change it manually with **Reconfigure**, or reserve the address
in your router to prevent it from changing.

## Using the tree

Each tree has two entities:

- A **light** for turning it on and off and choosing an effect.
- An **effect selector** for dashboards, automations and voice assistants.
  It doesn't show an active effect while the light is off.

### Lighting modes

The commands for all 12 effects are in the original app. The names below
come from the printed manual. I've confirmed warm white and multicolor on
my tree; the other descriptions still need to be checked against the
actual lights.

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

Here's an example of how to turn on the tree in warm white from an automation.
Replace the entity ID with your own:

```yaml
action: light.turn_on
target:
  entity_id: light.show_tree_wiimu_ap_1a2b
data:
  effect: warm_white
```

The music-reactive setting uses the tree's audio input. There's no control
for brightness or arbitrary colors, and this integration doesn't control
music playback.

### A note about the light's state

I haven't found a command that asks the tree what it's doing. Home Assistant
remembers the last command it sent, even after a restart. If someone changes
the lights with the original remote, the two may disagree until you send
another command from Home Assistant.

By default, the integration restores the last selected effect when you turn
the tree on. It also checks the tree's web port once a minute and marks the
device unavailable after three missed checks. You can turn either option
off under **Configure**.

### Apple Home

Use Home Assistant's [HomeKit Bridge](https://www.home-assistant.io/integrations/homekit/)
to add the light to Apple Home. You can then turn the tree on and off with
Siri or the Home app.

Apple Home doesn't have an equivalent to Home Assistant's lighting effect
list. To choose effects, expose the effect selector (each option becomes a
switch), or create scripts or scenes for your favorites.

## If something doesn't work

- Give the tree about a minute to start after plugging it in.
- If the tree is unavailable, check its Wi-Fi connection and IP address.
  Use **Reconfigure** if the address has changed.
- Automatic discovery relies on mDNS. If Home Assistant and the tree are on
  different VLANs, you may need to add the tree by IP address.
- If the effect names don't match what your tree actually does,
  [open a hardware report](https://github.com/gbyo/wiimu-show-tree/issues/new?template=hardware_report.yml).

For Wi-Fi setup problems, see the [setup guide](docs/SETUP_ASSISTANT.md).
When reporting an integration problem, you can include the diagnostics file
from the device menu in Home Assistant. The integration removes identifying
information from that file. Please also check anything you copy from Show
Tree Connect's Support Info for personal network details before posting it.

## Security and privacy

This is old hardware, and the original firmware is still running. The light
commands have no authentication, the tree normally leaves its own Wi-Fi
network open, and its Telnet setup connection isn't encrypted.

I'd keep the tree on a separate IoT network with a password that isn't used
on your main Wi-Fi. Make sure Home Assistant can still reach it. Don't
forward its ports to the internet.

Neither the integration nor Show Tree Connect sends analytics or requires
an account. The setup app doesn't store or log your Wi-Fi password on your
computer, though the tree itself has to retain the network credentials
to reconnect.

See [SECURITY.md](SECURITY.md) for more details and how to report a security
problem privately.

## How it works

The Wi-Fi module listens for plain-text UDP commands on port 48899. It passes
them to the lighting controller over a serial connection and sends back
an acknowledgement. Show Tree Connect uses the module's existing Telnet
service to configure Wi-Fi. It backs up the previous settings and checks
the connection before saving the new ones.

If you're interested in the reverse engineering or want to help test another
tree, these are the useful starting points:

- [Protocol reference](docs/PROTOCOL.md)
- [Research notes and what still needs testing](docs/RESEARCH.md)
- [Hardware test checklist](docs/HARDWARE_QUALIFICATION.md)
- [Investigation into the setup network and admin login](docs/SECURITY_INVESTIGATION.md)

## Development

```bash
python3.14 -m venv .venv && .venv/bin/pip install -r requirements_test.txt pywebview
.venv/bin/python -m pytest tests/integration
.venv/bin/python -m pytest tests/assistant -p no:homeassistant
```

You don't need a real tree to work on the setup app. There's a simulator in
`tools/wiimu_simulator` that imitates the lighting controller, Telnet shell,
Wi-Fi and saved network settings. Start the app in simulator mode with:

```bash
PYTHONPATH=setup_assistant/src:tools .venv/bin/python -m wiimu_setup --simulate
```

Contributions are welcome. See the
[pull request checklist](.github/pull_request_template.md). If you test a
feature on real hardware, please record the results in the hardware checklist
so others know what has actually been verified.

## License

[MIT](LICENSE). This is an independent project, not affiliated with or endorsed
by Holiday Living, Lowe's, LF, LLC, Nietech or WiiMu/Linkplay. The repository
doesn't distribute original firmware or apps. Their names are used to
describe compatibility.
