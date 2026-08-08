"""Command line interface."""

from __future__ import annotations

import argparse
import sys

from .merge import cluster, combine
from .parser import emit, parse_file
from .verify import check


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vcard-merge",
        description="Merge vCard files, combining duplicates without losing fields.",
    )
    parser.add_argument("inputs", nargs="+", help="one or more .vcf files")
    parser.add_argument("-o", "--output", required=True, help="merged .vcf to write")
    parser.add_argument("-r", "--region", default="41",
                        help="default country code for bare national numbers "
                             "(41=CH, 33=FR, 49=DE). Default: 41")
    parser.add_argument("--no-phone-merge", action="store_true",
                        help="never merge on a shared phone number, even when "
                             "names agree. Safest for address books with many "
                             "shared landlines.")
    parser.add_argument("--dry-run", action="store_true",
                        help="report what would happen, write nothing")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    cards = []
    for path in args.inputs:
        found = parse_file(path)
        print(f"{path}: {len(found)} cards")
        cards.extend(found)

    people = cluster(cards, region=args.region,
                     merge_on_shared_phone=not args.no_phone_merge)
    merged = [combine(person, region=args.region) for person in people]

    report = check(cards, merged, region=args.region)
    print()
    print(report.summary())

    if not report.ok:
        print("\nRefusing to write: the merge would lose data.", file=sys.stderr)
        return 1

    if args.dry_run:
        print("\nDry run, nothing written.")
        return 0

    with open(args.output, "w", encoding="utf-8", newline="") as handle:
        handle.write(emit(merged))
    print(f"\nWrote {len(merged)} cards to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
