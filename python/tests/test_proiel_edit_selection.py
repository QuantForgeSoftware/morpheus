"""Whole-source-bound strict edit selections preserve unrelated native graphs."""
from __future__ import annotations

import copy
import importlib.util
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import BOOKS, MorphToken, build_source, segment_sentences, validate_source
from morpheus_toolkit.proiel_xml import parse_xml

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(SCRIPTS))


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


EXPORT = load("selected_export_test", "validate_proiel_gnt.py")
IMPORT = load("selected_import_test", "apply_proiel_conllu.py")
NATIVE = load("selected_native_test", "apply_proiel_xml.py")


@pytest.fixture
def source(tmp_path):
    xml = tmp_path / "source.xml"
    tokens = [MorphToken(BOOKS["61"], 1, 1, "N-", "----NSM-", word, word, word.rstrip("."), "α")
              for word in ("α", "β.", "γ.")]
    build_source(segment_sentences(tokens), str(xml), source_id="synthetic")
    root = parse_xml(xml.read_bytes())
    root.insert(0, ET.Comment("whole-source provenance"))
    first, second = root.findall(".//sentence")
    second.set("status", "annotated")
    second.set("annotated-by", "synthetic preserved worker")
    second.insert(0, ET.ProcessingInstruction("review", "pending"))
    existing = second.find("token")
    existing.set("head-id", "4")
    existing.set("relation", "xobj")
    ET.SubElement(existing, "slash", {"target-id": "4", "relation": "xsub"})
    empty = ET.SubElement(second, "token", {"id": "4", "empty-token-sort": "V", "relation": "pred"})
    empty.append(ET.Comment("token-local synthetic evidence"))
    ET.ElementTree(root).write(xml)
    assert validate_source(str(xml)) == []
    return xml


def edited_rows(path):
    lines, count = [], 0
    for line in path.read_text().splitlines():
        if line and not line.startswith("#"):
            row = line.split("\t")
            count += 1
            row[2] = "δ"
            row[6] = "0" if count == 1 else "1"
            row[7] = "pred" if count == 1 else "sub"
            line = "\t".join(row)
        lines.append(line)
    path.write_text("\n".join(lines) + "\n")


def test_selected_export_import_keeps_entire_source_identity_and_untouched_native_graph(source, tmp_path):
    original = source.read_bytes()
    root = parse_xml(original)
    untouched = copy.deepcopy(root.findall(".//sentence")[1])
    patch = tmp_path / "selection.conllu"
    EXPORT._write_conllu(root, str(patch), sentence_ids=["1"])
    text = patch.read_text()
    assert text.count("# source_sha256 = ") == 1
    assert IMPORT.source_fingerprint(root) in text
    assert "SentenceId=1" in text and "SentenceId=2" not in text
    assert root.find(".//sentence").get("status") == "unannotated"
    edited_rows(patch)
    output = tmp_path / "accepted.xml"
    assert IMPORT.apply_conllu(str(source), str(patch), str(output), "annotated") == []
    after = parse_xml(output.read_bytes())
    assert NATIVE._signature(after.findall(".//sentence")[1]) == NATIVE._signature(untouched)
    assert after.find(".//sentence").get("status") == "annotated"
    assert after.find(".//token").get("lemma") == "δ"
    assert any(child.tag == ET.Comment and child.text == "whole-source provenance" for child in after)
    assert source.read_bytes() == original


@pytest.mark.parametrize("selection", [[], [""], ["1", ""], ["1", "1"], ["999"], ["01"], [1], "1"])
def test_bad_selections_never_overwrite_output(source, tmp_path, selection):
    output = tmp_path / "keep.conllu"
    output.write_bytes(b"keep existing export")
    with pytest.raises(ValueError):
        EXPORT._write_conllu(parse_xml(source.read_bytes()), str(output), sentence_ids=selection)
    assert output.read_bytes() == b"keep existing export"


@pytest.mark.parametrize("selection", [["2"], ["1", "2"], None])
def test_selected_unsupported_native_graphs_are_refused_before_output(source, tmp_path, selection):
    output = tmp_path / "keep.conllu"
    output.write_bytes(b"keep")
    with pytest.raises(ValueError, match="empty|child"):
        EXPORT._write_conllu(parse_xml(source.read_bytes()), str(output), sentence_ids=selection)
    assert output.read_bytes() == b"keep"


def test_one_source_required_even_when_sentence_selection_would_match(source, tmp_path):
    root = parse_xml(source.read_bytes())
    extra = copy.deepcopy(root.find("source"))
    extra.set("id", "other")
    root.append(extra)
    output = tmp_path / "no.conllu"
    with pytest.raises(ValueError, match="one identified source"):
        EXPORT._write_conllu(root, str(output), sentence_ids=["1"])
    assert not output.exists()


def test_unselected_source_change_invalidates_patch_fingerprint(source, tmp_path):
    patch = tmp_path / "selection.conllu"
    EXPORT._write_conllu(parse_xml(source.read_bytes()), str(patch), sentence_ids=["1"])
    edited_rows(patch)
    root = parse_xml(source.read_bytes())
    root.findall(".//sentence")[1].find("token").set("lemma", "different-unselected-lemma")
    ET.ElementTree(root).write(source)
    output = tmp_path / "keep.xml"
    output.write_bytes(b"existing result")
    errors = IMPORT.apply_conllu(str(source), str(patch), str(output), "annotated")
    assert any("stale" in error for error in errors)
    assert output.read_bytes() == b"existing result"


def test_main_selection_requires_export_and_entire_original_validation(source, tmp_path):
    with pytest.raises(SystemExit):
        EXPORT.main([str(source), "--sentences", "1"])
    output = tmp_path / "selection.conllu"
    assert EXPORT.main([str(source), "--conllu", str(output), "--sentences", "1", "--quiet"]) == 0
    before = output.read_bytes()
    root = parse_xml(source.read_bytes())
    root.find(".//token[@id='3']").set("head-id", "999")
    ET.ElementTree(root).write(source)
    assert EXPORT.main([str(source), "--conllu", str(output), "--sentences", "1", "--quiet"]) == 1
    assert output.read_bytes() == before


def test_main_unknown_selection_and_source_as_output_refused(source, tmp_path):
    output = tmp_path / "keep.conllu"
    output.write_bytes(b"keep")
    assert EXPORT.main([str(source), "--conllu", str(output), "--sentences", "999", "--quiet"]) == 1
    assert output.read_bytes() == b"keep"
    before = source.read_bytes()
    assert EXPORT.main([str(source), "--conllu", str(source), "--sentences", "1", "--quiet"]) == 1
    assert source.read_bytes() == before


def test_plain_surface_export_without_selection_is_backward_compatible(tmp_path):
    xml = tmp_path / "plain.xml"
    token = MorphToken(BOOKS["61"], 1, 1, "N-", "----NSM-", "α.", "α.", "α", "α")
    build_source(segment_sentences([token]), str(xml))
    root = parse_xml(xml.read_bytes())
    all_output, selected = tmp_path / "all.conllu", tmp_path / "one.conllu"
    EXPORT._write_conllu(root, str(all_output))
    EXPORT._write_conllu(root, str(selected), sentence_ids=["1"])
    assert all_output.read_bytes() == selected.read_bytes()
