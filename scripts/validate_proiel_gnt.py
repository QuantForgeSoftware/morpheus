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
import sys
import xml.etree.ElementTree as ET

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(REPO, "python"))

from morpheus_toolkit.proiel import (  # noqa: E402
    feats_for_morphology,
    upos_for_pos,
    validate_source,
)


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
    parser.add_argument("--conllu", help="write CoNLL-U from the XML tokens")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    errors = validate_source(args.path, xsd_path=args.schema)
    if args.conllu:
        root = ET.parse(args.path).getroot()
        _write_conllu(root, args.conllu)
        if not args.quiet:
            print(f"{args.conllu}: CoNLL-U written")
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    if not args.quiet:
        print(f"{args.path}: OK")
    return 0


def _write_conllu(root: ET.Element, path: str) -> None:
    """Write a minimal CoNLL-U view straight from PROIEL XML."""
    lines: list[str] = []
    for source in root.findall("source"):
        for div in source.findall("div"):
            for sentence in div.findall("sentence"):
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
                    head_index = id_map.get(head, 0) if head is not None else 0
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
                                str(head_index),
                                token.get("relation") or "_",
                                "_",
                                "|".join(misc),
                            ]
                        )
                    )
                lines.append("")
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))


if __name__ == "__main__":
    raise SystemExit(main())
