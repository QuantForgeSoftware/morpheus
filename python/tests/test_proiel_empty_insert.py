"""Explicit empty-node proposals preserve surface content and consume registry IDs."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import BOOKS, MorphToken, build_source, segment_sentences, validate_source
from morpheus_toolkit.proiel_xml import parse_xml

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/insert_proiel_empty.py'
spec = importlib.util.spec_from_file_location('insert_proiel_empty', SCRIPT)
empty = importlib.util.module_from_spec(spec)
spec.loader.exec_module(empty)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def context(tmp_path):
    tokens = [MorphToken(BOOKS['61'], 1, 1, 'N-', '----NSM-', word, word, word.rstrip('.'), 'λόγος')
              for word in ['λόγος', 'κόσμος.', 'ἄνθρωπος.']]
    xml = tmp_path / 'source.xml'
    build_source(segment_sentences(tokens), str(xml), source_id='test')
    root = parse_xml(xml.read_bytes())
    root.insert(0, ET.Comment('native provenance'))
    root.find('.//sentence').set('annotated-by', 'original-worker')
    root.find('.//token').append(ET.Comment('token evidence'))
    ET.ElementTree(root).write(xml, encoding='utf-8', xml_declaration=True)
    registry = tmp_path / 'registry'
    state = empty.registry_api.initialize(xml, registry)
    return {'tmp': tmp_path, 'xml': xml, 'registry': registry, 'head': state['head']['sha256']}


def plan():
    return {'plan_version': 1, 'nodes': [
        {'label': 'new:verb1', 'sentence_id': '1', 'after_token_id': '2', 'empty-token-sort': 'V',
         'head': None, 'relation': 'pred', 'information-status': 'new'}],
        'reattachments': [{'token_id': '1', 'head': 'new:verb1', 'relation': 'sub'},
                          {'token_id': '2', 'head': 'new:verb1', 'relation': 'obj'}]}


def run(context, proposal=None, *, out_name='bundle', expected_source=None, expected_registry=None, request_id='empty-one', schema=None):
    path = context['tmp'] / f'{out_name}-plan.json'
    raw = json.dumps(plan() if proposal is None else proposal).encode('utf-8')
    path.write_bytes(raw)
    out = context['tmp'] / out_name
    manifest = empty.insert(context['xml'], path, context['registry'], expected_source or digest(context['xml']),
                            expected_registry or context['head'], request_id, out, schema=schema)
    return manifest, out


def test_explicit_new_root_and_reattachments_preserve_surface_and_metadata(context):
    before = context['xml'].read_bytes()
    original_root = parse_xml(before)
    manifest, out = run(context)
    root = parse_xml((out / 'edited.xml').read_bytes())
    first, second, new, third = root.findall('.//token')
    assert [t.get('id') for t in (first, second, new, third)] == ['1', '2', '4', '3']
    assert first.get('head-id') == second.get('head-id') == '4'
    assert new.attrib == {'id': '4', 'empty-token-sort': 'V', 'information-status': 'new', 'relation': 'pred'}
    assert root.find('.//sentence').get('status') == 'annotated'
    assert root.findall('.//sentence')[1].get('status') == 'unannotated'
    assert root.find('.//sentence').get('annotated-by') == 'original-worker'
    for old, edited in zip(original_root.findall('.//token'), [first, second, third]):
        fixed = {key: value for key, value in edited.attrib.items() if key not in {'head-id', 'relation'}}
        assert fixed == old.attrib
        assert [(child.tag, child.text) for child in edited] == [(child.tag, child.text) for child in old]
    assert [(n.tag, n.text) for n in root.iter() if n.tag == ET.Comment] == [(n.tag, n.text) for n in original_root.iter() if n.tag == ET.Comment]
    assert context['xml'].read_bytes() == before
    assert validate_source(str(out / 'edited.xml')) == []
    assert manifest['new_nodes'][0]['anchor_token_id'] == '2'
    assert manifest['allocation_receipt']['snapshot']['allocations']['token'] == {'first': 4, 'last': 4, 'count': 1}
    assert manifest['output']['sha256'] == digest(out / 'edited.xml')
    assert manifest['plan_sha256'] == digest(out / 'plan.json')
    assert 'pending' in manifest['acceptance_status']
    assert json.loads((out / 'manifest.json').read_text()) == manifest


def test_forward_symbols_and_multiple_nodes_same_anchor_keep_plan_order(context):
    proposal = plan()
    proposal['nodes'][0]['head'] = 'new:conjunction'
    proposal['nodes'].append({'label': 'new:conjunction', 'sentence_id': '1', 'after_token_id': '2',
                              'empty-token-sort': 'C', 'head': None, 'relation': 'pred'})
    _, out = run(context, proposal)
    tokens = parse_xml((out / 'edited.xml').read_bytes()).find('.//sentence').findall('token')
    assert [t.get('id') for t in tokens] == ['1', '2', '4', '5']
    assert tokens[2].get('head-id') == '5'
    assert tokens[3].get('head-id') is None


def test_existing_annotated_empty_nodes_are_preserved(context):
    reserved = empty.registry_api.allocate(context['registry'], context['head'], 'preexisting', tokens=1)
    context['head'] = reserved['head']['sha256']
    root = parse_xml(context['xml'].read_bytes())
    sentence = root.find('.//sentence')
    sentence.set('status', 'annotated')
    first, second = sentence.findall('token')
    first.set('relation', 'pred')
    second.set('relation', 'obj')
    second.set('head-id', '1')
    old_empty = ET.SubElement(sentence, 'token', {'id': '4', 'empty-token-sort': 'P', 'head-id': '1', 'relation': 'sub'})
    ET.SubElement(old_empty, 'slash', {'target-id': '2', 'relation': 'xsub'})
    ET.ElementTree(root).write(context['xml'], encoding='utf-8')
    old_bytes = ET.tostring(old_empty)
    manifest, out = run(context)
    new_root = parse_xml((out / 'edited.xml').read_bytes())
    retained = next(t for t in new_root.findall('.//token') if t.get('id') == '4')
    assert ET.tostring(retained) == old_bytes
    assert manifest['new_nodes'][0]['token_id'] == '5'


@pytest.mark.parametrize('defect', ['p-node', 'unknown-attribute', 'duplicate-label', 'unknown-anchor', 'cross-anchor',
                                    'unknown-head', 'cross-head', 'invalid-info', 'bad-sort-type', 'bad-info-type',
                                    'bad-relation', 'duplicate-reattach', 'cross-reattach', 'invalid-token', 'node-form'])
def test_unsupported_or_malformed_plans_fail_before_reserving(context, defect):
    proposal = plan()
    node = proposal['nodes'][0]
    if defect == 'p-node':
        node['empty-token-sort'] = 'P'
    elif defect == 'unknown-attribute':
        node['confidence'] = 1.0
    elif defect == 'duplicate-label':
        proposal['nodes'].append(copy.deepcopy(node))
    elif defect == 'unknown-anchor':
        node['after_token_id'] = '999'
    elif defect == 'cross-anchor':
        node['after_token_id'] = '3'
    elif defect == 'unknown-head':
        node['head'] = 'new:missing'
    elif defect == 'cross-head':
        node['head'] = '3'
    elif defect == 'invalid-info':
        node['information-status'] = 'invented'
    elif defect == 'bad-sort-type':
        node['empty-token-sort'] = []
    elif defect == 'bad-info-type':
        node['information-status'] = {}
    elif defect == 'bad-relation':
        node['relation'] = 'xsub'
    elif defect == 'duplicate-reattach':
        proposal['reattachments'].append(proposal['reattachments'][0].copy())
    elif defect == 'cross-reattach':
        proposal['reattachments'][0]['token_id'] = '3'
    elif defect == 'invalid-token':
        proposal['reattachments'][0]['token_id'] = '999'
    else:
        node['form'] = 'invented surface token'
    with pytest.raises(ValueError):
        run(context, proposal)
    assert empty.registry_api.inspect(context['registry'])['head']['sha256'] == context['head']
    assert not (context['tmp'] / 'bundle').exists()


@pytest.mark.parametrize('defect', ['cycle', 'incomplete-original-edges'])
def test_invalid_complete_graph_consumes_ids_but_never_publishes(context, defect):
    proposal = plan()
    if defect == 'cycle':
        proposal['nodes'][0]['head'] = '1'
    else:
        proposal['reattachments'].pop()
    with pytest.raises(ValueError, match='failed validation'):
        run(context, proposal)
    assert not (context['tmp'] / 'bundle').exists()
    state = empty.registry_api.inspect(context['registry'])
    assert state['snapshot']['high_watermarks']['token'] == 4
    next_ids = empty.registry_api.allocate(context['registry'], state['head']['sha256'], 'later', tokens=1)
    assert next_ids['snapshot']['allocations']['token']['first'] == 5


def test_stale_source_stale_registry_wrong_membership_fail(context):
    with pytest.raises(ValueError, match='stale source'):
        run(context, expected_source='0' * 64)
    empty.registry_api.allocate(context['registry'], context['head'], 'other', tokens=1)
    with pytest.raises(ValueError, match='stale expected registry'):
        run(context)
    context['head'] = empty.registry_api.inspect(context['registry'])['head']['sha256']
    root = parse_xml(context['xml'].read_bytes())
    root.find('.//token').set('id', '999')
    ET.ElementTree(root).write(context['xml'], encoding='utf-8')
    with pytest.raises(ValueError, match='unreserved'):
        run(context)


@pytest.mark.parametrize('field', ['status', 'reviewed-by', 'reviewed-at'])
def test_review_certifications_are_not_carried_onto_changed_graphs(context, field):
    root = parse_xml(context['xml'].read_bytes())
    sentence = root.find('.//sentence')
    if field == 'status':
        sentence.set('status', 'reviewed')
        first, second = sentence.findall('token')
        first.set('relation', 'pred')
        second.set('relation', 'obj')
        second.set('head-id', '1')
    else:
        sentence.set(field, 'original-review')
    ET.ElementTree(root).write(context['xml'], encoding='utf-8')
    with pytest.raises(ValueError, match='review certification'):
        run(context)
    assert empty.registry_api.inspect(context['registry'])['head']['sha256'] == context['head']


def test_publication_failure_consumes_ids_and_exact_retry_is_idempotent(context, monkeypatch):
    original_replace = empty.os.replace
    def fail(src, dst):
        if Path(dst).name == 'manifest.json':
            raise OSError('simulated publication failure')
        return original_replace(src, dst)
    monkeypatch.setattr(empty.os, 'replace', fail)
    with pytest.raises(OSError, match='publication failure'):
        run(context)
    assert not (context['tmp'] / 'bundle').exists()
    assert empty.registry_api.inspect(context['registry'])['snapshot']['high_watermarks']['token'] == 4
    monkeypatch.setattr(empty.os, 'replace', original_replace)
    manifest, out = run(context)
    assert manifest['allocation_receipt']['idempotent'] is True
    with pytest.raises(ValueError, match='already exists'):
        run(context)
    changed = plan()
    changed['nodes'][0]['information-status'] = 'old'
    with pytest.raises(ValueError, match='stale expected registry'):
        run(context, changed, out_name='different')
    assert not list(context['tmp'].glob('.proiel-empty-*'))


def test_source_change_during_validation_preserved_without_publication(context, monkeypatch):
    validate = empty.validate_source
    before = context['xml'].read_bytes()
    def change(path, xsd_path=None):
        errors = validate(path, xsd_path=xsd_path)
        if Path(path).name == 'edited.xml':
            context['xml'].write_bytes(before + b'\n')
        return errors
    monkeypatch.setattr(empty, 'validate_source', change)
    with pytest.raises(ValueError, match='changed during validation'):
        run(context)
    assert context['xml'].read_bytes() == before + b'\n'
    assert not (context['tmp'] / 'bundle').exists()
    assert empty.registry_api.inspect(context['registry'])['snapshot']['high_watermarks']['token'] == 4


def test_cli_help_and_structural_no_approval_claim(context, capsys):
    path = context['tmp'] / 'cli-plan.json'
    path.write_text(json.dumps(plan()))
    args = ['--xml', str(context['xml']), '--plan', str(path), '--registry', str(context['registry']),
            '--expected-source-sha256', digest(context['xml']), '--expected-registry-sha256', context['head'],
            '--request-id', 'cli-one', '--out-dir', str(context['tmp'] / 'cli-out')]
    assert empty.main(args) == 0
    assert 'acceptance pending' in capsys.readouterr().out
    assert empty.main(args) == 1
    assert 'already exists' in capsys.readouterr().err


@pytest.mark.parametrize('mutation', ['form-edit', 'delete-token', 'boundary-edit'])
def test_surface_or_boundary_edit_requests_are_never_accepted(context, mutation):
    proposal = plan()
    if mutation == 'form-edit':
        proposal['reattachments'][0]['form'] = 'replacement'
    elif mutation == 'delete-token':
        proposal['delete_token_ids'] = ['1']
    else:
        proposal['nodes'][0]['new_sentence_id'] = '99'
    with pytest.raises(ValueError):
        run(context, proposal)
    assert empty.registry_api.inspect(context['registry'])['head']['sha256'] == context['head']


def test_missing_requested_schema_fails_before_reservation(context):
    with pytest.raises(ValueError, match='invalid source'):
        run(context, schema=context['tmp'] / 'absent-schema.xsd')
    assert empty.registry_api.inspect(context['registry'])['head']['sha256'] == context['head']


def test_pure_empty_plan_reconstruction_matches_bundle_without_registry_calls(context, monkeypatch):
    proposal = plan()
    manifest, out = run(context, proposal)
    root = parse_xml(context['xml'].read_bytes())
    def no_allocation(*args, **kwargs):
        raise AssertionError('pure application attempted an allocation')
    monkeypatch.setattr(empty.registry_api, 'allocate', no_allocation)
    applied = empty.apply_plan(root, proposal, 4)
    import io
    data = io.BytesIO()
    ET.ElementTree(root).write(data, encoding='utf-8', xml_declaration=True)
    assert data.getvalue() == (out / 'edited.xml').read_bytes()
    assert all(manifest[key] == value for key, value in applied.items())


def test_pure_empty_plan_reconstruction_rejects_reusing_current_token_ids(context):
    root = parse_xml(context['xml'].read_bytes())
    with pytest.raises(ValueError, match='reuse existing'):
        empty.apply_plan(root, plan(), 1)
