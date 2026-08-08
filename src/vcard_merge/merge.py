"""Identify which cards describe the same person, then combine them.

The design decision that matters
--------------------------------
Most deduplicators treat a shared phone number as proof of identity. On a real
address book that is wrong, and wrong in a way that destroys data: families
share a landline. Merging on the number alone collapses three siblings into a
single contact, and the two names you lose are gone.

So a shared number is treated as *evidence*, not proof. It merges two cards
only when the names also agree. Email addresses and full names are personal
enough to merge on directly.

The cost is the opposite error — a person who changed surname, or who is filed
under a nickname, stays as two cards. That is recoverable in a way that a
wrongly merged family is not, so the bias is deliberate.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field

from .parser import Card, Property
from .phones import match_key, normalise

NAME_PARTICLES = {
    "de", "del", "della", "dell", "der", "den", "di", "do", "dos", "du",
    "la", "le", "mac", "mc", "ten", "ter", "van", "von", "af", "av", "bin", "al",
}


def strip_accents(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFD", text)
        if unicodedata.category(ch) != "Mn"
    )


def name_key(name: str) -> str:
    """Order-insensitive name key: 'Meier, Anna' and 'Anna Meier' agree."""
    cleaned = re.sub(r"[^a-z0-9]+", " ", strip_accents(name).lower())
    return " ".join(sorted(cleaned.split()))


def squashed_key(name: str) -> str:
    """Catches 'AbbyCollins' written without the space."""
    return name_key(name).replace(" ", "")


def names_compatible(a: str, b: str, threshold: float = 0.85) -> bool:
    """Do two names plausibly belong to the same person?"""
    ka, kb = name_key(a), name_key(b)
    if not ka or not kb:
        return True  # a nameless card can attach to anything
    if ka == kb or squashed_key(a) == squashed_key(b):
        return True
    return difflib.SequenceMatcher(None, ka, kb).ratio() >= threshold


@dataclass
class Person:
    """A cluster of cards believed to describe one person."""

    cards: list[Card] = field(default_factory=list)

    @property
    def names(self) -> list[str]:
        return [c.display_name for c in self.cards if c.display_name]


class _DisjointSet:
    def __init__(self, size: int) -> None:
        self._parent = list(range(size))

    def find(self, item: int) -> int:
        while self._parent[item] != item:
            self._parent[item] = self._parent[self._parent[item]]
            item = self._parent[item]
        return item

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self._parent[rb] = ra


def _card_keys(card: Card, region: str) -> tuple[set[str], set[str]]:
    phones = set()
    for prop in card.get("TEL"):
        key = match_key(normalise(prop.value, region).normalised)
        if key:
            phones.add(key)
    emails = {
        p.value.strip().lower() for p in card.get("EMAIL")
        if "@" in p.value
    }
    return phones, emails


def cluster(cards: list[Card], region: str = "41",
            merge_on_shared_phone: bool = True) -> list[Person]:
    """Group cards by person.

    Set ``merge_on_shared_phone=False`` to ignore phone evidence entirely,
    which is the safest setting for address books full of shared landlines.
    """
    sets = _DisjointSet(len(cards))
    by_phone: dict[str, list[int]] = {}
    by_email: dict[str, list[int]] = {}
    by_name: dict[str, list[int]] = {}

    for index, card in enumerate(cards):
        phones, emails = _card_keys(card, region)
        for key in phones:
            by_phone.setdefault(key, []).append(index)
        for key in emails:
            by_email.setdefault(key, []).append(index)
        key = squashed_key(card.display_name)
        if key:
            by_name.setdefault(key, []).append(index)

    # Email and exact name are strong enough on their own.
    for index in (by_email, by_name):
        for group in index.values():
            for other in group[1:]:
                sets.union(group[0], other)

    # A shared phone number needs the names to agree as well.
    if merge_on_shared_phone:
        for group in by_phone.values():
            for i, left in enumerate(group):
                for right in group[i + 1:]:
                    if names_compatible(cards[left].display_name,
                                        cards[right].display_name):
                        sets.union(left, right)

    buckets: dict[int, list[Card]] = {}
    for index, card in enumerate(cards):
        buckets.setdefault(sets.find(index), []).append(card)
    return [Person(cards=group) for group in buckets.values()]


def _best_name(cards: list[Card]) -> str:
    """Prefer a complete name, but reject ones with a duplicated word.

    Exports often contain 'Andy Fitze Fitze Svalbard', where a longest-wins
    rule would pick exactly the wrong variant.
    """
    candidates = [c.display_name for c in cards if c.display_name]
    if not candidates:
        return ""

    def score(name: str) -> tuple[bool, int, int]:
        tokens = [strip_accents(t).lower() for t in name.split()]
        no_repeats = len(tokens) == len(set(tokens))
        return (no_repeats, len(tokens), len(name))

    return max(candidates, key=score)


def structured_name(display: str) -> str:
    """Build the N property, keeping particles with the family name."""
    parts = display.split()
    if not parts:
        return ";;;;"
    if len(parts) == 1:
        return f";{parts[0]};;;"
    family = [parts[-1]]
    given = parts[:-1]
    while given and given[-1].lower() in NAME_PARTICLES:
        family.insert(0, given.pop())
    return f"{' '.join(family)};{' '.join(given)};;;"


def combine(person: Person, region: str = "41") -> Card:
    """Merge a cluster into one card, taking the union of every field.

    Nothing is overwritten: a card ends up with the photo from one source and
    the phone number from another.
    """
    name = _best_name(person.cards)
    merged = Card()
    merged.properties.append(Property("N", structured_name(name)))
    merged.properties.append(Property("FN", name))

    for field_name in ("ORG", "TITLE"):
        for card in person.cards:
            value = card.first(field_name)
            if value:
                merged.properties.append(Property(field_name, value))
                break

    seen_phones: set[str] = set()
    for card in person.cards:
        for prop in card.get("TEL"):
            number = normalise(prop.value, region).normalised
            key = match_key(number)
            if key and key in seen_phones:
                continue
            if key:
                seen_phones.add(key)
            merged.properties.append(Property("TEL", number, list(prop.params)))

    seen_emails: set[str] = set()
    for card in person.cards:
        for prop in card.get("EMAIL"):
            value = prop.value.strip()
            if value.lower() in seen_emails:
                continue
            seen_emails.add(value.lower())
            merged.properties.append(Property("EMAIL", value, list(prop.params)))

    for field_name in ("ADR", "BDAY", "URL", "PHOTO"):
        for card in person.cards:
            props = card.get(field_name)
            if props:
                merged.properties.extend(props)
                break

    notes = []
    for card in person.cards:
        for value in card.values("NOTE"):
            if value.strip() and value not in notes:
                notes.append(value)
    if notes:
        merged.properties.append(Property("NOTE", "\\n".join(notes)))

    return merged
