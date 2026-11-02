"""Synthetic tests for the internal scorer, independent of external corpora."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts' / 'score_proiel_annotations.py'
spec = importlib.util.spec_from_file_location('internal_proiel_scorer', SCRIPT)
scorer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scorer)


def fixture(tmp_path):
    root = ET.fromstring('''<proiel schema-version="2.1"><source id="synthetic"><div id="1">
      <sentence id="1" status="annotated">
        <token id="1" form="α" lemma="α" citation-part="1.1" part-of-speech="Nb" morphology="-s---mn--i" relation="pred" information-status="new" />
        <token id="2" form="β" lemma="β" citation-part="1.1" part-of-speech="Nb" morphology="-s---mn--i" relation="sub" head-id="1" information-status="old" />
      </sentence><sentence id="2" status="annotated">
        <token id="3" form="γ" lemma="γ" citation-part="1.2" part-of-speech="Nb" morphology="-s---mn--i" relation="pred" information-status="new" />
      </sentence></div></source></proiel>''')
    a, b = tmp_path / 'a.xml', tmp_path / 'b.xml'
    ET.ElementTree(root).write(a)
    ET.ElementTree(root).write(b)
    return a, b, root


def write(path, root):
    ET.ElementTree(root).write(path)


def test_identity_and_complete_scores(tmp_path):
    a, b, _ = fixture(tmp_path)
    result = scorer.score_annotations(a, b)
    assert result['attachment']['uas'] == {'correct': 3, 'total': 3, 'value': 1.0}
    assert result['attachment']['las']['value'] == 1
    assert result['inputs']['reference_sha256'] == result['inputs']['prediction_sha256']
    assert result['sentence_boundaries']['f1'] == 1
    assert result['relation_labels']['nominal_alpha']['value'] == 1


def test_primary_root_and_relation_disagreements(tmp_path):
    a, b, root = fixture(tmp_path)
    root.find('.//token[@id="2"]').attrib.pop('head-id')
    root.find('.//token[@id="3"]').set('relation', 'sub')
    write(b, root)
    result = scorer.score_annotations(a, b, mode='agreement')
    assert result['attachment']['uaa']['correct'] == 2
    assert result['attachment']['laa']['correct'] == 1
    assert 'uas' not in result['attachment']


@pytest.mark.parametrize('edit', ['form', 'citation', 'source', 'order', 'id'])
def test_identity_mismatch_is_error(tmp_path, edit):
    a, b, root = fixture(tmp_path)
    token = root.find('.//token')
    if edit == 'form':
        token.set('form', 'δ')
    elif edit == 'citation':
        token.set('citation-part', '9.9')
    elif edit == 'source':
        root.find('source').set('id', 'other')
    elif edit == 'id':
        token.set('id', '10')
        root.find('.//token[@id="2"]').set('head-id', '10')
    else:
        sentence = root.find('.//sentence')
        sentence.remove(token)
        sentence.append(token)
    write(b, root)
    with pytest.raises(ValueError, match='differ|identity'):
        scorer.score_annotations(a, b)


def test_boundary_scoring_ignores_sentence_ids_and_trivial_final_boundary(tmp_path):
    a, b, root = fixture(tmp_path)
    div = root.find('.//div')
    s1, s2 = div.findall('sentence')
    s1.set('id', '99')
    s1.append(s2.find('token'))
    div.remove(s2)
    write(b, root)
    result = scorer.score_annotations(a, b)
    assert result['attachment']['las']['value'] == 1
    assert result['sentence_boundaries'] == {'matched': 0, 'reference': 1, 'prediction': 0,
                                            'precision': 0, 'recall': 0, 'f1': 0}


def test_missing_prediction_counts_error_missing_gold_reported(tmp_path):
    a, b, root = fixture(tmp_path)
    root.find('.//token[@id="1"]').attrib.pop('relation')
    write(b, root)
    result = scorer.score_annotations(a, b)
    assert result['attachment']['uas']['correct'] == 2
    assert result['attachment']['uas']['total'] == 3
    assert result['attachment']['exclusions_and_missingness']['missing_prediction_syntax'] == 1
    result = scorer.score_annotations(b, a)
    assert result['attachment']['uas']['total'] == 2
    assert result['attachment']['exclusions_and_missingness']['missing_reference_syntax'] == 1


def test_information_abstention_and_missingness_not_hidden(tmp_path):
    a, b, root = fixture(tmp_path)
    root.find('.//token[@id="1"]').set('information-status', 'info_unannotatable')
    root.find('.//token[@id="2"]').attrib.pop('information-status')
    write(b, root)
    result = scorer.score_annotations(a, b, info_eligible={('synthetic', str(i)) for i in range(1, 4)})
    info = result['information_status']
    assert info['eligible_units'] == 3
    assert info['sides']['prediction']['substantive_coverage'] == 1 / 3
    assert info['sides']['prediction']['missing'] == 1
    assert info['sides']['prediction']['info_unannotatable'] == 1
    assert info['agreement']['total'] == 1
    with pytest.raises(ValueError, match='eligibility'):
        scorer.score_annotations(a, b, info_eligible={('synthetic', '999')})


def test_empty_heads_and_secondary_counts_are_explicit(tmp_path):
    a, b, root = fixture(tmp_path)
    first_sentence = root.find('.//sentence')
    ET.SubElement(first_sentence, 'token', {'id': '4', 'empty-token-sort': 'V', 'relation': 'pred'})
    token = first_sentence.find('token')
    token.set('head-id', '4')
    ET.SubElement(token, 'slash', {'target-id': '2', 'relation': 'xsub'})
    write(b, root)
    result = scorer.score_annotations(a, b)
    assert result['attachment']['uas']['correct'] == 2
    assert result['attachment']['exclusions_and_missingness']['prediction_head_is_empty'] == 1
    assert result['unsupported_layers']['empty_nodes']['prediction'] == 1
    assert result['unsupported_layers']['secondary_edges']['prediction'] == 1
    result = scorer.score_annotations(b, a)
    assert result['attachment']['uas']['total'] == 2
    assert result['attachment']['exclusions_and_missingness']['reference_head_is_empty'] == 1


@pytest.mark.parametrize('problem', ['cycle', 'dangling', 'duplicate', 'cross-sentence'])
def test_invalid_graphs_rejected(tmp_path, problem):
    a, b, root = fixture(tmp_path)
    t1, t2, t3 = root.findall('.//token')
    if problem == 'cycle':
        t1.set('head-id', '2')
    elif problem == 'dangling':
        t1.set('head-id', '999')
    elif problem == 'duplicate':
        t3.set('id', '1')
    else:
        t1.set('head-id', '3')
    write(b, root)
    with pytest.raises(ValueError):
        scorer.score_annotations(a, b)


def test_cli_json_and_failed_output_preservation(tmp_path):
    a, b, _ = fixture(tmp_path)
    out = tmp_path / 'out.json'
    assert scorer.main([str(a), str(b), '--mode', 'agreement', '--out', str(out)]) == 0
    payload = out.read_bytes()
    assert json.loads(payload)['attachment']['laa']['correct'] == 3
    b.write_text('<invalid/>')
    assert scorer.main([str(a), str(b), '--out', str(out)]) == 1
    assert out.read_bytes() == payload


def test_alpha_matches_finite_sample_nominal_definition():
    result = scorer._alpha([('a', 'a'), ('a', 'b'), ('b', 'b')])
    assert result['observed_disagreement'] == pytest.approx(1 / 3)
    assert result['expected_disagreement'] == pytest.approx(0.6)
    assert result['value'] == pytest.approx(4 / 9)
    assert scorer._alpha([('a', 'a')])['value'] is None


def test_agreement_is_symmetric_for_missing_labels_and_fields(tmp_path):
    a, b, root = fixture(tmp_path)
    token = root.find('.//token[@id="1"]')
    token.attrib.pop('relation')
    token.attrib.pop('lemma')
    write(b, root)
    forward = scorer.score_annotations(a, b, mode='agreement')
    reverse = scorer.score_annotations(b, a, mode='agreement')
    for name in ('uaa', 'laa'):
        assert forward['attachment'][name] == reverse['attachment'][name]
        assert forward['attachment'][name] == {'correct': 2, 'total': 3, 'value': 2 / 3}
    assert forward['fields']['lemma']['value'] == reverse['fields']['lemma']['value'] == 2 / 3
    assert reverse['partial_reference_diagnostic_only']
    assert reverse['reference_syntax_coverage']['value'] == 2 / 3


def test_two_missing_annotations_never_count_as_agreement(tmp_path):
    a, b, root = fixture(tmp_path)
    token = root.find('.//token[@id="1"]')
    for attr in ('relation', 'lemma', 'part-of-speech', 'morphology', 'information-status'):
        token.attrib.pop(attr)
    write(a, root)
    write(b, root)
    report = scorer.score_annotations(a, b, mode='agreement')
    assert report['attachment']['uaa']['correct'] == 2
    assert report['attachment']['uaa']['total'] == 3
    assert report['attachment']['laa']['correct'] == 2
    for metric in report['fields'].values():
        assert metric['correct'] == 2
        assert metric['total'] == 3
        assert metric['missing_reference'] == metric['missing_prediction'] == 1
    assert report['information_status']['agreement']['total'] == 2
    assert report['information_status']['sides']['reference']['missing'] == 1


def test_empty_head_agreement_exclusions_are_symmetric(tmp_path):
    a, b, root = fixture(tmp_path)
    first_sentence = root.find('.//sentence')
    ET.SubElement(first_sentence, 'token', {'id': '4', 'empty-token-sort': 'V', 'relation': 'pred'})
    first_sentence.find('token').set('head-id', '4')
    write(b, root)
    forward = scorer.score_annotations(a, b, mode='agreement')
    reverse = scorer.score_annotations(b, a, mode='agreement')
    assert forward['attachment']['uaa'] == reverse['attachment']['uaa'] == {'correct': 2, 'total': 2, 'value': 1.0}
    assert forward['attachment']['exclusions_and_missingness']['excluded_empty_head_units'] == 1
    assert reverse['attachment']['exclusions_and_missingness']['excluded_empty_head_units'] == 1
    # Accuracy retains a prediction-only empty attachment as an error.
    assert scorer.score_annotations(a, b)['attachment']['uas']['value'] == 2 / 3


@pytest.mark.parametrize('attr,value', [('relation', 'invented'), ('relation', 'xsub'),
                                       ('information-status', 'invented'),
                                       ('part-of-speech', 'NOUN'),
                                       ('morphology', 'garbage'), ('morphology', 'zzzzzzzzzz')])
def test_invalid_present_labels_rejected(tmp_path, attr, value):
    a, b, root = fixture(tmp_path)
    root.find('.//token').set(attr, value)
    write(b, root)
    with pytest.raises(ValueError, match='invalid'):
        scorer.score_annotations(a, b)


def test_invalid_status_and_secondary_labels_rejected(tmp_path):
    a, b, root = fixture(tmp_path)
    root.find('.//sentence').set('status', 'gold')
    write(b, root)
    with pytest.raises(ValueError, match='invalid sentence status'):
        scorer.score_annotations(a, b)
    root.find('.//sentence').set('status', 'reviewed')
    ET.SubElement(root.find('.//token'), 'slash', {'target-id': '2', 'relation': 'invented'})
    write(b, root)
    with pytest.raises(ValueError, match='invalid secondary'):
        scorer.score_annotations(a, b)


def test_empty_reference_has_no_accuracy_value_and_is_diagnostic(tmp_path):
    a, b, root = fixture(tmp_path)
    for token in root.findall('.//token'):
        token.attrib.pop('relation')
    write(a, root)
    result = scorer.score_annotations(a, b)
    assert result['attachment']['uas'] == {'correct': 0, 'total': 0, 'value': None}
    assert result['partial_reference_diagnostic_only']
    assert result['reference_syntax_coverage']['value'] == 0


def test_missing_identity_and_overwriting_inputs_rejected(tmp_path):
    a, b, root = fixture(tmp_path)
    original = a.read_bytes()
    assert scorer.main([str(a), str(b), '--out', str(a)]) == 1
    assert a.read_bytes() == original
    root.find('.//token').attrib.pop('citation-part')
    write(a, root)
    write(b, root)
    with pytest.raises(ValueError, match='identity'):
        scorer.score_annotations(a, b)
