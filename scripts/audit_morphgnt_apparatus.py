#!/usr/bin/env python3
"""Find independently documented editorial alternatives to aligned MorphGNT spans."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import unicodedata
import xml.etree.ElementTree as ET

from convert_morphgnt import crasis_analysis, greek_key

BOOKS = (
    "Matt", "Mark", "Luke", "John", "Acts", "Rom", "1Cor", "2Cor", "Gal",
    "Eph", "Phil", "Col", "1Thess", "2Thess", "1Tim", "2Tim", "Titus",
    "Phlm", "Heb", "Jas", "1Pet", "2Pet", "1John", "2John", "3John", "Jude", "Rev",
)
REFERENCE = re.compile(r"(\d+):(\d+)$")
GREEK = re.compile(r"[Ά-ώἀ-ῼ][Ά-ώἀ-ῼ\u0300-\u036f’ʼ']*")
EDITIONS = {"WH", "Treg", "NIV", "RP", "NA28", "TH"}
ATTRIBUTION = (
    "The Greek New Testament: SBL Edition, edited by Michael W. Holmes. "
    "Copyright 2010 Society of Biblical Literature and Logos Bible Software. "
    "CC BY 4.0. https://github.com/Faithlife/SBLGNT"
)


def reference(book, value):
    match = REFERENCE.search(value or "")
    if match:
        chapter, verse = map(int, match.groups())
        return f"{book:02}{chapter:02}{verse:02}"
    return None


def word_key(word):
    return greek_key(word.replace("'", "’").replace("ʼ", "’"))


def same_letters(words):
    text = unicodedata.normalize("NFD", "".join(words).casefold())
    return "".join(c for c in text if c.isalpha())


def book_words(book, path):
    verses = defaultdict(list)
    current = None
    for node in ET.parse(path).getroot().iter():
        if node.tag == "verse-number":
            current = reference(book, node.get("id"))
        elif node.tag == "w" and current and node.text:
            verses[current].append(word_key(node.text))
    return verses


def book_notes(book, path):
    current = None
    for node in ET.parse(path).getroot():
        if node.tag == "verse":
            current = reference(book, node.text)
        elif node.tag == "note" and current:
            yield current, "".join(node.itertext())


def classify(aligned_rows, apparatus_words):
    source_words = [word_key(row["source"]["word"]) for row in aligned_rows]
    variant_words = [word_key(w) for w in apparatus_words]
    if variant_words == source_words:
        return None
    if same_letters(source_words) == same_letters(variant_words):
        return "reaccentuation_or_breathing" if len(variant_words) == len(source_words) else "word_division"
    if len(aligned_rows) == 1:
        row = aligned_rows[0]["source"]
        components, _ = crasis_analysis(greek_key(row["lemma"]), greek_key(row["word"]),
                                       row["parsing"][4], row["parsing"][5])
        if components and [word_key(w) for w in components] == variant_words:
            return "written_crasis_or_expansion"
    if len(aligned_rows) > 1 and len(variant_words) == 1:
        # The two side-by-side words independently determine the likely
        # lexical input for the prescribed contractive forms.
        lemma = "κἀκεῖνος" if source_words[-1].startswith(("ἐκεῖ", "ἐκεί")) else variant_words[0]
        components, _ = crasis_analysis(lemma, variant_words[0], "-", "-")
        if components and [word_key(w) for w in components] == source_words:
            return "written_crasis_or_expansion"
    return None


def propose_variants(book, name, edition, rows, counts):
    text = book_words(book, edition / "data" / "sblgnt" / "xml" / f"{name}.xml")
    notes = book_notes(book, edition / "data" / "sblgntapp" / "xml" / f"{name}.xml")
    for ref, passage in rows.items():
        tokens = [word_key(r["source"]["word"]) for r in passage]
        if tokens == text.get(ref):
            counts["whole_verse_tokens_aligned"] += len(tokens)
    for ref, note in notes:
        counts["apparatus_notes_seen"] += 1
        passage = rows.get(ref, [])
        tokens = [word_key(r["source"]["word"]) for r in passage]
        if not tokens or tokens != text.get(ref):
            continue
        left, separator, right = note.partition("]")
        if not separator or "…" in left:
            continue
        head = [word_key(w) for w in GREEK.findall(left)]
        if not head:
            continue
        locations = [i for i in range(len(tokens) - len(head) + 1) if tokens[i:i + len(head)] == head]
        if len(locations) != 1:
            continue
        counts["unique_aligned_lemma_notes"] += 1
        start = locations[0]
        selected = passage[start:start + len(head)]
        for branch in right.split(";"):
            branch = branch.strip()
            if not branch or branch.startswith(("+", "–", "−", "-")) or "…" in branch:
                continue
            variant = GREEK.findall(branch)
            if not variant or not (kind := classify(selected, variant)):
                continue
            counts[kind] += 1
            yield {
                "token_ids": [r["id"] for r in selected],
                "source_words": [r["source"]["word"] for r in selected],
                "editorial_alternative": variant,
                "kind": kind,
                "edition_witnesses": [s for s in branch.split() if s in EDITIONS],
                "review_only": True,
            }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("annotations", type=Path)
    parser.add_argument("edition", type=Path, help="official SBLGNT repository with text and apparatus XML")
    parser.add_argument("review_jsonl", type=Path)
    args = parser.parse_args()
    rows = defaultdict(lambda: defaultdict(list))
    with args.annotations.open(encoding="utf-8") as source:
        for line in source:
            row = json.loads(line)
            ref = row["source"]["reference"]
            rows[int(ref[:2])][ref].append(row)
    counts = Counter()
    with args.review_jsonl.open("x", encoding="utf-8") as target:
        for book, name in enumerate(BOOKS, 1):
            for item in propose_variants(book, name, args.edition, rows[book], counts):
                item["provenance"] = ATTRIBUTION
                target.write(json.dumps(item, ensure_ascii=False) + "\n")
    print(json.dumps({"attribution": ATTRIBUTION, "counts": dict(counts)}, indent=2))


if __name__ == "__main__":
    main()
