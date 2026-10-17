"""Command-line interface: `morpheus-toolkit analyze ...`."""
from __future__ import annotations

import argparse
import json
import sys
from typing import List

from .api import Morpheus
from .beta import to_beta
from .passage import (
    MIN_CONFIDENCE_DEFAULT,
    RefusedAlignment,
    align as align_passage,
    load_base_text,
)


def _read_tokens(args) -> List[str]:
    with open(args.path, encoding="utf-8") as handle:
        content = handle.read()
    if not args.morphgnt:
        from .tokenize import tokenize

        return tokenize(content)
    tokens = []
    index = args.token_field - 1
    for line in content.splitlines():
        fields = line.split()
        if len(fields) > index:
            tokens.append(fields[index])
    return tokens


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="morpheus-toolkit")
    sub = parser.add_subparsers(dest="command", required=True)

    analyze = sub.add_parser("analyze", help="analyze a UTF-8 Greek text or a columnar token file")
    analyze.add_argument("path")
    analyze.add_argument("--json", help="write JSONL results here")
    analyze.add_argument("--morphgnt", action="store_true", help="columnar input (e.g. MorphGNT/AF)")
    analyze.add_argument("--token-field", type=int, default=5, help="1-based token column in --morphgnt mode")
    analyze.add_argument("--sample", type=int, default=20)
    analyze.add_argument("--top", type=int, default=3, help="analyses to show per sampled token")
    analyze.add_argument("--language", default="greek", choices=["greek", "latin"])
    analyze.add_argument("--context", action="store_true", help="enable experimental contextual re-ranking")
    analyze.add_argument(
        "--homographs",
        action="store_true",
        help="re-rank ambiguous forms by context-conditional gold counts (Greek)",
    )
    numerals_group = analyze.add_mutually_exclusive_group()
    numerals_group.add_argument(
        "--numerals",
        action="store_true",
        help="give unanalyzed Greek letter-numeral tokens a synthetic analysis (papyri)",
    )
    numerals_group.add_argument(
        "--numerals-auto",
        action="store_true",
        help="as --numerals, but only when adaptive table selection picks the papyri table",
    )
    analyze.add_argument(
        "--unknown-as-proper",
        action="store_true",
        help="give unanalyzed tokens (proper names) a synthetic proper-noun analysis",
    )
    analyze.add_argument(
        "--ignore-accents",
        action="store_true",
        help="retry accented misses without accents/breathings (unaccented text)",
    )
    analyze.add_argument(
        "--no-learned",
        dest="learned",
        action="store_false",
        help="disable the learned re-ranker (on by default for Greek)",
    )
    analyze.add_argument(
        "--no-adaptive-tables",
        dest="adaptive_tables",
        action="store_false",
        help="disable automatic frequency-table selection (on by default for Greek)",
    )
    analyze.add_argument(
        "--no-recovery",
        dest="recovery",
        action="store_false",
        help="disable the recovery pre-pass for unanalyzed tokens (on by default for Greek)",
    )
    # Accepted no-ops kept for compatibility with older command lines.
    analyze.add_argument("--learned", dest="learned", action="store_true",
                         help=argparse.SUPPRESS)
    analyze.add_argument("--adaptive-tables", dest="adaptive_tables", action="store_true",
                         help=argparse.SUPPRESS)
    analyze.add_argument("--recovery", dest="recovery", action="store_true",
                         help=argparse.SUPPRESS)
    analyze.set_defaults(learned=True, adaptive_tables=True, recovery=True)
    analyze.add_argument(
        "--profile",
        help="rewrite output to a named lemma/POS convention, comma-combinable "
             "(morphgnt | lxx | base-lemmas)",
    )
    analyze.add_argument("--jobs", type=int, default=1,
                         help="parallel cruncher processes for large inputs (default 1)")

    align = sub.add_parser(
        "align",
        help="align a manuscript transcription to a known base text, then analyze it",
    )
    align.add_argument("path")
    align.add_argument(
        "--base-text",
        required=True,
        help="MorphGNT directory/file or a plain UTF-8 base text",
    )
    align.add_argument(
        "--base-format",
        choices=["auto", "morphgnt", "text"],
        default="auto",
        help="base-text format (default: auto-detect)",
    )
    align.add_argument(
        "--continua",
        action="store_true",
        help="transcript is scriptio continua (word boundaries come from the base)",
    )
    align.add_argument("--json", help="write JSONL results here (with alignment annotations)")
    align.add_argument("--variants", help="write the differences as a TSV here")
    align.add_argument(
        "--min-confidence",
        type=float,
        default=MIN_CONFIDENCE_DEFAULT,
        help=f"refuse to align below this confidence (default {MIN_CONFIDENCE_DEFAULT})",
    )
    align.add_argument("--k", type=int, default=8, help="k-gram length for passage identification")
    align.add_argument("--sample", type=int, default=10, help="non-equal records to show")
    align.add_argument(
        "--ignore-accents",
        action="store_true",
        help="retry accented misses without accents (unaccented base text)",
    )
    align.add_argument(
        "--no-analysis",
        action="store_true",
        help="alignment and variants only; do not run the analyzer",
    )
    align.add_argument(
        "--profile",
        help="rewrite output to a named lemma/POS convention "
             "(morphgnt | lxx | base-lemmas)",
    )
    align.add_argument("--jobs", type=int, default=1,
                       help="parallel cruncher processes for large inputs (default 1)")

    args = parser.parse_args(argv)
    profile = _validated_profile(parser, args.profile)
    if args.command == "align":
        return _run_align(args, profile)

    morpheus = Morpheus(
        use_context=args.context,
        unknown_as_proper=args.unknown_as_proper,
        ignore_accents=args.ignore_accents,
        use_homograph_context=args.homographs,
        numerals="auto" if args.numerals_auto else args.numerals,
        recovery=args.recovery,
        language=args.language,
        use_learned=args.learned,
        adaptive_tables=args.adaptive_tables,
        profile=profile,
        jobs=args.jobs,
    )
    tokens = _read_tokens(args)
    results = morpheus.analyze_tokens(tokens)

    analyzed = sum(1 for result in results if result.analyses)
    total = len(results)
    print(f"{total} tokens, {analyzed} analyzed ({100 * analyzed / max(total, 1):.1f}%), {total - analyzed} misses")

    for result in results:
        if not result.analyses:
            continue
        top = result.analyses[: args.top]
        rendered = "; ".join(
            f"{a.pos} {a.lemma}"
            + (f" G{a.strongs}" if a.strongs else "")
            + f" [{a.feature_string()}] ({a.confidence:.2f})"
            for a in top
        )
        print(f"  {result.token:<18} {result.beta:<18} {rendered}")
        args.sample -= 1
        if args.sample <= 0:
            break

    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            for result in results:
                handle.write(json.dumps(result.to_dict(), ensure_ascii=False) + "\n")
        print(f"\nWrote {args.json}")

    return 0


