# PyInstaller spec for Show Tree Connect.
# Build from the repository root:
#   pyinstaller setup_assistant/packaging/show_tree_connect.spec --noconfirm
# Produces dist/Show Tree Connect.app (macOS), dist/Show Tree Connect/ (Windows)
# or dist/show-tree-connect (Linux, single file).
# ruff: noqa
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parents[1]
SRC = ROOT / "setup_assistant" / "src"
PKG = ROOT / "setup_assistant" / "packaging"
sys.path.insert(0, str(SRC))
from wiimu_setup import __version__  # noqa: E402

datas = collect_data_files("wiimu_setup", includes=["web/*"])
hiddenimports = collect_submodules("zeroconf")
if sys.platform != "linux":
    hiddenimports += ["webview"]

a = Analysis(
    [str(PKG / "launcher.py")],
    pathex=[str(SRC)],
    datas=datas,
    hiddenimports=hiddenimports,
    # The simulator and test tooling are never shipped.
    excludes=["wiimu_simulator", "tkinter", "pytest", "homeassistant"],
    noarchive=False,
)
pyz = PYZ(a.pure)

if sys.platform == "linux":
    exe = EXE(
        pyz, a.scripts, a.binaries, a.datas, [],
        name="show-tree-connect",
        console=False,
        strip=True,
        upx=False,
    )
else:
    exe = EXE(
        pyz, a.scripts, [],
        exclude_binaries=True,
        name="Show Tree Connect",
        console=False,
        icon=str(PKG / ("ShowTreeConnect.ico" if sys.platform == "win32" else "ShowTreeConnect.icns")),
        version=str(PKG / "windows_version.txt") if sys.platform == "win32" else None,
        upx=False,
    )
    coll = COLLECT(exe, a.binaries, a.datas, name="Show Tree Connect", upx=False)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Show Tree Connect.app",
        icon=str(PKG / "ShowTreeConnect.icns"),
        bundle_identifier="io.github.gbyo.showtreeconnect",
        version=__version__,
        info_plist={
            "CFBundleName": "Show Tree Connect",
            "CFBundleDisplayName": "Show Tree Connect",
            "CFBundleShortVersionString": __version__,
            "CFBundleVersion": __version__,
            "LSMinimumSystemVersion": "11.0",
            "NSHighResolutionCapable": True,
            "LSApplicationCategoryType": "public.app-category.utilities",
            # macOS 15+ local network privacy: needed to reach the tree and
            # browse for it with Bonjour.
            "NSLocalNetworkUsageDescription": (
                "Show Tree Connect talks to your Show Tree on your local network "
                "to set up its Wi-Fi and confirm it responds."
            ),
            "NSBonjourServices": ["_raop._tcp"],
            "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True},
        },
    )
