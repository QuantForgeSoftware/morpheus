"""Public surface views expose every deliberate graph/feature projection loss."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from urllib.parse import unquote
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import BOOKS, MorphToken, build_source, segment_sentences
from morpheus_toolkit.proiel_views import export_bundle, render_view, verify_bundle


@pytest.fixture
def source(tmp_path):
    xml = tmp_path / "source.xml"
    tokens = [MorphToken(BOOKS["61"], 1, 1, "N-", "----NSM-", word, word, word.rstrip("."), "α")
              for word in ("α", "β.")]
    build_source(segment_sentences(tokens), str(xml), source_id="synthetic:source")
    root = ET.parse(xml).getroot()
    sentence = root.find(".//sentence")
    sentence.set("status", "annotated")
    first, second = sentence.findall("token")
    first.set("relation", "pred")
    second.set("head-id", first.get("id"))
    second.set("relation", "sub")
    ET.ElementTree(root).write(xml)
    return xml


def edit(path, action):
    tree = ET.parse(path)
    action(tree)
    tree.write(path)


def rows(view):
    return [line.split("\t") for line in view.decode().splitlines() if line and not line.startswith("#")]


@pytest.mark.parametrize("format", ["conllu", "conllx"])
def test_ten_columns_real_roots_identity_and_final_sentence_separator(source, format):
    original = source.read_bytes()
    view, report = render_view(source, format=format)
    first, second = rows(view)
    assert len(first) == len(second) == 10
    assert first[6:8] == ["0", "pred"]
    assert second[6:8] == ["1", "sub"]
    assert view.endswith(b"\n\n")
    assert report["loss_count"] == 0
    assert report["identities"][0]["token_id"] == "1"
    assert report["identities"][0]["citation"] == "MATT 1.1"
    if format == "conllx":
        assert first[8:] == ["_", "_"]
        assert report["columns"][8:] == ["PHEAD", "PDEPREL"]
    else:
        misc = dict(item.split("=", 1) for item in first[9].split("|"))
        assert unquote(misc["SourceId"]) == "synthetic:source"
        assert misc["SentenceId"] == misc["TokenId"] == "1"
        assert unquote(misc["Citation"]) == "MATT 1.1"
    assert source.read_bytes() == original


def empty_graph(source):
    def changes(tree):
        sentence = tree.find(".//sentence")
        ET.SubElement(sentence, "token", {"id": "90", "empty-token-sort": "V", "relation": "pred"})
        first = sentence.find("token")
        first.set("head-id", "90")
        first.set("relation", "sub")
        ET.SubElement(first, "slash", {"target-id": "2", "relation": "sub"})
    edit(source, changes)


@pytest.mark.parametrize("format", ["conllu", "conllx"])
def test_empty_head_is_unknown_not_fabricated_root_and_each_lost_edge_reported(source, format):
    empty_graph(source)
    with pytest.raises(ValueError, match="loss-policy=surface"):
        render_view(source, format=format)
    view, report = render_view(source, format=format, loss_policy="surface")
    first, second = rows(view)
    assert first[6:8] == ["_", "sub"]
    assert second[6] == "1"
    assert not any(row[6] == "0" for row in rows(view))
    losses = report["losses"]
    assert len([loss for loss in losses if loss["kind"] == "empty_node"]) == 1
    assert len([loss for loss in losses if loss["kind"] == "secondary_edge"]) == 1
    edges = [loss for loss in losses if loss["kind"] == "primary_edge"]
    assert len(edges) == 2
    assert {loss["token_id"] for loss in edges} == {"1", "90"}
    assert next(loss for loss in edges if loss["token_id"] == "1")["projected_head"] == "_"


def test_true_root_remains_root_beside_empty_head_unknown(source):
    empty_graph(source)
    def add_root(tree):
        root = tree.find(".//token[@id='2']")
        root.attrib.pop("head-id")
        root.set("relation", "voc")
    edit(source, add_root)
    view, _ = render_view(source, loss_policy="surface")
    assert [row[6] for row in rows(view)] == ["_", "0"]


def test_unannotated_syntax_stays_unknown(source):
    def unannotated(tree):
        tree.find(".//sentence").set("status", "unannotated")
        for token in tree.findall(".//token"):
            token.attrib.pop("head-id", None)
            token.attrib.pop("relation", None)
    edit(source, unannotated)
    view, report = render_view(source)
    assert [row[6:8] for row in rows(view)] == [["_", "_"], ["_", "_"]]
    assert report["loss_count"] == 0


@pytest.mark.parametrize("format", ["conllu", "conllx"])
def test_each_unrepresented_morphology_value_is_recorded(source, format):
    edit(source, lambda tree: tree.find(".//token").set("morphology", "-x---xx--i"))
    with pytest.raises(ValueError, match="morphology_feature"):
        render_view(source, format=format)
    view, report = render_view(source, format=format, loss_policy="surface")
    loss = [entry for entry in report["losses"] if entry["kind"] == "morphology_feature"]
    assert {(entry["field"], entry["value"]) for entry in loss} == {("number", "x"), ("gender", "x"), ("case", "x")}
    assert all(entry["token_id"] == "1" for entry in loss)
    assert rows(view)[0][5] == "Inflection=Infl"


def test_features_and_ambiguous_values_sorted(source):
    edit(source, lambda tree: tree.find(".//token").set("morphology", "-s---pn--i"))
    view, _ = render_view(source)
    feats = rows(view)[0][5]
    assert "Gender=Fem,Masc" in feats
    assert feats.split("|") == sorted(feats.split("|"), key=str.casefold)


def test_conllx_unrepresented_info_is_explicit_loss_but_conllu_misc_retains_it(source):
    edit(source, lambda tree: tree.find(".//token").set("information-status", "new"))
    uview, ureport = render_view(source)
    assert "InfoStatus=new" in rows(uview)[0][9]
    assert ureport["loss_count"] == 0
    with pytest.raises(ValueError, match="token_attribute"):
        render_view(source, format="conllx")
    _, xreport = render_view(source, format="conllx", loss_policy="surface")
    assert next(loss for loss in xreport["losses"] if loss["kind"] == "token_attribute")["attribute"] == "information-status"


def test_misc_escapes_reserved_delimiters_without_mutating_source(source):
    edit(source, lambda tree: tree.find(".//token").set("presentation-before", "a|b=c\t"))
    view, report = render_view(source)
    misc = dict(item.split("=", 1) for item in rows(view)[0][9].split("|"))
    assert unquote(misc["PresentationBefore"]) == "a|b=c\t"
    assert "%7C" in misc["PresentationBefore"]
    assert report["loss_count"] == 0


@pytest.mark.parametrize("attribute,value", [("lemma", "two words"), ("form", "a\tb"),
                                            ("lemma", "a\nb"), ("lemma", "_"), ("lemma", "α\u0301")])
def test_invalid_lexical_fields_rejected_instead_of_rewritten(source, attribute, value):
    edit(source, lambda tree: tree.find(".//token").set(attribute, value))
    with pytest.raises(ValueError, match="delimiter|NFC"):
        render_view(source, loss_policy="surface")


def test_omitted_empty_features_and_token_metadata_have_individual_entries(source):
    empty_graph(source)
    def metadata(tree):
        empty = tree.find(".//token[@id='90']")
        empty.set("morphology", "3saia----i")
        empty.set("lemma", "εἰμί")
        empty.set("part-of-speech", "V-")
        tree.find(".//token").append(ET.Comment("synthetic token note"))
    edit(source, metadata)
    _, report = render_view(source, loss_policy="surface")
    assert len([loss for loss in report["losses"] if loss["kind"] == "morphology_feature"]) == 6
    assert len([loss for loss in report["losses"] if loss["kind"] == "token_child_metadata"]) == 1
    assert next(loss for loss in report["losses"] if loss["kind"] == "empty_node")["xml_token_index"] == 3
    assert {loss["attribute"] for loss in report["losses"] if loss["kind"] == "token_attribute"} == {"lemma", "part-of-speech"}


def test_immutable_bundle_verify_corruption_and_no_overwrite(source, tmp_path):
    out = tmp_path / "bundle"
    before = source.read_bytes()
    manifest = export_bundle(source, out)
    assert verify_bundle(source, out) == manifest
    assert set(path.name for path in out.iterdir()) == {"view.conllu", "loss-report.json", "manifest.json"}
    with pytest.raises(ValueError, match="already exists"):
        export_bundle(source, out)
    (out / "view.conllu").write_bytes(b"tampered\n")
    with pytest.raises(ValueError, match="differs"):
        verify_bundle(source, out)
    assert source.read_bytes() == before


def test_source_drift_invalidates_deterministic_bundle(source, tmp_path):
    out = tmp_path / "bundle"
    export_bundle(source, out)
    source.write_bytes(source.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="differs"):
        verify_bundle(source, out)


def test_loss_report_manifest_last_and_failed_publication_cleanup(source, tmp_path, monkeypatch):
    import morpheus_toolkit.proiel_views as views
    calls = []
    real_link = views.os.link
    def record_link(a, b):
        calls.append(Path(b).name)
        if Path(b).name == "manifest.json":
            raise OSError("synthetic manifest failure")
        return real_link(a, b)
    monkeypatch.setattr(views.os, "link", record_link)
    out = tmp_path / "failed"
    with pytest.raises(OSError, match="manifest failure"):
        export_bundle(source, out)
    assert calls == ["view.conllu", "loss-report.json", "manifest.json"]
    assert not out.exists()


def test_cli_export_verify_default_error_and_preserved_bundle(source, tmp_path):
    script = Path(__file__).resolve().parents[2] / "scripts" / "export_proiel_views.py"
    spec = importlib.util.spec_from_file_location("public_views_cli", script)
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    out = tmp_path / "bundle"
    assert cli.main(["export", "--xml", str(source), "--out-dir", str(out), "--format", "conllx"]) == 0
    assert cli.main(["verify", "--xml", str(source), str(out)]) == 0
    before = (out / "manifest.json").read_bytes()
    assert cli.main(["export", "--xml", str(source), "--out-dir", str(out)]) == 1
    assert (out / "manifest.json").read_bytes() == before


def test_non21_or_invalid_graph_refused(source):
    edit(source, lambda tree: tree.find(".//token").set("head-id", "999"))
    with pytest.raises(ValueError, match="invalid source"):
        render_view(source, loss_policy="surface")
    edit(source, lambda tree: tree.getroot().set("schema-version", "3.0"))
    with pytest.raises(ValueError, match="2.1"):
        render_view(source, loss_policy="surface")
