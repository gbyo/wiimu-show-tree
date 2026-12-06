"""Constants for the WiiMu Show Tree integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "wiimu_tree"

# UDP lighting port served by the tree's ``m1transerver_nietech`` process
# (verified on WiiMu-A02, firmware WiiMu.1.2.1246).
LIGHTING_PORT: Final = 48899
# TCP port of the stock GoAhead web server (verified open on the same
# firmware). Used only for an optional connect/close reachability check.
WEB_PORT: Final = 80

CONF_RAOP_NAME: Final = "raop_name"
CONF_REAPPLY_EFFECT: Final = "reapply_effect"
CONF_CHECK_REACHABILITY: Final = "check_reachability"

DEFAULT_REAPPLY_EFFECT: Final = True
DEFAULT_CHECK_REACHABILITY: Final = True

# Ordered effect keys. Position + 1 is the number sent in
# ``FFAA MODE CHOICE NN BB``. Numbers come from the original Show Tree app;
# names come from the Holiday Living 0476153 (model W14L0244) manual.
EFFECTS: Final[tuple[str, ...]] = (
    "music_reactive",  # 01 Music Dancing
    "automatic_cycle",  # 02 Auto Combination
    "white_steady_color_cascade",  # 03 Warm White Steady-on, Multi Cascade
    "white_steady_color_fade",  # 04 Warm White Steady-on, Multi Fade-in & Fade-out
    "white_fade_color_steady",  # 05 Warm White Fade-in & Fade-out, Multi Steady-on
    "white_and_color_steady",  # 06 Steady-on
    "warm_white",  # 07 Warm White Steady-on
    "multicolor",  # 08 Multi Steady-on
    "white_steady_color_twinkle",  # 09 Warm White Steady-on, Multi Twinkle
    "white_twinkle_color_steady",  # 10 Warm White Twinkle, Multi Steady-on
    "white_steady_color_random_twinkle",  # 11 Warm White Steady-on, Multi Random Twinkle
    "fade",  # 12 Fade-in & Fade-out
)

EFFECT_NUMBERS: Final[dict[str, int]] = {
    key: index + 1 for index, key in enumerate(EFFECTS)
}

# Effects whose physical behaviour has been confirmed on real hardware.
# Every number is acknowledged by the firmware, but only these have been
# visually checked. Kept for diagnostics and documentation.
HARDWARE_VERIFIED_EFFECTS: Final = frozenset({"warm_white", "multicolor"})

MANUFACTURER: Final = "Holiday Living"
MODEL: Final = "Show Tree (WiiMu-A02)"

# Where users download Show Tree Connect, the Wi-Fi setup app.
SETUP_APP_URL: Final = "https://github.com/gbyo/wiimu-show-tree#1-connect-the-tree-to-wi-fi"
