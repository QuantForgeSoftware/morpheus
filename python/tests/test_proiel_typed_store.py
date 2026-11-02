"""Synthetic operator declarations exercise one local structural source lineage."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import multiprocessing
import shutil
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import BOOKS, MorphToken, build_source, segment_sentences
from morpheus_toolkit.proiel_xml import parse_xml

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/proiel_proposal_store.py'
spec = importlib.util.spec_from_file_location('typed_proposal_store', SCRIPT)
STORE = importlib.util.module_from_spec(spec)
spec.loader.exec_module(STORE)
BOUNDARY, EMPTY, REGISTRY = STORE.STRUCTURAL.BOUNDARY, STORE.STRUCTURAL.EMPTY, STORE.STRUCTURAL.REGISTRY


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_bytes(path):
    return {str(p.relative_to(path)): p.read_bytes() for p in path.rglob('*') if p.is_file()}


@pytest.fixture
def context(tmp_path):
    xml = tmp_path / 'base.xml'
    tokens = [MorphToken(BOOKS['61'], 1, 1, 'N-', '----NSM-', word, word, word.rstrip('.'), 'λόγος')
              for word in ['λόγος', 'κόσμος.', 'ἄνθρωπος.']]
    build_source(segment_sentences(tokens), str(xml), source_id='synthetic')
    root = parse_xml(xml.read_bytes())
    root.find('.//token').append(ET.Comment('synthetic immutable token evidence'))
    ET.ElementTree(root).write(xml, encoding='utf-8', xml_declaration=True)
    store, registry = tmp_path / 'store', tmp_path / 'registry'
    head = STORE.initialize(xml, store, 20)
    REGISTRY.initialize(xml, registry)
    pristine = tmp_path / 'pristine-registry'
    shutil.copytree(registry, pristine)
    return {'tmp': tmp_path, 'source': xml, 'store': store, 'registry': registry, 'pristine': pristine, 'head': head}


def export(context, name):
    state = STORE.inspect(context['store'])
    out = context['tmp'] / f'{name}.xml'
    STORE.export_snapshot(context['store'], out, state['head']['version'], state['head']['source_sha256'])
    return out, state['head']


def split(context, source=None, registry=None, name='split'):
    source = source or context['source']
    registry = registry or context['registry']
    plan = context['tmp'] / f'{name}-plan.json'
    plan.write_text(json.dumps({'plan_version': 1, 'operations': [
        {'type': 'split', 'sentence_id': '1', 'before_token_ids': ['2']}]}))
    out = context['tmp'] / f'{name}-bundle'
    BOUNDARY.edit(source, plan, registry, digest(source), REGISTRY.inspect(registry)['head']['sha256'], name, out)
    return out


def empty_bundle(context, source, *, registry=None, name='empty'):
    registry = registry or context['registry']
    plan = context['tmp'] / f'{name}-plan.json'
    plan.write_text(json.dumps({'plan_version': 1, 'nodes': [
        {'label': 'new:verb', 'sentence_id': '3', 'after_token_id': '1', 'empty-token-sort': 'V',
         'head': None, 'relation': 'pred'}],
        'reattachments': [{'token_id': '1', 'head': 'new:verb', 'relation': 'sub'}]}))
    out = context['tmp'] / f'{name}-bundle'
    EMPTY.insert(source, plan, registry, digest(source), REGISTRY.inspect(registry)['head']['sha256'], name, out)
    return out


def queue(context, bundle, head=None, registry=None):
    head = head or STORE.inspect(context['store'])['head']
    return STORE.enqueue_structural(context['store'], bundle, registry or context['registry'], head['version'], head['source_sha256'])


def review(context, proposal, outcome='approve', name='review'):
    path = context['tmp'] / f'{name}.json'
    path.write_text(json.dumps({'decision_version': 1, 'proposal_id': proposal['proposal_id'],
        'proposal_sha256': proposal['proposal_sha256'], 'base_version': proposal['base_version'],
        'base_sha256': proposal['base_sha256'], 'actor': 'SYNTHETIC TOOL operator declaration, not a human reviewer',
        'decision': outcome, 'evidence': {'note': 'Synthetic structural test; no linguistic approval or gold certification.'}}))
    return path


def decide(context, proposal, outcome='approve', name='review', head=None):
    head = head or STORE.inspect(context['store'])['head']
    return STORE.integrate(context['store'], review(context, proposal, outcome, name), head['version'], head['source_sha256'])


def test_boundary_empty_native_lineage_replays_without_live_registry_or_extra_allocations(context, monkeypatch):
    original = context['source'].read_bytes()
    boundary = split(context)
    reserved = tree_bytes(context['registry'])
    p1 = queue(context, boundary)
    assert p1['proposal_kind'] == 'boundary' and p1['changed_sentence_ids'] == ['1'] and p1['workload_tokens'] == 2
    assert queue(context, boundary) == p1
    accepted = decide(context, p1, name='review-boundary')
    assert tree_bytes(context['registry']) == reserved
    assert accepted['quality_tier'] == 'bronze'
    v1, head1 = export(context, 'accepted-one')
    insertion = empty_bundle(context, v1)
    reserved = tree_bytes(context['registry'])
    p2 = queue(context, insertion)
    assert p2['proposal_kind'] == 'empty' and p2['changed_sentence_ids'] == ['3'] and p2['workload_tokens'] == 2
    decide(context, p2, name='review-empty')
    assert tree_bytes(context['registry']) == reserved
    v2, head2 = export(context, 'accepted-two')
    root = parse_xml(v2.read_bytes())
    assert next(t for t in root.findall('.//token') if t.get('form') is None).get('id') == '4'
    assert any(s.get('id') == '4' for s in root.findall('.//sentence'))
    next(t for t in root.findall('.//token') if t.get('id') == '4').set('information-status', 'new')
    native = context['tmp'] / 'native.xml'
    ET.ElementTree(root).write(native, encoding='utf-8', xml_declaration=True)
    p3 = STORE.enqueue(context['store'], native, head2['version'], head2['source_sha256'], ['3'])
    assert p3['proposal_kind'] == 'identity'
    shutil.rmtree(context['registry'])
    def forbidden(*args, **kwargs):
        raise AssertionError('archival replay accessed/allocated live registry')
    monkeypatch.setattr(STORE.STRUCTURAL, 'capture_registry_proof', forbidden)
    monkeypatch.setattr(REGISTRY, 'allocate', forbidden)
    decide(context, p3, name='review-native')
    state = STORE.inspect(context['store'])
    assert state['head']['version'] == 3 and state['quality_tier'] == 'bronze'
    _, versions = STORE._state(context['store'])
    ledger = STORE._lineage(versions)
    assert ledger['retired_sentence_ids'] == [1]
    assert len(ledger['consumed_receipts']) == 2
    assert len(ledger['registry_prefix']) == 3
    assert context['source'].read_bytes() == original
    for version in (1, 2):
        files, _ = STORE._read_bundle(STORE._version_path(context['store'], version))
        assert STORE.TYPE_FILES <= files.keys()
        assert json.loads(files['edit-history.json'])['declared_actor'] == STORE.AUDIT_ACTOR


def test_rejection_releases_typed_scope_without_accepting_namespace_or_lineage(context):
    boundary = split(context)
    proposal = queue(context, boundary)
    assert STORE.inspect(context['store'])['pending_tokens'] == 2
    shutil.rmtree(context['registry'])
    outcome = decide(context, proposal, 'reject')
    assert outcome['decision'] == 'reject'
    state = STORE.inspect(context['store'])
    assert state['head']['version'] == 0 and state['pending_tokens'] == 0
    _, versions = STORE._state(context['store'])
    assert STORE._lineage(versions)['consumed_receipts'] == []


def test_registry_genesis_must_pin_store_version_zero_not_later_native_version(context):
    root = parse_xml(context['source'].read_bytes())
    root.find('.//token').set('lemma', 'λέξις')
    candidate = context['tmp'] / 'identity.xml'
    ET.ElementTree(root).write(candidate, encoding='utf-8')
    native = STORE.enqueue(context['store'], candidate, 0, context['head']['source_sha256'], ['1'])
    decide(context, native, name='review-native-first')
    current, _ = export(context, 'native-base')
    wrong = context['tmp'] / 'wrong-genesis-registry'
    REGISTRY.initialize(current, wrong)
    proposal = split(context, current, wrong, 'wrong-genesis')
    with pytest.raises(ValueError, match='genesis'):
        queue(context, proposal, registry=wrong)
    assert STORE.inspect(context['store'])['head']['version'] == 1


def test_accepted_proof_prefix_rejects_valid_but_divergent_registry_fork(context):
    first = queue(context, split(context))
    decide(context, first, name='first-split-review')
    current, _ = export(context, 'split-base')
    fork = context['tmp'] / 'fork'
    shutil.copytree(context['pristine'], fork)
    initial = REGISTRY.inspect(fork)
    # Same numeric sentence reservations as the accepted split, different history.
    REGISTRY.allocate(fork, initial['head']['sha256'], 'different-fork-reservation', sentences=2)
    proposal = empty_bundle(context, current, registry=fork, name='fork-empty')
    with pytest.raises(ValueError, match='forks|truncates'):
        queue(context, proposal, registry=fork)
    assert STORE.inspect(context['store'])['head']['version'] == 1


def test_typed_stale_base_and_overlap_are_rejected_before_acceptance(context):
    boundary = split(context)
    proposal = queue(context, boundary)
    native = parse_xml(context['source'].read_bytes())
    native.find('.//token').set('lemma', 'λέξις')
    path = context['tmp'] / 'overlap.xml'
    ET.ElementTree(native).write(path, encoding='utf-8')
    with pytest.raises(ValueError, match='owned'):
        STORE.enqueue(context['store'], path, 0, context['head']['source_sha256'], ['1'])
    decide(context, proposal)
    with pytest.raises(ValueError, match='stale'):
        STORE.enqueue_structural(context['store'], boundary, context['registry'], 99, context['head']['source_sha256'])


@pytest.mark.parametrize('defect', ['header', 'token-attribute', 'plan-substitution'])
def test_rehashed_typed_edits_cannot_escape_explicit_plan(context, defect):
    proposal = split(context)
    record = json.loads((proposal / 'manifest.json').read_text())
    if defect == 'plan-substitution':
        plan = json.loads((proposal / 'plan.json').read_text())
        (proposal / 'plan.json').write_text(json.dumps(plan, indent=2))
        record['plan_sha256'] = digest(proposal / 'plan.json')
    else:
        root = parse_xml((proposal / 'edited.xml').read_bytes())
        if defect == 'header':
            root.find('source/title').text = 'undeclared header'
        else:
            root.find('.//token').set('lemma', 'undeclared')
        ET.ElementTree(root).write(proposal / 'edited.xml', encoding='utf-8', xml_declaration=True)
        record['output']['sha256'] = digest(proposal / 'edited.xml')
    (proposal / 'manifest.json').write_text(json.dumps(record))
    with pytest.raises(ValueError):
        queue(context, proposal)
    assert STORE.inspect(context['store'])['head']['version'] == 0


@pytest.mark.parametrize('defect', ['missing-proof', 'proof-root', 'proof-head', 'missing-plan'])
def test_bad_typed_archive_cannot_recover_head_after_interrupted_commit(context, monkeypatch, defect):
    proposal = queue(context, split(context))
    decision = review(context, proposal)
    write_head = STORE._write_head
    def crash(*args):
        raise OSError('synthetic interruption before HEAD')
    monkeypatch.setattr(STORE, '_write_head', crash)
    with pytest.raises(OSError):
        STORE.integrate(context['store'], decision, 0, context['head']['source_sha256'])
    monkeypatch.setattr(STORE, '_write_head', write_head)
    old_head = (context['store'] / 'HEAD.json').read_bytes()
    v0 = STORE._version_path(context['store'], 0).read_bytes()
    path = STORE._version_path(context['store'], 1)
    files, _ = STORE._read_bundle(path)
    record = json.loads(files['provenance.json'])
    if defect == 'missing-proof':
        del files['registry-proof.json']
    elif defect == 'missing-plan':
        del files['structural-plan.json']
    else:
        proof = json.loads(files['registry-proof.json'])
        if defect == 'proof-root':
            proof['records'][0]['snapshot']['source']['sha256'] = '0' * 64
        else:
            proof['head']['sha256'] = '0' * 64
        files['registry-proof.json'] = REGISTRY._bytes(proof)
        record['registry_proof_sha256'] = hashlib.sha256(files['registry-proof.json']).hexdigest()
        files['provenance.json'] = STORE._bytes(record)
    path.write_bytes(STORE._archive(files))
    with pytest.raises(ValueError):
        STORE.inspect(context['store'])
    assert (context['store'] / 'HEAD.json').read_bytes() == old_head
    assert STORE._version_path(context['store'], 0).read_bytes() == v0


def test_valid_interrupted_typed_commit_recovers_without_live_registry(context, monkeypatch):
    proposal = queue(context, split(context))
    decision = review(context, proposal)
    write_head = STORE._write_head
    def crash(*args):
        raise OSError('synthetic interruption')
    monkeypatch.setattr(STORE, '_write_head', crash)
    with pytest.raises(OSError):
        STORE.integrate(context['store'], decision, 0, context['head']['source_sha256'])
    monkeypatch.setattr(STORE, '_write_head', write_head)
    shutil.rmtree(context['registry'])
    state = STORE.inspect(context['store'])
    assert state['head']['version'] == 1
    retry = STORE.integrate(context['store'], decision, 0, context['head']['source_sha256'])
    assert retry['version'] == 1
    assert len(list((context['store'] / 'versions').glob('*.zip'))) == 2


def test_native_identity_path_cannot_reintroduce_retired_sentence_id(context):
    proposal = queue(context, split(context))
    decide(context, proposal)
    current, head = export(context, 'current-base')
    root = parse_xml(current.read_bytes())
    root.find('.//sentence').set('id', '1')
    path = context['tmp'] / 'retired-reuse.xml'
    ET.ElementTree(root).write(path, encoding='utf-8')
    with pytest.raises(ValueError, match='identity|boundary'):
        STORE.enqueue(context['store'], path, head['version'], head['source_sha256'], ['3'])


def test_cli_typed_queue_uses_derived_scope_and_exact_guard(context, capsys):
    boundary = split(context)
    assert STORE.main(['enqueue-structural', '--store', str(context['store']), '--bundle', str(boundary),
        '--registry', str(context['registry']), '--expected-version', '0', '--expected-source-sha256', context['head']['source_sha256']]) == 0
    manifest = json.loads(capsys.readouterr().out)
    assert manifest['proposal_kind'] == 'boundary' and manifest['changed_sentence_ids'] == ['1']


@pytest.mark.parametrize('gap_ids', [False, True])
@pytest.mark.parametrize('defect', ['extra-zero-div', 'extra-high-div', 'omitted-token'])
def test_forged_self_consistent_registry_genesis_inventory_is_checked_against_actual_version_zero(tmp_path, gap_ids, defect):
    xml = tmp_path / 'base.xml'
    tokens = [MorphToken(BOOKS['61'], 1, 1, 'N-', '----NSM-', word, word, word.rstrip('.'), 'λόγος')
              for word in ['λόγος', 'κόσμος.', 'ἄνθρωπος.']]
    build_source(segment_sentences(tokens), str(xml), source_id='synthetic')
    root = parse_xml(xml.read_bytes())
    if gap_ids:
        root.find('.//div').set('id', '3')
        for sentence, value in zip(root.findall('.//sentence'), ['10', '20']):
            sentence.set('id', value)
        for token, value in zip(root.findall('.//token'), ['100', '105', '110']):
            token.set('id', value)
    ET.ElementTree(root).write(xml, encoding='utf-8', xml_declaration=True)
    store, registry = tmp_path / 'store', tmp_path / 'registry'
    head = STORE.initialize(xml, store, 20)
    REGISTRY.initialize(xml, registry)
    plan = tmp_path / 'plan.json'
    plan.write_text(json.dumps({'plan_version': 1, 'operations': [{'type': 'split', 'sentence_id': '10' if gap_ids else '1',
                        'before_token_ids': ['105' if gap_ids else '2']}]}))
    bundle = tmp_path / 'bundle'
    BOUNDARY.edit(xml, plan, registry, digest(xml), REGISTRY.inspect(registry)['head']['sha256'], 'synthetic-gaps', bundle)
    initial = json.loads((registry / 'snapshots/0000000000.json').read_text())
    allocation = json.loads((registry / 'snapshots/0000000001.json').read_text())
    # Forge structurally valid registry rows, preserving the exact source SHA,
    # then reseal parent hashes and the complete receipt. This must not certify
    # caller-invented genesis inventories against the actual stored XML.
    if defect == 'omitted-token':
        initial['source']['ids']['token'].remove(105 if gap_ids else 2)
    else:
        fake = 0 if defect == 'extra-zero-div' else 400
        initial['source']['ids']['div'] = sorted(initial['source']['ids']['div'] + [fake])
        initial['high_watermarks']['div'] = max(initial['source']['ids']['div'])
        allocation['high_watermarks']['div'] = initial['high_watermarks']['div']
    initial_raw = REGISTRY._bytes(initial)
    initial_sha = hashlib.sha256(initial_raw).hexdigest()
    allocation['parent_sha256'] = initial_sha
    allocation_raw = REGISTRY._bytes(allocation)
    allocation_sha = hashlib.sha256(allocation_raw).hexdigest()
    (registry / 'snapshots/0000000000.json').write_bytes(initial_raw)
    (registry / 'snapshots/0000000001.json').write_bytes(allocation_raw)
    (registry / 'head.json').write_bytes(REGISTRY._bytes(REGISTRY._head(1, allocation_sha)))
    manifest = json.loads((bundle / 'manifest.json').read_text())
    manifest['allocation_receipt']['snapshot'] = allocation
    manifest['allocation_receipt']['allocation_sha256'] = allocation_sha
    manifest['allocation_receipt']['head'] = REGISTRY._head(1, allocation_sha)
    (bundle / 'manifest.json').write_text(json.dumps(manifest))
    # Intrinsic registry validation succeeds: source checksum alone did not
    # authenticate the self-declared ID list/high-watermarks.
    REGISTRY.inspect(registry)
    before = (store / 'HEAD.json').read_bytes()
    with pytest.raises(ValueError, match='genesis|unregistered|inventory'):
        STORE.enqueue_structural(store, bundle, registry, 0, head['source_sha256'])
    assert (store / 'HEAD.json').read_bytes() == before
    assert len(list((store / 'versions').glob('*.zip'))) == 1


def test_consumed_receipt_cannot_be_accepted_twice_by_lineage_checker(context):
    proposal = queue(context, split(context))
    decide(context, proposal)
    _, versions = STORE._state(context['store'])
    meta, files = STORE._proposal_payload(context['store'], proposal['proposal_id'])
    with pytest.raises(ValueError, match='already consumed|reuse'):
        STORE._lineage(versions, (meta, files, versions[0]['files']['source.xml']))


def test_archived_typed_proposal_retry_and_rejection_require_no_live_registry(context):
    boundary = split(context)
    proposal = queue(context, boundary)
    shutil.rmtree(context['registry'])
    assert queue(context, boundary, context['head']) == proposal
    result = decide(context, proposal, 'reject', name='reject-offline')
    assert result['decision'] == 'reject'
    assert STORE.inspect(context['store'])['pending_tokens'] == 0


@pytest.mark.parametrize('old_version', [1, 2])
def test_older_store_prototypes_are_rejected_without_implicit_typed_upgrade(context, old_version):
    config = context['store'] / 'config.json'
    data = json.loads(config.read_text())
    data['store_version'] = old_version
    config.write_text(json.dumps(data))
    before = tree_bytes(context['store'])
    with pytest.raises(ValueError, match='format 3|older formats'):
        STORE.inspect(context['store'])
    assert tree_bytes(context['store']) == before


def _typed_integrator_worker(store, decision, head, start, results):
    start.wait(timeout=15)
    try:
        result = STORE.integrate(Path(store), Path(decision), head['version'], head['source_sha256'])
        results.put(('ok', result['proposal_id']))
    except Exception as exc:
        results.put(('error', str(exc)))


def test_typed_competing_operators_commit_one_current_base_and_keep_other_rejectable(context):
    first = queue(context, split(context))
    plan = context['tmp'] / 'second-empty-plan.json'
    plan.write_text(json.dumps({'plan_version': 1, 'nodes': [
        {'label': 'new:verb-second', 'sentence_id': '2', 'after_token_id': '3', 'empty-token-sort': 'V',
         'head': None, 'relation': 'pred'}],
        'reattachments': [{'token_id': '3', 'head': 'new:verb-second', 'relation': 'sub'}]}))
    out = context['tmp'] / 'second-empty'
    EMPTY.insert(context['source'], plan, context['registry'], digest(context['source']),
                 REGISTRY.inspect(context['registry'])['head']['sha256'], 'second-empty', out)
    second = queue(context, out)
    reviews = [review(context, proposal, name=f'parallel-{index}') for index, proposal in enumerate((first, second))]
    # Both structural proofs are now immutable; approval/recovery use no live registry.
    shutil.rmtree(context['registry'])
    mp = multiprocessing.get_context('spawn')
    start, results = mp.Event(), mp.Queue()
    processes = [mp.Process(target=_typed_integrator_worker, args=(str(context['store']), str(path), context['head'], start, results))
                 for path in reviews]
    for process in processes:
        process.start()
    start.set()
    outcomes = [results.get(timeout=20) for _ in processes]
    for process in processes:
        process.join(timeout=20)
        assert process.exitcode == 0
    assert sorted(value[0] for value in outcomes) == ['error', 'ok']
    assert 'stale' in next(value[1] for value in outcomes if value[0] == 'error')
    state = STORE.inspect(context['store'])
    assert state['head']['version'] == 1 and len(state['pending']) == 1
    losing = first if first['proposal_id'] == state['pending'][0]['proposal_id'] else second
    rejected = decide(context, losing, 'reject', name='release-stale-typed', head=state['head'])
    assert rejected['decision'] == 'reject'
    assert STORE.inspect(context['store'])['pending_tokens'] == 0


@pytest.mark.parametrize('defect', ['unknown-certification', 'forged-review-status'])
def test_accepted_typed_provenance_cannot_claim_authentication_or_gold(context, defect):
    proposal = queue(context, split(context))
    decide(context, proposal)
    version = STORE._version_path(context['store'], 1)
    files, _ = STORE._read_bundle(version)
    record = json.loads(files['provenance.json'])
    if defect == 'unknown-certification':
        record['human_authenticated'] = True
    else:
        record['review_status'] = 'authenticated human gold review'
    files['provenance.json'] = STORE._bytes(record)
    version.write_bytes(STORE._archive(files))
    with pytest.raises(ValueError, match='certification|status'):
        STORE.inspect(context['store'])


def test_approved_payload_still_rehashes_actual_archived_proof_after_clean_inspection(context):
    proposal = queue(context, split(context))
    decide(context, proposal)
    assert STORE.inspect(context['store'])['head']['version'] == 1
    path = context['store'] / 'proposals' / f"{proposal['proposal_id']}.zip"
    files, _ = STORE._read_bundle(path)
    files['registry-proof.json'] += b'\n'
    path.write_bytes(STORE._archive(files))
    before = (context['store'] / 'HEAD.json').read_bytes()
    with pytest.raises(ValueError, match='artifact/hash'):
        STORE.inspect(context['store'])
    assert (context['store'] / 'HEAD.json').read_bytes() == before


def test_fully_resealed_rejected_typed_outcome_still_requires_historical_reconstruction(context):
    proposal = queue(context, split(context))
    decide(context, proposal, 'reject')
    assert STORE.inspect(context['store'])['pending_tokens'] == 0
    proposal_path = context['store'] / 'proposals' / f"{proposal['proposal_id']}.zip"
    rejection_path = context['store'] / 'rejections' / proposal_path.name
    payload, _ = STORE._read_bundle(proposal_path)
    rejected, _ = STORE._read_bundle(rejection_path)
    structural = json.loads(payload['structural-manifest.json'])
    structural['ancestry'][0]['created'][0]['ancestor_sentence_ids'] = ['999']
    payload['structural-manifest.json'] = STORE._bytes(structural)
    meta = json.loads(payload['manifest.json'])
    meta['structural_manifest_sha256'] = STORE._hash(payload['structural-manifest.json'])
    meta['proposal_id'] = STORE._proposal_id(meta)
    payload['manifest.json'] = STORE._bytes(meta)
    decision = json.loads(rejected['decision.json'])
    decision['proposal_id'] = meta['proposal_id']
    rejected['decision.json'] = STORE._bytes(decision)
    record = json.loads(rejected['provenance.json'])
    record['proposal_id'] = meta['proposal_id']
    record['structural_manifest_sha256'] = meta['structural_manifest_sha256']
    record['decision_sha256'] = STORE._hash(rejected['decision.json'])
    rejected['provenance.json'] = STORE._bytes(record)
    new_name = meta['proposal_id'] + '.zip'
    proposal_path.with_name(new_name).write_bytes(STORE._archive(payload))
    rejection_path.with_name(new_name).write_bytes(STORE._archive(rejected))
    proposal_path.unlink()
    rejection_path.unlink()
    before = (context['store'] / 'HEAD.json').read_bytes()
    with pytest.raises(ValueError, match='ancestry'):
        STORE.inspect(context['store'])
    assert (context['store'] / 'HEAD.json').read_bytes() == before
