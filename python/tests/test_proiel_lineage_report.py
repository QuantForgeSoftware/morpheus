"""ID-only join reports never migrate sidecars or certify linguistic values."""
from pathlib import Path
import importlib.util
import json
import xml.etree.ElementTree as ET
import pytest

spec = importlib.util.spec_from_file_location('report_typed_helpers', Path(__file__).with_name('test_proiel_typed_store.py'))
T = importlib.util.module_from_spec(spec)
spec.loader.exec_module(T)
S, B, E, G = T.STORE, T.BOUNDARY, T.EMPTY, T.REGISTRY


@pytest.fixture
def context(tmp_path):
    return T.context.__wrapped__(tmp_path)


def accepted_chain(c):
    split = T.queue(c, T.split(c))
    T.decide(c, split, name='split')
    base, head = T.export(c, 'split-working')
    plan = c['tmp'] / 'merge-plan.json'
    plan.write_text(json.dumps({'plan_version': 1, 'operations': [{'type': 'merge', 'sentence_ids': ['3', '4']}]}))
    out = c['tmp'] / 'merge-bundle'
    B.edit(base, plan, c['registry'], T.digest(base), G.inspect(c['registry'])['head']['sha256'], 'merge', out)
    T.decide(c, T.queue(c, out), name='merge')
    base, head = T.export(c, 'merge-working')
    plan = c['tmp'] / 'empty-plan.json'
    plan.write_text(json.dumps({'plan_version': 1, 'nodes': [{'label': 'new:verb', 'sentence_id': '5', 'after_token_id': '2',
        'empty-token-sort': 'V', 'head': None, 'relation': 'pred'}],
        'reattachments': [{'token_id': '1', 'head': 'new:verb', 'relation': 'sub'},
                          {'token_id': '2', 'head': 'new:verb', 'relation': 'obj'}]}))
    out = c['tmp'] / 'empty-bundle'
    E.insert(base, plan, c['registry'], T.digest(base), G.inspect(c['registry'])['head']['sha256'], 'empty', out)
    T.decide(c, T.queue(c, out), name='empty')
    base, head = T.export(c, 'empty-working')
    root = T.parse_xml(base.read_bytes())
    root.find('.//token').set('lemma', 'PRIVATE_LEMMA_MUST_NOT_APPEAR')
    edited = c['tmp'] / 'native.xml'
    ET.ElementTree(root).write(edited, encoding='utf-8')
    proposal = S.enqueue(c['store'], edited, head['version'], head['source_sha256'], ['5'])
    T.decide(c, proposal, name='native')
    return S.inspect(c['store'])['head']


def test_actual_split_merge_empty_native_join_report_preserves_endpoints_without_text_or_promotion(context):
    head = accepted_chain(context)
    before = T.tree_bytes(context['store'])
    registry = T.tree_bytes(context['registry'])
    report = S.lineage_report(context['store'], 4, head['source_sha256'])
    assert report['endpoint'] == head and report['genesis'] == context['head']
    assert report['certification'] is False and report['external_sidecars_migrated'] is False
    assert report['quality_tier'] == 'bronze'
    assert [row['kind'] for row in report['accepted_history']] == ['baseline', 'boundary', 'boundary', 'empty', 'identity']
    split, merge, empty = report['structural_steps']
    assert split['preserved_token_joins'] == [
        {'token_id': '1', 'kind': 'surface', 'old_sentence_id': '1', 'new_sentence_id': '3', 'relationship': 'preserved token identity'},
        {'token_id': '2', 'kind': 'surface', 'old_sentence_id': '1', 'new_sentence_id': '4', 'relationship': 'preserved token identity'}]
    assert [(row['old_sentence_id'], row['new_sentence_id']) for row in merge['preserved_token_joins']] == [('3', '5'), ('4', '5')]
    assert merge['retired_sentence_ids'] == ['3', '4'] and merge['added_sentence_ids'] == ['5']
    assert empty['added_empty_token_ids'] == ['4'] and empty['added_surface_token_ids'] == []
    assert empty['after_memberships'][0]['surface_token_ids'] == ['1', '2']
    assert empty['after_memberships'][0]['empty_token_ids'] == ['4']
    assert empty['empty_anchor_positions'][0]['anchor_token_id'] == '2'
    assert empty['unchanged_sentence_count'] == 1 and empty['scope_is_exact_membership_difference']
    assert all(not row['annotation_compatibility_certified'] for row in report['accepted_history'])
    encoded = json.dumps(report)
    for forbidden in ['λόγος', 'PRIVATE_LEMMA_MUST_NOT_APPEAR', 'SYNTHETIC TOOL operator declaration', 'Synthetic structural test;']:
        assert forbidden not in encoded
    assert T.tree_bytes(context['store']) == before and T.tree_bytes(context['registry']) == registry


