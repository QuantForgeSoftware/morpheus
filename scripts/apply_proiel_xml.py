#!/usr/bin/env python3
"""Apply an identity-preserving native XML annotation patch atomically.

The patch is a full copy of the source XML. It may edit token annotation fields,
existing empty-token types, slash edges, and sentence status. Source/header and
provenance metadata, token membership/order, forms, citations and presentation
must match. New/deleted tokens and sentence boundary changes are unsupported.
Supply the SHA256 of the exact original XML bytes, not the patch.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import xml.etree.ElementTree as ET

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(REPO, "python"))

from morpheus_toolkit.proiel import (  # noqa: E402
    MORPHOLOGY_FIELDS, VALID_MORPH, VALID_POS, validate_source,
)

from morpheus_toolkit.proiel_xml import parse_xml as _parse, editing_lock

MUTABLE_TOKEN_ATTRIBUTES = frozenset({
    "lemma", "part-of-speech", "morphology", "head-id", "relation",
    "information-status", "empty-token-sort",
})
STATUSES = {"unannotated", "annotated", "reviewed"}


def _signature(element: ET.Element):
    """Ignore element indentation, preserving exact parsed comment/PI contents."""
    if element.tag in {ET.Comment, ET.ProcessingInstruction}:
        text = element.text
    else:
        text = element.text if element.text and element.text.strip() else None
    tail = element.tail if element.tail and element.tail.strip() else None
    return (element.tag, tuple(sorted(element.attrib.items())), text, tail,
            tuple(_signature(child) for child in element))


def _fixed_metadata(root: ET.Element):
    root = copy.deepcopy(root)
    for sentence in root.findall(".//sentence"):
        sentence.attrib.pop("status", None)
    for token in root.findall(".//token"):
        for attribute in MUTABLE_TOKEN_ATTRIBUTES:
            token.attrib.pop(attribute, None)
        for child in list(token):
            if child.tag == "slash":
                token.remove(child)
    return _signature(root)


def _edge_errors(root: ET.Element) -> list[str]:
    errors = []
    for token in root.findall(".//token"):
        # The shared validator checks surface morphology. Native edits may also
        # touch existing empty-token annotation, so check any supplied values.
        if "lemma" in token.attrib and not token.get("lemma", "").strip():
            errors.append(f"token {token.get('id')}: empty lemma")
        if "part-of-speech" in token.attrib and token.get("part-of-speech") not in VALID_POS:
            errors.append(f"token {token.get('id')}: bad POS")
        morphology = token.get("morphology")
        if morphology is not None:
            if len(morphology) != 10 or any(
                value != "-" and value not in VALID_MORPH[field]
                for value, (field, _) in zip(morphology, MORPHOLOGY_FIELDS)
            ):
                errors.append(f"token {token.get('id')}: bad morphology")
        for child in token:
            if child.tag in {ET.Comment, ET.ProcessingInstruction}:
                continue  # Immutable metadata is checked by _fixed_metadata.
            if child.tag != "slash":
                errors.append(f"token {token.get('id')}: unsupported child {child.tag!r}")
            elif (set(child.attrib) != {"target-id", "relation"} or len(child)
                  or (child.text and child.text.strip())
                  or (child.tail and child.tail.strip())):
                errors.append(f"token {token.get('id')}: malformed slash element")
    return errors


def _apply_xml_locked(
    xml_path: str, patch_path: str, out_path: str, expected_sha256: str,
    *, status: str | None = None, schema: str | None = None,
) -> list[str]:
    """Return errors without publishing a candidate unless every check succeeds."""
    temporary = None
    try:
        original_bytes = Path(xml_path).read_bytes()
        actual = hashlib.sha256(original_bytes).hexdigest()
        if expected_sha256.lower() != actual:
            return ["original XML SHA256 does not match expected version"]
        if status is not None and status not in STATUSES:
            return [f"unsupported sentence status {status!r}"]
        original = _parse(original_bytes)
        patch = _parse(Path(patch_path).read_bytes())
        if original.get("schema-version") != "2.1" or patch.get("schema-version") != "2.1":
            return ["native annotation exchange requires PROIEL schema-version 2.1"]
        if original.tag != "proiel" or patch.tag != "proiel":
            return ["both original and patch must have a proiel root"]
        if len(original.findall("source")) != 1 or len(patch.findall("source")) != 1:
            return ["native annotation patches require exactly one source"]
        if _fixed_metadata(original) != _fixed_metadata(patch):
            return ["unsupported metadata, identity, membership/order, form, citation or presentation change"]
        errors = _edge_errors(original) + _edge_errors(patch)
        if errors:
            return errors
        candidate = copy.deepcopy(original)
        for destination, edited in zip(candidate.findall(".//token"), patch.findall(".//token")):
            for attribute in MUTABLE_TOKEN_ATTRIBUTES:
                destination.attrib.pop(attribute, None)
                if attribute in edited.attrib:
                    destination.set(attribute, edited.attrib[attribute])
            for child in list(destination):
                destination.remove(child)
            for child in edited:
                destination.append(copy.deepcopy(child))
        for destination, edited in zip(candidate.findall(".//sentence"), patch.findall(".//sentence")):
            patch_status = edited.get("status")
            if patch_status is not None and patch_status not in STATUSES:
                return [f"unsupported patch sentence status {patch_status!r}"]
            requested_status = status if status is not None else patch_status
            destination.attrib.pop("status", None)
            if requested_status is not None:
                destination.set("status", requested_status)
        output = Path(out_path)
        if not output.parent.is_dir():
            return [f"output directory does not exist: {output.parent}"]
        # A sibling temporary allows atomic replace, including an in-place edit.
        with tempfile.NamedTemporaryFile(dir=output.parent, prefix=f".{output.name}.",
                                         suffix=".xml", delete=False) as handle:
            temporary = handle.name
            ET.ElementTree(candidate).write(handle, encoding="utf-8", xml_declaration=True)
        errors = validate_source(temporary, xsd_path=schema)
        if errors:
            return errors
        if hashlib.sha256(Path(xml_path).read_bytes()).hexdigest() != actual:
            return ["original XML changed while the patch was being validated"]
        os.replace(temporary, output)
        temporary = None
        return []
    except (OSError, ET.ParseError, ValueError) as exc:
        return [str(exc)]
    finally:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass


def apply_xml(xml_path: str, patch_path: str, out_path: str, expected_sha256: str,
              *, status: str | None = None, schema: str | None = None) -> list[str]:
    """Serialize cooperating source writers, retaining checksum failure checks."""
    try:
        with editing_lock(xml_path):
            return _apply_xml_locked(xml_path, patch_path, out_path, expected_sha256,
                                     status=status, schema=schema)
    except OSError as exc:
        return [str(exc)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xml", required=True)
    parser.add_argument("--patch", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--status", choices=sorted(STATUSES))
    parser.add_argument("--schema", help="optional XSD; requested validation must succeed")
    args = parser.parse_args(argv)
    errors = apply_xml(args.xml, args.patch, args.out, args.expected_sha256,
                       status=args.status, schema=args.schema)
    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)
    if errors:
        return 1
    print(f"{args.out}: native annotation patch merged and validated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
