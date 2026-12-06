"""Input validation and safe shell quoting for tree provisioning.

Why the rules are strict
------------------------
Settings travel through three layers on the tree, each with its own hazards:

1. The Telnet line we type. A CR, LF or NUL would end the command early and
   let the rest run as a new command, so control characters are refused.
2. ``iwpriv``/the Ralink driver. The driver profile parser splits values on
   ``;`` (rt2860v2 ``cmm_profile.c``), so ``;`` is refused.
3. The tree's startup script, ``/system/workdir/live.sh``, re-applies saved
   settings with unsafe unquoted expansion in some paths, including the
   passphrase. The SSID is passed through a separately quoted command string;
   persistence for names containing whitespace or symbols is not yet
   established on hardware.

Network names use a conservative compatibility character set until that
persistence is verified. Passwords
avoid the problem entirely when needed: the Ralink driver accepts a
64-character key as a raw pre-shared key (PMK) instead of a passphrase
(rt2860v2 ``cmm_cfg.c`` ``RT_CfgSetWPAPSKKey``), and the PMK is pure hex.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import string

# Characters that survive unquoted expansion in BusyBox ash: no whitespace,
# no glob, quote, expansion, redirection or separator characters.
SAFE_CHARS = frozenset(string.ascii_letters + string.digits + "-_.@+=:,%^/")
_HEX = frozenset("0123456789abcdefABCDEF")


class ValidationError(ValueError):
    """User input that cannot be stored safely on the tree."""

    def __init__(self, code: str, message: str) -> None:
        """Store a stable code (for the UI) and a readable message."""
        super().__init__(message)
        self.code = code
        self.message = message


def shell_quote(value: str) -> str:
    """Quote ``value`` as a single BusyBox ash word.

    Single quotes disable every expansion; an embedded single quote is
    written as ``'\\''``. Control characters are refused outright because
    they would end the Telnet command line.
    """
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
        raise ValidationError("control_character", "Text contains a control character.")
    return "'" + value.replace("'", "'\\''") + "'"


def check_ssid(ssid: str) -> None:
    """Raise ``ValidationError`` if ``ssid`` cannot be saved safely."""
    if not ssid:
        raise ValidationError(
            "ssid_empty",
            "Hidden networks are not supported. Make the network visible during setup.",
        )
    try:
        encoded = ssid.encode("ascii")
    except UnicodeEncodeError:
        raise ValidationError(
            "ssid_non_ascii",
            "Show Tree Connect currently supports ASCII network names. "
            "Use a network with a simpler name.",
        ) from None
    if len(encoded) > 32:
        raise ValidationError("ssid_too_long", "Wi-Fi network names are at most 32 characters.")
    if any(ch.isspace() for ch in ssid):
        raise ValidationError(
            "ssid_space",
            "Show Tree Connect does not configure network names containing spaces yet. "
            "Their persistence after a power cut has not been verified. "
            "Use a network whose name has no spaces, such as a separate IoT or guest network.",
        )
    if bad := sorted(set(ssid) - SAFE_CHARS):
        raise ValidationError(
            "ssid_symbol",
            "Show Tree Connect does not configure network names containing "
            + " ".join(bad)
            + ". Persistence has not been verified for these characters. "
            "Use a network whose name has only letters, numbers and - _ . characters.",
        )
    if ssid.startswith("-"):
        raise ValidationError("ssid_symbol", "Network names starting with - are not supported.")


@dataclass(frozen=True)
class PskPlan:
    """How the password will be stored on the tree."""

    value: str
    """The exact text given to ``ApCliWPAPSK`` (passphrase or 64-hex PMK)."""
    mode: str
    """``passphrase`` (verified on hardware) or ``pmk`` (derived key)."""


def derive_pmk(passphrase: str, ssid: str) -> str:
    """WPA2-Personal key derivation: PBKDF2-HMAC-SHA1(pass, ssid, 4096, 32)."""
    return hashlib.pbkdf2_hmac(
        "sha1", passphrase.encode("utf-8"), ssid.encode("utf-8"), 4096, 32
    ).hex()


def plan_psk(password: str, ssid: str) -> PskPlan:
    """Validate a WPA2 password and choose how to store it.

    Passwords made only of safe characters are stored as typed: the
    configuration path verified on real hardware. Anything else is
    converted to the equivalent 64-hex PMK, which contains no characters the
    startup script can mangle. The PMK path is confirmed live (the tree must
    actually join the network) before anything is saved.
    """
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in password):
        raise ValidationError("password_control", "The password contains an invalid character.")
    if len(password) == 64:
        if set(password) <= _HEX:
            return PskPlan(password.lower(), "pmk")
        raise ValidationError(
            "password_length",
            "A 64-character Wi-Fi key must be hexadecimal. Passwords are 8 to 63 characters.",
        )
    if not 8 <= len(password) <= 63:
        raise ValidationError("password_length", "WPA2 passwords are 8 to 63 characters long.")
    if any(ord(ch) > 0x7E for ch in password):
        # Non-ASCII passphrases are hashed as UTF-8 by every modern router,
        # so the derived key is still correct.
        return PskPlan(derive_pmk(password, ssid), "pmk")
    if set(password) <= SAFE_CHARS:
        return PskPlan(password, "passphrase")
    return PskPlan(derive_pmk(password, ssid), "pmk")


SUPPORTED_SECURITY = ("WPA2PSK", "WPA1PSKWPA2PSK")


def security_support(security: str) -> tuple[bool, str]:
    """Return (supported, reason) for a site-survey security string.

    Only WPA2-Personal with AES has been verified. Mixed WPA/WPA2 networks
    accept a WPA2/AES client, so they are allowed too.
    """
    auth, _, cipher = security.upper().partition("/")
    if auth in SUPPORTED_SECURITY and "AES" in cipher:
        return True, ""
    if auth in ("NONE", "OPEN", "") or security.upper() == "NONE":
        return False, "Open networks are not supported. Use a password-protected network."
    if auth in ("WEP", "SHARED", "AUTOWEP") or cipher == "WEP":
        return False, "WEP is insecure and not supported."
    if auth in ("WPA2", "WPA", "WPA1WPA2"):
        return False, "Enterprise (802.1X) networks are not supported."
    if auth == "WPAPSK":
        return False, "WPA (version 1) only networks are not supported. Enable WPA2 on your router."
    return False, f"Unsupported security type ({security})."


def redact(text: str, secrets: list[str]) -> str:
    """Replace every non-empty secret (and its shell-quoted form) in ``text``."""
    for secret in sorted({s for s in secrets if s}, key=len, reverse=True):
        # The secret as typed, as a quoted word, and as it appears inside a
        # larger quoted word (single quotes escaped as '\'').
        for form in (shell_quote_safe(secret), secret.replace("'", "'\\''"), secret):
            text = text.replace(form, "••••••")
    return text


def shell_quote_safe(value: str) -> str:
    """Like ``shell_quote`` but never raises (for redaction)."""
    return "'" + value.replace("'", "'\\''") + "'"
