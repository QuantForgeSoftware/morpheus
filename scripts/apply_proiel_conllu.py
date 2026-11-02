#!/usr/bin/env python3
"""Merge a CoNLL-U annotation back into a PROIEL XML file.

The CoNLL-U view written by ``validate_proiel_gnt.py`` carries stable
``TokenId`` and ``SentenceId`` values in MISC.  This script uses those IDs to
write HEAD/DEPREL/InfoStatus back to the authoritative XML, then validates the
result.

Example::

    scripts/validate_proiel_gnt.py tmp/proiel/pilot.xml \
        --conllu tmp/proiel/pilot.conllu
    # annotate tmp/proiel/pilot.conllu in INCEpTION/your tool
    scripts/apply_proiel_conllu.py --xml tmp/proiel/pilot.xml \
        --conllu tmp/proiel/pilot.conllu --out tmp/proiel/pilot-annotated.xml \
        --status reviewed
"""
from __future__ import annotations

import argparse
import os
import sys
import xml.etree.ElementTree as ET

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(REPO, "python"))

from morpheus_toolkit.proiel import validate_source  # noqa: E402


def _misc_field(misc: str, key: str) -> str | None:
    for item in misc.split("|"):
        name, _, value = item.partition("=")
        if name == key:
            return value
    return None


def apply_conllu(xml_path: str, conllu_path: str, out_path: str, status: str) -> list[str]:
    tree = ET.parse(xml_path)
    root = tree.getroot()
    token_by_id = {
        token.get("id"): token
        for token in root.findall(".//token")
        if token.get("id") is not None
    }
    sentence_by_id = {
        sentence.get("id"): sentence
        for sentence in root.findall(".//sentence")
        if sentence.get("id") is not None
    }

    blocks: list[list[str]] = []
    current: list[str] = []
    with open(conllu_path, encoding="utf-8") as handle:
        for line in handle:
            line = line.rstrip("\n")
            if not line:
                if current:
                    blocks.append(current)
                    current = []
                continue
            if line.startswith("#"):
                continue
            current.append(line)
    if current:
        blocks.append(current)

    touched_sentences: set[str] = set()
    missing_ids: list[str] = []
    for block in blocks:
        rows = []
        for line in block:
            columns = line.split("\t")
            if len(columns) < 8:
                continue
            if "-" in columns[0] or columns[0] == ".":
                continue  # multiword token or empty node: not in the XML token list
            rows.append(columns)
        if not rows:
            continue
        index_to_id = {}
        sentence_ids = set()
        for columns in rows:
            misc = columns[9] if len(columns) > 9 else ""
            token_id = _misc_field(misc, "TokenId")
            sentence_id = _misc_field(misc, "SentenceId")
            if sentence_id:
                sentence_ids.add(sentence_id)
            if token_id is None:
                missing_ids.append(columns[0])
                continue
            index_to_id[columns[0]] = token_id
        if missing_ids:
            continue
        for columns in rows:
            misc = columns[9] if len(columns) > 9 else ""
            token_id = _misc_field(misc, "TokenId")
            token = token_by_id.get(token_id or "")
            if token is None:
                continue
            head = columns[6]
            relation = columns[7]
            if head and head not in {"_", "0"}:
                head_id = index_to_id.get(head)
                if head_id is None:
                    continue
                token.set("head-id", head_id)
            elif "head-id" in token.attrib:
                del token.attrib["head-id"]
            if relation and relation != "_":
                token.set("relation", relation)
            info = _misc_field(misc, "InfoStatus")
            if info:
                token.set("information-status", info)
        touched_sentences.update(sentence_ids)

    for sid in touched_sentences:
        sentence = sentence_by_id.get(sid)
        if sentence is not None:
            sentence.set("status", status)

    ET.indent(root, space="  ")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    tree.write(out_path, encoding="utf-8", xml_declaration=True)
    errors = validate_source(out_path)
    if missing_ids:
        errors.append(f"{len(missing_ids)} CoNLL-U rows lacked TokenId (first: {missing_ids[0]})")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xml", required=True)
    parser.add_argument("--conllu", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--status", default="annotated", choices=["annotated", "reviewed"])
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    errors = apply_conllu(args.xml, args.conllu, args.out, args.status)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    if not args.quiet:
        print(f"{args.out}: annotation merged and validated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