def _validated_profile(parser, value: str | None) -> str | None:
    if not value:
        return None
    from morpheus_toolkit.profiles import PROFILE_NAMES

    unknown = [
        part for part in (p.strip().lower() for p in value.split(","))
        if part and part not in PROFILE_NAMES
    ]
    if unknown:
        parser.error(
            f"unknown profile(s): {', '.join(unknown)} "
            f"(choose from {', '.join(PROFILE_NAMES)})"
        )
    return value


def _tsv(value) -> str:
    """Collapse whitespace so a value can never break the TSV layout."""
    return "" if value is None else " ".join(str(value).split())


def _align_record(match, analyses, confidence: float) -> dict:
    return {
        "token": match.token,
        "beta": to_beta(match.token) if match.token else None,
        "analyses": [analysis.to_dict() for analysis in analyses],
        "alignment": {
            "class": match.cls,
            "subclass": match.subclass,
            "aligned_to": match.base_ref,
            "base_text": match.base_text,
            "restored": match.restored or None,
            "passage_confidence": round(confidence, 4),
        },
    }


def _run_align(args, profile: str | None) -> int:
    try:
        base = load_base_text(args.base_text, args.base_format)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    with open(args.path, encoding="utf-8") as handle:
        transcript = handle.read()
    try:
        alignment = align_passage(
            base,
            transcript,
            mode="continua" if args.continua else "text",
            k=args.k,
            min_confidence=args.min_confidence,
        )
    except RefusedAlignment as exc:
        print(f"refused: {exc}", file=sys.stderr)
        print("no output written (lower --min-confidence to override)", file=sys.stderr)
        return 2

    span = (
        f"{alignment.start_ref}..{alignment.end_ref}"
        if alignment.start_ref is not None
        else "unmatched"
    )
    counts = alignment.counts()
    summary = ", ".join(
        f"{name} {counts[name]}" for name in counts
    )
    print(f"passage {span}  confidence {alignment.confidence:.3f}  ({len(alignment.tokens)} tokens)")
    print(f"classes: {summary}")
    for match in alignment.differences()[: args.sample]:
        token = match.token if match.token is not None else "(lacuna)"
        label = match.cls if not match.subclass else f"{match.cls}/{match.subclass}"
        print(f"  {match.base_ref or '-':<8} {token:<16} -> {match.restored:<16} {label}")

    if args.no_analysis:
        analyses_by_token = [[] for _ in alignment.tokens]
    else:
        analyzer = Morpheus(
            ignore_accents=args.ignore_accents,
            profile=profile,
            jobs=args.jobs,
        )
        forms = [match.restored or (match.token or "") for match in alignment.tokens]
        analyses_by_token = [result.analyses for result in analyzer.analyze_tokens(forms)]

    records = [
        _align_record(match, analyses, alignment.confidence)
        for match, analyses in zip(alignment.tokens, analyses_by_token)
    ]
    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            for record in records:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        print(f"wrote {args.json} ({len(records)} records)")
    if args.variants:
        with open(args.variants, "w", encoding="utf-8") as handle:
            handle.write("manuscript\tbase\tref\tclass\tsubclass\trestored\n")
            for match in alignment.differences():
                handle.write(
                    "\t".join(
                        [
                            _tsv(match.token),
                            _tsv(match.base_text),
                            _tsv(match.base_ref),
                            match.cls,
                            match.subclass or "",
                            _tsv(match.restored),
                        ]
                    )
                    + "\n"
                )
        print(f"wrote {args.variants} ({len(alignment.differences())} rows)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
