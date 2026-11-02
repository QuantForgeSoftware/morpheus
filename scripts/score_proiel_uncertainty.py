#!/usr/bin/env python3
"""Diagnostic sentence-cluster bootstrap for canonical surface UAS/LAS.

Requires explicit JSON {"manifest_version":1,"clusters":[{"cluster_id":"c1",
"tokens":[["source","1"],["source","2"]]}, ...]}. Every canonical surface token
must occur exactly once, and no reference sentence may span clusters. Cluster
choices are supplied by the caller; this tool does not freeze the pilot protocol
or certify that annotation/model outputs were independently produced.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import random
import sys
import tempfile
import xml.etree.ElementTree as ET

_SCRIPT = Path(__file__).with_name("score_proiel_annotations.py")
_SPEC = importlib.util.spec_from_file_location("uncertainty_surface_scorer", _SCRIPT)
SURFACE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(SURFACE)

MIN_REPLICATES = 100
MAX_REPLICATES = 20_000
MAX_CLUSTER_DRAWS = 10_000_000


def _load_manifest(path: str, reference: dict) -> tuple[list[dict], str]:
    raw = Path(path).read_bytes()
    def unique(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"duplicate cluster manifest field {key}")
            result[key] = value
        return result
    manifest = json.loads(raw, object_pairs_hook=unique)
    if (not isinstance(manifest, dict) or set(manifest) != {"manifest_version", "clusters"}
            or type(manifest["manifest_version"]) is not int or manifest["manifest_version"] != 1
            or not isinstance(manifest["clusters"], list) or not manifest["clusters"]):
        raise ValueError("cluster manifest requires manifest_version=1 and nonempty clusters")
    members, names, clusters = {}, set(), []
    surface = set(reference["surface"])
    for cluster in manifest["clusters"]:
        if (not isinstance(cluster, dict) or set(cluster) != {"cluster_id", "tokens"}
                or not isinstance(cluster["cluster_id"], str) or not cluster["cluster_id"].strip()
                or not isinstance(cluster["tokens"], list) or not cluster["tokens"]):
            raise ValueError("each cluster needs a nonempty cluster_id and token pair list")
        name = cluster["cluster_id"]
        if name in names:
            raise ValueError("duplicate cluster ID")
        names.add(name)
        keys = []
        for unit in cluster["tokens"]:
            if (not isinstance(unit, list) or len(unit) != 2
                    or any(not isinstance(value, str) or not value for value in unit)):
                raise ValueError("cluster tokens must be [source, token_id] string pairs")
            key = tuple(unit)
            if key not in surface:
                raise ValueError(f"cluster includes unknown/non-surface identity {key}")
            if key in members:
                raise ValueError(f"duplicate cluster token identity {key}")
            members[key] = name
            keys.append(key)
        clusters.append({"cluster_id": name, "keys": keys})
    if set(members) != surface:
        raise ValueError("cluster manifest must cover every canonical surface token exactly once")
    # The surface scorer's internal boundary pairs identify physical reference
    # sentences independently of arbitrary/reused sentence IDs.
    previous = None
    sentence_cluster = None
    for key in reference["surface"]:
        new_sentence = (previous is None or previous[0] != key[0]
                        or (previous, key) in reference["boundaries"])
        if new_sentence:
            sentence_cluster = members[key]
        elif members[key] != sentence_cluster:
            raise ValueError("whole reference sentences must remain together within one cluster")
        previous = key
    return sorted(clusters, key=lambda item: item["cluster_id"]), hashlib.sha256(raw).hexdigest()


def _cluster_counts(clusters: list[dict], reference: dict, prediction: dict) -> list[dict]:
    result = []
    for cluster in clusters:
        counts = {"cluster_id": cluster["cluster_id"], "surface_tokens": len(cluster["keys"]),
                  "eligible_tokens": 0, "uas_correct": 0, "las_correct": 0,
                  "excluded_reference_empty_head": 0, "excluded_missing_reference_only": 0,
                  "missing_reference_syntax": 0, "missing_prediction_syntax": 0,
                  "eligible_missing_prediction_syntax": 0, "prediction_empty_heads": 0}
        for key in cluster["keys"]:
            a, b = (document["tokens"][key]["element"] for document in (reference, prediction))
            ar, br = a.get("relation"), b.get("relation")
            ah, bh = a.get("head-id"), b.get("head-id")
            a_empty = ah is not None and reference["tokens"][(key[0], ah)]["empty"]
            b_empty = bh is not None and prediction["tokens"][(key[0], bh)]["empty"]
            counts["missing_reference_syntax"] += int(not ar)
            counts["missing_prediction_syntax"] += int(not br)
            counts["prediction_empty_heads"] += int(b_empty)
            if a_empty:
                counts["excluded_reference_empty_head"] += 1
            elif not ar:
                counts["excluded_missing_reference_only"] += 1
            else:
                counts["eligible_tokens"] += 1
                counts["eligible_missing_prediction_syntax"] += int(not br)
                same_head = bool(br) and not b_empty and ah == bh
                counts["uas_correct"] += int(same_head)
                counts["las_correct"] += int(same_head and ar == br)
        result.append(counts)
    return result


def _percentile(values: list[float], probability: float) -> float:
    position = (len(values) - 1) * probability
    lower = int(position)
    fraction = position - lower
    return values[lower] + fraction * (values[min(lower + 1, len(values) - 1)] - values[lower])


def _replicate_rates(clusters: list[dict], replicates: int, seed: int) -> tuple[list, list]:
    rng = random.Random(seed)
    uas, las = [], []
    for _ in range(replicates):
        sampled = [clusters[rng.randrange(len(clusters))] for _ in clusters]
        denominator = sum(item["eligible_tokens"] for item in sampled)
        uas.append(sum(item["uas_correct"] for item in sampled) / denominator)
        las.append(sum(item["las_correct"] for item in sampled) / denominator)
    return uas, las


def score_uncertainty(reference_path: str, prediction_path: str, cluster_path: str,
                      *, seed: int = 0, replicates: int = 2000) -> dict:
    if type(seed) is not int or seed < 0 or seed >= 2 ** 64:
        raise ValueError("seed must be an integer in [0, 2**64)")
    if type(replicates) is not int or not MIN_REPLICATES <= replicates <= MAX_REPLICATES:
        raise ValueError(f"replicates must be an integer from {MIN_REPLICATES} to {MAX_REPLICATES}")
    # Keep the existing accuracy contract, including missing-gold diagnostics.
    baseline = SURFACE.score_annotations(reference_path, prediction_path, mode="accuracy")
    reference, prediction = SURFACE._load(reference_path), SURFACE._load(prediction_path)
    if (reference["sha256"] != baseline["inputs"]["reference_sha256"]
            or prediction["sha256"] != baseline["inputs"]["prediction_sha256"]):
        raise ValueError("annotation input changed during scoring")
    clusters, cluster_hash = _load_manifest(cluster_path, reference)
    counts = _cluster_counts(clusters, reference, prediction)
    eligible = [cluster for cluster in counts if cluster["eligible_tokens"]]
    if len(eligible) * replicates > MAX_CLUSTER_DRAWS:
        raise ValueError("requested bootstrap exceeds bounded cluster-draw budget; reduce replicates")
    denominator = sum(cluster["eligible_tokens"] for cluster in counts)
    for label in ("uas", "las"):
        observed = baseline["attachment"][label]
        if (observed["total"] != denominator
                or observed["correct"] != sum(cluster[f"{label}_correct"] for cluster in counts)):
            raise ValueError("surface scorer and cluster eligibility contracts disagree")
    rates = _replicate_rates(eligible, replicates, seed) if len(eligible) >= 2 else ([], [])
    intervals = {}
    for metric, values in zip(("uas", "las"), rates):
        values.sort()
        intervals[metric] = {
            **baseline["attachment"][metric], "confidence_level": .95,
            "lower": _percentile(values, .025) if values else None,
            "upper": _percentile(values, .975) if values else None,
            "interval_available": bool(values),
            "unavailable_reason": None if values else "fewer than two eligible clusters",
        }
    return {
        "contract": "canonical-surface-accuracy-cluster-bootstrap-diagnostic-v1",
        "protocol_frozen": False, "independence_certified": False,
        "inputs": {**baseline["inputs"], "cluster_manifest_sha256": cluster_hash,
                   "surface_scorer_sha256": hashlib.sha256(_SCRIPT.read_bytes()).hexdigest()},
        "method": {"name": "cluster bootstrap percentile95 with linear interpolation",
                   "sampling": "uniform eligible clusters with replacement; same number of clusters per replicate",
                   "weighting": "sum correct tokens / sum eligible tokens within each resample",
                   "seed": seed, "requested_replicates": replicates,
                   "completed_replicates": replicates if len(eligible) >= 2 else 0,
                   "eligible_cluster_draws_per_replicate": len(eligible)},
        "surface_tokens": len(reference["surface"]), "eligible_tokens": denominator,
        "excluded_tokens": len(reference["surface"]) - denominator,
        "cluster_counts": {"supplied": len(counts), "eligible": len(eligible),
                           "without_eligible_tokens": len(counts) - len(eligible)},
        "partial_reference_diagnostic_only": baseline["partial_reference_diagnostic_only"],
        "exclusions_and_missingness": baseline["attachment"]["exclusions_and_missingness"],
        "attachment": intervals, "clusters": counts,
        "limitations": [
            "Caller supplies the cluster manifest; whole-reference-sentence checks do not establish a frozen sampling protocol.",
            "Independent annotation/model evaluation, adjudication and quality-tier evidence are not certified.",
            "Accuracy-mode excludes reference-empty-head units and missing-gold labels; prediction-empty-head and missing-prediction cases remain errors.",
            "Clusters with no eligible tokens are reported and excluded from the resampling population.",
            "Few or homogeneous clusters can yield unstable or degenerate intervals; no normality, power or population representativeness claim is made.",
            "These intervals do not cover alpha, empty-node matching, secondary edges, boundary F1 or information status.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference")
    parser.add_argument("prediction")
    parser.add_argument("--clusters", required=True)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--replicates", type=int, default=2000)
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    temporary = None
    try:
        if args.out and Path(args.out).resolve() in {
            Path(args.reference).resolve(), Path(args.prediction).resolve(), Path(args.clusters).resolve(),
        }:
            raise ValueError("output must not overwrite an annotation input or cluster manifest")
        report = score_uncertainty(args.reference, args.prediction, args.clusters,
                                   seed=args.seed, replicates=args.replicates)
        payload = json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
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
