"""Sentence-cluster bootstrap diagnostics on synthetic canonical identities."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "score_proiel_uncertainty.py"
SPEC = importlib.util.spec_from_file_location("proiel_uncertainty_test", SCRIPT)
SCORER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SCORER)


@pytest.fixture
def sample(tmp_path):
    reference, prediction, clusters = [tmp_path / name for name in ("ref.xml", "pred.xml", "clusters.json")]
    root = ET.Element("proiel", {"schema-version": "2.1"})
    source = ET.SubElement(root, "source", {"id": "synthetic"})
    div = ET.SubElement(source, "div", {"id": "1"})
    for sid, ids in [("1", ["1", "2"]), ("2", ["3", "4", "5", "6"])]:
        sentence = ET.SubElement(div, "sentence", {"id": sid, "status": "annotated"})
        for index, tid in enumerate(ids):
            attributes = {"id": tid, "form": f"word{tid}", "citation-part": f"1.{sid}",
                          "lemma": f"lemma{tid}", "part-of-speech": "Nb", "morphology": "-s---mn--i",
                          "relation": "pred" if index == 0 else "sub"}
            if index:
                attributes["head-id"] = ids[0]
            ET.SubElement(sentence, "token", attributes)
    ET.ElementTree(root).write(reference)
    ET.ElementTree(root).write(prediction)
    clusters.write_text(json.dumps({"manifest_version": 1, "clusters": [
        {"cluster_id": "short", "tokens": [["synthetic", "1"], ["synthetic", "2"]]},
        {"cluster_id": "long", "tokens": [["synthetic", tid] for tid in ("3", "4", "5", "6")]},
    ]}))
    return reference, prediction, clusters


def score(sample, **kwargs):
    return SCORER.score_uncertainty(*map(str, sample), replicates=100, **kwargs)


def edit(path, action):
    tree = ET.parse(path)
    action(tree)
    tree.write(path)


def wrong(sentence):
    tokens = sentence.findall("token")
    new_head = tokens[1].get("id")
    for token in tokens:
        if token.get("id") == new_head:
            token.attrib.pop("head-id", None)
            token.set("relation", "pred")
        else:
            token.set("head-id", new_head)
            token.set("relation", "sub")


def test_reproducible_all_correct_intervals_and_hashes(sample):
    result = score(sample, seed=42)
    assert result == score(sample, seed=42)
    assert result["eligible_tokens"] == 6
    assert result["excluded_tokens"] == 0
    assert result["cluster_counts"] == {"supplied": 2, "eligible": 2, "without_eligible_tokens": 0}
    for label in ("uas", "las"):
        assert result["attachment"][label]["value"] == 1
        assert result["attachment"][label]["lower"] == 1
        assert result["attachment"][label]["upper"] == 1
    assert len(result["inputs"]["cluster_manifest_sha256"]) == 64
    assert result["protocol_frozen"] is False
    assert result["independence_certified"] is False


def test_all_wrong_intervals(sample):
    edit(sample[1], lambda tree: [wrong(sentence) for sentence in tree.findall(".//sentence")])
    result = score(sample)
    for metric in ("uas", "las"):
        assert result["attachment"][metric]["value"] == 0
        assert result["attachment"][metric]["lower"] == 0
        assert result["attachment"][metric]["upper"] == 0


def test_heterogeneous_clusters_use_token_weighted_resamples(sample):
    edit(sample[1], lambda tree: wrong(tree.findall(".//sentence")[1]))
    result = score(sample, seed=13)
    assert result["attachment"]["uas"]["correct"] == 2
    assert result["attachment"]["uas"]["value"] == 2 / 6
    eligible = [cluster for cluster in result["clusters"] if cluster["eligible_tokens"]]
    uas, las = SCORER._replicate_rates(eligible, 100, 13)
    assert set(uas) == {0, 1 / 3, 1}
    assert uas == las
    assert .5 not in uas


def test_labeled_errors_do_not_change_unlabeled_interval(sample):
    edit(sample[1], lambda tree: [token.set("relation", "obj") for token in tree.findall(".//token")])
    result = score(sample)
    assert result["attachment"]["uas"]["lower"] == 1
    assert result["attachment"]["las"]["upper"] == 0


def test_missing_prediction_is_error_missing_gold_excluded_diagnostic(sample):
    edit(sample[1], lambda tree: tree.find(".//token[@id='1']").attrib.pop("relation"))
    edit(sample[0], lambda tree: tree.find(".//token[@id='3']").attrib.pop("relation"))
    result = score(sample)
    assert result["eligible_tokens"] == 5
    assert result["excluded_tokens"] == 1
    assert result["attachment"]["uas"]["correct"] == 4
    assert result["partial_reference_diagnostic_only"] is True
    assert result["exclusions_and_missingness"]["missing_prediction_syntax"] == 1
    assert result["exclusions_and_missingness"]["missing_reference_syntax"] == 1


def test_missing_gold_everywhere_is_not_perfect_agreement(sample):
    edit(sample[0], lambda tree: [token.attrib.pop("relation") for token in tree.findall(".//token")])
    result = score(sample)
    assert result["eligible_tokens"] == 0
    assert result["excluded_tokens"] == 6
    assert result["attachment"]["uas"]["value"] is None
    assert result["attachment"]["uas"]["lower"] is None
    assert result["cluster_counts"]["eligible"] == 0
    assert result["method"]["completed_replicates"] == 0


def test_only_one_eligible_cluster_has_null_interval(sample):
    def empty_gold_cluster(tree):
        for token in tree.findall(".//sentence")[0].findall("token"):
            token.attrib.pop("relation")
    edit(sample[0], empty_gold_cluster)
    result = score(sample)
    assert result["eligible_tokens"] == 4
    assert result["cluster_counts"]["eligible"] == 1
    assert result["attachment"]["las"]["value"] == 1
    assert result["attachment"]["las"]["lower"] is None
    assert result["attachment"]["las"]["unavailable_reason"] == "fewer than two eligible clusters"


def test_reference_empty_head_excluded_but_prediction_empty_head_errors(sample):
    def reference_empty(tree):
        sentence = tree.find(".//sentence")
        ET.SubElement(sentence, "token", {"id": "90", "empty-token-sort": "V", "relation": "pred"})
        sentence.find("token").set("head-id", "90")
    def prediction_empty(tree):
        sentence = tree.findall(".//sentence")[1]
        ET.SubElement(sentence, "token", {"id": "91", "empty-token-sort": "V", "relation": "pred"})
        sentence.find("token").set("head-id", "91")
    edit(sample[0], reference_empty)
    edit(sample[1], prediction_empty)
    result = score(sample)
    assert result["eligible_tokens"] == 5
    assert result["excluded_tokens"] == 1
    assert result["attachment"]["uas"]["correct"] == 4
    assert result["exclusions_and_missingness"]["excluded_empty_head_units"] == 1
    assert sum(item["prediction_empty_heads"] for item in result["clusters"]) == 1


@pytest.mark.parametrize("defect", ["missing", "duplicate", "unknown", "split-sentence", "duplicate-name", "wrong-shape"])
def test_cluster_coverage_and_whole_sentence_contract_enforced(sample, defect):
    manifest = json.loads(sample[2].read_text())
    first, second = manifest["clusters"]
    if defect == "missing":
        first["tokens"].pop()
    elif defect == "duplicate":
        second["tokens"].append(first["tokens"][0])
    elif defect == "unknown":
        first["tokens"][0] = ["synthetic", "999"]
    elif defect == "split-sentence":
        second["tokens"].append(first["tokens"].pop())
    elif defect == "duplicate-name":
        first["cluster_id"] = second["cluster_id"]
    else:
        first["tokens"][0] = ["synthetic", 1]
    sample[2].write_text(json.dumps(manifest))
    with pytest.raises(ValueError):
        score(sample)


def test_multiple_whole_sentences_may_share_cluster(sample):
    manifest = json.loads(sample[2].read_text())
    first, second = manifest["clusters"]
    first["tokens"].extend(second["tokens"])
    manifest["clusters"] = [first]
    sample[2].write_text(json.dumps(manifest))
    result = score(sample)
    assert result["cluster_counts"]["eligible"] == 1
    assert result["attachment"]["uas"]["lower"] is None


def test_cluster_order_does_not_change_seeded_interval(sample):
    edit(sample[1], lambda tree: wrong(tree.findall(".//sentence")[1]))
    before = score(sample, seed=77)
    manifest = json.loads(sample[2].read_text())
    manifest["clusters"].reverse()
    sample[2].write_text(json.dumps(manifest))
    after = score(sample, seed=77)
    assert before["attachment"] == after["attachment"]
    assert before["inputs"]["cluster_manifest_sha256"] != after["inputs"]["cluster_manifest_sha256"]


@pytest.mark.parametrize("kwargs", [{"seed": -1}, {"seed": True}, {"seed": 2**64},
                                    {"replicates": 99}, {"replicates": 20001}, {"replicates": True}])
def test_bounded_parameters(sample, kwargs):
    with pytest.raises(ValueError):
        SCORER.score_uncertainty(*map(str, sample), **kwargs)


def test_cluster_draw_budget_is_bounded(sample, monkeypatch):
    monkeypatch.setattr(SCORER, "MAX_CLUSTER_DRAWS", 199)
    with pytest.raises(ValueError, match="draw budget"):
        score(sample)


def test_invalid_graph_identity_and_failed_cli_preserve_output(sample, tmp_path):
    output = tmp_path / "report.json"
    args = [str(sample[0]), str(sample[1]), "--clusters", str(sample[2]), "--replicates", "100", "--out", str(output)]
    assert SCORER.main(args) == 0
    before = output.read_bytes()
    edit(sample[1], lambda tree: tree.find(".//token").set("head-id", "999"))
    assert SCORER.main(args) == 1
    assert output.read_bytes() == before
    assert not list(tmp_path.glob(".report.json.*"))


def test_output_may_not_overwrite_inputs(sample):
    before = sample[0].read_bytes()
    assert SCORER.main([str(sample[0]), str(sample[1]), "--clusters", str(sample[2]),
                        "--out", str(sample[0])]) == 1
    assert sample[0].read_bytes() == before


def test_linear_percentile_interpolation_is_explicit():
    assert SCORER._percentile([0.0, .25, .75, 1.0], .5) == .5
    assert SCORER._percentile([0.0, 1.0], .025) == .025
