# Protocol reference

This page covers the Show Tree's WiiMu-A02 module on firmware
`WiiMu.1.2.1246`. Each fact is marked as either:

- **Verified:** observed on a physical tree.
- **Source:** taken from the original app, the manual or the Ralink driver
  source, but not yet observed on a tree.

See [RESEARCH.md](RESEARCH.md) for the full list of open questions.

## Services on the module

| Port | Service | Use in this project |
| --- | --- | --- |
| UDP 48899 | Lighting command relay (`m1transerver_nietech`) | Light control (integration) |
| TCP 80 | GoAhead web server | Reachability check only (TCP connect, no request) |
| TCP 23 | Telnet, BusyBox shell | Wi-Fi setup (Show Tree Connect only) |
| mDNS `_raop._tcp` | AirPlay receiver advertisement | Discovery |
| UPnP/DLNA | Audio renderer | Not used |

## Lighting (UDP 48899)

**Verified.** The `m1transerver_nietech` process receives ASCII datagrams on
UDP 48899 and forwards them to the light controller on `/dev/ttyS1` at 9600
baud, 8N1. Each datagram is exactly the command text, with no newline and no
NUL terminator:

| Command | Bytes |
| --- | --- |
| Lights on | `FFAA MODE START BB` |
| Lights off | `FFAA MODE STOP BB` |
| Effect *n* (1–12) | `FFAA MODE CHOICE nn BB`, with *n* written as two digits (`01` … `12`) |

- The tree replies to each command with the two ASCII bytes `OK`, sent to the
  datagram's source address and port. **Verified.**
- The original app sent from UDP source port 4567, but replies also reach an
  ephemeral source port. **Verified.**
- An `OK` means the module relayed the command. It doesn't prove that the
  lights changed.
- There is **no state query**. Nobody has found a command that reports power
  or the current effect, so this project doesn't invent one.

### Effects

| nn | Manual name | Integration key | Visually verified |
|---|---|---|---|
| 01 | Music Dancing | `music_reactive` | no |
| 02 | Auto Combination | `automatic_cycle` | no |
| 03 | Warm White Steady-on, Multi Cascade | `white_steady_color_cascade` | no |
| 04 | Warm White Steady-on, Multi Fade-in & Fade-out | `white_steady_color_fade` | no |
| 05 | Warm White Fade-in & Fade-out, Multi Steady-on | `white_fade_color_steady` | no |
| 06 | Steady-on | `white_and_color_steady` | no |
| 07 | Warm White Steady-on | `warm_white` | **yes** |
| 08 | Multi Steady-on | `multicolor` | **yes** |
| 09 | Warm White Steady-on, Multi Twinkle | `white_steady_color_twinkle` | no |
| 10 | Warm White Twinkle, Multi Steady-on | `white_twinkle_color_steady` | no |
| 11 | Warm White Steady-on, Multi Random Twinkle | `white_steady_color_random_twinkle` | no |
| 12 | Fade-in & Fade-out | `fade` | no |

The numbering comes from the original app, and the names come from the
manual for item 0476153 (page 7, "Function 1–12"). The manual's function list
is for the remote control. That the app's numbers line up with it is
**Source**, except for 07 and 08.

### How the integration sends commands

- **One socket per command.** Each command gets a fresh connected datagram
  socket, so a late `OK` from an earlier command can't be mistaken for a
  reply to the current one.
- **Retransmission.** The integration waits 2 s for `OK` and makes up to 3
  attempts. Repeating a command is safe because every command sets an
  absolute state. Some commands went unanswered in the hardware session
  log, which is why retries were added.
- **Serialization.** Commands to one tree go one at a time, at least 0.15 s
  apart. An "on with effect" operation (START, then CHOICE) can't be split by
  another command.
- **Errors.** A reply other than `OK` (ignoring surrounding whitespace or
  NUL bytes) doesn't count as an acknowledgement. If every attempt ends
  without an `OK`, the command fails as a protocol error when something
  else was received, or as a timeout otherwise. ICMP errors on every
  attempt (for example port unreachable) are reported as a connection
  error.
- **Assumed state.** After `OK`, the integration records the commanded state
  and restores it after a Home Assistant restart. When START fails, power
  becomes unknown. When START succeeds but CHOICE fails, the lights are shown
  as on with an unknown effect.

## Discovery (mDNS)

**Verified:** the module advertises an AirPlay receiver (`_raop._tcp.local.`).
Its instance name has the form `<12 hex digits>@<device name>`, and on the
tested tree the device name contains the factory SSID `WiiMu_AP_XXXX`.

- Home Assistant's zeroconf matcher in `manifest.json` is
  `{"type": "_raop._tcp.local.", "name": "*wiimu_ap_*"}`. Home Assistant
  lowercases the name before matching. Ordinary AirPlay speakers don't match.
- WiiMu modules were also used in some speakers, so a match alone doesn't
  prove the device is a tree. The user confirms every discovery, and can let
  Home Assistant switch the lights on to check.
- The 12-hex-digit prefix is used as the config entry's unique ID, which lets
  the integration follow IP address changes. It is commonly the module's MAC
  address. That hasn't been verified on this firmware, so the integration
  treats it as an opaque identifier and doesn't register it as a MAC
  connection.

## Wi-Fi setup (Telnet)

Show Tree Connect uses the module's root BusyBox shell on TCP 23, reached
through the factory access point `WiiMu_AP_XXXX` at `10.10.10.254`. It uses
this shell because:

