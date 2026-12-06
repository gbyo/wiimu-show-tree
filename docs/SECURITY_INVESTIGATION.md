# Security investigation: setup network and admin login

The project brief asked us to investigate how to safely change the tree's
default administrator credentials and secure its factory access point. This
page records what we found and why version 1.0 changes neither.

**Summary:** both changes look possible with the same NVRAM mechanism that
Wi-Fi setup uses. However, the setup network and the admin login are the
tree's **only recovery path**, and the A02 has no verified way to factory
reset. A mistake could therefore leave a tree that nobody can reach. Until
real hardware verifies a reset method, Show Tree Connect leaves both alone,
and the documentation recommends isolating the tree instead.

## What's exposed today

| Surface | Reachable from | Risk |
| --- | --- | --- |
| `WiiMu_AP_XXXX` setup network | Anyone in Wi-Fi range | Normally open. Gives access to all the services below. |
| Telnet (TCP 23), root shell | Setup network and home network | Login is the administrator account, which defaults to `admin`/`admin` (Ralink/WiiMu SDK default). Full control of the module, including reading the saved Wi-Fi key. |
| GoAhead web UI (TCP 80) | Setup network and home network | Same administrator account. Plain HTTP. |
| Lighting (UDP 48899) | Setup network and home network | No authentication. |
| AirPlay/UPnP audio | Home network | Anyone can play audio through the tree's speaker. |

## Options considered

### 1. Change the administrator password

The Ralink/WiiMu SDK stores the web and shell login in NVRAM section 2860 as
`Login` and `Password`. Set them with `nvram_set 2860 Password <new>`; they
probably take effect on reboot, or after the services restart.

Unknowns and risks:

- It hasn't been verified that the A02's Telnet daemon reads these keys. It
  might instead use `/etc/passwd`, rebuilt from NVRAM at boot, or a fixed
  account.
- If the new password is lost, or the login process reads it differently
  from how it was written (the same unquoted-expansion problem as
  `live.sh`), the shell and web UI are locked. No factory-reset procedure is
  documented or verified for this tree, so the Wi-Fi settings could then
  never be changed again.
- Show Tree Connect would have to store or display the new password, which
  conflicts with "never store credentials."

**Decision:** not implemented. The manual flow for qualified testers is in
[HARDWARE_QUALIFICATION.md](HARDWARE_QUALIFICATION.md), section D.

### 2. Put a password on the setup network

In the SDK the access point's security uses the keys `AuthMode`,
`EncrypType` and `WPAPSK1` (plus `SSID1`). Setting them to WPA2-PSK/AES
would close the open network.

Unknowns and risks:

- If the password is forgotten, the tree can't be re-provisioned, for the
  same reason as option 1.
- Changing AP settings restarts the radio, which also drops the client
  connection. That interaction is unverified on this single-radio module.
- `live.sh` may rewrite the AP settings at boot. This is unverified.

**Decision:** not implemented.

### 3. Turn off the setup network or Telnet

Turning off the setup network or Telnet would remove the recovery path
entirely. The brief says not to do this until an alternative recovery
mechanism is verified. **Not implemented.**

### 4. Isolate the tree (recommended)

This option changes nothing on the tree and is fully reversible:

- Put the tree on a dedicated 2.4 GHz IoT or guest network with its own
  password. Many routers can also block that network's internet access.
- Allow Home Assistant to reach the tree on UDP 48899, plus TCP 80 if the
  reachability check is on.
- Never forward the tree's ports.
- Unplug the tree out of season. This also turns off the open setup network.

## What would change the decision

These findings would let a future version offer an **opt-in, reversible**
"secure this tree" step:

1. A verified factory reset for the A02, such as a button or power-cycle
   sequence, that restores the default login and an open setup network.
2. Confirmation of which NVRAM keys the Telnet and web logins actually read,
   and that values survive `live.sh`.
3. Confirmation that changing the setup network's security doesn't disturb
   the Wi-Fi client.

If you can test any of these, please
[open a hardware report](https://github.com/gbyo/wiimu-show-tree/issues/new?template=hardware_report.yml),
leaving out the actual passwords.
