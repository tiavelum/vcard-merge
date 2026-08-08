# vcard-merge

![tests](https://github.com/tiavelum/vcard-merge/actions/workflows/test.yml/badge.svg)

Merge and deduplicate vCard address books without losing data.

Built while consolidating a real address book that had drifted across iCloud
and Google for years: 1,862 cards, many of them the same person two or three
times over. The result was 1,246 people with no phone number or email address
lost. The design notes below are the things that turned out to matter.

## Install

```bash
git clone https://github.com/<you>/vcard-merge.git
cd vcard-merge
pip install -e .
```

## Use

```bash
# Merge two exports into one file
vcard-merge icloud.vcf google.vcf -o merged.vcf

# See what would happen without writing anything
vcard-merge icloud.vcf google.vcf -o merged.vcf --dry-run

# French numbers rather than Swiss
vcard-merge contacts.vcf -o merged.vcf --region 33

# Never merge on a shared phone number, however similar the names
vcard-merge contacts.vcf -o merged.vcf --no-phone-merge
```

Typical output:

```
icloud.vcf: 652 cards
google.vcf: 1210 cards

Integrity check: OK
  cards   1862 -> 1246
  phones  1136 unique in, 1136 out   (lost 0)
  emails  592 unique in, 592 out   (lost 0)
  photos  80 preserved
  4 number(s) left as-is for review:
      ...
```

If the merge would lose a phone number or an email address, the tool prints
what went missing and exits non-zero without writing the file.

## As a library

```python
from vcard_merge import parse_file, cluster, combine, check, emit

cards  = parse_file("contacts.vcf")
people = cluster(cards, region="41")
merged = [combine(person) for person in people]

report = check(cards, merged)
print(report.summary())

if report.ok:
    open("merged.vcf", "w", newline="").write(emit(merged))
```

## Design notes

### A shared phone number does not prove two cards are one person

This is the mistake that costs you data. Families share a landline. Merge on
the number alone and three siblings collapse into a single contact, with two
names gone for good.

Here a shared number is evidence, not proof: it merges two cards only when the
names also agree. Email addresses and full names are personal enough to merge
on directly.

The opposite error still happens — someone who changed surname stays as two
cards. That is a minute of manual work, where a wrongly merged family is
unrecoverable. The bias is deliberate.

### Normalisation never rewrites a digit

Phone numbers are converted to E.164 by replacing a prefix and nothing else.
`0041 78 …`, `078 …` and `+41 78 …` all become `+4178…`, and an 078 number is
never going to come out as 079.

`verify_no_digit_changed()` checks this across an entire address book, so the
guarantee is testable rather than a promise in a README.

Anything the parser cannot classify with confidence is left exactly as it was
and reported for review. A wrong guess is worse than an unanswered question:
`0491543835` is a Swiss mobile or a Marseille landline depending on the
region, and the tool would rather ask than corrupt the number.

### Real exports break naive parsers

Two details, both present in exports from Apple Contacts and Google Contacts:

- **Line folding.** Long values wrap onto continuation lines beginning with a
  space. Reading line-by-line gives you a truncated value.
- **Grouped properties.** Apple writes `item1.TEL:` rather than `TEL:`. Code
  matching `startswith("TEL")` silently misses them, and contacts appear to
  have no phone number at all. This was a real bug during development: 16
  contacts looked empty when they were not.

### Longest name is not best name

Exports accumulate names like `Andy Fitze Fitze Svalbard`. A longest-wins rule
picks exactly the wrong variant, so candidates with a repeated word are
rejected before length is considered.

Name particles stay with the surname: `Bart de Wilde` becomes
`N:de Wilde;Bart`, not `N:Wilde;Bart de`.

## Privacy

**Never commit an address book.** `.gitignore` blocks `*.vcf` from the first
commit, with an exception for the synthetic fixture in `tests/fixtures/`.
Contacts are other people's personal data, and public repositories get
scraped. Every test fixture here is invented.

## Development

```bash
pip install -e ".[dev]"
pytest
```

## What this doesn't do

- No fuzzy matching beyond name similarity — no address or nickname matching
- No CardDAV or direct iCloud/Google API access; it works on exported files
- No interactive review UI; ambiguous cases are reported for you to handle
- Region support covers common European numbering plans, not the whole world

## Licence

MIT
