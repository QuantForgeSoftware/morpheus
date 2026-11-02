"""Native XML patch tests on independent synthetic annotations."""
from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import BOOKS, MorphToken, build_source, segment_sentences

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "apply_proiel_xml.py"
SPEC = importlib.util.spec_from_file_location("native_patch_test", SCRIPT)
NATIVE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(NATIVE)


@pytest.fixture
def sample(tmp_path):
    original, patch, output = [tmp_path / name for name in ("original.xml", "patch.xml", "out.xml")]
    token = MorphToken(BOOKS["61"], 1, 1, "N-", "----NSM-", "λόγος.", "λόγος.", "λόγος", "λόγος")
    build_source(segment_sentences([token]), str(original))
    tree = ET.parse(original)
    root = tree.getroot()
    root.insert(0, ET.Comment("original header note"))
    sentence = root.find(".//sentence")
    sentence.set("status", "annotated")
    sentence.set("annotated-by", "synthetic-person")
    surface = sentence.find("token")
    surface.set("relation", "xobj")
    surface.set("head-id", "2")
    surface.set("antecedent-id", "1")
    ET.SubElement(surface, "slash", {"target-id": "2", "relation": "xsub"})
    ET.SubElement(sentence, "token", {"id": "2", "empty-token-sort": "V", "relation": "pred"})
    tree.write(original, encoding="utf-8", xml_declaration=True)
    patch.write_bytes(original.read_bytes())
    return original, patch, output


def apply(sample, **kwargs):
    original, patch, output = sample
    digest = hashlib.sha256(original.read_bytes()).hexdigest()
    return NATIVE.apply_xml(str(original), str(patch), str(output), digest, **kwargs)


def edit(sample, action):
    tree = ET.ElementTree(NATIVE._parse(sample[1].read_bytes()))
    action(tree)
    tree.write(sample[1], encoding="utf-8", xml_declaration=True)


def test_unchanged_roundtrip_keeps_empty_secondary_and_metadata(sample):
    assert apply(sample) == []
    before = NATIVE._parse(sample[0].read_bytes())
    after = NATIVE._parse(sample[2].read_bytes())
    assert NATIVE._signature(before) == NATIVE._signature(after)
    assert after.find(".//token/slash").get("relation") == "xsub"
    assert after.findall(".//token")[1].get("empty-token-sort") == "V"


def test_annotation_edits_and_requested_status(sample):
    def changes(tree):
        first, empty = tree.findall(".//token")
        first.set("lemma", "νέος")
        first.set("part-of-speech", "A-")
        first.set("morphology", "-s---mnp-i")
        first.set("information-status", "new")
        empty.set("empty-token-sort", "C")
    edit(sample, changes)
    assert apply(sample, status="reviewed") == []
    result = ET.parse(sample[2])
    first, empty = result.findall(".//token")
    assert first.get("lemma") == "νέος"
    assert first.get("information-status") == "new"
    assert empty.get("empty-token-sort") == "C"
    assert result.find(".//sentence").get("status") == "reviewed"
    assert result.find(".//sentence").get("annotated-by") == "synthetic-person"


@pytest.mark.parametrize("change", [
    lambda root: root.find("source").set("id", "different"),
    lambda root: root.find(".//token").set("form", "different"),
    lambda root: root.find(".//token").set("citation-part", "elsewhere"),
    lambda root: root.find(".//token").set("presentation-after", "! "),
    lambda root: root.find(".//token").set("antecedent-id", "999"),
    lambda root: root.find(".//token").set("unexpected", "metadata"),
    lambda root: root.find(".//sentence").set("annotated-by", "different"),
    lambda root: root.find("source/title").__setattr__("text", "different"),
    lambda root: root.find(".//sentence").remove(root.find(".//token")),
    lambda root: root.find(".//sentence").append(ET.Element("token", {"id": "3"})),
])
def test_unsupported_changes_fail_without_output(sample, change):
    edit(sample, lambda tree: change(tree.getroot()))
    assert any("unsupported metadata" in error for error in apply(sample))
    assert not sample[2].exists()


@pytest.mark.parametrize("change", [
    lambda nodes: nodes[0].set("head-id", "999"),
    lambda nodes: nodes[1].set("head-id", "1"),
    lambda nodes: nodes[0].find("slash").set("target-id", "999"),
    lambda nodes: nodes[0].find("slash").set("relation", "bogus"),
    lambda nodes: nodes[0].find("slash").set("unexpected", "attribute"),
    lambda nodes: nodes[0].set("part-of-speech", "bogus"),
])
def test_invalid_annotation_does_not_overwrite_existing_output(sample, change):
    sample[2].write_bytes(b"keep existing output")
    edit(sample, lambda tree: change(tree.findall(".//token")))
    assert apply(sample)
    assert sample[2].read_bytes() == b"keep existing output"


