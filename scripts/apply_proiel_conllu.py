#!/usr/bin/env python3
"""Merge a CoNLL-U annotation back into a PROIEL XML file.

The CoNLL-U view written by ``validate_proiel_gnt.py`` carries stable
``TokenId`` and ``SentenceId`` values in MISC.  This script uses those IDs to
write lemma, POS, morphology, HEAD/DEPREL and InfoStatus back to the XML.
Only complete, unchanged sentence membership is accepted; unsupported changes
fail explicitly. The result is validated before atomic publication.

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
import hashlib
import tempfile
import os
import sys
import xml.etree.ElementTree as ET

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(REPO, "python"))

from morpheus_toolkit.proiel import (  # noqa: E402
    _FEATS, _FEAT_VALUES, VALID_POS, upos_for_pos, validate_source,
)


from morpheus_toolkit.proiel_xml import parse_xml, editing_lock


def source_fingerprint(root: ET.Element) -> str:
    """Fingerprint the parsed source, including annotations and sentence membership."""
    return hashlib.sha256(ET.tostring(root, encoding="utf-8")).hexdigest()


def _misc_fields(value: str) -> dict[str, str]:
    fields = {}
    if value == "_":
        return fields
    for item in value.split("|"):
        key, separator, content = item.partition("=")
        if not separator or not key or not content or key in fields:
            raise ValueError(f"malformed or duplicate MISC field: {item!r}")
        fields[key] = content
    return fields


def _parse_feats(value: str) -> dict[str, str]:
    fields = _misc_fields(value)
    allowed = {name: set(values.values()) for name, values in _FEAT_VALUES.items()}
    for key, content in fields.items():
        if key not in allowed or content not in allowed[key]:
            raise ValueError(f"unsupported FEATS value: {key}={content}")
    return fields


def _edited_morphology(original: str, value: str) -> str:
    """Apply the represented FEATS while retaining original unprojected fields."""
    fields = _parse_feats(value)
    morph = list(original)
    if len(morph) != 10:
        raise ValueError("source morphology must have ten fields")
    for index, (_, name) in enumerate(_FEATS):
        inverse = {v: k for k, v in _FEAT_VALUES[name].items()}
        if name in fields:
            morph[index] = inverse[fields[name]]
        elif morph[index] in _FEAT_VALUES[name]:
            morph[index] = "-"
    return "".join(morph)


def _apply_conllu_locked(xml_path: str, conllu_path: str, out_path: str, status: str) -> list[str]:
    """Apply complete sentence patches, publishing only a fully valid result.

    This conservative exchange supports surface tokens and primary dependencies.
    Boundary, form, empty-node, secondary-edge, and citation edits require native
    XML editing. A fingerprint binds every patch to the exact exported source.
    """
    if status not in {"annotated", "reviewed"}:
        return [f"unsupported status: {status}"]
    try:
        with open(xml_path, "rb") as handle:
            original_xml = handle.read()
        root = parse_xml(original_xml)
        if root.tag != "proiel" or root.get("schema-version") != "2.1":
            raise ValueError("CoNLL-U annotation exchange requires PROIEL schema-version 2.1")
        sources = root.findall("source")
        if (len(sources) != 1 or not sources[0].get("id")
                or root.findall(".//source") != sources):
            raise ValueError("strict CoNLL-U editing import requires exactly one identified direct source")
        tree = ET.ElementTree(root)
        sentence_list = root.findall(".//sentence")
        sentence_by_id = {s.get("id"): s for s in sentence_list}
        token_list = root.findall(".//token")
        token_by_id = {t.get("id"): t for t in token_list}
        if (len(sentence_by_id) != len(sentence_list) or None in sentence_by_id
                or len(token_by_id) != len(token_list) or None in token_by_id):
            raise ValueError("source contains missing or duplicate token/sentence IDs")
        blocks = []
        current = []
        fingerprints = []
        with open(conllu_path, encoding="utf-8") as handle:
            for raw_line in handle:
                line = raw_line.rstrip("\r\n")
                if line.startswith("# source_sha256 = "):
                    fingerprints.append(line.removeprefix("# source_sha256 = "))
                elif line.startswith("#"):
                    continue
                elif not line:
                    if current:
                        blocks.append(current)
                        current = []
                else:
                    columns = line.split("\t")
                    if len(columns) != 10:
                        raise ValueError("every token row must have exactly ten columns")
                    current.append(columns)
        if current:
            blocks.append(current)
        if fingerprints != [source_fingerprint(root)]:
            raise ValueError("missing, duplicate, or stale source_sha256 fingerprint; re-export the source")
        if not blocks:
            raise ValueError("no sentence patches in input")
        touched = set()
        seen_tokens = set()
        for rows in blocks:
            if [r[0] for r in rows] != [str(i) for i in range(1, len(rows) + 1)]:
                raise ValueError("row IDs must be consecutive integers; empty/multiword nodes and boundary edits are unsupported")
            misc = [_misc_fields(r[9]) for r in rows]
            sentence_ids = {m.get("SentenceId") for m in misc}
            if len(sentence_ids) != 1 or None in sentence_ids:
                raise ValueError("each block must identify exactly one SentenceId")
            sid = next(iter(sentence_ids))
            if sid not in sentence_by_id or sid in touched:
                raise ValueError(f"unknown or repeated sentence: {sid}")
            sentence = sentence_by_id[sid]
            expected_tokens = sentence.findall("token")
            if any(t.get("form") is None or list(t) for t in expected_tokens):
                raise ValueError("empty tokens or secondary edges require native XML exchange")
            ids = [m.get("TokenId") for m in misc]
            if ids != [t.get("id") for t in expected_tokens]:
                raise ValueError(f"sentence {sid}: TokenId order/membership differs from source (missing, stale, duplicate, or foreign ID)")
            if seen_tokens.intersection(ids):
                raise ValueError("duplicate TokenId in patch")
            seen_tokens.update(ids)
            for row, fields, token in zip(rows, misc, expected_tokens):
                unknown = set(fields) - {"TokenId", "SentenceId", "Citation", "InfoStatus"}
                if unknown:
                    raise ValueError(f"unsupported MISC fields: {sorted(unknown)}")
                if row[1] != token.get("form") or fields.get("Citation") != token.get("citation-part", ""):
                    raise ValueError(f"token {token.get('id')}: form or citation changed; use native XML exchange")
                if row[8] != "_":
                    raise ValueError("secondary DEPS edits require native XML exchange")
                if row[4] not in VALID_POS or row[3] != upos_for_pos(row[4]):
                    raise ValueError("XPOS must be a PROIEL POS and UPOS must match its projection")
                if row[2] == "_":
                    token.attrib.pop("lemma", None)
                elif not row[2]:
                    raise ValueError("empty lemma column")
                else:
                    token.set("lemma", row[2])
                token.set("part-of-speech", row[4])
                token.set("morphology", _edited_morphology(token.get("morphology", ""), row[5]))
                head = row[6]
                if head == "0":
                    token.attrib.pop("head-id", None)
                elif head in {str(i) for i in range(1, len(ids) + 1)}:
                    token.set("head-id", ids[int(head) - 1])
                else:
                    raise ValueError(f"invalid or unresolved HEAD: {head}")
                if row[7] == "_" or not row[7]:
                    raise ValueError("annotated patches require a primary DEPREL")
                token.set("relation", row[7])
                if "InfoStatus" in fields:
                    token.set("information-status", fields["InfoStatus"])
                else:
                    token.attrib.pop("information-status", None)
            sentence.set("status", status)
            touched.add(sid)
        # Validate a temporary sibling, then atomically publish. Existing output and
        # source remain unchanged on parse, graph, annotation, or write failures.
        target = os.path.abspath(out_path)
        directory = os.path.dirname(target)
        os.makedirs(directory, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=directory, prefix=".proiel-import-", suffix=".xml", delete=False) as handle:
            temporary = handle.name
        try:
            ET.indent(root, space="  ")
            tree.write(temporary, encoding="utf-8", xml_declaration=True)
            errors = validate_source(temporary)
            if errors:
                return errors
            with open(xml_path, "rb") as handle:
                if handle.read() != original_xml:
                    raise ValueError("source changed during validation; re-export before importing")
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
        return []
    except (ValueError, OSError, ET.ParseError) as exc:
        return [str(exc)]


def apply_conllu(xml_path: str, conllu_path: str, out_path: str, status: str) -> list[str]:
    """Serialize cooperating source writers, then validate and publish a patch."""
    try:
        with editing_lock(xml_path):
            return _apply_conllu_locked(xml_path, conllu_path, out_path, status)
    except OSError as exc:
        return [str(exc)]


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
