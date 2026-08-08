"""Prove the merge didn't lose anything.

A merge tool that quietly drops a phone number is worse than no tool, because
you find out months later when you need the number. Every run compares the
inputs against the output and reports what, if anything, went missing.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .parser import Card
from .phones import match_key, normalise, verify_no_digit_changed


@dataclass
class Report:
    cards_in: int = 0
    cards_out: int = 0
    phones_in: int = 0
    phones_out: int = 0
    emails_in: int = 0
    emails_out: int = 0
    photos_out: int = 0
    lost_phones: list[str] = field(default_factory=list)
    lost_emails: list[str] = field(default_factory=list)
    digit_changes: list[tuple[str, str]] = field(default_factory=list)
    unclassified: list[str] = field(default_factory=list)
    nameless: list[int] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not (self.lost_phones or self.lost_emails or self.digit_changes)

    def summary(self) -> str:
        status = "OK" if self.ok else "PROBLEMS FOUND"
        lines = [
            f"Integrity check: {status}",
            f"  cards   {self.cards_in} -> {self.cards_out}",
            (f"  phones  {self.phones_in} unique in, {self.phones_out} out"
             f"   (lost {len(self.lost_phones)})"),
            (f"  emails  {self.emails_in} unique in, {self.emails_out} out"
             f"   (lost {len(self.lost_emails)})"),
            f"  photos  {self.photos_out} preserved",
        ]
        if self.digit_changes:
            lines.append(f"  DIGITS ALTERED on {len(self.digit_changes)} number(s):")
            lines += [f"      {a!r} -> {b!r}" for a, b in self.digit_changes[:10]]
        if self.unclassified:
            lines.append(f"  {len(self.unclassified)} number(s) left as-is for review:")
            lines += [f"      {n}" for n in self.unclassified[:10]]
        if self.nameless:
            lines.append(f"  {len(self.nameless)} card(s) have no display name")
        for label, items in (("phone", self.lost_phones), ("email", self.lost_emails)):
            if items:
                lines.append(f"  LOST {label}s: {items[:10]}")
        return "\n".join(lines)


def _harvest(cards: list[Card], region: str) -> tuple[set[str], set[str]]:
    phones, emails = set(), set()
    for card in cards:
        for prop in card.get("TEL"):
            key = match_key(normalise(prop.value, region).normalised)
            if key:
                phones.add(key)
        for prop in card.get("EMAIL"):
            if "@" in prop.value:
                emails.add(prop.value.strip().lower())
    return phones, emails


def check(before: list[Card], after: list[Card], region: str = "41") -> Report:
    """Compare inputs against output and report any loss."""
    before_phones, before_emails = _harvest(before, region)
    after_phones, after_emails = _harvest(after, region)

    report = Report(
        cards_in=len(before),
        cards_out=len(after),
        phones_in=len(before_phones),
        phones_out=len(after_phones),
        emails_in=len(before_emails),
        emails_out=len(after_emails),
        photos_out=sum(1 for c in after if c.get("PHOTO")),
        lost_phones=sorted(before_phones - after_phones),
        lost_emails=sorted(before_emails - after_emails),
    )

    for card in before:
        for prop in card.get("TEL"):
            result = normalise(prop.value, region)
            if not verify_no_digit_changed(prop.value, result.normalised, region):
                report.digit_changes.append((prop.value, result.normalised))
            if result.needs_review:
                report.unclassified.append(f"{card.display_name}: {prop.value}")

    report.nameless = [i for i, c in enumerate(after) if not c.display_name]
    return report
