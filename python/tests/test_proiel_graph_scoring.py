"""Explicit empty identity and graph-layer metrics on synthetic fixtures."""
from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import BOOKS, MorphToken, build_source, segment_sentences

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "score_proiel_graph_layers.py"
SPEC = importlib.util.spec_from_file_location("graph_layer_scoring_test", SCRIPT)
SCORER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SCORER)


@pytest.fixture
def fixture(tmp_path):
    a, b, mapping = [tmp_path / name for name in ("ref.xml", "pred.xml", "mapping.json")]
    tokens = [MorphToken(BOOKS["61"], 1, 1, "N-", "----NSM-", "α", "α", "α", "α")
              for _ in range(2)]
    build_source(segment_sentences(tokens), str(a), source_id="synthetic")
    tree = ET.parse(a)
    sentence = tree.find(".//sentence")
    sentence.set("status", "annotated")
    t1, t2 = sentence.findall("token")
    t1.set("head-id", "10")
    t1.set("relation", "sub")
    t2.set("head-id", "10")
    t2.set("relation", "xobj")
    ET.SubElement(t2, "slash", {"target-id": "1", "relation": "xsub"})
    ET.SubElement(sentence, "token", {"id": "10", "empty-token-sort": "V", "relation": "pred"})
    tree.write(a)
    predicted = copy.deepcopy(tree)
    for token in predicted.findall(".//token"):
        if token.get("head-id") == "10":
            token.set("head-id", "90")
        if token.get("id") == "10":
            token.set("id", "90")
    predicted.write(b)
    mapping.write_text(json.dumps([["synthetic", "10", "90"]]))
    return a, b, mapping


def edit(path, action):
    tree = ET.parse(path)
    action(tree)
    tree.write(path)


def score(fixture):
    return SCORER.score_graph_layers(*map(str, fixture))


def test_complete_explicit_mapping_scores_all_graph_layers(fixture):
    result = score(fixture)
    assert result["empty_nodes"]["matched"] == 1
    assert result["empty_nodes"]["f1"] == 1
    assert result["empty_nodes"]["mapping_covers_all_empty_nodes"]
    assert result["primary"]["union_labeled_attachment"] == {"correct": 3, "total": 3, "value": 1.0}
    assert result["secondary_edges"]["matched"] == 1
    assert result["secondary_edges"]["f1"] == 1
    assert result["exclusions"] == {"nodes": 0, "primary_edges": 0, "secondary_edges": 0}
    assert result["protocol_frozen"] is False


def test_no_mapping_does_not_guess_even_same_numeric_empty_id(fixture):
    fixture[1].write_bytes(fixture[0].read_bytes())
    fixture[2].write_text("[]")
    result = score(fixture)
    assert result["empty_nodes"]["matched"] == 0
    assert result["empty_nodes"]["missing"] == 1
    assert result["empty_nodes"]["extra"] == 1
    assert result["empty_nodes"]["unmapped_reference"] == [["synthetic", "10"]]
    assert result["primary"]["union_node_denominator"] == 4
    # Both surface heads and both empty root edges mismatch; none are dropped.
    assert result["primary"]["union_unlabeled_attachment"]["correct"] == 0
    # This edge connects two surface tokens, so it remains correct independently.
    assert result["secondary_edges"]["matched"] == 1


def test_missing_empty_counts_deletion_and_incident_primary_errors(fixture):
    def delete(tree):
        sentence = tree.find(".//sentence")
        empty = sentence.find("token[@id='90']")
        sentence.remove(empty)
        for token in sentence.findall("token"):
            token.attrib.pop("head-id", None)
    edit(fixture[1], delete)
    fixture[2].write_text("[]")
    result = score(fixture)
    assert result["empty_nodes"]["missing"] == 1
    assert result["empty_nodes"]["extra"] == 0
    assert result["primary"]["union_unlabeled_attachment"]["total"] == 3
    assert result["primary"]["unlabeled_edges"]["missing"] == 3
    assert result["primary"]["unlabeled_edges"]["extra"] == 2


