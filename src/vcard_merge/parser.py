"""vCard parsing that survives real-world exports.

Two details trip up naive parsers, and both appear in exports from Apple
Contacts and Google Contacts:

1. **Line folding.** A long property is split across lines, with each
   continuation line beginning with a space or tab. A parser that reads
   line-by-line sees a truncated value.

2. **Grouped properties.** Apple writes ``item1.TEL:+41...`` rather than
   plain ``TEL:``. Code that matches on ``line.startswith("TEL")`` silently
   misses these, so contacts appear to have no phone number at all.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_FOLD_RE = re.compile(r"\r?\n[ \t]")
_GROUP_RE = re.compile(r"^(?:[A-Za-z0-9-]+\.)?(?P<name>[A-Za-z0-9-]+)$")


@dataclass
class Property:
    """A single vCard property such as ``TEL;type=CELL:+41791234567``."""

    name: str
    value: str
    params: list[str] = field(default_factory=list)
    group: str | None = None

    def has_param(self, needle: str) -> bool:
        needle = needle.lower()
        return any(needle in p.lower() for p in self.params)


@dataclass
class Card:
    """One vCard. ``raw`` keeps the original text so it can be re-emitted."""

    properties: list[Property] = field(default_factory=list)
    raw: str = ""

    def get(self, name: str) -> list[Property]:
        name = name.upper()
        return [p for p in self.properties if p.name == name]

    def first(self, name: str, default: str = "") -> str:
        props = self.get(name)
        return props[0].value if props else default

    def values(self, name: str) -> list[str]:
        return [p.value for p in self.get(name)]

    @property
    def display_name(self) -> str:
        """FN if present, else assembled from N, else the organisation."""
        fn = self.first("FN").strip()
        if fn:
            return fn
        n = self.first("N")
        if n:
            parts = [x.strip() for x in n.split(";") if x.strip()]
            if parts:
                # N is Family;Given;Additional;Prefix;Suffix
                family, given = (parts + ["", ""])[:2]
                return " ".join(x for x in (given, family) if x).strip()
        return self.first("ORG").split(";")[0].strip()


def unfold(text: str) -> str:
    """Join continuation lines back onto their property line."""
    return _FOLD_RE.sub("", text)


def fold(line: str, limit: int = 75) -> str:
    """Split a long property across continuation lines, per RFC 6350."""
    if len(line) <= limit:
        return line
    chunks = [line[:limit]]
    rest = line[limit:]
    while rest:
        chunks.append(" " + rest[: limit - 1])
        rest = rest[limit - 1 :]
    return "\r\n".join(chunks)


def parse_property(line: str) -> Property | None:
    if ":" not in line:
        return None
    head, value = line.split(":", 1)
    segments = head.split(";")
    name_part, params = segments[0], segments[1:]

    group = None
    if "." in name_part:
        group, name_part = name_part.split(".", 1)

    match = _GROUP_RE.match(name_part)
    if not match:
        return None
    return Property(
        name=match.group("name").upper(),
        value=value,
        params=params,
        group=group,
    )


def parse(text: str) -> list[Card]:
    """Parse a vCard file into Card objects."""
    text = text.replace("\r\n", "\n")
    unfolded = unfold(text)

    cards: list[Card] = []
    current: list[Property] | None = None
    raw_lines: list[str] = []

    for line in unfolded.split("\n"):
        stripped = line.strip()
        if stripped.upper().startswith("BEGIN:VCARD"):
            current, raw_lines = [], [line]
            continue
        if stripped.upper().startswith("END:VCARD"):
            if current is not None:
                raw_lines.append(line)
                cards.append(Card(properties=current, raw="\r\n".join(raw_lines)))
            current = None
            continue
        if current is not None:
            raw_lines.append(line)
            prop = parse_property(line)
            if prop is not None:
                current.append(prop)
    return cards


def parse_file(path: str) -> list[Card]:
    with open(path, encoding="utf-8", errors="replace", newline="") as handle:
        return parse(handle.read())


def emit(cards: list[Card]) -> str:
    """Serialise cards back to vCard text with CRLF line endings."""
    out: list[str] = []
    for card in cards:
        lines = ["BEGIN:VCARD", "VERSION:3.0"]
        for prop in card.properties:
            if prop.name == "VERSION":
                continue
            head = prop.name
            if prop.group:
                head = f"{prop.group}.{head}"
            if prop.params:
                head += ";" + ";".join(prop.params)
            lines.append(fold(f"{head}:{prop.value}"))
        lines.append("END:VCARD")
        out.append("\r\n".join(lines))
    return "\r\n".join(out) + "\r\n"
