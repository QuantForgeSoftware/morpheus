"""Synthetic declared tier evidence; no authenticated humans or gold certification."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import BOOKS, MorphToken, build_source, segment_sentences

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/validate_proiel_tiers.py'
spec = importlib.util.spec_from_file_location('validate_proiel_tiers', SCRIPT)
tiers = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tiers)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def linked(path):
    return {'path': path.name, 'sha256': digest(path)}


@pytest.fixture
def context(tmp_path):
    tokens = [MorphToken(BOOKS['61'], 1, 1, 'N-', '----NSM-', word, word, word.rstrip('.'), 'λόγος')
              for word in ['λόγος', 'κόσμος.', 'ἄνθρωπος.']]
    xml = tmp_path / 'accepted.xml'
    build_source(segment_sentences(tokens), str(xml), source_id='synthetic')
    root = ET.parse(xml).getroot()
    for sentence in root.findall('.//sentence'):
        sentence.set('status', 'reviewed')
        first = sentence.find('token').get('id')
        for token in sentence.findall('token'):
            token.set('relation', 'pred' if token.get('id') == first else 'sub')
            if token.get('id') != first:
                token.set('head-id', first)
            token.set('information-status', 'new')
    ET.ElementTree(root).write(xml, encoding='utf-8', xml_declaration=True)
    manual = tmp_path / 'manual.md'
    manual.write_text('Synthetic unfrozen manual for evidence validator tests; no linguistic approval.')
    enabled = ['syntax', 'lemma', 'pos', 'morph', 'info']
    manifest = {'manifest_version': 1, 'accepted_xml_sha256': digest(xml), 'manual': linked(manual),
                'enabled_layers': enabled,
                'actors': [{'actor_id': actor, 'kind': 'human', 'qualified': True}
                           for actor in ['synthetic-a', 'synthetic-b', 'synthetic-c']], 'claims': []}
    return {'xml': xml, 'manual': manual, 'tmp': tmp_path, 'manifest': manifest}


def write_manifest(context):
    path = context['tmp'] / 'tiers.json'
    path.write_text(json.dumps(context['manifest']))
    return path


def evidence(context, kind, actor='synthetic-c', layers=None, name=None):
    path = context['tmp'] / f'{name or kind}.json'
    record = {'evidence_version': 1, 'kind': kind, 'actor_id': actor,
              'accepted_xml_sha256': context['manifest']['accepted_xml_sha256'],
              'layers': layers or context['manifest']['enabled_layers'], 'token_ids': ['1', '2'],
              'note': 'Synthetic structural fixture; no actual human qualification, independence, or approval certified.'}
    path.write_text(json.dumps(record))
    return linked(path)


def gold(context, layer='lemma', different_boundaries=True):
    submissions = []
    for index, actor in enumerate(['synthetic-a', 'synthetic-b']):
        path = context['tmp'] / f'submission-{index}.xml'
        root = ET.parse(context['xml']).getroot()
        if index == 1 and different_boundaries:
            first, second = root.findall('.//sentence')
            for token in second.findall('token'):
                first.append(token)
            root.find('.//div').remove(second)
        ET.ElementTree(root).write(path, encoding='utf-8')
        submissions.append({'actor_id': actor, **linked(path), 'independent': True,
                            'layers': [layer], 'token_ids': ['1', '2']})
    claim = {'sentence_id': '1', 'layer': layer, 'tier': 'gold', 'submissions': submissions,
             'adjudication': evidence(context, 'adjudication', layers=[layer])}
    context['manifest']['claims'] = [claim]
    return claim


def silver(context, audited=True):
    claim = {'sentence_id': '1', 'layer': 'syntax', 'tier': 'silver', 'audited': audited,
             'review': evidence(context, 'review', 'synthetic-a')}
    if audited:
        claim['audit'] = evidence(context, 'audit', 'synthetic-b')
    context['manifest']['claims'] = [claim]
    return claim


def validate(context):
    return tiers.validate(context['xml'], write_manifest(context))


def test_missing_claims_default_bronze_even_when_xml_status_is_reviewed(context):
    report = validate(context)
    assert report['evidence_structure_valid'] is True and report['certification'] is False
    assert all(counts == {'bronze': 2, 'silver': 0, 'gold': 0} for counts in report['claimed_counts'].values())
    assert len(report['missing_claims']) == 2
    assert report['incomplete_annotation'] == []
    assert all(report['remaining_requirements'].values())


@pytest.mark.parametrize('layer', ['syntax', 'lemma', 'pos', 'morph', 'info'])
def test_gold_structure_accepts_canonical_surface_scope_despite_independent_boundaries(context, layer):
    gold(context, layer)
    before = context['xml'].read_bytes()
    report = validate(context)
    assert report['claimed_counts'][layer] == {'bronze': 1, 'silver': 0, 'gold': 1}
    assert report['certification'] is False
    assert context['xml'].read_bytes() == before


@pytest.mark.parametrize('defect', ['same-actor', 'same-file', 'not-independent', 'unqualified', 'scope', 'submission-hash', 'missing-layer', 'unknown-actor', 'unknown-field'])
def test_gold_requires_distinct_declared_qualified_independent_preserved_submissions(context, defect):
    claim = gold(context)
    second = claim['submissions'][1]
    if defect == 'same-actor':
        second['actor_id'] = claim['submissions'][0]['actor_id']
    elif defect == 'same-file':
        second['path'] = claim['submissions'][0]['path']
        second['sha256'] = claim['submissions'][0]['sha256']
    elif defect == 'not-independent':
        second['independent'] = False
    elif defect == 'unqualified':
        context['manifest']['actors'][1]['qualified'] = False
    elif defect == 'scope':
        second['token_ids'] = ['1']
    elif defect == 'submission-hash':
        second['sha256'] = '0' * 64
    elif defect == 'missing-layer':
        second['layers'] = ['syntax']
    elif defect == 'unknown-actor':
        second['actor_id'] = 'unknown'
    else:
        second['model_approval'] = True
    with pytest.raises(ValueError):
        validate(context)


@pytest.mark.parametrize('defect', ['form', 'citation', 'unknown-token', 'wrong-source'])
def test_submission_surfaces_and_source_are_canonical(context, defect):
    claim = gold(context)
    second = claim['submissions'][1]
    path = context['tmp'] / second['path']
    root = ET.parse(path).getroot()
    token = root.find('.//token')
    if defect == 'form':
        token.set('form', 'replacement')
    elif defect == 'citation':
        token.set('citation-part', 'OTHER 1.1')
    elif defect == 'unknown-token':
        token.set('id', '99')
        # Preserve a structurally valid graph while making its canonical identity wrong.
        for dependent in root.findall('.//token'):
            if dependent.get('head-id') == '1':
                dependent.set('head-id', '99')
    else:
        root.find('source').set('id', 'different')
    ET.ElementTree(root).write(path, encoding='utf-8')
    second['sha256'] = digest(path)
    with pytest.raises(ValueError):
        validate(context)


@pytest.mark.parametrize('defect', ['syntax', 'lemma', 'pos', 'morph', 'info'])
def test_incomplete_nonbronze_annotations_fail_while_unclaimed_bronze_reports_missing(context, defect):
    root = ET.parse(context['xml']).getroot()
    token = root.find('.//token')
    if defect == 'syntax':
        for sentence in root.findall('.//sentence'):
            sentence.set('status', 'unannotated')
            for node in sentence.findall('token'):
                node.attrib.pop('relation', None)
                node.attrib.pop('head-id', None)
    elif defect == 'lemma':
        token.set('lemma', '_')
    elif defect == 'pos':
        token.set('part-of-speech', 'X-')
    elif defect == 'morph':
        token.set('morphology', '----------')
    else:
        token.set('information-status', 'no_info_status')
    ET.ElementTree(root).write(context['xml'], encoding='utf-8')
    context['manifest']['accepted_xml_sha256'] = digest(context['xml'])
    bronze_report = validate(context)
    assert {'sentence_id': '1', 'layer': defect} in bronze_report['incomplete_annotation']
    gold(context, defect, different_boundaries=False)
    with pytest.raises(ValueError, match='incomplete'):
        validate(context)


@pytest.mark.parametrize('audited', [False, True])
def test_silver_records_review_and_optional_second_reviewer_without_statistical_claim(context, audited):
    silver(context, audited)
    report = validate(context)
    assert report['claimed_counts']['syntax']['silver'] == 1
    assert report['certification'] is False
    assert report['remaining_requirements']['silver_book_level_audit_rate_and_statistical_release_acceptance'] is True


@pytest.mark.parametrize('defect', ['same-auditor', 'missing-review-layer', 'missing-audit', 'wrong-accepted-hash', 'wrong-scope', 'unknown-evidence-field'])
def test_silver_review_audit_evidence_is_explicit_scoped_and_distinct(context, defect):
    claim = silver(context)
    if defect == 'missing-audit':
        del claim['audit']
    else:
        link = claim['review'] if defect == 'missing-review-layer' else claim['audit']
        path = context['tmp'] / link['path']
        record = json.loads(path.read_text())
        if defect == 'same-auditor':
            record['actor_id'] = 'synthetic-a'
        elif defect == 'missing-review-layer':
            record['layers'] = ['syntax']
        elif defect == 'wrong-accepted-hash':
            record['accepted_xml_sha256'] = '0' * 64
        elif defect == 'wrong-scope':
            record['token_ids'] = ['1']
        else:
            record['approved_gold'] = True
        path.write_text(json.dumps(record))
        link['sha256'] = digest(path)
    with pytest.raises(ValueError):
        validate(context)


@pytest.mark.parametrize('defect', ['manual-hash', 'accepted-hash', 'duplicate-claim', 'unknown-sentence', 'unknown-layer', 'duplicate-actor', 'unknown-field'])
def test_manifest_hashes_identities_and_fields_are_strict(context, defect):
    claim = {'sentence_id': '1', 'layer': 'lemma', 'tier': 'bronze'}
    context['manifest']['claims'] = [claim]
    if defect == 'manual-hash':
        context['manual'].write_text('changed manual')
    elif defect == 'accepted-hash':
        context['manifest']['accepted_xml_sha256'] = '0' * 64
    elif defect == 'duplicate-claim':
        context['manifest']['claims'].append(copy.deepcopy(claim))
    elif defect == 'unknown-sentence':
        claim['sentence_id'] = '999'
    elif defect == 'unknown-layer':
        claim['layer'] = 'semantics'
    elif defect == 'duplicate-actor':
        context['manifest']['actors'].append(copy.deepcopy(context['manifest']['actors'][0]))
    else:
        context['manifest']['gold_approved'] = True
    with pytest.raises(ValueError):
        validate(context)


def test_output_is_exclusive_inputs_unchanged_and_duplicate_json_keys_rejected(context, capsys):
    manifest_path = write_manifest(context)
    original_xml, original_manifest = context['xml'].read_bytes(), manifest_path.read_bytes()
    report = context['tmp'] / 'report.json'
    args = ['--xml', str(context['xml']), '--manifest', str(manifest_path), '--out', str(report)]
    assert tiers.main(args) == 0
    original_report = report.read_bytes()
    assert json.loads(original_report)['certification'] is False
    assert tiers.main(args) == 1
    assert 'already exists' in capsys.readouterr().err
    assert report.read_bytes() == original_report
    assert context['xml'].read_bytes() == original_xml and manifest_path.read_bytes() == original_manifest
    manifest_path.write_text('{"manifest_version":1,"manifest_version":2}')
    with pytest.raises(ValueError, match='duplicate JSON'):
        tiers.validate(context['xml'], manifest_path)


def test_two_hardlinked_paths_are_not_two_preserved_submission_files(context):
    import os
    claim = gold(context)
    first, second = claim['submissions']
    path = context['tmp'] / second['path']
    path.unlink()
    os.link(context['tmp'] / first['path'], path)
    second['sha256'] = digest(path)
    with pytest.raises(ValueError, match='preserved files'):
        validate(context)


def test_input_change_before_report_fails_without_publication(context, monkeypatch):
    manifest = write_manifest(context)
    original_complete = tiers._complete
    changed = False
    def change_manual(root, scope, layer):
        nonlocal changed
        if not changed:
            context['manual'].write_text('changed externally during evidence validation')
            changed = True
        return original_complete(root, scope, layer)
    monkeypatch.setattr(tiers, '_complete', change_manual)
    output = context['tmp'] / 'report.json'
    assert tiers.main(['--xml', str(context['xml']), '--manifest', str(manifest), '--out', str(output)]) == 1
    assert not output.exists()


def test_info_abstentions_and_missing_values_are_not_substantive_coverage(context):
    root = ET.parse(context['xml']).getroot()
    first, second, third = root.findall('.//token')
    first.set('information-status', 'info_unannotatable')
    second.set('information-status', 'no_info_status')
    third.attrib.pop('information-status')
    ET.ElementTree(root).write(context['xml'], encoding='utf-8')
    context['manifest']['accepted_xml_sha256'] = digest(context['xml'])
    coverage = validate(context)['information_status_coverage']
    assert coverage['surface_tokens'] == 3 and coverage['substantive_statuses'] == 0
    assert coverage['unannotatable'] == coverage['undecided'] == coverage['missing'] == 1
    assert coverage['by_sentence'][0]['unannotatable'] == 1


def test_explicit_unannotatable_is_structurally_complete_but_disclosed_as_abstention(context):
    root = ET.parse(context['xml']).getroot()
    for token in root.find('.//sentence').findall('token'):
        token.set('information-status', 'info_unannotatable')
    ET.ElementTree(root).write(context['xml'], encoding='utf-8')
    context['manifest']['accepted_xml_sha256'] = digest(context['xml'])
    gold(context, 'info')
    report = validate(context)
    assert report['evidence_structure_valid'] is True and report['certification'] is False
    assert report['information_status_coverage']['unannotatable'] == 2
    assert report['information_status_coverage']['substantive_statuses'] == 1