def test_extra_empty_in_union_denominator(fixture):
    edit(fixture[1], lambda tree: ET.SubElement(tree.find(".//sentence"), "token", {
        "id": "91", "empty-token-sort": "C", "relation": "pred"}))
    result = score(fixture)
    assert result["empty_nodes"]["extra"] == 1
    assert result["empty_nodes"]["precision"] == .5
    assert result["empty_nodes"]["recall"] == 1
    assert result["primary"]["union_labeled_attachment"] == {"correct": 3, "total": 4, "value": .75}
    assert result["primary"]["labeled_edges"]["precision"] == .75
    assert result["primary"]["labeled_edges"]["recall"] == 1


def test_primary_label_disagreement_keeps_unlabeled_match(fixture):
    edit(fixture[1], lambda tree: tree.find(".//token[@id='1']").set("relation", "obj"))
    result = score(fixture)
    assert result["primary"]["union_unlabeled_attachment"]["value"] == 1
    assert result["primary"]["union_labeled_attachment"]["correct"] == 2


def test_secondary_missing_extra_and_label_error(fixture):
    def edit_edges(tree):
        token = tree.find(".//token[@id='2']")
        token.find("slash").set("relation", "sub")
        ET.SubElement(tree.find(".//token[@id='90']"), "slash", {"target-id": "1", "relation": "sub"})
    edit(fixture[1], edit_edges)
    result = score(fixture)["secondary_edges"]
    assert result["matched"] == 0
    assert result["missing"] == 1
    assert result["extra"] == 2
    assert result["f1"] == 0


def test_secondary_edges_incident_to_unmatched_nodes_are_not_excluded(fixture):
    edit(fixture[0], lambda tree: ET.SubElement(tree.find(".//token[@id='10']"), "slash", {
        "target-id": "1", "relation": "sub"}))
    edit(fixture[1], lambda tree: ET.SubElement(tree.find(".//token[@id='90']"), "slash", {
        "target-id": "1", "relation": "sub"}))
    fixture[2].write_text("[]")
    result = score(fixture)["secondary_edges"]
    assert result["matched"] == 1
    assert result["missing"] == 1 and result["extra"] == 1
    assert result["f1"] == .5


@pytest.mark.parametrize("mapping", [
    {}, [["synthetic", "10"]], [["synthetic", 10, 90]],
    [["synthetic", "10", "90"], ["synthetic", "10", "90"]],
    [["missing", "10", "90"]], [["synthetic", "999", "90"]],
    [["synthetic", "10", "999"]], [["synthetic", "1", "90"]],
])
def test_malformed_unknown_surface_duplicate_mapping_rejected(fixture, mapping):
    fixture[2].write_text(json.dumps(mapping))
    with pytest.raises(ValueError, match="mapping"):
        score(fixture)


def test_incompatible_empty_types_rejected(fixture):
    edit(fixture[1], lambda tree: tree.find(".//token[@id='90']").set("empty-token-sort", "C"))
    with pytest.raises(ValueError, match="types differ"):
        score(fixture)


@pytest.mark.parametrize("attribute,value", [("form", "β"), ("citation-part", "2.2"), ("id", "3")])
def test_surface_identity_is_exact(fixture, attribute, value):
    def change(tree):
        token = tree.find(".//token[@id='2']")
        token.set(attribute, value)
    edit(fixture[1], change)
    with pytest.raises(ValueError, match="identity differs"):
        score(fixture)


@pytest.mark.parametrize("change", [
    lambda tree: tree.find(".//token[@id='1']").set("head-id", "999"),
    lambda tree: tree.find(".//token[@id='90']").set("head-id", "1"),
    lambda tree: tree.find(".//token[@id='2']/slash").set("target-id", "999"),
    lambda tree: tree.find(".//token[@id='2']/slash").set("relation", "bogus"),
    lambda tree: tree.find(".//token[@id='90']").set("empty-token-sort", "bogus"),
    lambda tree: tree.find(".//token[@id='1']").set("relation", "pid"),
    lambda tree: tree.find(".//sentence").set("status", "unannotated"),
])
def test_invalid_graphs_fail(fixture, change):
    edit(fixture[1], change)
    with pytest.raises(ValueError):
        score(fixture)


