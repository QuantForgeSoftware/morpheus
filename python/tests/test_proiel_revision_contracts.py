"""Adversarial cross-tool identity checks added during revision review."""
from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import BOOKS, MorphToken, build_source, read_morphgnt_dir, segment_sentences, validate_source


def module(name, script):
    path = Path(__file__).resolve().parents[2] / "scripts" / script
    spec = importlib.util.spec_from_file_location(name, path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


NATIVE = module("revision_native", "apply_proiel_xml.py")
QUEUE = module("revision_mapping_queue", "review_proiel_mapping.py")


def source(tmp_path):
    path = tmp_path / "source.xml"
    token = MorphToken(BOOKS["61"], 1, 1, "N-", "----NSM-", "α.", "α.", "α", "α")
    build_source(segment_sentences([token]), str(path), status="annotated")
    tree = ET.parse(path)
    tree.find(".//token").set("relation", "pred")
    tree.write(path)
    return path


@pytest.mark.parametrize("location", ["source", "div"])
def test_hidden_identity_nodes_are_not_silently_exempt_from_validation(tmp_path, location):
    xml = source(tmp_path)
    tree = ET.parse(xml)
    wrapper = ET.SubElement(tree.find(f".//{location}"), "unsupported-wrapper")
    ET.SubElement(wrapper, "token", {"id": "9", "empty-token-sort": "V", "relation": "pred"})
    tree.write(xml)
    original = xml.read_bytes()
    patch = tmp_path / "patch.xml"
    tree.find(".//token[@id='9']").set("head-id", "999")
    tree.write(patch)
    output = tmp_path / "out.xml"
    errors = NATIVE.apply_xml(str(xml), str(patch), str(output), hashlib.sha256(original).hexdigest())
    assert errors, "native patches must not publish unvalidated hidden identity nodes"
    assert not output.exists()
    assert xml.read_bytes() == original


def test_mapping_bundle_record_origin_and_canonical_xml_agree(tmp_path):
    directory = tmp_path / "corpus"
    directory.mkdir()
    # Source reference prefixes are NT ordinals; filenames use 61-based book codes.
    (directory / "61-test-morphgnt.txt").write_text(
        "010101 P- -------- α α α α\n\n010201 N- ----NSM- β. β. β β\n")
    (directory / "62-test-morphgnt.txt").write_text(
        "020101 C- -------- γ. γ. γ γ\n")
    out = tmp_path / "queue"
    QUEUE.prepare(directory, out)
    tokens = list(read_morphgnt_dir(str(directory)))
    xml = tmp_path / "full.xml"
    build_source(segment_sentences(tokens), str(xml))
    assert validate_source(str(xml)) == []
    import json
    nodes = {node.get("id"): node for node in ET.parse(xml).findall(".//token")}
    rows = [json.loads(line) for line in (out / "queue.jsonl").read_text().splitlines()]
    assert [(row["token_id"], row["input"]["file"], row["input"]["line"]) for row in rows] == [
        ("2", "61-test-morphgnt.txt", 3), ("3", "62-test-morphgnt.txt", 1)]
    for row in rows:
        node = nodes[row["token_id"]]
        assert node.get("citation-part") == row["citation"]
        assert node.get("form") == row["mapped"]["form"]
        assert node.get("part-of-speech") == row["mapped"]["part-of-speech"]
        assert node.get("morphology") == row["mapped"]["morphology"]


@pytest.mark.parametrize("version", ["2.0", "3.0"])
def test_editing_exchange_refuses_unreviewed_schema_versions(tmp_path, version, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    xml = source(tmp_path)
    tree = ET.parse(xml)
    tree.getroot().set("schema-version", version)
    tree.write(xml)
    patch = tmp_path / "patch.xml"
    patch.write_bytes(xml.read_bytes())
    output = tmp_path / "out.xml"
    native_errors = NATIVE.apply_xml(str(xml), str(patch), str(output),
                                    hashlib.sha256(xml.read_bytes()).hexdigest())
    assert any("2.1" in error for error in native_errors)
    assert not output.exists()
    importer = module("revision_conllu", "apply_proiel_conllu.py")
    empty_patch = tmp_path / "empty.conllu"
    empty_patch.write_text("")
    errors = importer.apply_conllu(str(xml), str(empty_patch), str(output), "annotated")
    assert any("2.1" in error for error in errors)
    assert not output.exists()
    exporter = module("revision_exporter", "validate_proiel_gnt.py")
    exported = tmp_path / "export.conllu"
    with pytest.raises(ValueError, match="2.1"):
        exporter._write_conllu(tree.getroot(), str(exported))
    assert not exported.exists()


def test_nested_proiel_cannot_make_its_source_look_like_a_direct_root_child(tmp_path):
    import copy
    xml = source(tmp_path)
    tree = ET.parse(xml)
    nested = ET.SubElement(tree.getroot(), "proiel", {"schema-version": "2.1"})
    extra_source = copy.deepcopy(tree.find("source"))
    extra_source.set("id", "hidden-other-source")
    nested.append(extra_source)
    tree.write(xml)
    errors = validate_source(str(xml))
    assert any("source outside root/direct source hierarchy" in error for error in errors)
