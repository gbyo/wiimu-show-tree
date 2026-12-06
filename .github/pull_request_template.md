## What this changes

<!-- One or two sentences. Link the issue if there is one. -->

## How it was tested

- [ ] `ruff check .`
- [ ] `pytest tests/integration`
- [ ] `pytest tests/assistant -p no:homeassistant`
- [ ] On a real tree (describe below, and update docs/HARDWARE_QUALIFICATION.md)

## Checklist

- [ ] No IP addresses, MAC addresses, Wi-Fi names or passwords from a real network
      (`python3 scripts/check_privacy.py`)
- [ ] No claim that a feature works on hardware unless it was checked on a tree
- [ ] CHANGELOG.md updated under "Unreleased"
- [ ] User-facing strings are in `translations/en.json` (integration) or `web/app.js` (Show Tree Connect)
