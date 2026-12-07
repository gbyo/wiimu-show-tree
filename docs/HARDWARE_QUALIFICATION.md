# Hardware qualification checklist

Run this checklist on a real tree before a release claims new hardware
support. It's also how unverified items in [RESEARCH.md](RESEARCH.md) become
verified. Record results in a
[hardware report](https://github.com/gbyo/wiimu-show-tree/issues/new?template=hardware_report.yml).

**Privacy:** never paste IP addresses, MAC addresses, network names or
passwords from your home into an issue. Write `192.0.2.x`, `XX:XX:…`,
"HomeNet" instead.

## Setup

- Tree model and item number: ______
- Firmware version: ______ (expected `WiiMu.1.2.1246`)
- Setup network name pattern: `WiiMu_AP_XXXX` / other: ______
- Router and band used: ______ (2.4 GHz, WPA2-PSK/AES)
- Show Tree Connect version, OS: ______
- Home Assistant version, integration version: ______

## A. Lighting (integration)

Add the tree in Home Assistant. For each row, send the command from the
light's more-info dialog and write down what the lights actually do.

| # | Command | Expected | Result | Pass |
|---|---|---|---|---|
| A1 | Turn on | Lights on, tree answers (no error) | | ☐ |
| A2 | Turn off | Lights off | | ☐ |
| A3 | Effect 1 Music reactive | Reacts to audio input | | ☐ |
| A4 | Effect 2 Automatic cycle | Cycles through effects | | ☐ |
| A5 | Effect 3 | Steady white, colors cascade | | ☐ |
| A6 | Effect 4 | Steady white, colors fade | | ☐ |
| A7 | Effect 5 | White fades, colors steady | | ☐ |
| A8 | Effect 6 | White and colors steady | | ☐ |
| A9 | Effect 7 | Steady warm white (verified previously) | | ☐ |
| A10 | Effect 8 | Steady multicolor (verified previously) | | ☐ |
| A11 | Effect 9 | Steady white, colors twinkle | | ☐ |
| A12 | Effect 10 | White twinkles, colors steady | | ☐ |
| A13 | Effect 11 | Steady white, colors twinkle randomly | | ☐ |
| A14 | Effect 12 | Everything fades | | ☐ |
| A15 | Choose effect while off | Lights come on in that effect | | ☐ |
| A16 | Turn off, then on (no effect given) | Comes on; with "Restore the last effect" on, shows the last effect | | ☐ |
| A17 | Rapidly toggle 10× from a script | Final state matches the last command, no errors | | ☐ |
| A18 | Use the physical remote, then turn on from HA | HA's effect matches the tree after turning on | | ☐ |
| A19 | Unplug the tree | Entity unavailable within ~3–4 minutes; commands show a clear error | | ☐ |
| A20 | Plug back in | Becomes available again; commands work after ≤ 2 minutes | | ☐ |
| A21 | Download diagnostics | No IP address, identifier or name in the file | | ☐ |
| A22 | Reconnect after a router channel change using Show Tree Connect repair | Same tree and credentials; lights work on LAN; HA retains its existing entry | | ☐ |

## B. Discovery

| # | Check | Result | Pass |
|---|---|---|---|
| B1 | After installing the integration and restarting, the tree appears under Discovered | | ☐ |
| B2 | The discovered name matches the tree's `WiiMu_AP_XXXX` | | ☐ |
| B3 | An ordinary AirPlay speaker on the network is **not** discovered | | ☐ |
| B4 | Change the tree's IP (new DHCP reservation, reboot tree): HA updates the address by itself | | ☐ |
| B5 | Reconfigure with the new address manually works | | ☐ |
| B6 | Compare the 12-hex discovery prefix with the module MAC (`ifconfig` via Show Tree Connect's Support Info). Same? | | ☐ |
| B7 | Prefix stays the same after a power cycle | | ☐ |
| B8 | Discover a tree advertising its factory AP and LAN addresses | Factory IP never replaces the LAN IP | | ☐ |

## C. Wi-Fi setup (Show Tree Connect)

Start from a tree that is **not** on your Wi-Fi (factory state, or after
**Restore** clears it).

| # | Check | Result | Pass |
|---|---|---|---|
| C1 | The app opens without a terminal on macOS / Windows / Linux | | ☐ |
| C2 | macOS asks for local network permission once; after allowing, setup proceeds | | ☐ |
| C3 | Joining `WiiMu_AP_XXXX` is detected automatically | | ☐ |
| C4 | Login `admin`/`admin` accepted (if not: what worked?) | | ☐ |
| C5 | Compatibility check passes | | ☐ |
| C6 | Network list shows your networks with plausible signal and security | | ☐ |
| C7 | A network name with a space is shown as unavailable with a reason | | ☐ |
| C8 | Wrong password: clear "couldn't join" error, tree still reachable on its setup network | | ☐ |
| C9 | Correct password made of letters/digits: tree joins, gets an address | | ☐ |
| C10 | Password with symbols such as `p@ss word!'"$`: tree joins using the derived key (**verifies hex PMK**) | | ☐ |
| C11 | Network on a different channel from the setup network: join succeeds (**verifies channel fallback**) and the app reconnects to the setup network on its own | | ☐ |
| C12 | "Saved" step verifies settings | | ☐ |
| C13 | Computer back on home Wi-Fi: the app finds the tree and "Turn Lights On" works | | ☐ |
| C14 | Unplug for 10 s and plug in: tree rejoins your Wi-Fi (record time: ___ s) | | ☐ |
| C15 | Unplug the tree mid-way through "Saving": after power-up the setup network is back and setup can be rerun | | ☐ |
| C16 | **Restore** from the app returns the previous settings | | ☐ |
| C17 | Support Info contains no password | | ☐ |
| C18 | Quit the app: no process left running | | ☐ |

## D. Security observations

These checks gather facts only. Don't change security settings on the tree
as part of qualification.

| # | Check | Result |
|---|---|---|
| D1 | Does `WiiMu_AP_XXXX` ask for a password on a fresh tree? | |
| D2 | `nvram_get 2860 Login` / `Password` values (just whether they're the defaults) | |
| D3 | `nvram_get 2860 AuthMode` / `EncrypType` / `WPAPSK1` for the setup network | |
| D4 | Which services listen on the home network side (`netstat -ln` if available) | |

## Sign-off

- Tester: ______  Date: ______
- Items that changed status in RESEARCH.md: ______
