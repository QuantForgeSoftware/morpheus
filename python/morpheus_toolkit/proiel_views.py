"""Explicit public surface projections, distinct from editable PROIEL exchange.

Column sources: https://universaldependencies.org/format.html and Buchholz &
Marsi (2006), https://aclanthology.org/W06-2920.pdf, section3. PROIEL labels are
retained; a ten-column view is not a certified UD treebank or editable XML.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unicodedata
from urllib.parse import quote
import xml.etree.ElementTree as ET

from .proiel import _FEATS, _FEAT_VALUES, upos_for_pos, validate_source
from .proiel_xml import parse_xml

VERSION = 1
_MISC_ATTRIBUTES = {
    "information-status": "InfoStatus", "antecedent-id": "AntecedentId",
    "contrast-group": "ContrastGroup", "foreign-ids": "ForeignIds",
    "alignment-id": "AlignmentId", "presentation-before": "PresentationBefore",
    "presentation-after": "PresentationAfter",
}
_ALLOWED_ATTRIBUTES = {"id", "form", "lemma", "part-of-speech", "morphology", "citation-part",
                       "head-id", "relation", "empty-token-sort", *_MISC_ATTRIBUTES}
_COLUMNS = {
    "conllu": ["ID", "FORM", "LEMMA", "UPOS", "XPOS", "FEATS", "HEAD", "DEPREL", "DEPS", "MISC"],
    "conllx": ["ID", "FORM", "LEMMA", "CPOSTAG", "POSTAG", "FEATS", "HEAD", "DEPREL", "PHEAD", "PDEPREL"],
}


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _json(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def _lexical(value: str, identity, name: str) -> str:
    if not value or value == "_" or any(char.isspace() or ord(char) < 32 for char in value):
        raise ValueError(f"{identity}: {name} contains an empty/dummy/whitespace delimiter value")
    if unicodedata.normalize("NFC", value) != value:
        raise ValueError(f"{identity}: {name} must already be NFC; source values are never silently normalized")
    return value


def _features(token, identity, losses, *, omitted=False):
    values = []
    morphology = token.get("morphology")
    if morphology is None:
        return "_"
    for value, (field, name) in zip(morphology, _FEATS):
        if value == "-":
            continue
        projected = _FEAT_VALUES[name].get(value)
        if omitted or projected is None:
            losses.append({"kind": "morphology_feature", **identity, "attribute": "morphology",
                           "field": field, "value": value,
                           "reason": "omitted_empty_node" if omitted else "no_declared_feature_projection"})
        else:
            values.append(f"{name}={','.join(sorted(projected.split(','), key=str.casefold))}")
    return "|".join(sorted(values, key=str.casefold)) or "_"


def render_view(xml_path: str | Path, *, format="conllu", loss_policy="error") -> tuple[bytes, dict]:
    if format not in _COLUMNS or loss_policy not in {"error", "surface"}:
        raise ValueError("format must be conllu/conllx and loss policy must be error/surface")
    path = Path(xml_path)
    raw = path.read_bytes()
    root = parse_xml(raw)
    if root.tag != "proiel" or root.get("schema-version") != "2.1":
        raise ValueError("public views require identified PROIEL XML2.1 input")
    errors = validate_source(str(path))
    if errors:
        raise ValueError("invalid source: " + "; ".join(errors[:5]))
    if path.read_bytes() != raw:
        raise ValueError("source changed during view validation")
    lines, losses, identities, sidecar = [], [], [], []
    surface_count = sentence_count = 0
    for source in root.findall("source"):
        source_id = source.get("id")
        for sentence in source.findall("./div/sentence"):
            sid = sentence.get("id")
            all_tokens = sentence.findall("token")
            tokens = [token for token in all_tokens if token.get("form") is not None]
            indices = {token.get("id"): index for index, token in enumerate(tokens, 1)}
            for xml_index, token in enumerate(all_tokens, 1):
                identity = {"source_id": source_id, "sentence_id": sid, "token_id": token.get("id")}
                unknown = set(token.attrib) - _ALLOWED_ATTRIBUTES
                if unknown:
                    raise ValueError(f"{identity}: unsupported token attributes {sorted(unknown)}")
                omitted = token.get("form") is None
                if omitted:
                    losses.append({"kind": "empty_node", **identity, "xml_token_index": xml_index,
                                   "attributes": dict(token.attrib)})
                    for attribute in ("lemma", "part-of-speech", *_MISC_ATTRIBUTES):
                        if attribute in token.attrib:
                            losses.append({"kind": "token_attribute", **identity, "attribute": attribute,
                                           "value": token.get(attribute), "reason": "omitted_empty_node"})
                    _features(token, identity, losses, omitted=True)
                    if token.get("relation") is not None:
                        losses.append({"kind": "primary_edge", **identity, "head_id": token.get("head-id"),
                                       "relation": token.get("relation"), "reason": "omitted_empty_dependent"})
                for child in token:
                    if child.tag == "slash":
                        losses.append({"kind": "secondary_edge", **identity, "target_id": child.get("target-id"),
                                       "relation": child.get("relation"), "reason": "surface_view_has_no_secondary_graph"})
                    elif child.tag in {ET.Comment, ET.ProcessingInstruction}:
                        losses.append({"kind": "token_child_metadata", **identity,
                                       "xml": ET.tostring(child, encoding="unicode")})
            if not tokens:
                losses.append({"kind": "sentence_without_surface", "source_id": source_id, "sentence_id": sid})
                continue
            sentence_count += 1
            if format == "conllu":
                sent_id = quote(source_id, safe="") + ":" + quote(sid, safe="")
                lines.extend([f"# sent_id = {sent_id}", "# relation_inventory = PROIEL (not UD)"])
            for token in tokens:
                tid = token.get("id")
                identity = {"source_id": source_id, "sentence_id": sid, "token_id": tid}
                form = _lexical(token.get("form"), identity, "form")
                lemma = _lexical(token.get("lemma"), identity, "lemma")
                pos = token.get("part-of-speech")
                relation = token.get("relation")
                annotated = sentence.get("status") in {"annotated", "reviewed"} and relation is not None
                head = token.get("head-id")
                if not annotated:
                    projected_head, projected_relation = "_", "_"
                elif head is None:
                    projected_head, projected_relation = "0", relation
                elif head in indices:
                    projected_head, projected_relation = str(indices[head]), relation
                else:
                    projected_head, projected_relation = "_", relation
                    losses.append({"kind": "primary_edge", **identity, "head_id": head, "relation": relation,
                                   "reason": "surface_dependent_head_is_omitted_empty", "projected_head": "_"})
                features = _features(token, identity, losses)
                mapping = {**identity, "sentence_index": sentence_count, "row_id": indices[tid],
                           "citation": token.get("citation-part"), "original_attributes": dict(token.attrib)}
                identities.append(mapping)
                preserved = {key: value for key, value in token.attrib.items()
                             if key in {"citation-part", "presentation-before", "presentation-after"}}
                if format == "conllu":
                    misc = {"SourceId": source_id, "SentenceId": sid, "TokenId": tid,
                            "Citation": token.get("citation-part")}
                    misc.update({_MISC_ATTRIBUTES[key]: token.get(key) for key in _MISC_ATTRIBUTES if key in token.attrib})
                    final = "|".join(f"{key}={quote(value, safe='')}" for key, value in sorted(misc.items()))
                    ending = ["_", final]
                else:
                    for attribute in ("information-status", "antecedent-id", "contrast-group", "foreign-ids", "alignment-id"):
                        if attribute in token.attrib:
                            losses.append({"kind": "token_attribute", **identity, "attribute": attribute,
                                           "value": token.get(attribute), "reason": "CoNLL-X_has_no_MISC_column"})
                    ending = ["_", "_"]
                    sidecar.append({**identity, "attributes": preserved})
                row = [str(indices[tid]), form, lemma, upos_for_pos(pos), pos, features,
                       projected_head, projected_relation, *ending]
                lines.append("\t".join(row))
                surface_count += 1
            lines.append("")
    if not surface_count:
        raise ValueError("no surface tokens available for public projection")
    if losses and loss_policy == "error":
        kinds = sorted({loss["kind"] for loss in losses})
        raise ValueError(f"public view would lose {len(losses)} items ({', '.join(kinds)}); explicit loss-policy=surface required")
    # An additional LF makes the final sentence separator a true blank line.
    view = ("\n".join(lines) + "\n").encode("utf-8")
    skeleton = copy.deepcopy(root)
    for sentence in skeleton.findall(".//sentence"):
        for token in sentence.findall("token"):
            sentence.remove(token)
    report = {
        "view_version": VERSION, "format": format, "columns": _COLUMNS[format],
        "input_sha256": _hash(raw), "loss_policy": loss_policy,
        "surface_tokens": surface_count, "surface_sentences": sentence_count,
        "losses": losses, "loss_count": len(losses), "identities": identities,
        "sidecar_only_token_metadata": sidecar,
        "source_sentence_metadata_xml_without_tokens": ET.tostring(skeleton, encoding="unicode"),
        "conllu_misc_encoding": "UTF8 percent-encoding per value; decode percent escapes once",
        "syntax_inventory": "PROIEL relations retained verbatim; not standard UD relation labels",
        "coarse_pos_projection": "existing upos_for_pos coarse mapping; no new mapping policy inferred",
        "feature_projection": "declared PROIEL-to-feature strings, including project extensions; names and multi-values sorted",
        "standards": {"conllu": "https://universaldependencies.org/format.html",
                      "conllx": "https://aclanthology.org/W06-2920.pdf"},
        "limitations": ["Public surface projection, not editable authoritative exchange or a certified UD treebank.",
                        "PROIEL relations are not converted to UD; unknown heads and multiple virtual-root dependents may occur.",
                        "Empty-headed surface dependents keep HEAD=_; no roots or replacement heads are fabricated.",
                        "Source/sentence XML metadata and original surface attributes are audit sidecars, not CoNLL columns.",
                        "Punctuation stays in presentation metadata; no punctuation tokens or reconstructed text comment are fabricated.",
                        "This bundle does not claim a complete lossless XML/graph roundtrip, annotation approval or a frozen linguistic mapping."],
    }
    return view, report


def _bundle_files(xml, format, loss_policy):
    view, report = render_view(xml, format=format, loss_policy=loss_policy)
    name = "view.conllu" if format == "conllu" else "view.conll"
    report_raw = _json(report)
    manifest = {"bundle_version": VERSION, "input_sha256": report["input_sha256"],
                "format": format, "loss_policy": loss_policy,
                "files": {name: _hash(view), "loss-report.json": _hash(report_raw)}}
    return {name: view, "loss-report.json": report_raw, "manifest.json": _json(manifest)}


def export_bundle(xml: str | Path, out: str | Path, *, format="conllu", loss_policy="error") -> dict:
    xml, out = Path(xml), Path(out)
    if out.exists() or out.is_symlink():
        raise ValueError("immutable public-view bundle already exists")
    files = _bundle_files(xml, format, loss_policy)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.mkdir()
    created, temporary = [], None
    try:
        for name in [key for key in files if key != "manifest.json"] + ["manifest.json"]:
            with tempfile.NamedTemporaryFile(dir=out, prefix=".view-", delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(files[name])
                handle.flush()
                os.fsync(handle.fileno())
            target = out / name
            os.link(temporary, target)
            created.append(target)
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


def verify_bundle(xml: str | Path, bundle: str | Path) -> dict:
    bundle = Path(bundle)
    if bundle.is_symlink() or not bundle.is_dir() or (bundle / "manifest.json").is_symlink():
        raise ValueError("public-view bundle must be a real directory with regular files")
    manifest = json.loads((bundle / "manifest.json").read_bytes())
    if (not isinstance(manifest, dict) or set(manifest) != {"bundle_version", "input_sha256", "format", "loss_policy", "files"}
            or type(manifest["bundle_version"]) is not int or manifest["bundle_version"] != VERSION):
        raise ValueError("malformed public-view manifest")
    expected = _bundle_files(xml, manifest["format"], manifest["loss_policy"])
    if {path.name for path in bundle.iterdir()} != set(expected):
        raise ValueError("unexpected/missing public-view files")
    if any((bundle / name).is_symlink() or (bundle / name).read_bytes() != raw for name, raw in expected.items()):
        raise ValueError("public-view bundle or source differs from deterministic export")
    return json.loads(expected["manifest.json"])
