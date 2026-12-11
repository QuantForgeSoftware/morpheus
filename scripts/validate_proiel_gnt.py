#!/usr/bin/env python3
"""Validate a PROIEL XML file and, optionally, export CoNLL-U.

Runs the structural/semantic checks in morpheus_toolkit.proiel and, when an XSD
is available, `xmllint --schema`.

Examples::

    scripts/validate_proiel_gnt.py tmp/proiel/sblgnt.xml \
        --schema tmp/syntacticus/proiel-2.1.xsd

    scripts/validate_proiel_gnt.py tmp/proiel/sblgnt.xml \
        --conllu tmp/proiel/sblgnt.conllu
"""
from __future__ import annotations

import argparse
import os
import re
import tempfile
import sys
import xml.etree.ElementTree as ET

from apply_proiel_conllu import source_fingerprint

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(REPO, "python"))

from morpheus_toolkit.proiel import (  # noqa: E402
    feats_for_morphology,
    upos_for_pos,
    validate_source,
)


from morpheus_toolkit.proiel_xml import parse_xml
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path")
    default_schema = os.path.join(REPO, "tmp/syntacticus/proiel-2.1.xsd")
    parser.add_argument(
        "--schema",
        default=os.environ.get("PROIEL_XSD")
        or (default_schema if os.path.exists(default_schema) else None),
        help="PROIEL XSD path (or PROIEL_XSD)",
    )
    parser.add_argument("--conllu", help="write strict CoNLL-U editing rows from the XML tokens")
    parser.add_argument("--sentences", help="comma-separated canonical sentence IDs to export; requires --conllu")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    if args.sentences is not None and not args.conllu:
        parser.error("--sentences requires --conllu")
    selected = args.sentences.split(",") if args.sentences is not None else None
    if selected is not None:
        selected = [value.strip() for value in selected]

    errors = validate_source(args.path, xsd_path=args.schema)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    if args.conllu:
        try:
            if Path(args.path).resolve() == Path(args.conllu).resolve():
                raise ValueError("CoNLL-U output must not overwrite its XML source")
            _write_conllu(parse_xml(Path(args.path).read_bytes()), args.conllu, sentence_ids=selected)
        except (ValueError, OSError, ET.ParseError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        if not args.quiet:
            print(f"{args.conllu}: CoNLL-U written")
    if not args.quiet:
        print(f"{args.path}: OK")
    return 0


def _write_conllu(root: ET.Element, path: str, sentence_ids=None) -> None:
    """Write a strict surface-token editing view; unsupported graphs fail closed.

    This deliberately does not claim lossless general PROIEL exchange. Empty and
    secondary nodes require the authoritative native XML exchange. Selection
    changes only exported rows; its fingerprint always binds the full source.
    """
    if root.tag != "proiel" or root.get("schema-version") != "2.1":
        raise ValueError("CoNLL-U annotation exchange requires PROIEL schema-version 2.1")
    sources = root.findall("source")
    if len(sources) != 1 or not sources[0].get("id") or root.findall(".//source") != sources:
        raise ValueError("strict CoNLL-U editing export requires exactly one identified source")
    sentences = sources[0].findall("./div/sentence")
    ids = [sentence.get("id") for sentence in sentences]
    if any(not isinstance(identifier, str) or re.fullmatch(r"0|[1-9][0-9]*", identifier) is None
           for identifier in ids) or len(set(ids)) != len(ids):
        raise ValueError("source has missing, noncanonical or duplicate sentence IDs")
    if sentence_ids is not None:
        if isinstance(sentence_ids, (str, bytes)):
            raise ValueError("sentence selection must be an explicit sequence of canonical ID strings")
        requested = list(sentence_ids)
        if (not requested or any(not isinstance(value, str) or re.fullmatch(r"0|[1-9][0-9]*", value) is None
                                 for value in requested) or len(set(requested)) != len(requested)):
            raise ValueError("sentence selection must be nonempty unique canonical ID strings")
        unknown = set(requested) - set(ids)
        if unknown:
            raise ValueError(f"unknown requested sentence IDs: {sorted(unknown)}")
        selected_ids = set(requested)
        sentences = [sentence for sentence in sentences if sentence.get("id") in selected_ids]
    if not sentences:
        raise ValueError("no sentences available for strict editing export")
    # All support checks apply to complete selected sentences. The fingerprint
    # below still covers the ENTIRE original, including unselected native graphs.
    for sentence in sentences:
        tokens = sentence.findall("token")
        if not tokens:
            raise ValueError(f"selected sentence {sentence.get('id')} has no tokens")
        for token in tokens:
            if token.get("form") is None or token.get("empty-token-sort") is not None:
                raise ValueError("CoNLL-U editing view does not support empty tokens; use authoritative XML")
            if list(token):
                raise ValueError("CoNLL-U editing view does not support token child annotations (including secondary edges)")
    lines: list[str] = [f"# source_sha256 = {source_fingerprint(root)}"]
    for sentence in sentences:
        tokens = sentence.findall("token")
        id_map: dict[str, int] = {}
        index = 0
        for token in tokens:
            if token.get("form") is None:
                continue
            index += 1
            id_map[token.get("id", str(index))] = index
        sid = sentence.get("id", "")
        for token in tokens:
            form = token.get("form")
            if form is None:
                continue
            tid = token.get("id", "")
            head = token.get("head-id")
            if head is not None and head not in id_map:
                raise ValueError(f"token {tid}: head {head} is not in sentence {sid}")
            head_index = str(id_map[head]) if head is not None else (
                "0" if token.get("relation") is not None else "_"
            )
            pos = token.get("part-of-speech") or "_"
            misc = [
                f"TokenId={tid}",
                f"SentenceId={sid}",
                f"Citation={token.get('citation-part', '')}",
            ]
            if token.get("information-status"):
                misc.append(f"InfoStatus={token.get('information-status')}")
            lines.append(
                "\t".join(
                    [
                        str(id_map[tid]),
                        form,
                        token.get("lemma") or "_",
                        upos_for_pos(pos),
                        pos,
                        feats_for_morphology(token.get("morphology") or ""),
                        head_index,
                        token.get("relation") or "_",
                        "_",
                        "|".join(misc),
                    ]
                )
            )
        lines.append("")
    directory = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(directory, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory,
                                         prefix=".proiel-edit-export-", delete=False) as handle:
            temporary = handle.name
            handle.write("\n".join(lines))
        os.replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            os.unlink(temporary)



if __name__ == "__main__":
    raise SystemExit(main())
