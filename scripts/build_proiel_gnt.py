#!/usr/bin/env python3
"""Build a PROIEL XML 2.1 source from MorphGNT rows.

This is the Phase-2 converter from docs/proiel-gnt-plan.md.  It writes
unannotated sentences (lemma/POS/morphology only); syntax and information
status are added later by the annotation workflow.

Examples::

    scripts/build_proiel_gnt.py --morphgnt-dir ~/Code/bibloi/data/morphgnt \
        --out tmp/proiel/sblgnt.xml

    scripts/build_proiel_gnt.py --morphgnt-dir ~/Code/bibloi/data/morphgnt \
        --pilot --out tmp/proiel/pilot.xml --conllu tmp/proiel/pilot.conllu
"""
from __future__ import annotations

import argparse
import os
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(REPO, "python"))

from morpheus_toolkit.proiel import (  # noqa: E402
    BOOKS,
    build_source,
    read_morphgnt_dir,
    segment_sentences,
    to_conllu,
)

PILOT_PASSAGES = "62:1,66:1,83:1,82:1,87:1,80:1"


def _parse_passages(value: str) -> set[tuple[str, int]]:
    passages: set[tuple[str, int]] = set()
    for item in value.split(","):
        item = item.strip()
        if not item:
            continue
        book, _, chapter = item.partition(":")
        if book not in BOOKS:
            raise SystemExit(f"unknown book code {book!r}; expected one of {sorted(BOOKS)}")
        if not chapter.isdigit():
            raise SystemExit(f"bad passage {item!r}; expected BOOK:CHAPTER")
        passages.add((book, int(chapter)))
    return passages


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--morphgnt-dir",
        default=os.environ.get("MORPHGNT_DIR"),
        help="directory of MorphGNT *-morphgnt.txt files (or MORPHGNT_DIR)",
    )
    parser.add_argument("--out", default="tmp/proiel/sblgnt.xml")
    parser.add_argument("--source-id", default="sblgnt")
    parser.add_argument("--title", default="The Greek New Testament (SBLGNT)")
    parser.add_argument("--status", default="unannotated", choices=["unannotated", "annotated", "reviewed"])
    parser.add_argument("--sentence-mode", default="punctuation", choices=["punctuation", "verse"])
    parser.add_argument("--books", help="comma-separated MorphGNT book codes, e.g. 62,66")
    parser.add_argument(
        "--passages",
        help="comma-separated BOOK:CHAPTER filters, e.g. 62:1,66:1",
    )
    parser.add_argument(
        "--pilot",
        action="store_true",
        help=f"use the pilot passages ({PILOT_PASSAGES})",
    )
    parser.add_argument("--conllu", help="optional CoNLL-U output path")
    parser.add_argument("--export-time", help="fixed export-time for reproducible releases")
    parser.add_argument("--source-date", help="fixed source date (YYYY-MM-DD)")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    if not args.morphgnt_dir:
        parser.error("--morphgnt-dir or MORPHGNT_DIR is required")
    if not os.path.isdir(args.morphgnt_dir):
        parser.error(f"not a directory: {args.morphgnt_dir}")

    books = set(args.books.split(",")) if args.books else None
    if args.passages and args.pilot:
        parser.error("use --passages or --pilot, not both")
    passages = _parse_passages(args.passages or (PILOT_PASSAGES if args.pilot else ""))

    tokens = list(read_morphgnt_dir(args.morphgnt_dir))
    if books:
        tokens = [token for token in tokens if token.book.code in books]
    if passages:
        tokens = [token for token in tokens if (token.book.code, token.chapter) in passages]
    if not tokens:
        parser.error("no tokens matched the filters")

    sentences = segment_sentences(tokens, mode=args.sentence_mode)
    counts = build_source(
        sentences,
        args.out,
        source_id=args.source_id,
        title=args.title,
        status=args.status,
        export_time=args.export_time,
        source_date=args.source_date,
    )
    if args.conllu:
        with open(args.conllu, "w", encoding="utf-8") as handle:
            handle.write(to_conllu(sentences))

    if not args.quiet:
        print(
            f"{args.out}: {counts['divs']} divs, {counts['sentences']} sentences, "
            f"{counts['tokens']} tokens (mode={args.sentence_mode}, status={args.status})"
        )
        if args.conllu:
            print(f"{args.conllu}: CoNLL-U written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
