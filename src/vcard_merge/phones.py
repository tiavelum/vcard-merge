"""Phone normalisation to E.164, with a guarantee worth stating plainly.

Normalisation only ever *replaces a prefix*. It never rewrites, reorders or
drops a digit of the subscriber number. ``verify_no_digit_changed`` proves
this over a whole address book, which turns "did the tool mangle my numbers?"
from a matter of trust into something you can check.

The ambiguity worth knowing about: a ten-digit number starting with ``0`` is
Swiss *and* French *and* Dutch. Passing ``default_region`` tells the parser
which to assume; anything it cannot classify is returned untouched and
reported, rather than guessed at.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# National number length (excluding the trunk '0') for regions where a bare
# 0XXXXXXXXX is unambiguous once you know the country.
NATIONAL_TRUNK_LENGTH: dict[str, int] = {
    "41": 10,  # Switzerland   079 123 45 67
    "33": 10,  # France        04 91 54 38 35
    "49": 11,  # Germany       varies; treated loosely
    "39": 10,  # Italy
    "43": 11,  # Austria
    "31": 10,  # Netherlands
    "44": 11,  # UK
}

# Mobile prefixes by country, used for labelling rather than parsing.
MOBILE_PREFIXES: dict[str, tuple[str, ...]] = {
    "41": ("74", "75", "76", "77", "78", "79"),
    "33": ("6", "7"),
    "49": ("15", "16", "17"),
    "44": ("7",),
    "39": ("3",),
    "43": ("64", "65", "66", "67", "68", "69"),
    "31": ("6",),
}


@dataclass
class PhoneResult:
    original: str
    normalised: str
    changed: bool
    confident: bool
    reason: str

    @property
    def needs_review(self) -> bool:
        return not self.confident


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def normalise(raw: str, default_region: str = "41") -> PhoneResult:
    """Convert a phone number to E.164 (``+<country><subscriber>``).

    Anything that cannot be classified with confidence is returned unchanged
    and flagged, so a wrong guess never silently enters the address book.
    """
    text = raw.strip().replace("\u00b1", "+")  # '±' shows up as a typo for '+'
    if not text:
        return PhoneResult(raw, raw, False, True, "empty")

    compact = re.sub(r"[^0-9+]", "", text)
    if compact.count("+") > 1:
        compact = "+" + compact.replace("+", "")

    if compact.startswith("+"):
        digits = _digits(compact[1:])
        return PhoneResult(raw, "+" + digits, "+" + digits != text,
                           True, "already international")

    digits = _digits(compact)
    if not digits:
        return PhoneResult(raw, raw, False, True, "no digits")

    if digits.startswith("00"):
        return PhoneResult(raw, "+" + digits[2:], True, True, "00 international prefix")

    trunk_len = NATIONAL_TRUNK_LENGTH.get(default_region, 10)
    if digits.startswith("0") and len(digits) == trunk_len:
        return PhoneResult(raw, f"+{default_region}{digits[1:]}", True, True,
                           f"national format, assumed +{default_region}")

    # Country code present but the '+' was lost, e.g. 41791234567
    if digits.startswith(default_region) and len(digits) == trunk_len - 1 + len(default_region):
        return PhoneResult(raw, "+" + digits, True, True, "country code without +")

    # Mobile with the trunk 0 dropped, e.g. 791234567
    mobiles = MOBILE_PREFIXES.get(default_region, ())
    if len(digits) == trunk_len - 1 and digits.startswith(mobiles):
        return PhoneResult(raw, f"+{default_region}{digits}", True, True,
                           "mobile without trunk 0")

    if len(digits) <= 5:
        return PhoneResult(raw, digits, digits != text, True, "short or service code")

    return PhoneResult(raw, text, False, False, "could not classify")


def is_mobile(number: str, region: str | None = None) -> bool:
    """True if an E.164 number falls in a known mobile range."""
    if not number.startswith("+"):
        return False
    digits = _digits(number)
    regions = [region] if region else sorted(MOBILE_PREFIXES, key=len, reverse=True)
    for code in regions:
        if code and digits.startswith(code):
            return digits[len(code):].startswith(MOBILE_PREFIXES.get(code, ()))
    return False


def match_key(number: str, significant: int = 9) -> str | None:
    """Comparison key: the last N digits.

    Comparing full strings would treat ``+41791234567`` and ``079 123 45 67``
    as different numbers. The tail is stable across formats.
    """
    digits = _digits(number)
    return digits[-significant:] if len(digits) >= 7 else None


def verify_no_digit_changed(original: str, normalised: str,
                            default_region: str = "41") -> bool:
    """Check that normalisation only swapped a prefix.

    Run across a whole file, this is what lets you state that an 078 number
    stayed 078 rather than hoping it did.
    """
    src = _digits(original.replace("\u00b1", "+"))
    dst = _digits(normalised)
    if not src or not dst:
        return True
    if src == dst:
        return True
    if src.startswith("00") and dst == src[2:]:
        return True
    if src.startswith("0") and dst == default_region + src[1:]:
        return True
    return dst == default_region + src
