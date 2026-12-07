# Changelog

All notable changes are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/). The integration and Show Tree
Connect share one version number.

## [Unreleased]

### Added

- Repair a saved Wi-Fi connection in Show Tree Connect without re-entering
  the password, including after the router changes its 2.4 GHz channel.

### Fixed

- Never use the tree's shared factory setup address for automatic LAN
  discovery. Verify address changes before replacing existing Home Assistant
  config entries, and keep their entities and automations intact.
- Select reachable LAN addresses in Show Tree Connect.
- Wait for an associated Wi-Fi client and its connected subnet route before
  saving settings, and request DHCP renewal if the existing client stalls.

## [1.1.1] - 2026-12-05

### Fixed

- Keep unexpected UDP reply contents out of diagnostics and exceptions.
- Preserve shared device identifiers and existing registry entries during ID
  migration, including compatibility with newer Home Assistant registry APIs.
- Check device identities before setup and reconfiguration lighting tests.
- Recover verified DHCP address swaps without changing entity IDs or sending
  lighting commands.
- Cross-check TCP reachability against known mDNS identities periodically,
  preserving working hostnames and retaining TCP-only operation when
  discovery is unavailable.
- Clarify Marketplace installation, HomeKit effects and unverified SSID
  persistence restrictions.

## [1.1.0] - 2026-12-05

### Added

- Network discovery when adding the integration, with a native search progress
  dialog, a device picker, retry, manual setup and Show Tree Connect instructions.
- Bundled integration icons for light and dark themes.
- Connectivity and network address diagnostic entities.
- Automatic rediscovery of known trees after network address changes and a
  native Repairs flow after sustained connectivity loss.
- German and Spanish translations.
- An optional Home Assistant timer automation blueprint for scheduled shutoff.

### Changed

- Simplified effect display names without changing their underlying keys.
- Check connectivity during setup without sending lighting commands.
- Enable the address diagnostic by default on new installations. Existing
  entity preferences are preserved.

### Compatibility

- Existing config entries, entity IDs and effect keys remain unchanged.
- Home Assistant 2025.4 remains the minimum supported version.
- The tree still cannot report its actual lighting state. The optional timer
  uses Home Assistant rather than unverified firmware timer commands.

## [1.0.0] - 2026-12-05

First public release.

### Integration (`wiimu_tree`)

- Local control of Holiday Living Show Tree (WiiMu-A02) lights over UDP port
  48899: on, off and 12 effects. No cloud account and no telemetry.
- A light entity with an effect list, plus an "Effect" select entity for
  Home Assistant dashboards and automations.
- UI setup with a connection test, automatic discovery of trees that are on
  your network (`_raop._tcp` names containing `WiiMu_AP_`), multiple trees,
  reconfiguration, and IP address changes picked up from discovery.
- Commands are serialized per tree, retried when the tree does not answer
  `OK`, and reported as errors when it never does.
- Assumed state: the tree cannot report whether it is on or which effect is
  showing, so Home Assistant shows the last command it sent and keeps it
  across restarts.
- Optional reachability check (TCP connect to the tree's web port once a
  minute) that marks the tree unavailable after three misses.
- Diagnostics with addresses and identifiers redacted.

### Show Tree Connect (setup assistant)

- Native-style desktop app for macOS, Windows and Linux that moves a tree from
  its `WiiMu_AP_XXXX` setup network onto your Wi-Fi without a terminal.
- Checks that the device is a compatible Show Tree before changing anything.
- Lists nearby networks with signal and security, validates the network name,
  and converts passwords that the tree's startup script cannot store safely
  into a pre-computed key.
- Joins the network live first, saves the settings only after the tree has an
  address, verifies what was saved, and keeps a backup it can restore.
- Finds the tree on your Wi-Fi afterwards and links to the integration in the
  Home Assistant Marketplace.
- Runs only while open. Stays on your computer: no accounts, uploads or
  analytics.

### Known limitations

- Only the effects "Steady warm white" (7) and "Multicolor" (8) have been
  checked on real hardware. See `docs/HARDWARE_QUALIFICATION.md`.
- Network names with spaces or certain symbols are conservatively refused
  by the setup app until persistence is verified on hardware.
- The setup channel uses the tree's legacy, unencrypted Telnet service. See
  `SECURITY.md`.

[Unreleased]: https://github.com/gbyo/wiimu-show-tree/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/gbyo/wiimu-show-tree/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/gbyo/wiimu-show-tree/releases/tag/v1.0.0
