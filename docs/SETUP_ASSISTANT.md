# Show Tree Connect

Show Tree Connect puts a Holiday Living Show Tree on your Wi-Fi so Home
Assistant can control it. It runs on macOS 11+, Windows 10/11 and Linux
(x86-64). It only runs while it's open, leaves nothing running in the
background, and sends nothing to the internet.

## Before you start

You need:

- The tree, assembled and plugged in.
- A computer with Wi-Fi, near the tree.
- A **2.4 GHz** Wi-Fi network with **WPA2-Personal** security, and its
  password. We recommend a separate IoT or guest network (see
  [SECURITY.md](../SECURITY.md)).
- A network name made of letters, numbers and `- _ .` is recommended. The
  setup app conservatively rejects spaces and some symbols until persistence
  across power cycles has been verified on this firmware. If your network is
  rejected, use a guest or IoT network with a simpler name.

Your password can contain any characters.

## Download

Get the file for your computer from the
[latest release](https://github.com/gbyo/wiimu-show-tree/releases/latest):

| Computer | File |
| --- | --- |
| Mac with Apple silicon (M1 or later) | `ShowTreeConnect-<version>-macOS-arm64.zip` |
| Mac with Intel | `ShowTreeConnect-<version>-macOS-x86_64.zip` |
| Windows 10/11 | `ShowTreeConnect-<version>-Windows-x64.zip` |
| Linux x86-64 | `show-tree-connect-<version>-linux-x86_64.tar.gz` |

`SHA256SUMS.txt` in the release lets you check the download, for example
with `shasum -a 256 <file>` on a Mac or `certutil -hashfile <file> SHA256` on
Windows.

### Opening an unsigned build

The builds are not code-signed yet, so your computer warns you the first
time you open the app.

**macOS:**

1. Unzip the file and move **Show Tree Connect** to Applications.
2. Open it. macOS says it can't verify the developer. Click **Done**.
3. Open **System Settings → Privacy & Security**, scroll down, and click
   **Open Anyway** next to "Show Tree Connect". Confirm with your password.
4. When the app asks to find devices on your local network, click
   **Allow**. Without this permission it can't reach the tree. If you
   clicked Don't Allow, turn it on in **System Settings → Privacy & Security →
   Local Network**.

**Windows:**

1. Right-click the zip, choose **Extract All**, and open the extracted
   folder.
2. Run **Show Tree Connect.exe**. If SmartScreen says "Windows protected
   your PC", click **More info → Run anyway**.
3. If Windows Firewall asks, allow access on **private networks**.

The app opens in its own window using Microsoft Edge WebView2, which is
built into Windows 11 and current Windows 10.

**Linux:**

```bash
tar -xzf show-tree-connect-*-linux-x86_64.tar.gz
./show-tree-connect
```

On Linux the app opens in a Chromium-based browser's app window if one is
installed, and otherwise in your default browser.

## Setup, step by step

1. **Introduction.** The app first checks whether a tree is already on your
   network. If it finds one, you can skip straight to Home Assistant.
2. **Connect to Tree.** Open your computer's Wi-Fi menu and join
   `WiiMu_AP_` followed by four characters. It normally has no password. The
   app notices automatically when you've joined.

   Your computer may warn that this network has no internet. That's expected.
3. **Compatibility check.** The app logs in to the tree and confirms that it
   is a Show Tree with supported firmware. If the default login doesn't
   work, it asks for the tree's administrator login. **Nothing is changed in
   this step.**
4. **Choose Network.** The tree scans for nearby networks, and you choose
   yours. Networks outside the setup app's supported settings are shown greyed out with the reason,
   such as "Name contains spaces" or "Open network". The tree's radio only
   sees 2.4 GHz networks, so 5 GHz-only networks don't appear at all. Use the
   arrow keys and Enter, or click.
5. **Password.** Enter the network's password.
6. **Join Network.** The tree joins your network while the app watches:
   - **Connect.** The tree associates with your router. This can take up to
     90 seconds. If your router is on a different channel, the tree's setup
     network may drop briefly and the app reconnects to it by itself.
   - **Get an address.** Your router gives the tree an IP address.
   - **Save.** Only after both of the above succeed are the settings saved
     on the tree.
   - **Verify.** The saved settings are read back and checked. Your password
     is never shown.
7. **Reconnect.** Switch your computer back to your normal Wi-Fi. The app
   looks for the tree there, and you can click **Turn Lights On** to
   confirm.
8. **Summary.** Write down or copy the tree's address. Then install the
   integration from the Home Assistant Marketplace (or HACS on older
   versions), using the links in the app.

## If something goes wrong

The app tells you whether anything was changed. Before the **Save** step,
the tree keeps its previous settings, and unplugging it for ten seconds
always brings back its earlier behavior.

| Message | What to do |
| --- | --- |
| Can't Reach the Tree | Join `WiiMu_AP_…` and wait a minute after plugging the tree in. |
| Not a Show Tree / Unsupported Firmware | The device isn't a compatible Show Tree. Nothing was changed. Please send a [hardware report](https://github.com/gbyo/wiimu-show-tree/issues/new?template=hardware_report.yml). |
| Couldn't Join the Network | Check the password (it's case-sensitive). Move the tree closer to the router. Make sure the router offers WPA2 on 2.4 GHz, not WPA3 only. |
| No Network Address | The tree joined, but your router gave it no address. Check DHCP, or approve the new device in your router's app. |
| Network Name Not Supported | Use a network whose name has only letters, numbers and `- _ .`. Many routers let you add an IoT or guest network for this. |
| Settings Weren't Saved / Don't Match | Use **Restore Previous Settings**, then try again. |
| Connection Lost | Rejoin `WiiMu_AP_…`. If it happened during **Save**, the tree starts with only its setup network and can be set up again. |

