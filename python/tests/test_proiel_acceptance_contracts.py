"""Cross-tool acceptance/recovery integrity checks; synthetic declarations only."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import BOOKS, MorphToken, build_source, segment_sentences
from morpheus_toolkit.proiel_xml import parse_xml


def load(name, filename):
    path = Path(__file__).resolve().parents[2] / "scripts" / filename
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


STORE = load("acceptance_store", "proiel_proposal_store.py")
NATIVE = load("acceptance_native", "apply_proiel_xml.py")
BOUNDARY = load("acceptance_boundary", "edit_proiel_boundaries.py")
EMPTY = load("acceptance_empty", "insert_proiel_empty.py")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source(tmp_path, *, notes=False):
    xml = tmp_path / "base.xml"
    tokens = [MorphToken(BOOKS["61"], 1, 1, "N-", "----NSM-", word, word, word.rstrip("."), "α")
              for word in ("α", "β.", "γ.")]
    build_source(segment_sentences(tokens), str(xml), source_id="synthetic")
    if notes:
        root = parse_xml(xml.read_bytes())
        token = root.find(".//token")
        token.append(ET.Comment("independent synthetic token evidence"))
        token.append(ET.ProcessingInstruction("synthetic-review", "pending"))
        ET.ElementTree(root).write(xml)
    return xml


def queued(tmp_path):
    xml = source(tmp_path)
    store = tmp_path / "store"
    head = STORE.initialize(xml, store, 3)
    root = parse_xml(xml.read_bytes())
    root.find(".//token").set("lemma", "β")
    proposal_xml = tmp_path / "proposal.xml"
    ET.ElementTree(root).write(proposal_xml)
    proposal = STORE.enqueue(store, proposal_xml, 0, head["source_sha256"], ["1"])
    return xml, store, head, proposal


def decision(tmp_path, proposal, outcome="approve"):
    path = tmp_path / f"{outcome}.json"
    path.write_text(json.dumps({"decision_version": 1, "proposal_id": proposal["proposal_id"],
        "proposal_sha256": proposal["proposal_sha256"], "base_version": proposal["base_version"],
        "base_sha256": proposal["base_sha256"], "actor": "synthetic operator declaration",
        "decision": outcome, "evidence": {"note": "synthetic structure check; no human domain review"}}))
    return path


def test_recovery_does_not_commit_head_before_checking_immutable_proposal_audit_link(tmp_path, monkeypatch):
    _, store, head, proposal = queued(tmp_path)
    review = decision(tmp_path, proposal)
    real_write_head = STORE._write_head
    def crash(*args):
        raise OSError("synthetic crash before HEAD")
    monkeypatch.setattr(STORE, "_write_head", crash)
    with pytest.raises(OSError, match="before HEAD"):
        STORE.integrate(store, review, 0, head["source_sha256"])
    monkeypatch.setattr(STORE, "_write_head", real_write_head)
    before = (store / "HEAD.json").read_bytes()
    (store / "proposals" / f"{proposal['proposal_id']}.zip").unlink()
    with pytest.raises(ValueError, match="missing immutable proposal"):
        STORE.inspect(store)
    assert (store / "HEAD.json").read_bytes() == before, "failed recovery must not commit a dangling audit chain"


def test_rejection_record_integration_guard_must_link_to_real_accepted_history(tmp_path):
    _, store, head, proposal = queued(tmp_path)
    review = decision(tmp_path, proposal, "reject")
    STORE.integrate(store, review, 0, head["source_sha256"])
    path = store / "rejections" / f"{proposal['proposal_id']}.zip"
    files, _ = STORE._read_bundle(path)
    record = json.loads(files["provenance.json"])
    record["integration_guard"] = {"version": 999, "bundle_sha256": "0" * 64, "source_sha256": "0" * 64}
    files["provenance.json"] = STORE._bytes(record)
    path.write_bytes(STORE._archive(files))
    with pytest.raises(ValueError, match="guard|history|HEAD"):
        STORE.inspect(store)


def test_native_patch_after_structural_work_preserves_token_comments_and_pis(tmp_path):
    xml = source(tmp_path, notes=True)
    root = parse_xml(xml.read_bytes())
    root.find(".//token").set("lemma", "β")
    patch = tmp_path / "patch.xml"
    ET.ElementTree(root).write(patch)
    output = tmp_path / "edited.xml"
    assert NATIVE.apply_xml(str(xml), str(patch), str(output), digest(xml)) == []
    result = parse_xml(output.read_bytes())
    before_children = [(child.tag, child.text) for child in parse_xml(xml.read_bytes()).find(".//token")]
    assert [(child.tag, child.text) for child in result.find(".//token")] == before_children
    assert result.find(".//token").get("lemma") == "β"


def test_shared_registry_keeps_sentence_and_new_empty_identity_namespaces_distinct(tmp_path):
    xml = source(tmp_path, notes=True)
    registry = tmp_path / "ids"
    initialized = BOUNDARY.registry_api.initialize(xml, registry)
    plan = tmp_path / "boundary.json"
    plan.write_text(json.dumps({"plan_version": 1, "operations": [
        {"type": "split", "sentence_id": "1", "before_token_ids": ["2"]}]}))
    split_dir = tmp_path / "split"
    split = BOUNDARY.edit(xml, plan, registry, digest(xml), initialized["head"]["sha256"], "split-one", split_dir)
    split_xml = split_dir / "edited.xml"
    split_root = parse_xml(split_xml.read_bytes())
    # New sentence IDs3/4 intentionally overlap existing token3/new token4.
    assert [sentence.get("id") for sentence in split_root.findall(".//sentence")] == ["3", "4", "2"]
    empty_plan = tmp_path / "empty.json"
    empty_plan.write_text(json.dumps({"plan_version": 1, "nodes": [
        {"label": "new:verb", "sentence_id": "3", "after_token_id": "1",
         "empty-token-sort": "V", "head": None, "relation": "pred"}],
        "reattachments": [{"token_id": "1", "head": "new:verb", "relation": "sub"}]}))
    empty_dir = tmp_path / "empty"
    inserted = EMPTY.insert(split_xml, empty_plan, registry, digest(split_xml),
                            split["allocation_receipt"]["head"]["sha256"], "empty-one", empty_dir)
    assert inserted["new_nodes"][0]["token_id"] == "4"
    root = parse_xml((empty_dir / "edited.xml").read_bytes())
    EMPTY.registry_api.validate_xml_membership(root, registry)
    assert len({token.get("id") for token in root.findall(".//token")}) == 4
    assert len({sentence.get("id") for sentence in root.findall(".//sentence")}) == 3
    assert [(child.tag, child.text) for child in root.find(".//token[@id='1']")] == [
        (child.tag, child.text) for child in parse_xml(xml.read_bytes()).find(".//token")]

    cli = os.environ.get("PROIEL_TEST_CLI")
    if cli:
        checked = subprocess.run([cli, "validate", str(empty_dir / "edited.xml")],
                                 text=True, capture_output=True)
        assert checked.returncode == 0, checked.stdout + checked.stderr
