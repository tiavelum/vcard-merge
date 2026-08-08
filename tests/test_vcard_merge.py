"""Tests for vcard_merge.

Every fixture here is synthetic. Real address books must never be committed.
"""

from pathlib import Path

import pytest

from vcard_merge import (
    check,
    cluster,
    combine,
    emit,
    is_mobile,
    match_key,
    names_compatible,
    normalise,
    parse,
    parse_file,
    verify_no_digit_changed,
)
from vcard_merge.merge import structured_name

FIXTURE = Path(__file__).parent / "fixtures" / "synthetic.vcf"


# --------------------------------------------------------------- parser

def test_parses_all_cards():
    assert len(parse_file(FIXTURE)) == 6


def test_reads_grouped_properties():
    """item1.TEL must be found as TEL.

    This was a real bug: contacts appeared to have no phone number at all
    because their number was written in grouped form.
    """
    cards = parse_file(FIXTURE)
    anna_grouped = next(c for c in cards if c.display_name == "Anna Muster"
                        and c.get("BDAY"))
    assert anna_grouped.values("TEL") == ["+41791234567"]


def test_unfolds_long_lines():
    cards = parse_file(FIXTURE)
    bart = next(c for c in cards if c.display_name == "Bart de Wilde")
    assert "folding logic in the parser" in bart.first("NOTE")


def test_round_trip_preserves_values():
    cards = parse_file(FIXTURE)
    reparsed = parse(emit(cards))
    assert len(reparsed) == len(cards)
    assert [c.display_name for c in reparsed] == [c.display_name for c in cards]


def test_long_line_survives_fold_and_unfold():
    cards = parse_file(FIXTURE)
    note = next(c for c in cards if c.display_name == "Bart de Wilde").first("NOTE")
    reparsed = parse(emit(cards))
    assert next(c for c in reparsed if c.display_name == "Bart de Wilde").first("NOTE") == note


def test_display_name_falls_back_to_structured_name():
    card = parse("BEGIN:VCARD\nVERSION:3.0\nN:Meier;Anna;;;\nEND:VCARD\n")[0]
    assert card.display_name == "Anna Meier"


# --------------------------------------------------------------- phones

@pytest.mark.parametrize("raw,expected", [
    ("079 123 45 67", "+41791234567"),
    ("0041 79 123 45 67", "+41791234567"),
    ("+41 79 123 45 67", "+41791234567"),
    ("791234567", "+41791234567"),
    ("41791234567", "+41791234567"),
    ("00 44 7577 182848", "+447577182848"),
])
def test_normalises_to_e164(raw, expected):
    assert normalise(raw).normalised == expected


@pytest.mark.parametrize("raw", ["078 660 47 31", "076 123 45 67", "079 304 44 31"])
def test_mobile_prefix_is_never_rewritten(raw):
    """078 must stay 078. This is the guarantee people actually care about."""
    result = normalise(raw)
    assert result.normalised[3:5] == raw.replace(" ", "")[1:3]
    assert verify_no_digit_changed(raw, result.normalised)


def test_unclassifiable_number_is_left_alone():
    result = normalise("681 29 23 11")
    assert result.needs_review
    assert result.normalised == "681 29 23 11"


def test_short_code_survives():
    assert normalise("1414").normalised == "1414"


def test_region_changes_interpretation():
    """The same digits are Swiss or French depending on the region given."""
    assert normalise("0491543835", "41").normalised == "+41491543835"
    assert normalise("0491543835", "33").normalised == "+33491543835"


def test_plus_minus_typo_is_repaired():
    assert normalise("\u00b1447577182848").normalised == "+447577182848"


def test_is_mobile():
    assert is_mobile("+41791234567")
    assert not is_mobile("+41445556677")


def test_match_key_ignores_formatting():
    assert match_key("+41 79 123 45 67") == match_key("079 123 45 67")


# --------------------------------------------------------------- merging

def test_same_person_across_two_cards_is_merged():
    people = cluster(parse_file(FIXTURE))
    anna = [p for p in people if "Anna Muster" in p.names]
    assert len(anna) == 1
    assert len(anna[0].cards) == 2


def test_family_sharing_a_landline_stays_separate():
    """The central safeguard.

    Bruno, Clara and Dora Beispiel share one landline. Merging on the number
    alone would collapse them into one contact and lose two people.
    """
    people = cluster(parse_file(FIXTURE))
    names = {n for p in people for n in p.names if n.endswith("Beispiel")}
    assert names == {"Bruno Beispiel", "Clara Beispiel", "Dora Beispiel"}


def test_no_phone_merge_flag_is_honoured():
    people = cluster(parse_file(FIXTURE), merge_on_shared_phone=False)
    assert all(len(p.cards) <= 2 for p in people)


def test_merge_keeps_fields_from_both_sources():
    """One card has the email, the other the birthday. Both must survive."""
    people = cluster(parse_file(FIXTURE))
    anna = combine(next(p for p in people if "Anna Muster" in p.names))
    assert anna.values("EMAIL") == ["anna@example.com"]
    assert anna.values("BDAY") == ["1980-01-15"]
    assert anna.values("TEL") == ["+41791234567"]


def test_names_compatible():
    assert names_compatible("Anna Muster", "Muster Anna")
    assert names_compatible("Abby Collins", "AbbyCollins")
    assert not names_compatible("Bruno Beispiel", "Clara Beispiel")


def test_repeated_word_in_name_is_rejected():
    cards = parse(
        "BEGIN:VCARD\nVERSION:3.0\nFN:Andy Fitze Svalbard\nTEL:+41791111111\nEND:VCARD\n"
        "BEGIN:VCARD\nVERSION:3.0\nFN:Andy Fitze Fitze Svalbard\nTEL:+41791111111\nEND:VCARD\n"
    )
    merged = combine(cluster(cards)[0])
    assert merged.first("FN") == "Andy Fitze Svalbard"


def test_structured_name_keeps_particles_with_surname():
    assert structured_name("Bart de Wilde") == "de Wilde;Bart;;;"
    assert structured_name("Anna Muster") == "Muster;Anna;;;"
    assert structured_name("Andro") == ";Andro;;;"


# --------------------------------------------------------------- verification

def test_verification_reports_no_loss():
    cards = parse_file(FIXTURE)
    merged = [combine(p) for p in cluster(cards)]
    report = check(cards, merged)
    assert report.ok
    assert report.lost_phones == []
    assert report.lost_emails == []
    assert report.digit_changes == []


def test_verification_detects_loss():
    cards = parse_file(FIXTURE)
    report = check(cards, [])
    assert not report.ok
    assert report.lost_phones


def test_verify_no_digit_changed_catches_a_real_change():
    assert verify_no_digit_changed("079 123 45 67", "+41791234567")
    assert not verify_no_digit_changed("079 123 45 67", "+41781234567")
