"""Read-only namespace/reconstruction witnesses; synthetic proposals remain unaccepted."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import shutil
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import BOOKS, MorphToken, build_source, segment_sentences
from morpheus_toolkit.proiel_xml import parse_xml

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/verify_proiel_structural.py'
spec = importlib.util.spec_from_file_location('verify_proiel_structural', SCRIPT)
verify_api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify_api)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def context(tmp_path):
    xml = tmp_path / 'base.xml'
    rows = [MorphToken(BOOKS['61'], 1, 1, 'N-', '----NSM-', word, word, word.rstrip('.'), 'λόγος')
            for word in ['λόγος', 'κόσμος.', 'ἄνθρωπος.']]
    build_source(segment_sentences(rows), str(xml), source_id='synthetic')
    root = parse_xml(xml.read_bytes())
    root.insert(0, ET.Comment('synthetic source metadata'))
    root.find('.//token').append(ET.Comment('synthetic token provenance'))
    ET.ElementTree(root).write(xml, encoding='utf-8', xml_declaration=True)
    registry = tmp_path / 'ids'
    head = verify_api.REGISTRY.initialize(xml, registry)['head']
    return {'tmp': tmp_path, 'xml': xml, 'registry': registry, 'head': head}


def bundle(context, kind='boundary'):
    out = context['tmp'] / f'{kind}-bundle'
    plan = context['tmp'] / f'{kind}-plan.json'
    if kind == 'boundary':
        plan.write_text(json.dumps({'plan_version': 1, 'operations': [
            {'type': 'split', 'sentence_id': '1', 'before_token_ids': ['2']}]}))
        manifest = verify_api.BOUNDARY.edit(context['xml'], plan, context['registry'], digest(context['xml']),
                                           context['head']['sha256'], 'synthetic-split', out)
    else:
        plan.write_text(json.dumps({'plan_version': 1, 'nodes': [
            {'label': 'new:verb', 'sentence_id': '1', 'after_token_id': '2', 'empty-token-sort': 'V',
             'head': None, 'relation': 'pred'}],
            'reattachments': [{'token_id': '1', 'head': 'new:verb', 'relation': 'sub'},
                              {'token_id': '2', 'head': 'new:verb', 'relation': 'obj'}]}))
        manifest = verify_api.EMPTY.insert(context['xml'], plan, context['registry'], digest(context['xml']),
                                           context['head']['sha256'], 'synthetic-empty', out)
    return out, manifest


def observed_files(root):
    return {str(path.relative_to(root)): path.read_bytes() for path in root.rglob('*') if path.is_file() and not path.is_symlink()}


def verify(context, out):
    return verify_api.verify(context['xml'], digest(context['xml']), out, context['registry'])


def save_manifest(out, manifest):
    (out / 'manifest.json').write_text(json.dumps(manifest))


@pytest.mark.parametrize('kind', ['boundary', 'empty'])
def test_valid_bundle_verifies_without_any_source_bundle_or_registry_write(context, kind, monkeypatch):
    out, manifest = bundle(context, kind)
    before = observed_files(context['tmp'])
    def forbidden(*args, **kwargs):
        raise AssertionError('read-only verifier attempted allocation/recovery/write')
    for name in ('allocate', 'inspect', '_read_chain', '_write_head', '_publish', 'validate_xml_membership'):
        monkeypatch.setattr(verify_api.REGISTRY, name, forbidden)
    monkeypatch.setattr(verify_api.EMPTY.registry_api, 'allocate', forbidden)
    witness = verify(context, out)
    assert witness['structural_proposal_verified'] is True
    assert witness['certification'] is False and witness['acceptance_status'] == 'unaccepted diagnostic witness'
    assert witness['registry']['allocation_sha256'] == manifest['allocation_receipt']['allocation_sha256']
    assert observed_files(context['tmp']) == before


@pytest.mark.parametrize('kind', ['boundary', 'empty'])
@pytest.mark.parametrize('edit', ['token-lemma', 'header', 'token-punctuation'])
def test_rehashed_undeclared_native_edits_do_not_pass_reconstruction(context, kind, edit):
    out, manifest = bundle(context, kind)
    root = parse_xml((out / 'edited.xml').read_bytes())
    if edit == 'token-lemma':
        root.find('.//token').set('lemma', 'undeclared')
    elif edit == 'header':
        root.find('source/title').text = 'undeclared source revision'
    else:
        root.find('.//token').set('presentation-after', 'changed punctuation')
    ET.ElementTree(root).write(out / 'edited.xml', encoding='utf-8', xml_declaration=True)
    manifest['output']['sha256'] = digest(out / 'edited.xml')
    save_manifest(out, manifest)
    with pytest.raises(ValueError, match='reconstructed candidate'):
        verify(context, out)


@pytest.mark.parametrize('defect', ['unregistered', 'wrong-hash', 'wrong-namespace', 'wrong-head', 'wrong-request'])
def test_allocation_receipt_must_be_exact_registered_request_in_correct_namespace(context, defect):
    out, manifest = bundle(context)
    receipt = manifest['allocation_receipt']
    if defect == 'unregistered':
        receipt['snapshot']['sequence'] = 99
    elif defect == 'wrong-hash':
        receipt['allocation_sha256'] = '0' * 64
    elif defect == 'wrong-namespace':
        # This is a real registry allocation, but in the token namespace.
        state = verify_api.REGISTRY.inspect(context['registry'])
        receipt = verify_api.REGISTRY.allocate(context['registry'], state['head']['sha256'], 'wrong-kind', tokens=2)
        manifest['allocation_receipt'] = receipt
    elif defect == 'wrong-head':
        receipt['head']['sha256'] = '0' * 64
    else:
        manifest['caller_request_id'] = 'substituted-request'
    save_manifest(out, manifest)
    with pytest.raises(ValueError, match='receipt|allocation|request'):
        verify(context, out)


def test_plan_substitution_even_rehashed_is_not_the_registered_request(context):
    out, manifest = bundle(context)
    plan = json.loads((out / 'plan.json').read_text())
    plan['operations'][0]['before_token_ids'] = ['2']
    # Semantically equal whitespace change is still a different pinned plan.
    (out / 'plan.json').write_text(json.dumps(plan, indent=2))
    manifest['plan_sha256'] = digest(out / 'plan.json')
    save_manifest(out, manifest)
    with pytest.raises(ValueError, match='request/counts'):
        verify(context, out)


@pytest.mark.parametrize('kind', ['boundary', 'empty'])
def test_duplicate_or_reused_structural_ids_cannot_be_blessed_by_rehash(context, kind):
    out, manifest = bundle(context, kind)
    root = parse_xml((out / 'edited.xml').read_bytes())
    if kind == 'boundary':
        sentences = root.findall('.//sentence')
        sentences[1].set('id', sentences[0].get('id'))
    else:
        new = next(t for t in root.findall('.//token') if t.get('form') is None)
        new.set('id', '1')
    ET.ElementTree(root).write(out / 'edited.xml', encoding='utf-8')
    manifest['output']['sha256'] = digest(out / 'edited.xml')
    save_manifest(out, manifest)
    with pytest.raises(ValueError, match='duplicate'):
        verify(context, out)


def test_wrong_or_stale_base_cannot_verify(context):
    out, _ = bundle(context)
    with pytest.raises(ValueError, match='stale or wrong base'):
        verify_api.verify(context['xml'], '0' * 64, out, context['registry'])
    root = parse_xml(context['xml'].read_bytes())
    root.find('.//token').set('lemma', 'different-base')
    ET.ElementTree(root).write(context['xml'], encoding='utf-8')
    with pytest.raises(ValueError, match='checksum mismatch'):
        verify(context, out)


def test_divergent_registry_fork_and_wrong_canonical_base_fail(context):
    pristine = context['tmp'] / 'pristine-registry'
    shutil.copytree(context['registry'], pristine)
    out, _ = bundle(context)
    fork_state = verify_api.REGISTRY.inspect(pristine)
    verify_api.REGISTRY.allocate(pristine, fork_state['head']['sha256'], 'different-fork-request', sentences=2)
    with pytest.raises(ValueError, match='receipt differs'):
        verify_api.verify(context['xml'], digest(context['xml']), out, pristine)
    other_xml = context['tmp'] / 'different-source.xml'
    root = parse_xml(context['xml'].read_bytes())
    root.find('source/title').text = 'different pinned initial source'
    ET.ElementTree(root).write(other_xml, encoding='utf-8')
    other_registry = context['tmp'] / 'different-ids'
    verify_api.REGISTRY.initialize(other_xml, other_registry)
    with pytest.raises(ValueError, match='canonical registry source'):
        verify_api.verify(context['xml'], digest(context['xml']), out, other_registry)


def test_interrupted_registry_successor_is_not_recovered_or_modified(context, monkeypatch):
    out, _ = bundle(context)
    current = verify_api.REGISTRY.inspect(context['registry'])
    original = verify_api.REGISTRY._write_head
    def crash(*args):
        raise OSError('synthetic interruption')
    monkeypatch.setattr(verify_api.REGISTRY, '_write_head', crash)
    with pytest.raises(OSError):
        verify_api.REGISTRY.allocate(context['registry'], current['head']['sha256'], 'interrupted', tokens=1)
    monkeypatch.setattr(verify_api.REGISTRY, '_write_head', original)
    before = observed_files(context['registry'])
    with pytest.raises(ValueError, match='interrupted'):
        verify(context, out)
    assert observed_files(context['registry']) == before


@pytest.mark.parametrize('target', ['bundle', 'member', 'registry-snapshot'])
def test_bundle_and_registry_symlinks_are_refused(context, target):
    out, _ = bundle(context)
    if target == 'bundle':
        linked = context['tmp'] / 'linked-bundle'
        linked.symlink_to(out, target_is_directory=True)
        out = linked
    elif target == 'member':
        member = out / 'plan.json'
        actual = context['tmp'] / 'actual-plan.json'
        member.rename(actual)
        member.symlink_to(actual)
    else:
        member = context['registry'] / 'snapshots' / '0000000000.json'
        actual = context['tmp'] / 'actual-snapshot.json'
        member.rename(actual)
        member.symlink_to(actual)
    with pytest.raises(ValueError, match='symlink'):
        verify(context, out)


def test_exact_diagnostic_output_is_exclusive_and_unclaimed(context, capsys):
    out, _ = bundle(context)
    witness = context['tmp'] / 'witness.json'
    args = ['--xml', str(context['xml']), '--expected-source-sha256', digest(context['xml']), '--bundle', str(out),
            '--registry', str(context['registry']), '--out', str(witness)]
    assert verify_api.main(args) == 0
    report = json.loads(witness.read_text())
    assert report['certification'] is False
    assert report['acceptance_status'] == 'unaccepted diagnostic witness'
    before = witness.read_bytes()
    assert verify_api.main(args) == 1
    assert 'already exists' in capsys.readouterr().err
    assert witness.read_bytes() == before


def test_ancestry_claim_or_acceptance_label_cannot_be_tampered(context):
    out, manifest = bundle(context)
    manifest['ancestry'][0]['created'][0]['ancestor_sentence_ids'] = ['999']
    save_manifest(out, manifest)
    with pytest.raises(ValueError, match='ancestry'):
        verify(context, out)
    manifest['acceptance_status'] = 'accepted gold'
    save_manifest(out, manifest)
    with pytest.raises(ValueError, match='ancestry/status'):
        verify(context, out)


def test_old_registered_receipt_remains_a_namespace_witness_after_later_allocations(context):
    out, manifest = bundle(context)
    current = verify_api.REGISTRY.inspect(context['registry'])
    later = verify_api.REGISTRY.allocate(context['registry'], current['head']['sha256'], 'later-token-request', tokens=1)
    witness = verify(context, out)
    assert witness['registry']['head'] == later['head']
    assert witness['registry']['allocation_sha256'] == manifest['allocation_receipt']['allocation_sha256']
    assert witness['new_ids'] == {'sentence': [3, 4]}


def test_boundary_then_empty_same_numeric_ids_are_distinct_registered_namespaces(context):
    boundary, split = bundle(context)
    base = boundary / 'edited.xml'
    plan = context['tmp'] / 'child-empty-plan.json'
    plan.write_text(json.dumps({'plan_version': 1, 'nodes': [
        {'label': 'new:verb', 'sentence_id': '3', 'after_token_id': '1', 'empty-token-sort': 'V',
         'head': None, 'relation': 'pred'}],
        'reattachments': [{'token_id': '1', 'head': 'new:verb', 'relation': 'sub'}]}))
    out = context['tmp'] / 'child-empty'
    verify_api.EMPTY.insert(base, plan, context['registry'], digest(base), split['allocation_receipt']['head']['sha256'],
                             'synthetic-child-empty', out)
    witness = verify_api.verify(base, digest(base), out, context['registry'])
    assert witness['new_ids'] == {'token': [4]}
    assert any(s.get('id') == '4' for s in parse_xml((out / 'edited.xml').read_bytes()).findall('.//sentence'))
    assert witness['certification'] is False


def test_archived_registry_proof_and_namespace_reconstruction_are_pure_bytes(context, monkeypatch):
    out, _ = bundle(context)
    base = context['xml'].read_bytes()
    files = verify_api.read_bundle_files(out)
    proof = verify_api.capture_registry_proof(context['registry'])
    shutil.rmtree(context['registry'])
    def no_file_io(*args, **kwargs):
        raise AssertionError('pure archived reconstruction read filesystem')
    monkeypatch.setattr(Path, 'read_bytes', no_file_io)
    result = verify_api.reconstruct_bytes(base, files, proof)
    assert result['namespace_reconstruction_valid'] is True
    assert result['structural_proposal_verified'] is False
    assert result['graph_validation'] == 'not performed by pure byte reconstruction'
    assert result['certification'] is False


def test_archived_proof_rejects_boolean_head_sequence(context):
    bundle(context)
    proof = json.loads(verify_api.capture_registry_proof(context['registry']))
    assert proof['head']['sequence'] == 1
    proof['head']['sequence'] = True
    with pytest.raises(ValueError, match='HEAD'):
        verify_api.decode_registry_proof(verify_api.REGISTRY._bytes(proof))
