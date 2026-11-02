"""Explicit operator root choices bridge normalization without core relaxation."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import BOOKS, MorphToken, build_source, segment_sentences
from morpheus_toolkit.proiel_xml import parse_xml

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / file)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


BRIDGE = load("operator_editor_bridge", "bridge_proiel_conllueditor.py")
EXPORT = load("operator_edit_export", "validate_proiel_gnt.py")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def sample(tmp_path):
    xml, editor, decisions = [tmp_path / name for name in ("source.xml", "editor.conllu", "choices.json")]
    words = ["α", "β.", "γ", "δ."]
    tokens = [MorphToken(BOOKS["61"], 1, 1, "N-", "----NSM-", word, word, word.rstrip("."), "α") for word in words]
    build_source(segment_sentences(tokens), str(xml), source_id="synthetic")
    root = parse_xml(xml.read_bytes())
    for sentence in root.findall(".//sentence"):
        sentence.set("status", "annotated")
    a, b, c, d = root.findall(".//token")
    a.set("head-id", "2"); a.set("relation", "sub")
    b.set("relation", "pred"); c.set("relation", "voc"); d.set("relation", "pred")
    ET.ElementTree(root).write(xml)
    EXPORT._write_conllu(parse_xml(xml.read_bytes()), str(editor))
    lines = []
    for line in editor.read_text().splitlines(keepends=True):
        if line and not line.startswith("#") and line.strip():
            body = line.rstrip("\n").split("\t")
            if body[6] == "0":
                body[7] = "root"
            if "TokenId=1|" in body[9]:
                body[2] = "β#synthetic-edit"
                body[9] += "|InfoStatus=new"
            line = "\t".join(body) + "\n"
        lines.append(line)
    editor.write_text("".join(lines))
    data = {"decision_version": 1, "source_sha256": digest(xml), "editor_sha256": digest(editor),
            "actor": "synthetic operator; unauthenticated; no domain review",
            "root_relations": [{"sentence_id": "1", "token_id": "2", "relation": "pred"},
                               {"sentence_id": "2", "token_id": "3", "relation": "voc"},
                               {"sentence_id": "2", "token_id": "4", "relation": "pred"}]}
    decisions.write_text(json.dumps(data))
    return xml, editor, decisions


def run(sample, tmp_path):
    return BRIDGE.bridge(*sample, tmp_path / "bundle", digest(sample[0]))


def mutate_decisions(sample, action):
    data = json.loads(sample[2].read_text()); action(data)
    sample[2].write_text(json.dumps(data))


def mutate_editor(sample, action):
    text = sample[1].read_text(); sample[1].write_text(action(text))
    mutate_decisions(sample, lambda data: data.update(editor_sha256=digest(sample[1])))


def test_explicit_choices_preserve_all_other_bytes_and_create_only_proposal(sample, tmp_path):
    source_before = sample[0].read_bytes()
    manifest = run(sample, tmp_path)
    bundle = tmp_path / "bundle"
    assert (bundle / "editor.conllu").read_bytes() == sample[1].read_bytes()
    assert (bundle / "root-decisions.json").read_bytes() == sample[2].read_bytes()
    old_lines = sample[1].read_bytes().splitlines(keepends=True)
    new_lines = (bundle / "corrected.conllu").read_bytes().splitlines(keepends=True)
    assert len(old_lines) == len(new_lines)
    replacements = 0
    for old, new in zip(old_lines, new_lines):
        if old == new:
            continue
        before, after = old.split(b"\t"), new.split(b"\t")
        assert before[:7] == after[:7] and before[8:] == after[8:]
        assert before[7] == b"root" and after[7] in {b"pred", b"voc"}
        replacements += 1
    assert replacements == 3
    assert manifest["quality_tier"] == "bronze"
    assert len(manifest["root_edits"]) == 3
    result = parse_xml((bundle / "proposal.xml").read_bytes())
    assert result.find(".//token").get("lemma") == "β#synthetic-edit"
    assert result.find(".//token").get("information-status") == "new"
    assert result.find(".//token[@id='3']").get("relation") == "voc"
    assert sample[0].read_bytes() == source_before
    for name, expected in manifest["files"].items():
        assert digest(bundle / name) == expected
    with pytest.raises(ValueError, match="already exists"):
        run(sample, tmp_path)


@pytest.mark.parametrize("defect", ["missing", "extra", "duplicate", "nonroot", "invalid-label", "actor", "source", "export"])
def test_choices_fail_closed_without_defaults_or_inferred_previous_labels(sample, tmp_path, defect):
    def change(data):
        if defect == "missing": data["root_relations"].pop()
        elif defect == "extra": data["root_relations"].append({"sentence_id":"9","token_id":"99","relation":"pred"})
        elif defect == "duplicate": data["root_relations"].append(data["root_relations"][0])
        elif defect == "nonroot": data["root_relations"].append({"sentence_id":"1","token_id":"1","relation":"sub"})
        elif defect == "invalid-label": data["root_relations"][0]["relation"] = "root"
        elif defect == "actor": data["actor"] = ""
        elif defect == "source": data["source_sha256"] = "0" * 64
        else: data["editor_sha256"] = "0" * 64
    mutate_decisions(sample, change)
    with pytest.raises(ValueError): run(sample, tmp_path)
    assert not (tmp_path / "bundle").exists()


def test_nonroot_choice_with_allowed_label_also_rejected(sample, tmp_path):
    mutate_decisions(sample, lambda data: data["root_relations"].append({"sentence_id":"1","token_id":"1","relation":"pred"}))
    with pytest.raises(ValueError, match="nonroot"):
        run(sample, tmp_path)


def test_operator_choice_is_never_inferred_from_previous_root_relation(sample, tmp_path):
    # Explicit parpred differs from previous pred; the bridge obeys the bound
    # declaration while asserting neither semantic correctness nor human review.
    mutate_decisions(sample, lambda data: data["root_relations"][0].update(relation="parpred"))
    run(sample, tmp_path)
    assert parse_xml((tmp_path / "bundle/proposal.xml").read_bytes()).find(".//token[@id='2']").get("relation") == "parpred"


@pytest.mark.parametrize("defect", ["fingerprint", "id-loss", "form", "split", "invalid-graph", "unsupported-field"])
def test_strict_identity_graph_and_field_contract_is_not_relaxed(sample, tmp_path, defect):
    def change(text):
        if defect == "fingerprint": return "\n".join(text.splitlines()[1:]) + "\n"
        if defect == "id-loss": return text.replace("TokenId=1|", "")
        if defect == "form": return text.replace("1\tα\t", "1\tchanged\t", 1)
        if defect == "split": return text.replace("2\tβ\t", "3\tβ\t", 1)
        if defect == "unsupported-field": return text.replace("Citation=", "Unknown=", 1)
        rows = text.splitlines(keepends=True)
        for index,line in enumerate(rows):
            if line.startswith("1\t"):
                columns = line.rstrip("\n").split("\t");columns[6] = "1";rows[index] = "\t".join(columns) + "\n";break
        return "".join(rows)
    mutate_editor(sample, change)
    with pytest.raises(ValueError): run(sample, tmp_path)
    assert not (tmp_path / "bundle").exists()
    assert not list(tmp_path.glob(".proiel-editor-bridge-*"))


def test_stale_expected_raw_source_is_refused(sample, tmp_path):
    with pytest.raises(ValueError, match="stale"):
        BRIDGE.bridge(*sample, tmp_path / "bundle", "0" * 64)
    assert not (tmp_path / "bundle").exists()


def test_publication_failure_removes_partial_bundle_and_keeps_inputs(sample, tmp_path, monkeypatch):
    before = [path.read_bytes() for path in sample]
    original_replace = BRIDGE.os.replace
    def fail_manifest(a,b):
        if Path(b).name == "manifest.json":raise OSError("synthetic manifest failure")
        return original_replace(a,b)
    monkeypatch.setattr(BRIDGE.os,"replace",fail_manifest)
    with pytest.raises(OSError):run(sample,tmp_path)
    assert not (tmp_path / "bundle").exists()
    assert before == [path.read_bytes() for path in sample]


def test_crlf_comments_and_nonroot_cells_are_not_reformatted(sample, tmp_path):
    sample[1].write_bytes(sample[1].read_bytes().replace(b"\n", b"\r\n"))
    mutate_decisions(sample,lambda data:data.update(editor_sha256=digest(sample[1])))
    run(sample,tmp_path)
    corrected=(tmp_path / "bundle/corrected.conllu").read_bytes()
    assert corrected.count(b"\r\n")==sample[1].read_bytes().count(b"\r\n")
    assert corrected.splitlines()[0]==sample[1].read_bytes().splitlines()[0]


def test_cli_requires_decisions_and_raw_source_guard(sample,tmp_path):
    with pytest.raises(SystemExit):BRIDGE.main(["--xml",str(sample[0])])
    assert BRIDGE.main(["--xml",str(sample[0]),"--editor",str(sample[1]),"--root-decisions",str(sample[2]),
                        "--expected-source-sha256",digest(sample[0]),"--out-dir",str(tmp_path / "bundle")])==0


@pytest.mark.parametrize("which", [0, 1, 2])
def test_changed_bound_input_during_validation_is_not_published(sample, tmp_path, monkeypatch, which):
    original = BRIDGE.STRICT._apply_conllu_locked
    def changed(*args, **kwargs):
        errors = original(*args, **kwargs)
        sample[which].write_bytes(sample[which].read_bytes() + b"\n")
        return errors
    monkeypatch.setattr(BRIDGE.STRICT, "_apply_conllu_locked", changed)
    with pytest.raises(ValueError, match="changed during"):
        run(sample, tmp_path)
    assert not (tmp_path / "bundle").exists()


def test_optional_actual_recorded_synthetic_editor_export(tmp_path):
    import os
    folder = os.environ.get("PROIEL_EDITOR_PROOF")
    if not folder:
        pytest.skip("set PROIEL_EDITOR_PROOF to the recorded synthetic-only editor proof directory")
    proof = Path(folder)
    xml, editor, choices = proof / "source.xml", proof / "assigned.conllu.2", proof / "synthetic-root-decisions.json"
    before = parse_xml(xml.read_bytes())
    assert before.find("source").get("id") == "synthetic-constructed-draft"
    assert "synthetic" in json.loads(choices.read_text())["actor"]
    manifest = BRIDGE.bridge(xml, editor, choices, tmp_path / "actual", digest(xml))
    assert len(manifest["root_edits"]) == 6
    after = parse_xml((tmp_path / "actual/proposal.xml").read_bytes())
    assert after.find(".//token[@id='1']").get("lemma") == "ἵππος#synthetic-trial"
    assert after.find(".//token[@id='1']").get("information-status") == "new"
    assert after.find(".//token[@id='3']").get("head-id") == "4"
    native = load("bridge_actual_native", "apply_proiel_xml.py")
    for sid in ("3", "4", "5"):
        assert native._signature(before.find(f".//sentence[@id='{sid}']")) == native._signature(after.find(f".//sentence[@id='{sid}']"))
