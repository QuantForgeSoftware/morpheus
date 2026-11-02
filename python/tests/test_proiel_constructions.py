"""Engineering contracts on provisional constructions, never linguistic gold."""
from __future__ import annotations

import hashlib
import importlib.util
import os
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import validate_source
from morpheus_toolkit.proiel_views import render_view
from morpheus_toolkit.proiel_xml import parse_xml

FIXTURE = Path(__file__).parent / "fixtures" / "proiel" / "constructed-constructions.xml"
SPEC = importlib.util.spec_from_file_location("construction_native", Path(__file__).resolve().parents[2] / "scripts" / "apply_proiel_xml.py")
NATIVE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(NATIVE)


def root():
    return parse_xml(FIXTURE.read_bytes())


def token(tree, tid):
    return tree.find(f".//token[@id='{tid}']")


def test_local_validation_and_explicit_unreviewed_synthetic_identity():
    tree = root()
    assert validate_source(str(FIXTURE)) == []
    source = tree.find("source")
    assert source.get("id") == "synthetic-constructed-draft"
    assert "NON-GOLD" in source.findtext("title")
    assert "qualified human linguistic review" in source.findtext("principal")
    assert "Routine P insertion disabled" in source.findtext("editorial-note")
    assert all(sentence.get("reviewed-by") is None for sentence in tree.findall(".//sentence"))
    assert {node.get("empty-token-sort") for node in tree.findall(".//token") if node.get("form") is None} == {"V", "C"}


def test_conjunction_heads_subjects_with_shared_function():
    tree = root()
    assert (token(tree, "1").get("head-id"), token(tree, "3").get("head-id")) == ("2", "2")
    assert token(tree, "2").get("head-id") == "4"
    assert {token(tree, tid).get("relation") for tid in ("1", "2", "3")} == {"sub"}


def test_relative_verb_modifies_antecedent_relative_word_keeps_internal_object_role():
    tree = root()
    assert (token(tree, "7").get("head-id"), token(tree, "7").get("relation")) == ("5", "atr")
    assert (token(tree, "6").get("head-id"), token(tree, "6").get("relation")) == ("7", "obj")
    assert token(tree, "8").get("head-id") is None


@pytest.mark.parametrize("subject,predicate,verb", [("9", "10", "11"), ("12", "13", "90")])
def test_overt_and_empty_copulas_keep_predicative_and_secondary_subject_edges(subject, predicate, verb):
    tree = root()
    assert token(tree, subject).get("head-id") == verb
    assert token(tree, predicate).get("head-id") == verb
    assert token(tree, predicate).get("relation") == "xobj"
    assert token(tree, verb).get("head-id") is None
    assert token(tree, verb).get("relation") == "pred"
    slash = token(tree, predicate).find("slash")
    assert slash.attrib == {"target-id": subject, "relation": "xsub"}


def test_null_conjunction_and_multiple_root_dependents_use_distinct_structures():
    tree = root()
    assert token(tree, "91").get("empty-token-sort") == "C"
    assert token(tree, "14").get("head-id") == token(tree, "15").get("head-id") == "91"
    assert token(tree, "91").get("head-id") == "16"
    sentence = tree.find(".//sentence[@id='6']")
    roots = [node for node in sentence.findall("token") if node.get("head-id") is None]
    assert [(node.get("id"), node.get("relation")) for node in roots] == [("17", "voc"), ("18", "pred")]
    assert all(node.get("form") is not None for node in sentence.findall("token"))


def test_surface_tokenization_elision_crasis_and_punctuation_are_preserved():
    tree = root()
    expected = {
        "1": ["ἵππος", "καὶ", "ὄνος", "τρέχουσιν"],
        "2": ["κῆπος", "ὃν", "βλέπω", "ἀνθεῖ"],
        "3": ["δένδρον", "μικρόν", "ἐστίν"],
        "4": ["θάλασσα", "πλατεῖα"],
        "5": ["ἀνὴρ", "γυνὴ", "βαδίζουσιν"],
        "6": ["ναῦτα", "γράφε"],
        "7": ["τοὔνομα", "μένει"],
        "8": ["ἀπ’", "ἀγροῦ", "ἔρχομαι"],
    }
    for sentence in tree.findall(".//sentence"):
        surface = [node for node in sentence.findall("token") if node.get("form") is not None]
        assert [node.get("form") for node in surface] == expected[sentence.get("id")]
        assert surface[-1].get("presentation-after") == ". "
    assert token(tree, "17").get("presentation-after") == ", "
    assert token(tree, "19").get("form") == "τοὔνομα"
    assert token(tree, "21").get("form") == "ἀπ’"
    assert len([node for node in tree.findall(".//token") if node.get("form") is not None]) == 23


def test_native_roundtrip_preserves_draft_examples_without_certifying_analysis(tmp_path):
    before = FIXTURE.read_bytes()
    original = tmp_path / "constructed.xml"
    original.write_bytes(before)
    output = tmp_path / "roundtrip.xml"
    assert NATIVE.apply_xml(str(original), str(original), str(output), hashlib.sha256(before).hexdigest()) == []
    assert NATIVE._signature(parse_xml(output.read_bytes())) == NATIVE._signature(parse_xml(before))
    assert FIXTURE.read_bytes() == before


def test_public_projection_reports_constructed_empty_and_secondary_losses_without_new_roots():
    with pytest.raises(ValueError, match="loss-policy=surface"):
        render_view(FIXTURE)
    view, report = render_view(FIXTURE, loss_policy="surface")
    by_id = {}
    for line in view.decode().splitlines():
        if not line or line.startswith("#"):
            continue
        columns = line.split("\t")
        misc = dict(field.split("=", 1) for field in columns[9].split("|"))
        by_id[misc["TokenId"]] = columns
    assert all(by_id[tid][6] == "_" for tid in ("12", "13", "14", "15"))
    assert by_id["17"][6] == by_id["18"][6] == "0"
    assert by_id["19"][1] == "τοὔνομα" and by_id["21"][1] == "ἀπ’"
    assert len([loss for loss in report["losses"] if loss["kind"] == "empty_node"]) == 2
    assert len([loss for loss in report["losses"] if loss["kind"] == "secondary_edge"]) == 2
    assert len([loss for loss in report["losses"] if loss["kind"] == "primary_edge"]) == 6


def test_optional_pinned_proiel_cli_validates_fixture_schema():
    cli = os.environ.get("PROIEL_TEST_CLI")
    if not cli:
        pytest.skip("set PROIEL_TEST_CLI to run the independently pinned PROIEL XML validator")
    result = subprocess.run([cli, "validate", str(FIXTURE)], text=True, capture_output=True)
    assert result.returncode == 0, result.stdout + result.stderr
