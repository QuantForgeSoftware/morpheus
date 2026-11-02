#!/usr/bin/env python3
"""Build or verify an immutable, deterministic MorphGNT mapping review bundle.

These transparent rules identify review candidates, never predicted errors or
confidence. The existing repository POS/morphology mapper is used; its rule
origins still require audit. This queue run does not read evaluation corpora.
Read the entire supplied source directory before filtering for canonical IDs.
A bundle contains queue.jsonl and manifest.json; manifest publication marks a
complete bundle. Existing bundles must match exactly and are never overwritten.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "python"))
from morpheus_toolkit import proiel, proiel_input  # noqa: E402

RULE_VERSION = "morphgnt-review-candidates-v1"
SOURCE_POS = {"N-", "A-", "V-", "P-", "D-", "C-", "X-", "I-", "RA", "RD", "RI", "RP", "RR"}
PARSE_INVENTORIES = [
    ("person", set("-123")), ("tense", set("-PIFAXY")),
    ("voice", set("-AMP")), ("mood", set("-IDSONP")),
    ("case", set("-NGDAV")), ("number", set("-SPD")),
    ("gender", set("-MFN")), ("degree", set("-CS")),
]
REASONS = {
    "conjunction_category": "Source C- does not settle conjunction/subjunction/adverb usage.",
    "article_function": "An article may need a contextual pronominal/function analysis.",
    "pronoun_subtype": "Pronoun subtype and interpretation require contextual review.",
    "noun_name_category": "Source N- does not distinguish common and proper nouns.",
    "proper_name_heuristic": "Mapped proper-noun status uses lemma capitalization.",
    "adjective_category": "Adjective/pronominal/numeral/substantival distinctions may need context.",
    "adverb_category": "Plain/relative/interrogative adverb distinctions may need context.",
    "particle_category": "Source particle has no direct target particle category.",
    "unknown_source_pos": "Source POS is outside the mapper's declared input inventory.",
    "unassigned_mapped_pos": "Mapped POS remains X-; no automatic correction is proposed.",
    "inferred_person": "Target person is supplied despite missing source person.",
    "inferred_gender": "Target gender is supplied despite missing source gender.",
    "combined_article_gender": "Target article gender combines source masculine/neuter.",
    "inferred_positive_degree": "Target positive adjective degree fills a source dash.",
    "underspecified_morphology": "An inflecting-category candidate has an all-dash source parse.",
    **{f"unknown_parse_{name}": f"Source {name} character is outside the mapper's declared inventory."
       for name, _ in PARSE_INVENTORIES},
}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json(value, *, indent=None) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=indent,
                       separators=None if indent else (",", ":")) + "\n").encode("utf-8")


def _files(directory: Path) -> list[Path]:
    """Compatibility wrapper for shared strict discovery."""
    return proiel_input.discover_files(directory)


def _strict_source(directory: Path) -> tuple[list, list, list]:
    """Compatibility wrapper retaining the original tokens/origins/inventory API."""
    return proiel_input.strict_source(directory)


def _reasons(token, pos: str, morph: str) -> list[str]:
    reasons = []
    categories = {"C-": "conjunction_category", "RA": "article_function",
                  "N-": "noun_name_category", "A-": "adjective_category",
                  "D-": "adverb_category", "X-": "particle_category"}
    if token.pos in categories:
        reasons.append(categories[token.pos])
    elif token.pos.startswith("R"):
        reasons.append("pronoun_subtype")
    if token.pos not in SOURCE_POS:
        reasons.append("unknown_source_pos")
    if pos == "X-":
        reasons.append("unassigned_mapped_pos")
    if token.pos == "N-" and pos == "Ne":
        reasons.append("proper_name_heuristic")
    for character, (name, allowed) in zip(token.parse, PARSE_INVENTORIES):
        if character not in allowed:
            reasons.append(f"unknown_parse_{name}")
    if token.parse[0] == "-" and morph[0] != "-":
        reasons.append("inferred_person")
    if token.parse[6] == "-" and morph[5] != "-":
        reasons.append("inferred_gender")
    if pos == "S-" and morph[5] == "o":
        reasons.append("combined_article_gender")
    if token.parse[7] == "-" and morph[7] == "p":
        reasons.append("inferred_positive_degree")
    if token.parse == "--------" and (token.pos in {"N-", "A-", "V-"} or token.pos.startswith("R")):
        reasons.append("underspecified_morphology")
    return sorted(set(reasons))


def _filters(books, passages):
    books = sorted(set(books or []))
    passages = sorted(set(tuple(item) for item in (passages or [])))
    if any(book not in proiel.BOOKS for book in books):
        raise ValueError("unknown book filter")
    if any(len(item) != 2 or item[0] not in proiel.BOOKS or type(item[1]) is not int or item[1] < 1
           for item in passages):
        raise ValueError("passage filters require known book and positive integer chapter")
    return books, passages


def _bundle(directory: Path, *, source_id: str, books=None, passages=None) -> dict[str, bytes]:
    if not isinstance(source_id, str) or not source_id.strip():
        raise ValueError("source ID must be nonempty")
    books, passages = _filters(books, passages)
    tokens, origins, inventory = _strict_source(directory)
    sentences = proiel.segment_sentences(tokens)  # Full allocation precedes any slice.
    rows, reasons, selected = [], Counter(), 0
    for sentence in sentences:
        if books and sentence.book.code not in books:
            continue
        if passages and (sentence.book.code, sentence.chapter) not in passages:
            continue
        for token in sentence.tokens:
            selected += 1
            pos = proiel.map_pos(token)
            morph = proiel.map_morphology(token, pos)
            flags = _reasons(token, pos, morph)
            if not flags:
                continue
            reasons.update(flags)
            rows.append({
                "source_id": source_id, "token_id": str(token.canonical_id),
                "sentence_id": str(sentence.canonical_id), "citation": token.citation,
                "input": {**origins[token.canonical_id - 1], "pos": token.pos, "parse": token.parse,
                          "text": token.text, "word": token.word, "normalized": token.normalized,
                          "lemma": token.lemma},
                "mapped": {"form": token.form, "lemma": proiel.strip_editorial(token.lemma),
                           "part-of-speech": pos, "morphology": morph},
                "reasons": flags, "review_status": "pending",
            })
    queue = b"".join(_json(row) for row in rows)
    manifest = {
        "manifest_version": 1, "rule_version": RULE_VERSION, "source_id": source_id,
        "mapping_origin_audit": "pending",
        "licensing_approval": False, "annotation_approval": False,
        "source_files": inventory,
        "implementation_sha256": _sha(Path(__file__).read_bytes()),
        "mapper_sha256": _sha(Path(proiel.__file__).read_bytes()),
        "parser_sha256": _sha(Path(proiel_input.__file__).read_bytes()),
        "filters": {"books": books, "passages": [list(item) for item in passages]},
        "canonical_allocation": "full supplied source file inventory; punctuation segmentation before filtering",
        "queue": {"file": "queue.jsonl", "sha256": _sha(queue), "records": len(rows)},
        "summary": {"source_tokens": len(tokens), "selected_tokens": selected,
                    "flagged_tokens": len(rows), "unflagged_tokens": selected - len(rows),
                    "by_reason": dict(sorted(reasons.items()))},
        "reason_definitions": REASONS,
        "limitations": ["Candidates are not error predictions or accepted corrections.",
                        "This run uses no learned model, confidence score, or PROIEL evaluation input; it certifies no human review.",
                        "Existing mapper-rule provenance remains unaudited; generic queue reasons do not establish independent mapping origins or licensing approval.",
                        "IDs are canonical for the complete supplied input inventory; partial directories define a different source version."],
    }
    # Detect file replacement/addition while building, before any output publication.
    current = [{"file": path.name, "sha256": _sha(path.read_bytes())} for path in _files(directory)]
    if current != [{"file": item["file"], "sha256": item["sha256"]} for item in inventory]:
        raise ValueError("MorphGNT source inventory changed during queue preparation")
    return {"queue.jsonl": queue, "manifest.json": _json(manifest, indent=2)}


def prepare(directory: Path, out: Path, *, source_id="sblgnt", books=None, passages=None) -> dict:
    files = _bundle(Path(directory), source_id=source_id, books=books, passages=passages)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        out.mkdir()
    except FileExistsError:
        if out.is_symlink() or not out.is_dir() or {p.name for p in out.iterdir()} != set(files):
            raise ValueError("immutable review bundle exists with different/incomplete contents")
        if any((out / name).is_symlink() or (out / name).read_bytes() != data for name, data in files.items()):
            raise ValueError("immutable review bundle differs; use a new destination")
        return json.loads(files["manifest.json"])
    created = []
    temporary = None
    try:
        # Exclusive hard links publish only fully written bytes. Manifest is the
        # completion marker and is deliberately published last.
        for name in ("queue.jsonl", "manifest.json"):
            path = out / name
            with tempfile.NamedTemporaryFile(dir=out, prefix=".prepare-", delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(files[name])
                handle.flush()
                os.fsync(handle.fileno())
            os.link(temporary, path)
            created.append(path)
            temporary.unlink()
            temporary = None
    except BaseException:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        for path in reversed(created):
            path.unlink(missing_ok=True)
        out.rmdir()
        raise
    return json.loads(files["manifest.json"])


def verify(directory: Path, bundle: Path) -> dict:
    bundle = Path(bundle)
    if bundle.is_symlink() or any((bundle / name).is_symlink() for name in ("manifest.json", "queue.jsonl")):
        raise ValueError("symlink review bundle is unsupported")
    supplied = json.loads((bundle / "manifest.json").read_bytes())
    expected = _bundle(Path(directory), source_id=supplied["source_id"],
                       books=supplied["filters"]["books"], passages=supplied["filters"]["passages"])
    if {path.name for path in bundle.iterdir()} != set(expected):
        raise ValueError("review bundle has unexpected/missing files")
    if any((bundle / name).read_bytes() != data for name, data in expected.items()):
        raise ValueError("review bundle or bound source/rules changed")
    return json.loads(expected["manifest.json"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("prepare")
    build.add_argument("--morphgnt-dir", required=True, type=Path)
    build.add_argument("--out", required=True, type=Path)
    build.add_argument("--source-id", default="sblgnt")
    build.add_argument("--books", help="comma-separated MorphGNT book codes")
    build.add_argument("--passages", help="comma-separated BOOK:CHAPTER pairs")
    check = commands.add_parser("verify")
    check.add_argument("--morphgnt-dir", required=True, type=Path)
    check.add_argument("bundle", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            books = args.books.split(",") if args.books else None
            passages = None
            if args.passages:
                passages = []
                for item in args.passages.split(","):
                    book, separator, chapter = item.partition(":")
                    if not separator or not chapter.isdigit():
                        raise ValueError("passages must be BOOK:CHAPTER pairs")
                    passages.append((book, int(chapter)))
            result = prepare(args.morphgnt_dir, args.out, source_id=args.source_id,
                             books=books, passages=passages)
        else:
            result = verify(args.morphgnt_dir, args.bundle)
        print(json.dumps(result["summary"], sort_keys=True))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
