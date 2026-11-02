#!/usr/bin/env python3
"""Score two independently produced, canonically identified PROIEL XML files.

This internal scorer never aligns against an external treebank. Identity, form,
citation, source membership and surface order must agree exactly. Sentence IDs
may differ, allowing boundary comparison. Empty-node matching and secondary-edge
scoring remain unsupported and are explicitly excluded; this report cannot by
itself establish pilot readiness. Values are fractions, not percentages.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "python"))
from morpheus_toolkit.proiel import (  # noqa: E402
    MORPHOLOGY_FIELDS, PRIMARY_RELATIONS, SECONDARY_RELATIONS,
    VALID_INFO, VALID_MORPH, VALID_POS,
)


ABSTENTIONS = {"info_unannotatable", "no_info_status"}
Key = tuple[str, str]


def _load(path: str) -> dict:
    data = Path(path).read_bytes()
    root = ET.fromstring(data)
    if root.tag != "proiel":
        raise ValueError(f"{path}: expected proiel root")
    tokens, surface, boundaries = {}, [], set()
    empty_count = secondary_count = 0
    source_ids = set()
    for source in root.findall("source"):
        source_id = source.get("id")
        if not source_id or source_id in source_ids:
            raise ValueError(f"{path}: missing/duplicate source ID")
        source_ids.add(source_id)
        source_surface = []
        sentence_ends = []
        for sentence in source.findall(".//sentence"):
            if sentence.get("status") not in {None, "unannotated", "annotated", "reviewed"}:
                raise ValueError(f"{path}: invalid sentence status {sentence.get('status')!r}")
            members = []
            for token in sentence.findall("token"):
                tid = token.get("id")
                key = (source_id, tid)
                if not tid or key in tokens:
                    raise ValueError(f"{path}: missing/duplicate token ID {key}")
                if token.get("form") is not None and token.get("empty-token-sort") is not None:
                    raise ValueError(f"{path}: token {key} is both surface and empty")
                empty = token.get("form") is None
                if not empty and (not token.get("form") or not token.get("citation-part")):
                    raise ValueError(f"{path}: surface token {key} missing form/citation identity")
                if empty and not token.get("empty-token-sort"):
                    raise ValueError(f"{path}: token {key} has neither form nor empty type")
                # Validate present labels independently of sentence promotion:
                # missing annotations are measured, invalid annotations are errors.
                for attr, inventory in (("relation", PRIMARY_RELATIONS),
                                        ("information-status", VALID_INFO),
                                        ("part-of-speech", VALID_POS)):
                    value = token.get(attr)
                    if value is not None and value not in inventory:
                        raise ValueError(f"{path}: token {key} invalid {attr} {value!r}")
                morph = token.get("morphology")
                if morph is not None:
                    if len(morph) != len(MORPHOLOGY_FIELDS) or any(
                        value != "-" and value not in VALID_MORPH[field]
                        for value, (field, _) in zip(morph, MORPHOLOGY_FIELDS)
                    ):
                        raise ValueError(f"{path}: token {key} invalid morphology {morph!r}")
                tokens[key] = {"element": token, "empty": empty}
                members.append(key)
                empty_count += int(empty)
                secondary_count += len(token.findall("slash"))
                if not empty:
                    surface.append(key)
                    source_surface.append(key)
            if members:
                local = set(members)
                for key in members:
                    head = tokens[key]["element"].get("head-id")
                    if head is not None and (source_id, head) not in local:
                        raise ValueError(f"{path}: token {key} has a dangling/cross-sentence head {head}")
                    for slash in tokens[key]["element"].findall("slash"):
                        target = slash.get("target-id")
                        if ((source_id, target) not in local or target == key[1] or
                                slash.get("relation") not in SECONDARY_RELATIONS):
                            raise ValueError(f"{path}: token {key} invalid secondary edge")
                    seen = set()
                    cursor = key
                    while cursor is not None:
                        if cursor in seen:
                            raise ValueError(f"{path}: primary dependency cycle at {key}")
                        seen.add(cursor)
                        parent = tokens[cursor]["element"].get("head-id")
                        cursor = (source_id, parent) if parent is not None else None
                overt = [key for key in members if not tokens[key]["empty"]]
                if overt:
                    sentence_ends.append(overt[-1])
        # Only internal boundaries count: identical source ends are trivial.
        positions = {key: i for i, key in enumerate(source_surface)}
        for key in sentence_ends:
            index = positions[key]
            if index + 1 < len(source_surface):
                boundaries.add((key, source_surface[index + 1]))
    if not surface:
        raise ValueError(f"{path}: no surface tokens")
    return {"tokens": tokens, "surface": surface, "boundaries": boundaries,
            "empty_nodes": empty_count, "secondary_edges": secondary_count,
            "sha256": hashlib.sha256(data).hexdigest()}


def _ratio(correct: int, total: int) -> dict:
    return {"correct": correct, "total": total, "value": correct / total if total else None}


def _prf(reference: set, prediction: set) -> dict:
    matched = len(reference & prediction)
    precision = matched / len(prediction) if prediction else (1.0 if not reference else 0.0)
    recall = matched / len(reference) if reference else (1.0 if not prediction else 0.0)
    return {"matched": matched, "reference": len(reference), "prediction": len(prediction),
            "precision": precision, "recall": recall,
            "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0}


def _alpha(pairs: list[tuple[str, str]]) -> dict:
    """Nominal Krippendorff alpha for two complete ratings per included unit."""
    counts = Counter(label for pair in pairs for label in pair)
    n = 2 * len(pairs)
    if n < 2:
        return {"paired_units": len(pairs), "value": None}
    observed = sum(a != b for a, b in pairs) / len(pairs)
    expected = (n * n - sum(c * c for c in counts.values())) / (n * (n - 1))
    return {"paired_units": len(pairs), "observed_disagreement": observed,
            "expected_disagreement": expected,
            "value": 1 - observed / expected if expected else None}


def score_annotations(reference_path: str, prediction_path: str, *, mode: str = "accuracy",
                      info_eligible: set[Key] | None = None) -> dict:
    if mode not in {"accuracy", "agreement"}:
        raise ValueError("mode must be accuracy or agreement")
    reference, prediction = _load(reference_path), _load(prediction_path)
    if reference["surface"] != prediction["surface"]:
        raise ValueError("surface token IDs, source membership, or order differ; canonical identity is required")
    keys = reference["surface"]
    for key in keys:
        a, b = (doc["tokens"][key]["element"] for doc in (reference, prediction))
        for attr in ("form", "citation-part"):
            if a.get(attr) != b.get(attr):
                raise ValueError(f"token {key}: {attr} differs; no fuzzy alignment is permitted")
    if info_eligible is not None and not info_eligible <= set(keys):
        raise ValueError("information-status eligibility contains non-surface or unknown IDs")
    eligible = set(keys) if info_eligible is None else info_eligible
    counts = Counter()
    fields = {attr: Counter() for attr in ("lemma", "part-of-speech", "morphology")}
    labels = []
    info_pairs = []
    info_counts = {"reference": Counter(), "prediction": Counter()}
    confusion = Counter()
    for key in keys:
        a, b = (doc["tokens"][key]["element"] for doc in (reference, prediction))
        for attr, field_counts in fields.items():
            av, bv = a.get(attr), b.get(attr)
            if av or mode == "agreement":
                field_counts["total"] += 1
                field_counts["correct"] += int(bool(av) and av == bv)
            field_counts["missing_reference"] += int(not av)
            field_counts["missing_prediction"] += int(not bv)
        ar, br = a.get("relation"), b.get("relation")
        ah, bh = a.get("head-id"), b.get("head-id")
        a_empty = ah is not None and reference["tokens"][(key[0], ah)]["empty"]
        b_empty = bh is not None and prediction["tokens"][(key[0], bh)]["empty"]
        counts["missing_reference_syntax"] += int(not ar)
        counts["missing_prediction_syntax"] += int(not br)
        counts["reference_head_is_empty"] += int(a_empty)
        counts["prediction_head_is_empty"] += int(b_empty)
        # Agreement must be invariant to annotator order. Unsupported empty-head
        # units are excluded by the union; absent labels still count as failure,
        # including two missing labels, rather than apparent root agreement.
        excluded = a_empty or (mode == "agreement" and b_empty)
        counts["excluded_empty_head_units"] += int(excluded)
        if not excluded and (ar or mode == "agreement"):
            counts["eligible"] += 1
            same_head = bool(ar) and bool(br) and not b_empty and ah == bh
            counts["uas"] += int(same_head)
            counts["las"] += int(same_head and ar == br)
            if ar and br:
                labels.append((ar, br))
                confusion[(ar, br)] += 1
        if key in eligible:
            info_values = [a.get("information-status"), b.get("information-status")]
            for side, value in zip(("reference", "prediction"), info_values):
                category = "missing" if not value else value if value in ABSTENTIONS else "substantive"
                info_counts[side][category] += 1
            if all(value and value not in ABSTENTIONS for value in info_values):
                info_pairs.append(tuple(info_values))
    names = ("uas", "las") if mode == "accuracy" else ("uaa", "laa")
    report = {
        "contract": "canonical-surface-v1", "mode": mode,
        "inputs": {"reference_sha256": reference["sha256"], "prediction_sha256": prediction["sha256"]},
        "surface_tokens": len(keys),
        "reference_syntax_coverage": _ratio(len(keys) - counts["missing_reference_syntax"], len(keys)),
        "prediction_syntax_coverage": _ratio(len(keys) - counts["missing_prediction_syntax"], len(keys)),
        "partial_reference_diagnostic_only": bool(counts["missing_reference_syntax"]),
        "attachment": {names[0]: _ratio(counts["uas"], counts["eligible"]),
                       names[1]: _ratio(counts["las"], counts["eligible"]),
                       "exclusions_and_missingness": {k: counts[k] for k in (
                           "missing_reference_syntax", "reference_head_is_empty",
                           "prediction_head_is_empty", "missing_prediction_syntax", "excluded_empty_head_units")}},
        "fields": {attr: dict(_ratio(c["correct"], c["total"]),
                              missing_reference=c["missing_reference"], missing_prediction=c["missing_prediction"])
                   for attr, c in fields.items()},
        "sentence_boundaries": _prf(reference["boundaries"], prediction["boundaries"]),
        "relation_labels": {"nominal_alpha": _alpha(labels),
                            "confusion": [{"reference": a, "prediction": b, "count": n}
                                          for (a, b), n in sorted(confusion.items())]},
        "information_status": {"eligibility": "supplied_frozen_ids" if info_eligible is not None else "all_surface_tokens_diagnostic_only",
                               "eligible_units": len(eligible),
                               "sides": {side: {**{k: c[k] for k in ("substantive", "missing", *sorted(ABSTENTIONS))},
                                                "substantive_coverage": c["substantive"] / len(eligible) if eligible else None}
                                         for side, c in info_counts.items()},
                               "agreement": _ratio(sum(a == b for a, b in info_pairs), len(info_pairs)),
                               "nominal_alpha": _alpha(info_pairs)},
        "unsupported_layers": {"empty_nodes": {"reference": reference["empty_nodes"], "prediction": prediction["empty_nodes"]},
                               "secondary_edges": {"reference": reference["secondary_edges"], "prediction": prediction["secondary_edges"]}},
        "limitations": ["No deterministic empty-node matching, empty-node F1, or secondary-edge F1 is implemented.",
                        "Accuracy excludes reference empty heads; agreement excludes the union of either side's empty heads (symmetric unsupported units).",
                        "Accuracy excludes missing reference syntax and flags the result diagnostic-only; agreement includes missing labels as disagreement.",
                        "No confidence intervals or human independence/tier certification; these remain pilot gate requirements.",
                        "Information-status alpha uses paired substantive labels; consult coverage and abstentions before interpretation."],
    }
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference")
    parser.add_argument("prediction")
    parser.add_argument("--mode", choices=("accuracy", "agreement"), default="accuracy")
    parser.add_argument("--info-eligible", help="JSON array of [source_id, token_id] frozen eligible units")
    parser.add_argument("--out", help="JSON output; defaults to stdout")
    args = parser.parse_args(argv)
    try:
        if args.out and Path(args.out).resolve() in {
            Path(args.reference).resolve(), Path(args.prediction).resolve(),
            *([Path(args.info_eligible).resolve()] if args.info_eligible else []),
        }:
            raise ValueError("output must not overwrite an input annotation or eligibility file")
        eligible = None
        if args.info_eligible:
            raw = json.loads(Path(args.info_eligible).read_text())
            if not isinstance(raw, list) or any(not isinstance(k, list) or len(k) != 2 or
                                               not all(isinstance(v, str) for v in k) for k in raw):
                raise ValueError("eligibility must be an array of [source_id, token_id] string pairs")
            eligible = {tuple(key) for key in raw}
            if len(eligible) != len(raw):
                raise ValueError("duplicate information-status eligible IDs")
        report = score_annotations(args.reference, args.prediction, mode=args.mode, info_eligible=eligible)
        result = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        if args.out:
            Path(args.out).write_text(result)
        else:
            print(result, end="")
    except (ValueError, OSError, ET.ParseError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
