"""Synthetic graph and corpus-identity regressions; no external treebank input."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import (
    BOOKS, MorphToken, build_source, segment_sentences, validate_source,
)


def token(book="61", chapter=1, word="λόγος."):
    return MorphToken(BOOKS[book], chapter, 1, "N-", "----NSM-", word,
                      word, word.rstrip("."), "λόγος")


def graph(tmp_path, count=3):
    path = tmp_path / "graph.xml"
    build_source(segment_sentences([token(word="λόγος") for _ in range(count)]), str(path))
    tree = ET.parse(path)
    tree.find(".//sentence").set("status", "annotated")
    nodes = tree.findall(".//token")
    for node in nodes:
        node.set("relation", "pred")
    return path, tree, nodes


def errors(path, tree):
    tree.write(path, encoding="utf-8", xml_declaration=True)
    return validate_source(str(path))


def test_disconnected_cycle_is_rejected_even_with_valid_root(tmp_path):
    path, tree, nodes = graph(tmp_path)
    nodes[1].set("head-id", nodes[2].get("id"))
    nodes[2].set("head-id", nodes[1].get("id"))
    assert any("cycle" in e for e in errors(path, tree))


def test_multiple_virtual_root_dependents_are_valid(tmp_path):
    path, tree, _ = graph(tmp_path)
    assert errors(path, tree) == []


def test_head_chain_and_self_cycle(tmp_path):
    path, tree, nodes = graph(tmp_path)
    nodes[0].set("head-id", nodes[1].get("id"))
    nodes[1].set("head-id", nodes[2].get("id"))
    assert errors(path, tree) == []
    nodes[2].set("head-id", nodes[2].get("id"))
    assert any("cycle" in e for e in errors(path, tree))


@pytest.mark.parametrize("head", ["999", "missing", "-1"])
def test_invalid_heads_are_rejected(tmp_path, head):
    path, tree, nodes = graph(tmp_path)
    nodes[0].set("head-id", head)
    assert errors(path, tree)


def test_cross_sentence_head_is_rejected(tmp_path):
    path, tree, nodes = graph(tmp_path)
    div = tree.find(".//div")
    sentence = ET.SubElement(div, "sentence", {"id": "2", "status": "annotated"})
    div.find("sentence").remove(nodes[2])
    sentence.append(nodes[2])
    nodes[0].set("head-id", nodes[2].get("id"))
    assert any("not in sentence" in e for e in errors(path, tree))


@pytest.mark.parametrize("relation", ["pid", "xsub"])
def test_secondary_only_primary_labels_rejected(tmp_path, relation):
    path, tree, nodes = graph(tmp_path)
    nodes[0].set("relation", relation)
    assert any("bad relation" in e for e in errors(path, tree))


def test_secondary_edges_checked_independently(tmp_path):
    path, tree, nodes = graph(tmp_path)
    slash = ET.SubElement(nodes[0], "slash", {"target-id": nodes[1].get("id"), "relation": "xsub"})
    assert errors(path, tree) == []
    slash.set("target-id", "999")
    assert any("secondary target" in e for e in errors(path, tree))
    slash.set("target-id", nodes[1].get("id"))
    slash.set("relation", "nonsense")
    assert any("bad secondary relation" in e for e in errors(path, tree))


@pytest.mark.parametrize("kind", ["token", "sentence", "div"])
def test_duplicate_and_missing_ids_rejected(tmp_path, kind):
    path, tree, _ = graph(tmp_path)
    node = tree.find(f".//{kind}")
    saved_id = node.attrib.pop("id")
    assert any("missing or non-numeric id" in e for e in errors(path, tree))
    node.set("id", saved_id)
    import copy
    parent = next(p for p in tree.iter() if node in list(p))
    parent.append(copy.deepcopy(node))
    assert any(f"duplicate {kind} id" in e for e in errors(path, tree))


@pytest.mark.parametrize("attrs", [
    {"empty-token-sort": "Z"},
    {"empty-token-sort": "P", "form": "word"},
    {"form": "."},
])
def test_invalid_empty_and_punctuation_tokens_rejected(tmp_path, attrs):
    path, tree, nodes = graph(tmp_path)
    nodes[0].attrib.update(attrs)
    assert errors(path, tree)


def test_empty_node_can_be_primary_head(tmp_path):
    path, tree, nodes = graph(tmp_path)
    nodes[0].attrib.pop("form")
    nodes[0].set("empty-token-sort", "V")
    nodes[1].set("head-id", nodes[0].get("id"))
    assert errors(path, tree) == []


def identities(path):
    root = ET.parse(path).getroot()
    return {node.get("citation-part"): (node.get("id"), sentence.get("id"), div.get("id"))
            for div in root.findall(".//div") for sentence in div.findall("sentence")
            for node in sentence.findall("token")}


def test_full_segmentation_ids_survive_slicing_and_rebuild(tmp_path):
    sentences = segment_sentences([token(), token(chapter=2), token(book="62")])
    full, subset, rebuilt = [tmp_path / name for name in ("full.xml", "subset.xml", "rebuilt.xml")]
    build_source(sentences, str(full))
    build_source(sentences[-1:], str(subset))
    build_source(segment_sentences([token(), token(chapter=2), token(book="62")]), str(rebuilt))
    assert identities(full) == identities(rebuilt)
    assert identities(subset).items() <= identities(full).items()
    assert next(iter(identities(subset).values())) == ("3", "3", "3")


def test_cli_allocates_ids_before_book_filtering(tmp_path):
    script = Path(__file__).resolve().parents[2] / "scripts" / "build_proiel_gnt.py"
    spec = importlib.util.spec_from_file_location("build_proiel_for_test", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    for book in ("61", "62"):
        (corpus / f"{book}-test-morphgnt.txt").write_text(
            f"{int(book)-60:02d}0101 N- ----NSM- λόγος. λόγος. λόγος λόγος\n", encoding="utf-8")
    full, subset = tmp_path / "all.xml", tmp_path / "filtered.xml"
    common = ["--morphgnt-dir", str(corpus), "--quiet"]
    assert module.main(common + ["--out", str(full)]) == 0
    assert module.main(common + ["--books", "62", "--out", str(subset)]) == 0
    assert identities(subset).items() <= identities(full).items()
    assert next(iter(identities(subset).values())) == ("2", "2", "2")


def test_duplicate_canonical_ids_fail_before_writing(tmp_path):
    sentences = segment_sentences([token(), token()])
    path = tmp_path / "new.xml"
    with pytest.raises(ValueError, match="duplicate canonical sentence"):
        build_source([sentences[0], sentences[0]], str(path))
    assert not path.exists()


def test_requested_schema_fails_if_xmllint_unavailable(tmp_path, monkeypatch):
    path, tree, _ = graph(tmp_path)
    errors(path, tree)
    def missing(*args, **kwargs):
        raise FileNotFoundError("xmllint unavailable")
    monkeypatch.setattr("morpheus_toolkit.proiel.subprocess.run", missing)
    result = validate_source(str(path), "schema.xsd")
    assert any("cannot run xmllint" in error for error in result)


def test_missing_xml_is_a_validation_error(tmp_path):
    assert "cannot read XML" in validate_source(str(tmp_path / "missing.xml"))[0]


def test_information_status_checked_in_unannotated_sentence(tmp_path):
    path, tree, nodes = graph(tmp_path)
    tree.find(".//sentence").set("status", "unannotated")
    for node in nodes:
        node.attrib.pop("relation")
    nodes[0].set("information-status", "nonsense")
    assert any("bad information-status" in error for error in errors(path, tree))
