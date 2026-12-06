"""Print the CHANGELOG.md section for one version (used by the release workflow)."""

from __future__ import annotations

from pathlib import Path
import re
import sys

CHANGELOG = Path(__file__).resolve().parents[1] / "CHANGELOG.md"


def section(version: str) -> str:
    text = CHANGELOG.read_text(encoding="utf-8")
    match = re.search(
        rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.M | re.S
    )
    if not match:
        raise SystemExit(f"CHANGELOG.md has no section for {version}")
    return match.group(1).strip()


if __name__ == "__main__":
    version = sys.argv[1]
    print(section(version))
    print(
        "\n---\n\n**Show Tree Connect downloads** are attached below. The builds are "
        "not code-signed yet: see "
        "[the setup guide](https://github.com/gbyo/wiimu-show-tree/blob/main/docs/SETUP_ASSISTANT.md#opening-an-unsigned-build) "
        "for how to open them, and check them against `SHA256SUMS.txt`."
    )
