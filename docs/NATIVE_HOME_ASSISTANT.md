# Home Assistant integration behavior

The integration uses the Home Assistant config flow, standard light and select
entities, device registry, options flow, diagnostic entities, and Repairs.
There is no custom dashboard or frontend extension.

## Device page

The light and effect selector use the same device registry entry. Connectivity
is a diagnostic binary sensor. It checks reachability at setup, then every
minute. After a successful check, three consecutive misses are required
before reporting disconnected.
If reachability checks are disabled, this diagnostic is unavailable.

The Network address sensor is enabled by default for new installations.
Existing installations may need to enable it once in the device's entity
list; user-disabled entities remain disabled. The sensor shows the configured
address even when the tree is offline. The device page also links to the tree's local
legacy web interface; that interface is HTTP and is not secured by Home
Assistant. See [Security](../SECURITY.md).

The product family is known. A retail model number, hardware revision or
firmware version must not be asserted for every tree merely because one
sample has those values. The lighting protocol exposes no verified version
query, and Home Assistant does not log into the legacy Telnet shell. These
fields remain unset until a safe, verified source is established.

## Discovery and Repairs

Adding the integration starts a native search progress dialog. If candidates
are found, select one, then confirm the light test. If not, retry, enter an
address manually, or follow the Show Tree Connect instructions. The search
does not send lighting commands. RAOP names can also identify speakers,
so the lighting test is intentional.

The module takes time to reconnect after power loss. The integration uses a
TCP connect/close on the stock web port once per minute, not a state query.
A successful TCP connection is a reachability hint, not proof of the device's
identity. For a tree with a known RAOP identifier, every fifth successful TCP
probe also checks for conflicting mDNS advertisements. When no relevant
advertisement is visible, the TCP check remains the fallback, including on
networks that block mDNS. After three consecutive failed checks the light and
effect selector become unavailable.
The recovery monitor periodically searches for the existing stable RAOP ID
and verifies the candidate address is reachable. Automatic discovery and
recovery exclude the shared factory setup address (`10.10.10.254`). A single
announcement cannot replace the configured host; an address change requires a
unique, reachable matching LAN advertisement. It does not sweep the
subnet or select a different ID. An address change reloads the same entry
and preserves entity IDs and history.

After 24 hours of failed checks, a native repair issue is created. The repair
tries discovery first, then allows entry of a replacement address with an
explicit lighting test. A successful command, probe, or entry unload clears
the issue. For seasonal storage, disable the config entry rather than leaving
it disconnected indefinitely. Disabling periodic checks also disables
periodic recovery and repair notifications.

## Timers and audio

For timed shutoff, use Home Assistant's [Timer helper](https://www.home-assistant.io/integrations/timer/)
and the included [shutoff automation blueprint](../blueprints/automation/wiimu_tree/turn_off_when_timer_finishes.yaml). Create a Timer helper, import the blueprint from its GitHub file URL in Settings > Automations & scenes > Blueprints, and choose the timer and the tree. Start the timer from its native entity or an automation.
This is a Home Assistant-side timer, not the tree's internal countdown.
See the Timer documentation for restart and downtime limitations.

The module advertises AirPlay and a UPnP renderer. Home Assistant's built-in
[DLNA Digital Media Renderer](https://www.home-assistant.io/integrations/dlna_dmr/)
integration is a possible native media-player companion. It may be offered
automatically under Devices & services. Test playback and volume on the actual
tree before describing it as compatible. We have not verified renderer service
descriptions, supported codecs, volume, stop or playback on the tree.

## Open hardware work

- Capture SSDP device and service descriptions and DHCP discovery metadata.
  Do not match every WiiMu/Linkplay device or rely on a vendor MAC prefix.
- Find a safe read-only model/firmware query; do not add default Telnet
  credentials or store the Wi-Fi password in Home Assistant.
- Verify the original app's timer commands, duration mapping, cancellation,
  restart behavior and interaction with the lights before adding a native
  on-device timer control.
- Verify the DLNA renderer and determine whether it already provides the
  required native media-player functionality. Avoid duplicate media entities.
- Exercise the discovery, repair, reconnect and connectivity paths on a real
  tree, including DHCP address changes and Home Assistant restarts.

See [Hardware qualification](HARDWARE_QUALIFICATION.md) and
[Research](RESEARCH.md). The quality scale file tracks engineering goals;
it is not a claim of official Home Assistant Gold certification.