The tree's setup network always stays on, so you can run Show Tree Connect
again at any time to move the tree to another network.

### Repairing Wi-Fi after a router channel change

The older WiiMu radio can remain on the channel saved during setup even
after the router switches channels. The tree's own setup Wi-Fi may still
be visible while Home Assistant cannot reach it.

1. Join the tree's `WiiMu_AP_…` network and open Show Tree Connect.
2. After the compatibility check, choose **Repair Wi-Fi** for the saved
   network. The app scans for that network, retunes the radio, and reconnects
   using its stored credentials.
3. The app checks the associated client, IPv4 address, and connected subnet
   route before saving the observed channel. If DHCP stalls, it requests
   renewal from the existing DHCP client.
4. Return the computer to your normal Wi-Fi and test the lights. If Home
   Assistant still lists `10.10.10.254`, reconfigure the existing integration
   with the LAN address instead of deleting it.

If the network name or password changed, choose **Choose a Different Network**
and enter the current settings. If repair fails before saving, the original settings remain available. A
power cycle restores them if the runtime rollback cannot complete.

Repair does not modify the firmware or install a background process. Future
router channel changes may require another repair. The repair workflow has
been exercised in the simulator; the complete workflow still needs to be
qualified on a physical tree.

### Restoring the previous settings

Before changing anything, the app reads the tree's saved Wi-Fi settings.
**Restore Previous Settings** (offered after a save or verify error) writes
them back.

### Support Info

**Support Info** in the sidebar shows what the app did: the app version,
the commands it ran and any errors. Passwords and keys are replaced with
`••••••`. Network names and addresses can still appear in it, so check it
before pasting it into a bug report. Nothing is sent automatically.

## Privacy

- The app talks only to your tree, plus mDNS on your local network to find
  it. It has no analytics or crash reporting and doesn't check for updates.
- It keeps your password in memory only while setup runs. It doesn't write
  the password to disk, log it, or show it again.
- Its interface is served on `127.0.0.1` only, on a random port, with a
  secret token for each launch. Other devices and websites can't use it.
- Your Wi-Fi password travels to the tree **unencrypted** over the tree's
  open setup network. The tree's firmware offers no secure alternative. Run
  setup at home, and prefer a dedicated IoT network.

## Uninstall

Delete the app. On macOS, drag it from Applications to the Trash. On Windows
or Linux, delete the extracted folder or file. The app installs no services
and keeps no settings.

## Command-line options

These are for advanced users and troubleshooting:

```text
show-tree-connect [--browser] [--no-browser] [--port N] [--debug]
  --browser     open in the default browser instead of an app window
  --no-browser  only print the local address to open
  --port N      use a fixed local port instead of a random one
  --debug       verbose logging to the terminal (passwords are never logged)
```