- The stock web interface's site survey was unreliable on the tested firmware.
- No authenticated web provisioning endpoint has been verified on the A02.
  Newer Linkplay HTTP APIs (`httpapi.asp?command=…`) are **not** assumed to
  exist on this module.

### Login

The shell asks for a login. Show Tree Connect first tries `admin`/`admin`,
the default administrator account of the Ralink/WiiMu SDK, and asks the user
if that fails. **Source:** not yet confirmed on every unit.

### Command framing

Commands run one at a time. Each is wrapped in markers so that the output and
exit status can be read back reliably over Telnet:

```sh
echo T1_""S; { <command> ; } 2>&1; echo T1_""E$?
```

The `""` keeps the terminal's echo of the command line from matching the
marker.

### Identification (read-only)

Before changing anything, Show Tree Connect checks that the device is a Show
Tree. All of these must succeed:

| Check | Command | Expect |
| --- | --- | --- |
| Lighting relay running | `ps` | `m1transerver_nietech` |
| AP-client interface exists | `iwconfig apcli0` | interface present |
| NVRAM tool exists | `nvram_get 2860 ApCliEnable` | no "not found" |
| Startup script exists | `ls /system/workdir/live.sh` | file present |

It also records `/proc/version`, the BusyBox version and the factory SSID.

### Scan

**Verified:**

```sh
iwpriv ra0 set SiteSurvey=1
# wait ~4 s
iwpriv ra0 get_site_survey
```

The output has fixed-width columns (Ch 4, SSID 33, BSSID 20, Security 23,
Signal 9, then mode and extension columns). **Source (Ralink driver):**

- Some driver versions print an SSID that contains spaces or non-printable
  characters as hex, and newer ones prefix it with `0x`.
- Hidden networks have a blank SSID.

The parser anchors each row on the BSSID column. If one name appears on
several access points, it keeps only the strongest. Hidden networks are
skipped.

### Join (live, nothing saved)

**Verified sequence:**

```sh
iwpriv apcli0 set ApCliEnable=0
iwpriv apcli0 set ApCliAuthMode=WPA2PSK
iwpriv apcli0 set ApCliEncrypType=AES
iwpriv apcli0 set ApCliSsid=<ssid>
iwpriv apcli0 set ApCliWPAPSK=<password or PMK>
iwpriv apcli0 set ApCliSsid=<ssid>
iwpriv apcli0 set ApCliEnable=1
```

Notes on this sequence:

- **Why the SSID is set twice.** Per the Ralink driver source, setting the
  SSID makes the driver derive the PMK from the passphrase that is current at
  that moment.
- **Quoting.** Every value is validated and single-quoted for the shell.
- **Channel.** The module has one radio, so its access point and its client
  must share a channel. If the client hasn't associated after 25 s, Show Tree
  Connect sets `iwpriv ra0 set Channel=<network's channel>`. This drops the
  setup network briefly, and the app reconnects automatically. **Source:**
  this fallback has been exercised only against the simulator.
- **Success check.** `iwconfig apcli0` must show an access point. Then
  `ifconfig apcli0` must show a valid IPv4 address with a directly
  connected subnet route on `apcli0` within 60 s. A default route is optional
  for isolated networks. If the address or route is missing, the app
  requests renewal from the existing `udhcpc` client; it does not start a
  second client. Association can take more than a minute after a restart, so the app
  waits up to 90 s.
- **Rollback.** If the join fails, the client is disabled and then
  reapplied from the backed-up settings, if the client was enabled before.
  NVRAM hasn't been touched at this point, so a power cycle also restores the
  previous behavior.

### Save (NVRAM)

**Verified:** `/system/workdir/live.sh` reads these keys with
`nvram_get 2860 <key>` at boot. Values written with `nvram_set 2860 <key>
<value>` survive a power cycle.

The keys are written in a crash-safe order:

1. `ApCliEnable=0`
2. `ApCliAuthMode=WPA2PSK`, `ApCliEncrypType=AES`, `ApCliSsid`,
   `ApCliWPAPSK`, and `ApCliChannel` (taken from the selected network's
   survey row)
3. `ApCliEnable=1` last

If power is lost partway through, the tree boots with its client disabled
instead of with half the settings. Afterwards every key is read back and
compared. Passwords are checked but never displayed.

### The startup script's quoting problem

The startup script `live.sh` expands some saved values, including the
passphrase, without quotes. This can cause shell word splitting or globbing.
The SSID path instead builds a quoted command string, so persistence of
network names containing spaces or symbols still needs hardware testing.
Show Tree Connect uses conservative compatibility rules:

- **Network names** may contain only letters, digits and `- _ . @ + = : , % ^ /`,
  must not start with `-`, and must be ASCII and at most 32 bytes. Other names
  are refused until their persistence is verified, not because all have been
  demonstrated to fail on this firmware.
- **Passwords** made only of those characters are stored as typed. Any other
  password is converted to the 64-hex-digit WPA2 PMK, computed as
  `PBKDF2-HMAC-SHA1(password, ssid, 4096, 32)`. A 64-hex value in
  `ApCliWPAPSK` is accepted as a raw PMK (**Source:** Ralink driver). The PMK
  is tried live first, so the tree must actually join with it before
  anything is saved. Whether the A02 driver accepts a hex PMK has **not yet
  been verified on hardware**.
- The NVRAM profile format uses `;` as a separator, so `;` can never appear
  in a stored value. Passwords containing it always go through the PMK path.

### Restore

Before the first change, Show Tree Connect reads all six keys. **Restore**
writes them back in the same crash-safe order.
