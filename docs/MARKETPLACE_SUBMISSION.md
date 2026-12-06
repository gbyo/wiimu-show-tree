# Releasing and listing in the Marketplace

This guide is for the maintainer. Nothing here runs automatically: every
public step (creating the repository, publishing a release, opening the
catalog pull request) needs a person to review and do it.

## 1. One-time repository setup

1. Create the public repository **`gbyo/wiimu-show-tree`** on GitHub and
   push the `main` branch.
2. Under **Settings → General**:
   - Description: *Local Home Assistant control and Wi-Fi setup for Holiday
     Living Show Tree Christmas trees (WiiMu-A02).*
   - Topics: `home-assistant`, `hacs`, `home-assistant-integration`,
     `homeassistant-custom-component`, `christmas-tree`, `wiimu`.
   - Turn on **Issues** and **Discussions**. The issue template links to
     Discussions.
3. Under **Settings → Code security**, turn on **Private vulnerability
   reporting**, which [SECURITY.md](../SECURITY.md) relies on, and Dependabot
   alerts.
4. Under **Settings → Actions → General**, allow GitHub Actions. The release
   workflow needs "Read and write permissions" for `GITHUB_TOKEN` **only** in
   the `draft` job, which it requests itself, so the default read-only
   setting is fine.
5. Optionally add a branch protection rule for `main` that requires the
   **Tests** and **Validate** checks.

Check that **Validate** (HACS and hassfest) and **Tests** pass on `main`.
The HACS check also confirms that the repository has a description, topics
and issues turned on.

## 2. Release checklist

For version `X.Y.Z`:

- [ ] All CI checks are green on `main`.
- [ ] Hardware checks for anything new were done and recorded
      ([HARDWARE_QUALIFICATION.md](HARDWARE_QUALIFICATION.md)), and
      README/RESEARCH claims match.
- [ ] `custom_components/wiimu_tree/manifest.json` → `"version": "X.Y.Z"`
- [ ] `setup_assistant/src/wiimu_setup/__init__.py` → `__version__ = "X.Y.Z"`
- [ ] `setup_assistant/pyproject.toml` → `version = "X.Y.Z"`
- [ ] `setup_assistant/packaging/windows_version.txt` → `filevers`,
      `prodvers`, `FileVersion`, `ProductVersion`
- [ ] `CHANGELOG.md`: move "Unreleased" to `## [X.Y.Z] - YYYY-MM-DD` and
      update the links at the bottom.
- [ ] `hacs.json` → `homeassistant` still the oldest version CI tests.
- [ ] `python3 scripts/check_privacy.py` passes.

Then tag and push:

```bash
git tag -a vX.Y.Z -m "WiiMu Show Tree X.Y.Z"
```

```bash
git push origin vX.Y.Z
```

The **Release** workflow:

1. Checks that the tag, manifest, app version and changelog agree.
2. Runs the full test suite.
3. Builds Show Tree Connect on macOS (Apple silicon and Intel), Windows and
   Linux.
4. Zips the integration as `wiimu_tree-X.Y.Z.zip` and writes `SHA256SUMS.txt`.
5. Creates a **draft** release with the changelog section as its notes.

### Review the draft, then publish

- [ ] Download each Show Tree Connect build and open it on that platform at
      least as far as the Introduction screen. Ideally run a full setup on
      one platform with a real tree.
- [ ] Confirm the release isn't marked **pre-release**. The Marketplace and
      HACS only offer full releases, and the latest full release decides the
      version users get.
- [ ] Click **Publish release**.

After publishing, HACS and the Marketplace pick up the new version on their
next refresh, which can take a few hours.

### If a release is wrong

Don't delete a published tag that people may have installed. Fix the
problem and release `X.Y.Z+1`.

## 3. Listing in the catalog (`hacs/default`)

The Home Assistant Marketplace (2026.11+) and HACS on older Home Assistant
versions read the same catalog. Once the repository is listed there, users
can find it by searching, and the badges in the README work.

Requirements to check before submitting:

- [ ] At least one **published, non-prerelease** release exists, and its tag
      matches `manifest.json` (for example `v1.0.0` and `1.0.0`).
- [ ] The **Validate** workflow (HACS action without `ignore`, plus hassfest)
      passes on `main`.
- [ ] The repository has a description and topics, and issues are turned on.
- [ ] Brand images are in `custom_components/wiimu_tree/brand/`.
- [ ] `manifest.json` has `documentation`, `issue_tracker`, `codeowners`,
      `version`, `categories` and `connectivity`.
- [ ] The README explains what the integration does, how to install it, and
      its limitations.

Submit the pull request **from your personal GitHub account** (not an
organization) so the HACS team can reach you:

1. Fork <https://github.com/hacs/default>.
2. Create a branch, for example `add-wiimu-show-tree`.
3. Open the file **`integration`**, a JSON list of repositories. Add
   `"gbyo/wiimu-show-tree"` in **alphabetical order**. The file must stay
   valid JSON, so watch the commas.
4. Commit, push and open a pull request against `hacs/default:master`.
5. Fill in **every** item of the pull request template, including the
   links to the passing HACS action and hassfest runs and to the release.
6. Wait for review. The bot runs its own checks, and reviewers may ask for
   changes. Don't open duplicate pull requests.

After the pull request merges, check:

- [ ] The [Marketplace badge](https://my.home-assistant.io/redirect/marketplace_repository/?owner=gbyo&repository=wiimu-show-tree&category=integration)
      opens the integration in Home Assistant 2026.11+.
- [ ] The [HACS badge](https://my.home-assistant.io/redirect/hacs_repository/?owner=gbyo&repository=wiimu-show-tree&category=integration)
      works on an older Home Assistant with HACS.
- [ ] Show Tree Connect's final screen links work (they use the same URLs).

## 4. Before the first release: open items

These items still need the maintainer before v1.0.0 is published:

- [ ] Run the hardware qualification checklist sections A–C on the tree,
      especially C10 (hex PMK) and C11 (channel fallback), which so far have
      only been tested against the simulator.
- [ ] Decide whether to code-sign: an Apple Developer ID plus notarization
      for macOS, and a code-signing certificate for Windows. Until then the
      docs explain how to open unsigned builds.
- [ ] Watch the first CI run on GitHub. The HACS and hassfest validation
      actions and the cross-platform builds have not been run locally.