def test_stale_sha_and_in_place_failure(sample):
    original = sample[0].read_bytes()
    assert NATIVE.apply_xml(str(sample[0]), str(sample[1]), str(sample[0]), "0" * 64)
    assert sample[0].read_bytes() == original
    edit(sample, lambda tree: tree.find(".//token").set("head-id", "999"))
    digest = hashlib.sha256(original).hexdigest()
    assert NATIVE.apply_xml(str(sample[0]), str(sample[1]), str(sample[0]), digest)
    assert sample[0].read_bytes() == original


def test_requested_xsd_validation_failure_leaves_no_output(sample, monkeypatch):
    monkeypatch.setattr(NATIVE, "validate_source", lambda path, xsd_path=None: [f"schema failed {xsd_path}"])
    assert apply(sample, schema="schema.xsd") == ["schema failed schema.xsd"]
    assert not sample[2].exists()
    assert not list(sample[2].parent.glob(".out.xml.*.xml"))


def test_patch_cannot_silently_add_document_metadata(sample):
    sample[1].write_bytes(b'<?xml version="1.0"?><!--outside-->' + sample[1].read_bytes().split(b'?>', 1)[1])
    assert any("document-level comments" in error for error in apply(sample))
    assert not sample[2].exists()


def test_token_order_change_rejected(sample):
    def swap(tree):
        sentence = tree.find(".//sentence")
        first = sentence.find("token")
        sentence.remove(first)
        sentence.append(first)
    edit(sample, swap)
    assert apply(sample)
    assert not sample[2].exists()


def test_original_change_during_validation_rejected(sample, monkeypatch):
    def race(path, xsd_path=None):
        sample[0].write_bytes(sample[0].read_bytes() + b"\n")
        return []
    monkeypatch.setattr(NATIVE, "validate_source", race)
    assert any("changed while" in error for error in apply(sample))
    assert not sample[2].exists()


@pytest.mark.parametrize("attribute,value", [
    ("part-of-speech", "bogus"), ("morphology", "bogus"), ("lemma", ""),
])
def test_empty_node_annotation_values_are_checked(sample, attribute, value):
    edit(sample, lambda tree: tree.findall(".//token")[1].set(attribute, value))
    assert apply(sample)
    assert not sample[2].exists()


def test_successful_in_place_update(sample):
    edit(sample, lambda tree: tree.find(".//token").set("lemma", "νέος"))
    digest = hashlib.sha256(sample[0].read_bytes()).hexdigest()
    assert NATIVE.apply_xml(str(sample[0]), str(sample[1]), str(sample[0]), digest) == []
    assert ET.parse(sample[0]).find(".//token").get("lemma") == "νέος"


@pytest.mark.parametrize('kind', ['comment', 'pi'])
@pytest.mark.parametrize('output_mode', ['new', 'existing', 'in-place'])
def test_token_metadata_whitespace_changes_are_immutable(sample, kind, output_mode):
    original, patch, output = sample
    root = NATIVE._parse(original.read_bytes())
    marker = ET.Comment(' ') if kind == 'comment' else ET.ProcessingInstruction('audit', 'note ')
    root.find('.//token').append(marker)
    ET.ElementTree(root).write(original, encoding='utf-8', xml_declaration=True)
    source_bytes = original.read_bytes()
    edited = NATIVE._parse(source_bytes)
    edited.find('.//token')[-1].text += ' '
    ET.ElementTree(edited).write(patch, encoding='utf-8', xml_declaration=True)
    if output_mode == 'in-place':
        output = original
    elif output_mode == 'existing':
        output.write_bytes(b'previous accepted result')
    errors = NATIVE.apply_xml(str(original), str(patch), str(output),
                              hashlib.sha256(source_bytes).hexdigest())
    assert any('unsupported metadata' in error for error in errors)
    assert original.read_bytes() == source_bytes
    if output_mode == 'new':
        assert not output.exists()
    elif output_mode == 'existing':
        assert output.read_bytes() == b'previous accepted result'
    else:
        assert output.read_bytes() == source_bytes


def test_indentation_only_patch_preserves_exact_comment_and_pi_contents(sample):
    original, patch, output = sample
    root = NATIVE._parse(original.read_bytes())
    token = root.find('.//token')
    token.extend([ET.Comment(' '), ET.ProcessingInstruction('audit', 'note ')])
    ET.ElementTree(root).write(original, encoding='utf-8', xml_declaration=True)
    edited = NATIVE._parse(original.read_bytes())
    ET.indent(edited, space='    ')
    ET.ElementTree(edited).write(patch, encoding='utf-8', xml_declaration=True)
    before = NATIVE._parse(original.read_bytes())
    assert NATIVE._signature(before) == NATIVE._signature(edited)
    assert apply(sample) == []
    after = NATIVE._parse(output.read_bytes())
    notes = lambda tree: [(child.tag, child.text) for child in tree.find('.//token')
                           if child.tag in {ET.Comment, ET.ProcessingInstruction}]
    assert notes(before) == notes(after)
