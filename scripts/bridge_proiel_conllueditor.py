#!/usr/bin/env python3
"""Create a PROIEL annotation proposal from explicit editor root-label decisions.

This narrowly bridges the observed ConlluEditor normalization HEAD=0/DEPREL=root.
No root relation is inferred from the original XML. Caller decision JSON pins
exact source/editor SHA256 and an unauthenticated actor, with one explicit
pred/parpred/voc choice per normalized root, keyed by SentenceId and TokenId.
All other bytes are retained; the existing strict importer remains authoritative.
No accepted annotation, human qualification or gold tier is created.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "python"))
from morpheus_toolkit.proiel_xml import editing_lock  # noqa: E402

_SPEC = importlib.util.spec_from_file_location("bridge_strict_import", Path(__file__).with_name("apply_proiel_conllu.py"))
STRICT = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(STRICT)
_HEX = re.compile(r"[a-f0-9]{64}\Z")
_ROOT_RELATIONS = {"pred", "parpred", "voc"}


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _json(raw):
    def unique(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"duplicate decision field {key}")
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=unique)


def _decisions(raw, source_hash, editor_hash):
    data = _json(raw)
    required = {"decision_version", "source_sha256", "editor_sha256", "actor", "root_relations"}
    if (not isinstance(data, dict) or set(data) != required or type(data["decision_version"]) is not int
            or data["decision_version"] != 1 or not isinstance(data["actor"], str) or not data["actor"].strip()
            or not isinstance(data["root_relations"], list)):
        raise ValueError("malformed explicit root decisions")
    if data["source_sha256"] != source_hash or data["editor_sha256"] != editor_hash:
        raise ValueError("root decisions do not bind this exact source and editor export")
    choices = {}
    for choice in data["root_relations"]:
        if (not isinstance(choice, dict) or set(choice) != {"sentence_id", "token_id", "relation"}
                or any(not isinstance(choice[field], str) or not choice[field] for field in choice)
                or choice["relation"] not in _ROOT_RELATIONS):
            raise ValueError("root choices require explicit sentence_id/token_id and pred/parpred/voc relation")
        key = choice["sentence_id"], choice["token_id"]
        if key in choices:
            raise ValueError("duplicate root choice identity")
        choices[key] = choice["relation"]
    return data, choices


def _correct(editor_raw: bytes, choices: dict) -> tuple[bytes, list]:
    editor_raw.decode("utf-8")  # Reject undecodable data, never guess encoding.
    lines, used, edits = [], set(), []
    for line_number, line in enumerate(editor_raw.splitlines(keepends=True), 1):
        ending = b"\r\n" if line.endswith(b"\r\n") else b"\n" if line.endswith(b"\n") else b""
        body = line[:-len(ending)] if ending else line
        if not body or body.startswith(b"#"):
            lines.append(line)
            continue
        columns = body.split(b"\t")
        if len(columns) != 10:
            raise ValueError("editor token rows must retain exactly ten fields")
        misc = STRICT._misc_fields(columns[9].decode("utf-8"))
        key = misc.get("SentenceId"), misc.get("TokenId")
        if None in key:
            raise ValueError("editor export must already retain SentenceId and TokenId MISC identity")
        if columns[6:8] == [b"0", b"root"]:
            if key in used:
                raise ValueError("duplicate normalized root identity in editor export")
            if key not in choices:
                raise ValueError(f"missing explicit normalized root choice for {key}")
            used.add(key)
            relation = choices[key]
            columns[7] = relation.encode("ascii")
            lines.append(b"\t".join(columns) + ending)
            edits.append({"line": line_number, "sentence_id": key[0], "token_id": key[1],
                          "from": "root", "to": relation, "head": "0"})
        else:
            lines.append(line)
    if set(choices) != used:
        raise ValueError("extra root choices target absent, non-normalized or nonroot rows")
    return b"".join(lines), edits


def bridge(xml: Path, editor: Path, decisions: Path, out_dir: Path, expected_source_sha256: str) -> dict:
    xml, editor, decisions, out_dir = map(Path, (xml, editor, decisions, out_dir))
    if not isinstance(expected_source_sha256, str) or not _HEX.fullmatch(expected_source_sha256):
        raise ValueError("expected source SHA256 must be explicit lowercase hex")
    if out_dir.exists() or out_dir.is_symlink():
        raise ValueError("immutable bridge proposal bundle already exists")
    with editing_lock(str(xml)):
        source_raw, editor_raw, decision_raw = xml.read_bytes(), editor.read_bytes(), decisions.read_bytes()
        source_hash, editor_hash = _hash(source_raw), _hash(editor_raw)
        if source_hash != expected_source_sha256:
            raise ValueError("stale original source SHA256")
        decision, choices = _decisions(decision_raw, source_hash, editor_hash)
        corrected, edits = _correct(editor_raw, choices)
        out_dir.parent.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(dir=out_dir.parent, prefix=".proiel-editor-bridge-"))
        reserved = published = False
        try:
            (stage / "editor.conllu").write_bytes(editor_raw)
            (stage / "root-decisions.json").write_bytes(decision_raw)
            (stage / "corrected.conllu").write_bytes(corrected)
            # Outer source lock is held; calling the internal helper avoids a
            # second flock while retaining all strict identity/graph validation.
            errors = STRICT._apply_conllu_locked(str(xml), str(stage / "corrected.conllu"),
                                                  str(stage / "proposal.xml"), "annotated")
            if errors:
                raise ValueError("strict importer refused bridge: " + "; ".join(errors))
            if (xml.read_bytes() != source_raw or editor.read_bytes() != editor_raw
                    or decisions.read_bytes() != decision_raw):
                raise ValueError("source, editor export or decisions changed during bridge validation")
            files = ["editor.conllu", "root-decisions.json", "corrected.conllu", "proposal.xml"]
            manifest = {"bridge_version": 1, "source_sha256": source_hash, "editor_sha256": editor_hash,
                        "decisions_sha256": _hash(decision_raw), "actor": decision["actor"],
                        "root_edits": edits, "files": {name: _hash((stage / name).read_bytes()) for name in files},
                        "acceptance_status": "proposal only; explicit operator choices; no human qualification or gold certification",
                        "quality_tier": "bronze", "source_status_changed": False,
                        "limitation": "Normalized root cells only; no missing metadata/identity repair or empty-primary editor bridge"}
            (stage / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
            out_dir.mkdir()
            reserved = True
            for name in files + ["manifest.json"]:
                os.replace(stage / name, out_dir / name)
            published = True
            return manifest
        finally:
            shutil.rmtree(stage)
            if reserved and not published:
                for name in ("manifest.json", "proposal.xml", "corrected.conllu", "root-decisions.json", "editor.conllu"):
                    (out_dir / name).unlink(missing_ok=True)
                out_dir.rmdir()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xml", required=True, type=Path)
    parser.add_argument("--editor", required=True, type=Path)
    parser.add_argument("--root-decisions", required=True, type=Path)
    parser.add_argument("--expected-source-sha256", required=True)
    parser.add_argument("--out-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        result = bridge(args.xml, args.editor, args.root_decisions, args.out_dir, args.expected_source_sha256)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except (OSError, ValueError, KeyError, TypeError, ET.ParseError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