def test_score_is_symmetric_with_reversed_mapping(fixture):
    edit(fixture[1], lambda tree: ET.SubElement(tree.find(".//sentence"), "token", {
        "id": "91", "empty-token-sort": "C", "relation": "pred"}))
    forward = score(fixture)
    fixture[2].write_text(json.dumps([["synthetic", "90", "10"]]))
    reverse = SCORER.score_graph_layers(str(fixture[1]), str(fixture[0]), str(fixture[2]))
    assert forward["primary"]["union_labeled_attachment"] == reverse["primary"]["union_labeled_attachment"]
    assert forward["empty_nodes"]["precision"] == reverse["empty_nodes"]["recall"]
    assert forward["secondary_edges"]["f1"] == reverse["secondary_edges"]["f1"]


def test_deterministic_report_and_cli_preserves_output_on_error(fixture, tmp_path):
    assert score(fixture) == score(fixture)
    output = tmp_path / "result.json"
    args = [str(fixture[0]), str(fixture[1]), "--empty-map", str(fixture[2]), "--out", str(output)]
    assert SCORER.main(args) == 0
    before = output.read_bytes()
    fixture[2].write_text("not JSON")
    assert SCORER.main(args) == 1
    assert output.read_bytes() == before


def test_missing_map_file_rejected(fixture):
    fixture[2].unlink()
    with pytest.raises(OSError):
        score(fixture)


def test_mapping_cannot_reuse_one_prediction_for_distinct_references(fixture):
    edit(fixture[0], lambda tree: ET.SubElement(tree.find(".//sentence"), "token", {
        "id": "11", "empty-token-sort": "V", "relation": "pred"}))
    fixture[2].write_text(json.dumps([["synthetic", "10", "90"], ["synthetic", "11", "90"]]))
    with pytest.raises(ValueError, match="one-to-one"):
        score(fixture)


def test_source_local_ids_cannot_cross_match(fixture):
    for path in fixture[:2]:
        def duplicate_source(tree):
            second = copy.deepcopy(tree.find("source"))
            second.set("id", "other")
            tree.getroot().append(second)
        edit(path, duplicate_source)
    result = score(fixture)
    assert result["empty_nodes"]["matched"] == 1
    assert result["empty_nodes"]["unmapped_reference"] == [["other", "10"]]
    assert result["empty_nodes"]["unmapped_prediction"] == [["other", "90"]]
    assert result["primary"]["union_labeled_attachment"]["total"] == 7
    assert result["primary"]["union_labeled_attachment"]["correct"] == 3
    fixture[2].write_text(json.dumps([["synthetic", "10", "90"], ["other", "10", "90"]]))
    assert score(fixture)["primary"]["union_labeled_attachment"]["value"] == 1


def test_cross_sentence_graph_reference_rejected(fixture):
    def move_empty(tree):
        div = tree.find(".//div")
        first = div.find("sentence")
        empty = first.find("token[@id='90']")
        first.remove(empty)
        second = ET.SubElement(div, "sentence", {"id": "2", "status": "annotated"})
        second.append(empty)
    edit(fixture[1], move_empty)
    with pytest.raises(ValueError, match="not in sentence"):
        score(fixture)


def test_malformed_secondary_attributes_rejected(fixture):
    edit(fixture[1], lambda tree: tree.find(".//slash").set("unknown", "field"))
    with pytest.raises(ValueError, match="malformed secondary"):
        score(fixture)


def test_unknown_antecedent_reference_rejected(fixture):
    edit(fixture[1], lambda tree: tree.find(".//token").set("antecedent-id", "999"))
    with pytest.raises(ValueError, match="antecedent"):
        score(fixture)


def test_no_empty_or_secondary_layers_have_explicit_perfect_empty_set_scores(fixture):
    for path in fixture[:2]:
        def remove_layers(tree):
            sentence = tree.find(".//sentence")
            for token in list(sentence):
                if token.get("empty-token-sort"):
                    sentence.remove(token)
                else:
                    token.attrib.pop("head-id", None)
                    token.set("relation", "pred")
                    for slash in token.findall("slash"):
                        token.remove(slash)
        edit(path, remove_layers)
    fixture[2].write_text("[]")
    result = score(fixture)
    assert result["empty_nodes"]["reference"] == 0
    assert result["empty_nodes"]["prediction"] == 0
    assert result["empty_nodes"]["f1"] == 1
    assert result["secondary_edges"]["f1"] == 1
    assert result["primary"]["union_labeled_attachment"]["total"] == 2
