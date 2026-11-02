#!/usr/bin/env python3
"""Score primary/secondary PROIEL graphs with caller-frozen empty-node identities.

This diagnostic foundation does not freeze the project's scoring protocol.
Surface source/ID/form/citation/order must match exactly. Supply an explicit JSON
list of [source_id, reference_empty_id, prediction_empty_id] string triples,
including [] when no empties are matched. No automatic empty alignment occurs.
Unmapped empties and their incident edges remain missing/extra scoring errors.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "python"))
from morpheus_toolkit.proiel import validate_source  # noqa: E402

Key = tuple[str, str]
Identity = tuple[str, str, str]


def _load(path: str) -> dict:
    data = Path(path).read_bytes()
    errors = validate_source(path)
    if errors:
        raise ValueError(f"{path}: invalid graph: {'; '.join(errors[:5])}")
    if Path(path).read_bytes() != data:
        raise ValueError(f"{path}: input changed during validation")
    root = ET.fromstring(data)
    tokens, surface, sources = {}, [], []
    for source in root.findall("source"):
        source_id = source.get("id")
        if not source_id:
            raise ValueError(f"{path}: missing source ID")
        sources.append(source_id)
        for sentence in source.findall(".//sentence"):
            if sentence.get("status") not in {"annotated", "reviewed"}:
                raise ValueError(f"{path}: complete annotated/reviewed sentences required")
            for token in sentence.findall("token"):
                key = (source_id, token.get("id"))
                tokens[key] = token
                if token.get("form") is not None:
                    surface.append((key, token.get("form"), token.get("citation-part")))
                for slash in token.findall("slash"):
                    if (set(slash.attrib) != {"target-id", "relation"} or len(slash)
                            or (slash.text and slash.text.strip())
                            or (slash.tail and slash.tail.strip())):
                        raise ValueError(f"{path}: malformed secondary edge on {key}")
    for key, token in tokens.items():
        antecedent = token.get("antecedent-id")
        if antecedent is not None and (key[0], antecedent) not in tokens:
            raise ValueError(f"{path}: unknown antecedent reference on {key}")
    if not surface:
        raise ValueError(f"{path}: no surface tokens")
    return {"tokens": tokens, "surface": surface, "sources": sources,
            "sha256": hashlib.sha256(data).hexdigest()}


def _mapping(path: str, reference: dict, prediction: dict) -> tuple[dict, str]:
    data = Path(path).read_bytes()
    records = json.loads(data)
    if not isinstance(records, list):
        raise ValueError("empty mapping must be a JSON list of string triples")
    result, used_prediction = {}, set()
    for record in records:
        if (not isinstance(record, list) or len(record) != 3
                or any(not isinstance(value, str) or not value for value in record)):
            raise ValueError("each empty mapping entry must be [source, reference_id, prediction_id] strings")
        source, reference_id, prediction_id = record
        a, b = (source, reference_id), (source, prediction_id)
        if a in result or b in used_prediction:
            raise ValueError("empty mapping must be one-to-one; duplicate/ambiguous entry")
        for key, document, side in ((a, reference, "reference"), (b, prediction, "prediction")):
            token = document["tokens"].get(key)
            if token is None:
                raise ValueError(f"empty mapping contains unknown {side} token {key}")
            if token.get("form") is not None:
                raise ValueError(f"empty mapping contains a surface {side} token {key}")
        if reference["tokens"][a].get("empty-token-sort") != prediction["tokens"][b].get("empty-token-sort"):
            raise ValueError(f"empty mapping types differ for {a} and {b}")
        result[a] = b
        used_prediction.add(b)
    return result, hashlib.sha256(data).hexdigest()


def _prf(reference: set, prediction: set) -> dict:
    matched = len(reference & prediction)
    missing, extra = len(reference - prediction), len(prediction - reference)
    # Empty/empty is perfect agreement; any one-sided set has zero F1.
    precision = matched / len(prediction) if prediction else (1.0 if not reference else 0.0)
    recall = matched / len(reference) if reference else (1.0 if not prediction else 0.0)
    return {"matched": matched, "reference": len(reference), "prediction": len(prediction),
            "missing": missing, "extra": extra, "precision": precision, "recall": recall,
            "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0}


def _ratio(correct: int, total: int) -> dict:
    return {"correct": correct, "total": total, "value": correct / total if total else None}


def _identities(document: dict, side: str, mapping: dict) -> dict[Key, Identity]:
    identities = {}
    inverse = {b: a for a, b in mapping.items()}
    for key, token in document["tokens"].items():
        if token.get("form") is not None:
            identities[key] = (key[0], "surface", key[1])
        elif side == "reference" and key in mapping:
            identities[key] = (key[0], "matched_empty", key[1])
        elif side == "prediction" and key in inverse:
            identities[key] = (key[0], "matched_empty", inverse[key][1])
        else:
            identities[key] = (key[0], f"unmatched_{side}_empty", key[1])
    return identities


def _edges(document: dict, identities: dict) -> tuple[set, set, set]:
    unlabeled, labeled, secondary = set(), set(), set()
    for key, token in document["tokens"].items():
        dependent = identities[key]
        head_id = token.get("head-id")
        head = identities[(key[0], head_id)] if head_id is not None else (key[0], "virtual_root", "")
        edge = (dependent, head)
        unlabeled.add(edge)
        labeled.add((*edge, token.get("relation")))
        for slash in token.findall("slash"):
            target = identities[(key[0], slash.get("target-id"))]
            secondary.add((dependent, target, slash.get("relation")))
    return unlabeled, labeled, secondary


def score_graph_layers(reference_path: str, prediction_path: str, mapping_path: str) -> dict:
    reference, prediction = _load(reference_path), _load(prediction_path)
    if reference["sources"] != prediction["sources"] or reference["surface"] != prediction["surface"]:
        raise ValueError("canonical surface identity differs: source, ID, form, citation and order must match")
    mapping, mapping_hash = _mapping(mapping_path, reference, prediction)
    reference_ids = _identities(reference, "reference", mapping)
    prediction_ids = _identities(prediction, "prediction", mapping)
    reference_edges = _edges(reference, reference_ids)
    prediction_edges = _edges(prediction, prediction_ids)
    all_nodes = set(reference_ids.values()) | set(prediction_ids.values())
    empty_reference = {identity for identity in reference_ids.values() if identity[1] != "surface"}
    empty_prediction = {identity for identity in prediction_ids.values() if identity[1] != "surface"}
    primary_unlabeled, primary_labeled, secondary = [
        _prf(a, b) for a, b in zip(reference_edges, prediction_edges)
    ]
    return {
        "contract": "explicit-empty-mapping-graph-diagnostic-v1",
        "protocol_frozen": False,
        "inputs": {"reference_sha256": reference["sha256"],
                   "prediction_sha256": prediction["sha256"], "empty_mapping_sha256": mapping_hash},
        "surface_tokens": len(reference["surface"]),
        "empty_nodes": {
            **_prf(empty_reference, empty_prediction),
            "mapped_pairs": [[a[0], a[1], b[1]] for a, b in sorted(mapping.items())],
            "unmapped_reference": [list(key) for key, identity in sorted(reference_ids.items())
                                   if identity[1] == "unmatched_reference_empty"],
            "unmapped_prediction": [list(key) for key, identity in sorted(prediction_ids.items())
                                    if identity[1] == "unmatched_prediction_empty"],
            "mapping_covers_all_empty_nodes": len(mapping) == len(empty_reference) == len(empty_prediction),
        },
        "primary": {
            "union_node_denominator": len(all_nodes),
            "union_unlabeled_attachment": _ratio(primary_unlabeled["matched"], len(all_nodes)),
            "union_labeled_attachment": _ratio(primary_labeled["matched"], len(all_nodes)),
            "unlabeled_edges": primary_unlabeled,
            "labeled_edges": primary_labeled,
        },
        "secondary_edges": secondary,
        "exclusions": {"nodes": 0, "primary_edges": 0, "secondary_edges": 0},
        "limitations": [
            "Caller supplies and freezes the empty-node correspondence; no linguistic alignment is inferred.",
            "Union attachment counts each unmatched reference/prediction empty as a separate failed unit; consult edge precision/recall too.",
            "Missing/extra empty identities make all their incident unmatched edges errors, even if numeric IDs coincide.",
            "Sentence boundaries and information status are not scored here; canonical virtual-root identity is source-local.",
            "No confidence intervals, human independence, quality-tier certification, or frozen pilot protocol is established.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference")
    parser.add_argument("prediction")
    parser.add_argument("--empty-map", required=True, help="frozen JSON list of string triples; [] allowed")
    parser.add_argument("--out", help="optional JSON report path; otherwise stdout")
    args = parser.parse_args(argv)
    temporary = None
    try:
        report = score_graph_layers(args.reference, args.prediction, args.empty_map)
        payload = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        if args.out:
            output = Path(args.out)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent,
                                             prefix=f".{output.name}.", delete=False) as handle:
                temporary = handle.name
                handle.write(payload)
            os.replace(temporary, output)
            temporary = None
        else:
            print(payload, end="")
        return 0
    except (OSError, ValueError, ET.ParseError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    finally:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
