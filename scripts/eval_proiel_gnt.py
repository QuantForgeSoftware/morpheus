#!/usr/bin/env python3
"""Compare our PROIEL XML to the external PROIEL Greek NT (evaluation only).

PROIEL data is CC BY-NC-SA 4.0.  This script reads it from a local path (keep it
under ``tmp/``) and writes aggregate metrics only.  Do not commit PROIEL data or
derived tables.

Example::

    scripts/eval_proiel_gnt.py \
        --ours tmp/proiel/sblgnt.xml \
        --proiel tmp/syntacticus/greek-nt.xml \
        --json tmp/proiel/eval.json
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from typing import Dict, Iterable, List, Tuple

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(REPO, "python"))


def normalise(value: str) -> str:
    value = unicodedata.normalize("NFC", value or "").lower()
    return re.sub(r"[^\w\u0370-\u03ff\u1f00-\u1fff]", "", value)


def read_proiel(path: str) -> Dict[Tuple[str, int, int], List[Tuple[str, str, str]]]:
    """Return (citation-book, chapter, verse) -> [(norm_form, POS, morph)]."""
    root = ET.parse(path).getroot()
    rows: Dict[Tuple[str, int, int], List[Tuple[str, str, str]]] = collections.defaultdict(list)
    for token in root.findall(".//token"):
        form = token.get("form")
        if not form:
            continue
        citation = token.get("citation-part") or ""
        match = re.match(r"([A-Z0-9]+)\s+(\d+)\.(\d+)", citation)
        if not match:
            continue
        key = (match.group(1), int(match.group(2)), int(match.group(3)))
        rows[key].append((normalise(form), token.get("part-of-speech") or "", token.get("morphology") or ""))
    return rows


def read_ours(path: str) -> Dict[Tuple[str, int, int], List[Tuple[str, str, str]]]:
    """Same shape as read_proiel for our own PROIEL XML."""
    return read_proiel(path)


def compare(
    ours: Dict[Tuple[str, int, int], List[Tuple[str, str, str]]],
    proiel: Dict[Tuple[str, int, int], List[Tuple[str, str, str]]],
) -> dict:
    shared_verses = set(ours) & set(proiel)
    ours_only = set(ours) - set(proiel)
    proiel_only = set(proiel) - set(ours)

    pos_total = pos_match = morph_total = morph_match = 0
    form_total = form_match = 0
    pos_conf: collections.Counter = collections.Counter()
    morph_conf: collections.Counter = collections.Counter()

    for key in shared_verses:
        left = collections.defaultdict(list)
        right = collections.defaultdict(list)
        for row in ours[key]:
            left[row[0]].append(row)
        for row in proiel[key]:
            right[row[0]].append(row)
        for form in set(left) & set(right):
            for our_row, proiel_row in zip(left[form], right[form]):
                _, our_pos, our_morph = our_row
                _, pro_pos, pro_morph = proiel_row
                form_total += 1
                form_match += 1
                pos_total += 1
                morph_total += 1
                if our_pos == pro_pos:
                    pos_match += 1
                else:
                    pos_conf[(our_pos, pro_pos)] += 1
                if our_morph == pro_morph:
                    morph_match += 1
                else:
                    morph_conf[(our_morph, pro_morph)] += 1

    return {
        "verses_ours": len(ours),
        "verses_proiel": len(proiel),
        "verses_shared": len(shared_verses),
        "verses_ours_only": len(ours_only),
        "verses_proiel_only": len(proiel_only),
        "ours_tokens_only_verses": sum(len(ours[key]) for key in ours_only),
        "proiel_tokens_only_verses": sum(len(proiel[key]) for key in proiel_only),
        "ours_tokens": sum(len(rows) for rows in ours.values()),
        "proiel_tokens": sum(len(rows) for rows in proiel.values()),
        "exact_form_matches": form_match,
        "exact_form_coverage": form_match / max(sum(len(rows) for rows in ours.values()), 1),
        "pos_matches": pos_match,
        "pos_total": pos_total,
        "pos_accuracy": pos_match / max(pos_total, 1),
        "morph_matches": morph_match,
        "morph_total": morph_total,
        "morph_accuracy": morph_match / max(morph_total, 1),
        "top_pos_confusions": [
            {"ours": ours_tag, "proiel": proiel_tag, "count": count}
            for (ours_tag, proiel_tag), count in pos_conf.most_common(15)
        ],
        "top_morph_confusions": [
            {"ours": ours_tag, "proiel": proiel_tag, "count": count}
            for (ours_tag, proiel_tag), count in morph_conf.most_common(15)
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ours", required=True, help="our PROIEL XML")
    parser.add_argument("--proiel", required=True, help="PROIEL greek-nt.xml (tmp only)")
    parser.add_argument("--json", help="write the aggregate result here")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    ours = read_ours(args.ours)
    proiel = read_proiel(args.proiel)
    result = compare(ours, proiel)
    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)) or ".", exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2)
    if not args.quiet:
        print(f"verses: ours={result['verses_ours']} proiel={result['verses_proiel']} "
              f"shared={result['verses_shared']} ours-only={result['verses_ours_only']} "
              f"proiel-only={result['verses_proiel_only']}")
        print(f"tokens: ours={result['ours_tokens']} proiel={result['proiel_tokens']} "
              f"exact-form matches={result['exact_form_matches']} "
              f"({result['exact_form_coverage']:.1%})")
        print(f"POS exact: {result['pos_matches']}/{result['pos_total']} "
              f"({result['pos_accuracy']:.1%})")
        print(f"morphology exact: {result['morph_matches']}/{result['morph_total']} "
              f"({result['morph_accuracy']:.1%})")
        print("top POS confusions:")
        for row in result["top_pos_confusions"]:
            print(f"  {row['count']:6d}  {row['ours']} -> {row['proiel']}")
        print("top morphology confusions:")
        for row in result["top_morph_confusions"]:
            print(f"  {row['count']:6d}  {row['ours']} -> {row['proiel']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