def test_endpoint_guard_and_report_output_are_protected_from_clobber_and_aliases(context):
    report = context['tmp'] / 'report.json'
    report.write_bytes(b'keep existing')
    with pytest.raises(FileExistsError):
        S.lineage_report(context['store'], 0, context['head']['source_sha256'], report)
    assert report.read_bytes() == b'keep existing'
    with pytest.raises(ValueError, match='stale'):
        S.lineage_report(context['store'], 99, context['head']['source_sha256'])
    alias = context['tmp'] / 'store-alias'
    alias.symlink_to(context['store'], target_is_directory=True)
    with pytest.raises(ValueError, match='outside the store'):
        S.lineage_report(context['store'], 0, context['head']['source_sha256'], alias / 'new-parent/report.json')
    assert not (context['store'] / 'new-parent').exists()
    assert S.inspect(context['store'])['head'] == context['head']


def test_report_excludes_pending_and_rejected_proposals_and_retains_unicode_source_id(context):
    # Identity/source IDs are exact values, even when Unicode; no free-form text is exported.
    source = context['tmp'] / 'unicode-source.xml'
    root = T.parse_xml(context['source'].read_bytes())
    root.find('source').set('id', 'synthetic-δοκιμή')
    ET.ElementTree(root).write(source, encoding='utf-8')
    store = context['tmp'] / 'unicode-store'
    head = S.initialize(source, store, 20)
    root.find('.//token').set('lemma', 'not-copied')
    proposal = context['tmp'] / 'pending.xml'
    ET.ElementTree(root).write(proposal, encoding='utf-8')
    S.enqueue(store, proposal, 0, head['source_sha256'], ['1'])
    report = S.lineage_report(store, 0, head['source_sha256'])
    assert report['source_id'] == 'synthetic-δοκιμή'
    assert len(report['accepted_history']) == 1 and report['structural_steps'] == []
    assert 'not-copied' not in json.dumps(report)


def test_report_recovers_only_previously_completed_commit_and_documents_it(context, monkeypatch):
    proposal = T.queue(context, T.split(context))
    decision = T.review(context, proposal)
    write_head = S._write_head
    def crash(*args):
        raise OSError('synthetic interruption')
    monkeypatch.setattr(S, '_write_head', crash)
    with pytest.raises(OSError):
        S.integrate(context['store'], decision, 0, context['head']['source_sha256'])
    monkeypatch.setattr(S, '_write_head', write_head)
    report = S.lineage_report(context['store'], 1, proposal['proposal_sha256'])
    assert report['endpoint']['version'] == 1
    assert report['store_inspection_may_recover_completed_commits'] is True
    assert S.inspect(context['store'])['head']['version'] == 1


def test_report_rejects_corrupted_history_instead_of_exposing_unverified_lineage(context):
    proposal = T.queue(context, T.split(context))
    T.decide(context, proposal)
    (context['store'] / 'proposals' / f"{proposal['proposal_id']}.zip").unlink()
    with pytest.raises(ValueError, match='missing immutable proposal'):
        S.lineage_report(context['store'], 1, proposal['proposal_sha256'])


def test_lineage_cli_writes_new_diagnostic_report(context, capsys):
    output = context['tmp'] / 'new-report.json'
    assert S.main(['lineage', '--store', str(context['store']), '--expected-version', '0',
        '--expected-source-sha256', context['head']['source_sha256'], '--out', str(output)]) == 0
    report = json.loads(output.read_text())
    assert report['endpoint'] == context['head'] and report['external_sidecars_migrated'] is False


@pytest.mark.parametrize('defect', ['empty-lemma', 'missing-form', 'bad-pos'])
def test_resealed_semantically_invalid_genesis_is_rejected_by_inspect_and_lineage(context, defect):
    version = S._version_path(context['store'], 0)
    files, _ = S._read_bundle(version)
    root = T.parse_xml(files['source.xml'])
    token = root.find('.//token')
    if defect == 'empty-lemma':
        token.set('lemma', '')
    elif defect == 'missing-form':
        token.attrib.pop('form')
    else:
        token.set('part-of-speech', 'INVALID')
    files['source.xml'] = ET.tostring(root, encoding='utf-8', xml_declaration=True)
    source_sha = S._hash(files['source.xml'])
    record = json.loads(files['provenance.json'])
    record['source_sha256'] = record['store_genesis_source_sha256'] = source_sha
    files['provenance.json'] = S._bytes(record)
    version.write_bytes(S._archive(files))
    S._write_head(context['store'], S._head(0, T.digest(version), source_sha))
    before = T.tree_bytes(context['store'])
    with pytest.raises(ValueError, match='invalid XML/graph'):
        S.inspect(context['store'])
    with pytest.raises(ValueError, match='invalid XML/graph'):
        S.lineage_report(context['store'], 0, source_sha)
    assert T.tree_bytes(context['store']) == before
