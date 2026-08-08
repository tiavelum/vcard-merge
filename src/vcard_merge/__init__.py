"""Merge and deduplicate vCard address books without losing data."""

from .merge import Person, cluster, combine, names_compatible
from .parser import Card, Property, emit, parse, parse_file
from .phones import is_mobile, match_key, normalise, verify_no_digit_changed
from .verify import Report, check

__version__ = "0.1.0"
__all__ = [
    "Card",
    "Person",
    "Property",
    "Report",
    "check",
    "cluster",
    "combine",
    "emit",
    "is_mobile",
    "match_key",
    "names_compatible",
    "normalise",
    "parse",
    "parse_file",
    "verify_no_digit_changed",
]
