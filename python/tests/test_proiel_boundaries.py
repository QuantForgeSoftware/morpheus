"""Explicit registry-backed sentence edits preserve native token content."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import BOOKS, MorphToken, build_source, segment_sentences
from morpheus_toolkit.proiel_xml import parse_xml

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/edit_proiel_boundaries.py'
spec = importlib.util.spec_from_file_location('edit_proiel_boundaries', SCRIPT)
boundaries = importlib.util.module_from_spec(spec)
spec.loader.exec_module(boundaries)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def context(tmp_path):
    words = ['λόγος', 'ἄνθρωπος', 'κόσμος.', 'λόγος.', 'κόσμος.']
    tokens = [MorphToken(BOOKS['61'], 1, 1, 'N-', '----NSM-', word, word, word.rstrip('.'), 'λόγος')
              for word in words]
    xml = tmp_path / 'source.xml'
    build_source(segment_sentences(tokens), str(xml), source_id='test')
    root = ET.parse(xml).getroot()
    root.insert(0, ET.Comment('source provenance'))
    sentence = root.find('.//sentence')
    sentence.set('annotated-by', 'proposal-worker')
    sentence.insert(1, ET.Comment('token-local note'))
    sentence.insert(2, ET.ProcessingInstruction('review', 'pending'))
    sentence.find('token').append(ET.Comment('token evidence'))
    ET.ElementTree(root).write(xml, encoding='utf-8', xml_declaration=True)
    registry = tmp_path / 'registry'
    initial = boundaries.registry_api.initialize(xml, registry)
    return {'xml': xml, 'registry': registry, 'head': initial['head']['sha256'], 'tmp': tmp_path}


def run(context, operations, *, out_name='bundle', request_id='edit-one', source=None, expected_head=None):
    source = source or context['xml']
    plan = context['tmp'] / f'{out_name}-plan.json'
    plan.write_text(json.dumps({'plan_version': 1, 'operations': operations}))
    out = context['tmp'] / out_name
    result = boundaries.edit(source, plan, context['registry'], digest(source),
                             expected_head or context['head'], request_id, out)
    return result, out


def token_content(root):
    return [ET.tostring(t, encoding='unicode').strip() for t in root.findall('.//token')]


def comments(root):
    return [(node.tag, node.text) for node in root.iter() if node.tag in {ET.Comment, ET.ProcessingInstruction}]


def test_split_then_merge_preserves_ids_tokens_punctuation_comments_and_provenance(context):
    original = context['xml'].read_bytes()
    root = parse_xml(original)
    token_before = token_content(root)
    old_sentence = root.find('.//sentence')
    old_id = old_sentence.get('id')
    cut = old_sentence.findall('token')[1].get('id')
    manifest, out = run(context, [{'type': 'split', 'sentence_id': old_id, 'before_token_ids': [cut]}])
    edited = out / 'edited.xml'
    split_root = parse_xml(edited.read_bytes())
    created = manifest['ancestry'][0]['created']
    assert [item['sentence_id'] for item in created] == ['4', '5']
    assert manifest['ancestry'][0]['retired'][0]['sentence_id'] == old_id
    assert [item['token_ids'] for item in created] == [['1'], ['2', '3']]
    assert token_content(split_root) == token_before
    assert comments(split_root) == comments(root)
    assert all(s.get('annotated-by') == 'proposal-worker' for s in split_root.findall('.//sentence')[:2])
    second, merged_out = run(context, [{'type': 'merge', 'sentence_ids': ['4', '5']}],
                             out_name='merged', request_id='merge-one', source=edited,
                             expected_head=manifest['allocation_receipt']['head']['sha256'])
    merged_root = parse_xml((merged_out / 'edited.xml').read_bytes())
    assert token_content(merged_root) == token_before
    assert comments(merged_root) == comments(root)
    assert len(merged_root.findall('.//sentence')) == len(root.findall('.//sentence'))
    assert merged_root.find('.//sentence').get('id') == '6'
    assert context['xml'].read_bytes() == original
    assert manifest['acceptance_status'] == 'pending integrator acceptance'
    assert json.loads((out / 'manifest.json').read_text()) == manifest
    assert manifest['output']['sha256'] == digest(edited)
    assert manifest['plan_sha256'] == digest(out / 'plan.json')
    assert second['ancestry'][0]['created'][0]['ancestor_sentence_ids'] == ['4', '5']


def test_split_outer_sentence_presentation_preserved(context):
    xml = context['xml']
    root = parse_xml(xml.read_bytes())
    sentence = root.find('.//sentence')
    sentence.set('presentation-before', 'START')
    sentence.set('presentation-after', 'END')
    ET.ElementTree(root).write(xml, encoding='utf-8')
    _, out = run(context, [{'type': 'split', 'sentence_id': '1', 'before_token_ids': ['2', '3']}])
    split = parse_xml((out / 'edited.xml').read_bytes()).findall('.//sentence')[:3]
    assert [s.get('presentation-before') for s in split] == ['START', None, None]
    assert [s.get('presentation-after') for s in split] == [None, None, 'END']


@pytest.mark.parametrize('operations', [
    [{'type': 'split', 'sentence_id': '1', 'before_token_ids': ['1']}],
    [{'type': 'split', 'sentence_id': '1', 'before_token_ids': ['3', '2']}],
    [{'type': 'split', 'sentence_id': '1', 'before_token_ids': ['2', '2']}],
    [{'type': 'split', 'sentence_id': '1', 'before_token_ids': ['999']}],
    [{'type': 'split', 'sentence_id': '1', 'before_token_ids': ['2']}, {'type': 'merge', 'sentence_ids': ['1', '2']}],
    [{'type': 'merge', 'sentence_ids': ['1', '3']}],
    [{'type': 'merge', 'sentence_ids': ['2', '1']}],
    [{'type': 'merge', 'sentence_ids': ['2', '2']}],
    [{'type': 'merge', 'sentence_ids': ['2']}],
    [{'type': 'unknown', 'sentence_id': '1'}],
    [{'type': 'split', 'sentence_id': '999', 'before_token_ids': ['2']}],
])
def test_invalid_or_conflicting_operations_do_not_reserve_ids(context, operations):
    with pytest.raises(ValueError):
        run(context, operations)
    assert boundaries.registry_api.inspect(context['registry'])['head']['sha256'] == context['head']
    assert not (context['tmp'] / 'bundle').exists()


@pytest.mark.parametrize('defect', ['annotated', 'empty', 'syntax', 'alignment', 'provenance', 'interior-presentation', 'intervening-comment', 'cross-div'])
def test_unsupported_changes_are_rejected_without_annotation_loss(context, defect):
    xml = context['xml']
    root = parse_xml(xml.read_bytes())
    first, second, third = root.findall('.//sentence')
    operations = [{'type': 'merge', 'sentence_ids': ['2', '3']}]
    if defect == 'annotated':
        second.set('status', 'reviewed')
        second.find('token').set('relation', 'pred')
    elif defect == 'empty':
        second.find('token').attrib.pop('form')
        second.find('token').set('empty-token-sort', 'P')
    elif defect == 'syntax':
        second.find('token').set('antecedent-id', '1')
    elif defect == 'alignment':
        second.set('alignment-id', '2')
    elif defect == 'provenance':
        third.set('annotated-by', 'different-worker')
    elif defect == 'interior-presentation':
        second.set('presentation-after', 'interior')
    elif defect == 'intervening-comment':
        div = root.find('.//div')
        div.insert(list(div).index(third), ET.Comment('division-scoped evidence'))
    else:
        div = ET.SubElement(root.find('source'), 'div', {'id': '2'})
        ET.SubElement(div, 'title').text = 'Matthew 2'
        root.find('.//div').remove(third)
        div.append(third)
        # Register this legitimate pre-edit source with two divisions.
        ET.ElementTree(root).write(xml, encoding='utf-8')
        other_registry = context['tmp'] / 'two-div-registry'
        init = boundaries.registry_api.initialize(xml, other_registry)
        context['registry'], context['head'] = other_registry, init['head']['sha256']
    ET.ElementTree(root).write(xml, encoding='utf-8')
    before = xml.read_bytes()
    with pytest.raises(ValueError):
        run(context, operations)
    assert xml.read_bytes() == before
    assert boundaries.registry_api.inspect(context['registry'])['head']['sha256'] == context['head']


def test_stale_source_and_registry_rejected(context):
    plan = context['tmp'] / 'plan.json'
    plan.write_text(json.dumps({'plan_version': 1, 'operations': [{'type': 'split', 'sentence_id': '1', 'before_token_ids': ['2']}]}))
    with pytest.raises(ValueError, match='stale source'):
        boundaries.edit(context['xml'], plan, context['registry'], '0' * 64, context['head'], 'one', context['tmp'] / 'out')
    boundaries.registry_api.allocate(context['registry'], context['head'], 'other-worker', sentences=1)
    with pytest.raises(ValueError, match='stale expected registry'):
        boundaries.edit(context['xml'], plan, context['registry'], digest(context['xml']), context['head'], 'one', context['tmp'] / 'out')


@pytest.mark.parametrize('change', ['source', 'unknown-token', 'missing-original-token'])
def test_registry_source_and_token_membership_enforced(context, change):
    xml = context['xml']
    root = parse_xml(xml.read_bytes())
    if change == 'source':
        root.find('source').set('id', 'other-source')
    elif change == 'unknown-token':
        root.find('.//token').set('id', '999')
    else:
        sentence = root.find('.//sentence')
        sentence.remove(sentence.findall('token')[-1])
    ET.ElementTree(root).write(xml, encoding='utf-8')
    with pytest.raises(ValueError):
        run(context, [{'type': 'split', 'sentence_id': '1', 'before_token_ids': ['2']}])
    assert boundaries.registry_api.inspect(context['registry'])['head']['sha256'] == context['head']


def test_failed_publication_consumes_ids_and_retry_is_plan_bound(context, monkeypatch):
    original_replace = boundaries.os.replace
    def fail_publication(src, dst):
        if Path(dst).name == 'manifest.json':
            raise OSError('simulated publication failure')
        return original_replace(src, dst)
    monkeypatch.setattr(boundaries.os, 'replace', fail_publication)
    operations = [{'type': 'split', 'sentence_id': '1', 'before_token_ids': ['2']}]
    with pytest.raises(OSError, match='publication failure'):
        run(context, operations)
    assert not (context['tmp'] / 'bundle').exists()
    current = boundaries.registry_api.inspect(context['registry'])
    assert current['snapshot']['high_watermarks']['sentence'] == 5
    monkeypatch.setattr(boundaries.os, 'replace', original_replace)
    manifest, out = run(context, operations)
    assert manifest['allocation_receipt']['idempotent'] is True
    with pytest.raises(ValueError, match='already exists'):
        run(context, operations)
    with pytest.raises(ValueError, match='stale expected registry'):
        run(context, [{'type': 'split', 'sentence_id': '1', 'before_token_ids': ['3']}], out_name='different')
    after = boundaries.registry_api.allocate(context['registry'], current['head']['sha256'], 'later-worker', sentences=1)
    assert after['snapshot']['allocations']['sentence']['first'] == 6
    assert not list(context['tmp'].glob('.proiel-boundaries-*'))


def test_changed_source_during_validation_does_not_publish_or_recycle(context, monkeypatch):
    validate = boundaries.validate_source
    original = context['xml'].read_bytes()
    def edit_source_during_result_validation(path):
        errors = validate(path)
        if Path(path).name == 'edited.xml':
            context['xml'].write_bytes(original + b'\n')
        return errors
    monkeypatch.setattr(boundaries, 'validate_source', edit_source_during_result_validation)
    with pytest.raises(ValueError, match='changed during validation'):
        run(context, [{'type': 'split', 'sentence_id': '1', 'before_token_ids': ['2']}])
    assert not (context['tmp'] / 'bundle').exists()
    assert boundaries.registry_api.inspect(context['registry'])['snapshot']['high_watermarks']['sentence'] == 5
    assert context['xml'].read_bytes() == original + b'\n'


@pytest.mark.parametrize('defect', ['noncanonical-id', 'nested-token', 'sentence-tail'])
def test_unrepresentable_metadata_and_identity_structure_fail_explicitly(context, defect):
    xml = context['xml']
    root = parse_xml(xml.read_bytes())
    if defect == 'noncanonical-id':
        root.find('.//token').set('id', '01')
    elif defect == 'nested-token':
        metadata = ET.SubElement(root, 'metadata')
        ET.SubElement(metadata, 'token', {'id': '1'})
    else:
        root.find('.//sentence').tail = 'meaningful outside-sentence metadata'
    ET.ElementTree(root).write(xml, encoding='utf-8')
    with pytest.raises(ValueError):
        run(context, [{'type': 'split', 'sentence_id': '1', 'before_token_ids': ['2']}])
    assert boundaries.registry_api.inspect(context['registry'])['head']['sha256'] == context['head']


def test_cli_and_existing_bundle_fail_closed(context, capsys):
    plan = context['tmp'] / 'cli-plan.json'
    plan.write_text(json.dumps({'plan_version': 1, 'operations': [{'type': 'split', 'sentence_id': '1', 'before_token_ids': ['2']}]}))
    args = ['--xml', str(context['xml']), '--plan', str(plan), '--registry', str(context['registry']),
            '--expected-source-sha256', digest(context['xml']), '--expected-registry-sha256', context['head'],
            '--request-id', 'cli-one', '--out-dir', str(context['tmp'] / 'cli-out')]
    assert boundaries.main(args) == 0
    assert boundaries.main(args) == 1
    assert 'already exists' in capsys.readouterr().err


@pytest.mark.parametrize('field', ['reviewed-by', 'reviewed-at'])
def test_prior_review_certification_is_not_copied_to_new_boundaries(context, field):
    xml = context['xml']
    root = parse_xml(xml.read_bytes())
    root.find('.//sentence').set(field, 'prior-review')
    ET.ElementTree(root).write(xml, encoding='utf-8')
    with pytest.raises(ValueError, match='review certification'):
        run(context, [{'type': 'split', 'sentence_id': '1', 'before_token_ids': ['2']}])
    assert boundaries.registry_api.inspect(context['registry'])['head']['sha256'] == context['head']
