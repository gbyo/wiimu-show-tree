# Audit of the 0.1.0 prototype

Version 1.0.0 started from a private prototype of the `wiimu_tree`
integration (0.1.0). Its protocol work was correct and careful: exact
command bytes, one socket per command, requiring `OK`, assumed state with
restore, and no commands sent during setup. This page records what changed
and why.

| # | Prototype behavior | Problem | 1.0.0 |
|---|---|---|---|
| 1 | Default address in the setup form was a real home IP, and the README named the owner and their address. | Personal data in a public repository. | Removed. Examples use documentation addresses, and CI runs `scripts/check_privacy.py`. |
| 2 | Blocking `socket` calls in the executor, 3 s timeout, **no retransmission**. | UDP datagrams are lost. The hardware log shows unanswered commands. | Native asyncio datagram endpoint, 2 s × 3 attempts (commands are idempotent), ICMP errors detected. |
| 3 | Lock per entity only. | Fine for one entity, but no lock across entities on one tree. | One client per tree serializes commands, and a per-device operation lock keeps START+CHOICE together. |
| 4 | Unique ID and device identifier from `entry_id`. | Not stable across remove/re-add, and can't follow an IP change. | RAOP identifier when available (with migration of existing entities), `entry_id` otherwise. |
| 5 | IPv4 only, no host names. Duplicate check by address only. | IP changes needed a remove/re-add (stated in its README). | Reconfigure flow, discovery updates the address, host names accepted. |
| 6 | No discovery. | Users had to find the IP themselves. | `_raop._tcp` zeroconf matcher on `*wiimu_ap_*` with user confirmation. |
| 7 | No connection test, deliberately ("non-invasive"). | A typo creates a dead entry. | Optional and on by default: setup sends START and requires `OK`. The user can turn it off. |
| 8 | Effect names were display strings ("07 - Steady white"). | Hard to use in automations, and not translatable. | Stable keys (`warm_white`) with translated names, plus a select entity. |
| 9 | Device named "Christmas Tree", manufacturer "WiiMu". | Generic; the actual product is the Show Tree. | Manufacturer "Holiday Living", model "Show Tree (WiiMu-A02)", named after the tree's `WiiMu_AP_` ID. |
| 10 | A timeout set *both* power and effect to unknown. | A failed CHOICE after a successful START lost the known "on" state. | Each step's outcome is tracked separately. |
| 11 | No availability handling. | An unplugged tree looked available until a command failed. | Optional TCP reachability check, unavailable after 3 misses. |
| 12 | No diagnostics, translations, brand, icons, options, tests in Home Assistant, CI or HACS metadata. | Not Marketplace-ready. | All added. |
| 13 | Tests used `unittest` against a bare UDP receiver. | No Home Assistant coverage. | pytest-homeassistant-custom-component suite plus a full simulator, run on the minimum and latest Home Assistant. |
| 14 | HomeKit: suggested scripts as switches for effects. | Works, but manual. | The select entity bridges directly, with each effect as a HomeKit switch. |

The prototype's careful choices were kept:

- Exact bytes with no terminator.
- `OK` required, after stripping whitespace.
- Effect number validated as an int from 1 to 12.
- `ColorMode.ONOFF` with no brightness or color claims.
- `assumed_state`, and no state query was invented.
- Setup that doesn't change the lights when the user opts out.
