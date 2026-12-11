#!/usr/bin/env python3
"""Audit MorphGNT inflection against Morpheus candidates without changing either."""
from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from itertools import product
import json
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "python"))

from morpheus_toolkit.api import Morpheus  # noqa: E402
from morpheus_toolkit.beta import normalize_lemma  # noqa: E402
from morpheus_toolkit.morphgnt import CASE, GENDER, MOOD, NUMBER, PERSON, TENSE  # noqa: E402


FINITE_MOODS = {"I", "D", "S", "O"}
NOMINAL_POS = {"N-", "A-", "RA", "RD", "RP", "RR", "RI"}
NOMINAL_MORPHEUS_POS = {p.rstrip("-") for p in NOMINAL_POS}
SCOPE_POS = {
    "finite": {"V"},
    "nonfinite": {"V"},
    "nominal": NOMINAL_MORPHEUS_POS,
}
FEATURE_SLOTS = (
    ("person", PERSON), ("tense", TENSE), ("voice", {}),
    ("mood", MOOD), ("case", CASE), ("number", NUMBER),
    ("gender", GENDER),
)
SCOPES = {
    "finite": {"finite": (0, 1, 3, 5)},
    "nonfinite": {"infinitive": (1, 3), "participle": (1, 3, 4, 5, 6)},
    "nominal": {"declension": (4, 5, 6), "genderless_pronoun": (4, 5)},
}


def selected_fields(scope, pos, parse):
    if scope == "finite" and pos == "V-" and parse[3] in FINITE_MOODS:
        return "finite"
    if scope == "nonfinite" and pos == "V-":
        return {"P": "participle", "N": "infinitive"}.get(parse[3])
    if scope == "nominal" and pos in NOMINAL_POS and "-" not in (parse[4], parse[5]):
        if parse[6] != "-":
            return "declension"
        if pos == "RP":
            return "genderless_pronoun"
    return None


def load_tokens(source, scope):
    tokens = []
    verse_ordinals = Counter()
    for path in sorted(source.glob("*-morphgnt.txt")):
        with path.open(encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                cells = line.split()
                if len(cells) != 7 or len(cells[2]) != 8:
                    raise ValueError(f"{path}:{line_number}: invalid MorphGNT row")
                ref, pos, parse, _, word, _, lemma = cells
                verse_ordinals[ref] += 1
                if group := selected_fields(scope, pos, parse):
                    slots = SCOPES[scope][group]
                    inflection = "".join(parse[i] for i in slots)
                    tokens.append((f"{ref}.{verse_ordinals[ref]}", word, lemma, group, inflection))
    return tokens


def morpheus_candidates(analyzer, words, scope):
    results = {}
    for start in range(0, len(words), 2000):
        for token in analyzer.analyze_tokens(words[start:start + 2000]):
            inflections = {group: defaultdict(set) for group in SCOPES[scope]}
            found_category = False
            for a in token.analyses:
                if a.pos not in SCOPE_POS[scope] or a.proposed:
                    continue
                found_category = True
                for group, slots in SCOPES[scope].items():
                    if group == "genderless_pronoun" and a.pos != "RP":
                        continue
                    codes = []
                    for i in slots:
                        feature, table = FEATURE_SLOTS[i]
                        codes.append(tuple(table[v] for v in a.features.get(feature, ()) if v in table))
                    combinations = {"".join(values) for values in product(*codes)}
                    if group == "finite":
                        combinations = {value for value in combinations if value[2] in FINITE_MOODS}
                    elif group == "infinitive":
                        combinations = {value for value in combinations if value[1] == "N"}
                    elif group == "participle":
                        combinations = {value for value in combinations if value[1] == "P"}
                    inflections[group][normalize_lemma(a.lemma)].update(combinations)
            results[token.token] = found_category, inflections
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="directory containing *-morphgnt.txt")
    parser.add_argument("--scope", choices=tuple(SCOPES), default="finite")
    parser.add_argument("--morpheus-dir", type=Path, default=REPO, help="directory with bin/cruncher and stemlib")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--review-tsv", type=Path, help="new file for tokens without an exact same-lemma match")
    args = parser.parse_args()
    try:
        tokens = load_tokens(args.source, args.scope)
        if not tokens:
            parser.error(f"no {args.scope} tokens found")
        analyzer = Morpheus(morpheus_dir=str(args.morpheus_dir), recovery=False,
                            use_learned=False, adaptive_tables=False, jobs=args.jobs)
        by_word = morpheus_candidates(analyzer, sorted({word for _, word, *_ in tokens}), args.scope)
        totals = Counter()
        alternate_lemma_counts = Counter()
        group_counts = defaultdict(Counter)
        review = []
        for token, word, lemma, group, source in tokens:
            found, all_inflections = by_word[word]
            inflections = all_inflections[group]
            key = normalize_lemma(lemma)
            if not found:
                status = "no_nominal_analysis" if args.scope == "nominal" else "no_verbal_analysis"
            elif key not in inflections:
                status = "no_same_lemma"
            elif source in inflections[key]:
                status = "supports_source_inflection"
            else:
                status = "same_lemma_without_source_inflection"
            totals[status] += 1
            group_counts[group][status] += 1
            if status != "supports_source_inflection":
                alternatives = sorted(k for k, candidates in inflections.items() if k != key and source in candidates)
                if alternatives:
                    alternate_lemma_counts[status] += 1
                if args.review_tsv:
                    review.append((token, word, lemma, source, status, ",".join(sorted(inflections.get(key, ()))),
                                   ",".join(alternatives), group))
        if args.review_tsv:
            with args.review_tsv.open("x", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream, delimiter="\t")
                reading = "source_person_tense_mood_number" if args.scope == "finite" else "source_inflection"
                writer.writerow(("token", "word", "lemma", reading,
                                 "review_reason", "same_lemma_candidates", "other_lemmas_with_source_inflection",
                                 "feature_group"))
                writer.writerows(review)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps({f"{args.scope}_tokens": len(tokens), "counts": dict(totals),
                      "counts_by_feature_group": dict(group_counts),
                      "with_shape_match_under_other_lemma": dict(alternate_lemma_counts)}, indent=2))


if __name__ == "__main__":
    main()
