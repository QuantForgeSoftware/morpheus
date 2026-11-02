"""Synthetic local queue declarations; these fixtures certify no human reviews."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import multiprocessing
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import BOOKS, MorphToken, build_source, segment_sentences

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/proiel_proposal_store.py'
spec = importlib.util.spec_from_file_location('proiel_proposal_store', SCRIPT)
store_api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(store_api)


@pytest.fixture
def context(tmp_path):
    tokens = [MorphToken(BOOKS['61'], 1, 1, 'N-', '----NSM-', word, word, word.rstrip('.'), 'λόγος')
              for word in ['λόγος', 'κόσμος.', 'ἄνθρωπος.']]
    xml = tmp_path / 'base.xml'
    build_source(segment_sentences(tokens), str(xml), source_id='test')
    store = tmp_path / 'store'
    head = store_api.initialize(xml, store, 3)
    return {'tmp': tmp_path, 'xml': xml, 'store': store, 'head': head}


def candidate(context, sentence_id='1', name='proposal', lemma='λέξις'):
    root = ET.parse(context['xml']).getroot()
    sentence = next(s for s in root.findall('.//sentence') if s.get('id') == sentence_id)
    sentence.find('token').set('lemma', lemma)
    path = context['tmp'] / f'{name}.xml'
    ET.ElementTree(root).write(path, encoding='utf-8', xml_declaration=True)
    return path


def enqueue(context, sentence_id='1', name='proposal', lemma='λέξις'):
    path = candidate(context, sentence_id, name, lemma)
    head = context['head']
    proposal = store_api.enqueue(context['store'], path, head['version'], head['source_sha256'], [sentence_id])
    return proposal, path


def decision(context, proposal, outcome='approve', name='decision', evidence=None):
    data = {'decision_version': 1, 'proposal_id': proposal['proposal_id'], 'proposal_sha256': proposal['proposal_sha256'],
            'base_version': proposal['base_version'], 'base_sha256': proposal['base_sha256'],
            'actor': 'synthetic test declaration, not an authenticated human', 'decision': outcome,
            'evidence': evidence or {'note': 'synthetic structural test only; no linguistic review certified'}}
    path = context['tmp'] / f'{name}.json'
    path.write_text(json.dumps(data))
    return path


def integrate(context, path, head=None):
    head = head or context['head']
    return store_api.integrate(context['store'], path, head['version'], head['source_sha256'])


def test_init_pins_original_bronze_state_and_requires_explicit_capacity(context):
    original = context['xml'].read_bytes()
    state = store_api.inspect(context['store'])
    assert state['max_pending_tokens'] == 3 and state['pending_tokens'] == 0
    assert state['quality_tier'] == 'bronze'
    files, _ = store_api._read_bundle(Path(state['accepted_bundle']))
    assert files['source.xml'] == original
    assert json.loads(files['provenance.json'])['review_status'] == 'unreviewed'
    with pytest.raises(FileExistsError):
        store_api.initialize(context['xml'], context['store'], 3)
    with pytest.raises(ValueError):
        store_api.initialize(context['xml'], context['tmp'] / 'negative', -1)
    assert context['xml'].read_bytes() == original


def test_enqueue_pins_bytes_changed_sentence_workload_and_exact_retry(context):
    proposal, path = enqueue(context)
    assert proposal['workload_tokens'] == 2
    assert store_api.enqueue(context['store'], path, 0, context['head']['source_sha256'], ['1']) == proposal
    pinned, pinned_xml = store_api._proposal(context['store'], proposal['proposal_id'])
    assert pinned == proposal and pinned_xml == path.read_bytes()
    state = store_api.inspect(context['store'])
    assert state['pending_tokens'] == 2 and len(state['pending']) == 1


def test_overlap_budget_stale_and_exact_changed_scope_rejections(context):
    enqueue(context)
    overlap = candidate(context, name='overlap', lemma='ἔργον')
    with pytest.raises(ValueError, match='owned'):
        store_api.enqueue(context['store'], overlap, 0, context['head']['source_sha256'], ['1'])
    second, _ = enqueue(context, '2', 'second')
    assert store_api.inspect(context['store'])['pending_tokens'] == 3
    with pytest.raises(ValueError, match='stale'):
        store_api.enqueue(context['store'], overlap, 99, context['head']['source_sha256'], ['1'])
    fresh = context['tmp'] / 'small-store'
    head = store_api.initialize(context['xml'], fresh, 1)
    with pytest.raises(ValueError, match='budget'):
        store_api.enqueue(fresh, overlap, 0, head['source_sha256'], ['1'])
    with pytest.raises(ValueError, match='exactly match'):
        store_api.enqueue(fresh, overlap, 0, head['source_sha256'], ['2'])


@pytest.mark.parametrize('defect', ['form', 'citation', 'metadata', 'boundary', 'new-empty', 'invalid-graph'])
def test_unsupported_or_invalid_native_changes_rejected(context, defect):
    path = candidate(context)
    root = ET.parse(path).getroot()
    token = root.find('.//token')
    if defect == 'form':
        token.set('form', 'replacement')
    elif defect == 'citation':
        token.set('citation-part', 'OTHER 1.1')
    elif defect == 'metadata':
        root.find('source/title').text = 'different source'
    elif defect == 'boundary':
        first, second = root.findall('.//sentence')
        moving = first.findall('token')[-1]
        first.remove(moving)
        second.insert(0, moving)
    elif defect == 'new-empty':
        ET.SubElement(root.find('.//sentence'), 'token', {'id': '99', 'empty-token-sort': 'V'})
    else:
        root.find('.//sentence').set('status', 'annotated')
        token.set('head-id', '999')
        token.set('relation', 'sub')
    ET.ElementTree(root).write(path, encoding='utf-8')
    with pytest.raises(ValueError):
        store_api.enqueue(context['store'], path, 0, context['head']['source_sha256'], ['1'])
    assert store_api.inspect(context['store'])['pending_tokens'] == 0


def test_reject_releases_budget_and_approval_pins_immutable_xml_decision_evidence(context):
    rejected, _ = enqueue(context)
    rejection = decision(context, rejected, 'reject', 'reject-one')
    record = integrate(context, rejection)
    assert record['decision'] == 'reject'
    assert store_api.inspect(context['store'])['pending_tokens'] == 0
    approved, path = enqueue(context, '1', 'revised', lemma='ἔργον')
    evidence_path = context['tmp'] / 'evidence.txt'
    evidence_path.write_bytes(b'synthetic structural evidence, no actual domain approval')
    approval = decision(context, approved, evidence={'path': 'evidence.txt', 'sha256': hashlib.sha256(evidence_path.read_bytes()).hexdigest()})
    before = context['xml'].read_bytes()
    accepted = integrate(context, approval)
    state = store_api.inspect(context['store'])
    assert state['head']['version'] == 1 and state['pending_tokens'] == 0
    files, _ = store_api._read_bundle(Path(state['accepted_bundle']))
    assert files['source.xml'] == path.read_bytes()
    assert files['decision.json'] == approval.read_bytes()
    assert files['evidence.bin'] == evidence_path.read_bytes()
    assert accepted['quality_tier'] == 'bronze' and 'unauthenticated' in accepted['review_status']
    evidence_path.unlink()
    assert integrate(context, approval) == accepted  # retry uses immutable pinned evidence
    assert context['xml'].read_bytes() == before


@pytest.mark.parametrize('defect', ['actor', 'wrong-proposal', 'wrong-base', 'no-evidence', 'bad-evidence-hash', 'decision-type'])
def test_explicit_decision_is_required_and_bound_to_proposal(context, defect):
    proposal, _ = enqueue(context)
    path = decision(context, proposal)
    data = json.loads(path.read_text())
    if defect == 'actor':
        data['actor'] = ''
    elif defect == 'wrong-proposal':
        data['proposal_sha256'] = '0' * 64
    elif defect == 'wrong-base':
        data['base_version'] = 1
    elif defect == 'no-evidence':
        data['evidence'] = {}
    elif defect == 'bad-evidence-hash':
        evidence = context['tmp'] / 'evidence.txt'
        evidence.write_bytes(b'explicit synthetic evidence')
        data['evidence'] = {'path': 'evidence.txt', 'sha256': '0' * 64}
    else:
        data['decision'] = []
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        integrate(context, path)
    assert store_api.inspect(context['store'])['head']['version'] == 0


def test_stale_approval_rejected_but_explicit_current_guard_rejection_can_release_it(context):
    first, _ = enqueue(context)
    second, _ = enqueue(context, '2', 'second')
    integrate(context, decision(context, first))
    current = store_api.inspect(context['store'])['head']
    with pytest.raises(ValueError, match='stale'):
        integrate(context, decision(context, second, name='stale-approval'))
    with pytest.raises(ValueError, match='base is stale'):
        integrate(context, decision(context, second, name='still-stale'), current)
    integrate(context, decision(context, second, 'reject', 'release-stale'), current)
    assert store_api.inspect(context['store'])['pending_tokens'] == 0


def test_interrupted_accepted_bundle_recovers_head_and_retry_commits_once(context, monkeypatch):
    proposal, _ = enqueue(context)
    review = decision(context, proposal)
    write_head = store_api._write_head
    def crash(*args):
        raise OSError('simulated crash before HEAD')
    monkeypatch.setattr(store_api, '_write_head', crash)
    with pytest.raises(OSError, match='before HEAD'):
        integrate(context, review)
    assert json.loads((context['store'] / 'HEAD.json').read_text())['version'] == 0
    assert store_api._version_path(context['store'], 1).exists()
    monkeypatch.setattr(store_api, '_write_head', write_head)
    state = store_api.inspect(context['store'])
    assert state['head']['version'] == 1 and state['pending_tokens'] == 0
    assert integrate(context, review)['version'] == 1
    assert len(list((context['store'] / 'versions').glob('*.zip'))) == 2


def _integrator_worker(store, review, head, start, queue):
    start.wait(timeout=15)
    try:
        result = store_api.integrate(Path(store), Path(review), head['version'], head['source_sha256'])
        queue.put(('ok', result['proposal_id']))
    except Exception as exc:
        queue.put(('error', str(exc)))


def test_multiprocess_integrators_serialize_and_reject_stale_competitor(context):
    first, _ = enqueue(context)
    second, _ = enqueue(context, '2', 'second')
    decisions = [decision(context, proposal, name=f'review-{index}') for index, proposal in enumerate((first, second))]
    mp = multiprocessing.get_context('spawn')
    start, queue = mp.Event(), mp.Queue()
    workers = [mp.Process(target=_integrator_worker, args=(str(context['store']), str(path), context['head'], start, queue)) for path in decisions]
    for worker in workers:
        worker.start()
    start.set()
    outcomes = [queue.get(timeout=20) for _ in workers]
    for worker in workers:
        worker.join(timeout=20)
        assert worker.exitcode == 0
    assert sorted(item[0] for item in outcomes) == ['error', 'ok']
    assert 'stale' in next(item[1] for item in outcomes if item[0] == 'error')
    assert store_api.inspect(context['store'])['head']['version'] == 1


def test_store_tampering_and_zero_capacity_fail_closed(context):
    (context['store'] / 'config.json').write_text(json.dumps({'store_version': store_api.STORE_VERSION, 'max_pending_tokens': 999}))
    with pytest.raises(ValueError, match='provenance'):
        store_api.inspect(context['store'])
    fresh = context['tmp'] / 'zero-store'
    head = store_api.initialize(context['xml'], fresh, 0)
    path = candidate(context)
    with pytest.raises(ValueError, match='budget'):
        store_api.enqueue(fresh, path, 0, head['source_sha256'], ['1'])


def test_cli_required_budget_and_readable_json(context, capsys):
    assert store_api.main(['show', '--store', str(context['store'])]) == 0
    assert json.loads(capsys.readouterr().out)['pending_tokens'] == 0
    path = candidate(context)
    args = ['enqueue', '--store', str(context['store']), '--xml', str(path), '--expected-version', '0',
            '--expected-source-sha256', context['head']['source_sha256'], '--changed-sentence-ids', '1']
    assert store_api.main(args) == 0
    assert json.loads(capsys.readouterr().out)['workload_tokens'] == 2


def test_conflicting_decision_cannot_overwrite_a_prior_outcome(context):
    proposal, _ = enqueue(context)
    original_review = decision(context, proposal, 'reject', 'first-decision')
    original = integrate(context, original_review)
    with pytest.raises(ValueError, match='already decided'):
        integrate(context, decision(context, proposal, 'approve', 'conflicting-decision'))
    assert integrate(context, original_review) == original
    assert store_api.inspect(context['store'])['head']['version'] == 0


def test_original_and_pinned_proposal_mutations_do_not_alter_accepted_history(context):
    proposal, external = enqueue(context)
    pinned_before = store_api._proposal(context['store'], proposal['proposal_id'])[1]
    external.write_bytes(b'external file was replaced')
    assert store_api._proposal(context['store'], proposal['proposal_id'])[1] == pinned_before
    integrate(context, decision(context, proposal))
    proposal_path = context['store'] / 'proposals' / f"{proposal['proposal_id']}.zip"
    proposal_path.unlink()
    with pytest.raises(ValueError, match='missing immutable proposal'):
        store_api.inspect(context['store'])


def test_multiprocess_exact_decision_retries_do_not_create_two_versions(context):
    proposal, _ = enqueue(context)
    review = decision(context, proposal)
    mp = multiprocessing.get_context('spawn')
    start, queue = mp.Event(), mp.Queue()
    workers = [mp.Process(target=_integrator_worker, args=(str(context['store']), str(review), context['head'], start, queue)) for _ in range(2)]
    for worker in workers:
        worker.start()
    start.set()
    results = [queue.get(timeout=20) for _ in workers]
    for worker in workers:
        worker.join(timeout=20)
        assert worker.exitcode == 0
    assert all(item == ('ok', proposal['proposal_id']) for item in results)
    assert store_api.inspect(context['store'])['head']['version'] == 1
    assert len(list((context['store'] / 'versions').glob('*.zip'))) == 2


def test_accepted_history_is_exact_observed_diff_and_not_reviewer_authorship(context):
    proposal, path = enqueue(context)
    review = decision(context, proposal)
    accepted = integrate(context, review)
    state = store_api.inspect(context['store'])
    files, _ = store_api._read_bundle(Path(state['accepted_bundle']))
    history = json.loads(files['edit-history.json'])
    assert accepted['edit_history_sha256'] == hashlib.sha256(files['edit-history.json']).hexdigest()
    assert history['before_sha256'] == context['head']['source_sha256']
    assert history['after_sha256'] == proposal['proposal_sha256']
    assert history['proposal_id'] == proposal['proposal_id']
    assert history['declared_actor'] == 'proiel_proposal_store'
    assert history['declared_actor'] != accepted['actor']
    assert history['declared_origin'] == 'tool'
    assert history['integration_origin'] == 'proiel_proposal_store.integrate'
    assert history['actor_role'] == 'declared observer'
    assert history['authorship_inferred'] is False and history['human_certification'] is False
    assert history['changes'] == [{'source_id': 'test', 'kind': 'token', 'id': '1', 'operation': 'edited',
                                   'fields': {'lemma': {'before': 'λόγος', 'after': 'λέξις'}}}]
    assert history == store_api.observed_audit.audit_bytes(context['xml'].read_bytes(), path.read_bytes(),
        actor=store_api.AUDIT_ACTOR, origin='tool', proposal_id=proposal['proposal_id'],
        integration_origin=store_api.AUDIT_ORIGIN)


@pytest.mark.parametrize('defect', ['missing', 'wrong-before', 'wrong-after', 'wrong-proposal', 'reviewer-as-author', 'missing-changes', 'not-object'])
def test_corrupt_history_prevents_recovery_before_head_commit(context, monkeypatch, defect):
    proposal, _ = enqueue(context)
    review = decision(context, proposal)
    real_write_head = store_api._write_head
    def crash(*args):
        raise OSError('synthetic interruption before HEAD')
    monkeypatch.setattr(store_api, '_write_head', crash)
    with pytest.raises(OSError, match='before HEAD'):
        integrate(context, review)
    monkeypatch.setattr(store_api, '_write_head', real_write_head)
    head_before = (context['store'] / 'HEAD.json').read_bytes()
    initial_before = store_api._version_path(context['store'], 0).read_bytes()
    path = store_api._version_path(context['store'], 1)
    files, _ = store_api._read_bundle(path)
    record = json.loads(files['provenance.json'])
    if defect == 'missing':
        del files['edit-history.json']
    else:
        history = json.loads(files['edit-history.json'])
        if defect == 'wrong-before':
            history['before_sha256'] = '0' * 64
        elif defect == 'wrong-after':
            history['after_sha256'] = '0' * 64
        elif defect == 'wrong-proposal':
            history['proposal_id'] = '0' * 64
        elif defect == 'reviewer-as-author':
            history['declared_actor'] = record['actor']
        elif defect == 'missing-changes':
            history['changes'] = []
        else:
            history = []
        files['edit-history.json'] = store_api._bytes(history)
        record['edit_history_sha256'] = hashlib.sha256(files['edit-history.json']).hexdigest()
        files['provenance.json'] = store_api._bytes(record)
    path.write_bytes(store_api._archive(files))
    with pytest.raises(ValueError, match='history|files'):
        store_api.inspect(context['store'])
    assert (context['store'] / 'HEAD.json').read_bytes() == head_before
    assert store_api._version_path(context['store'], 0).read_bytes() == initial_before


def test_published_candidate_audit_failure_keeps_all_prior_accepted_records_intact(context, monkeypatch):
    first, _ = enqueue(context)
    integrate(context, decision(context, first, name='first-review'))
    state = store_api.inspect(context['store'])
    version_one = store_api._version_path(context['store'], 1)
    initial_bytes = store_api._version_path(context['store'], 0).read_bytes()
    version_one_bytes = version_one.read_bytes()
    head_bytes = (context['store'] / 'HEAD.json').read_bytes()
    files, _ = store_api._read_bundle(version_one)
    next_base = context['tmp'] / 'current-base.xml'
    next_base.write_bytes(files['source.xml'])
    next_context = {**context, 'xml': next_base, 'head': state['head']}
    proposal, _ = enqueue(next_context, '2', 'next-proposal')
    review = decision(next_context, proposal, name='second-review')
    archive = store_api._archive
    def drop_history(files):
        if 'edit-history.json' in files:
            files = {key: value for key, value in files.items() if key != 'edit-history.json'}
        return archive(files)
    monkeypatch.setattr(store_api, '_archive', drop_history)
    with pytest.raises(ValueError, match='files'):
        integrate(next_context, review)
    assert (context['store'] / 'HEAD.json').read_bytes() == head_bytes
    assert store_api._version_path(context['store'], 0).read_bytes() == initial_bytes
    assert version_one.read_bytes() == version_one_bytes
    assert store_api._version_path(context['store'], 2).exists()


def test_legacy_format_is_explicitly_rejected_without_fabricating_history(context):
    config = context['store'] / 'config.json'
    data = json.loads(config.read_text())
    data['store_version'] = 1
    config.write_text(json.dumps(data))
    before = {str(p.relative_to(context['store'])): p.read_bytes() for p in context['store'].rglob('*') if p.is_file()}
    with pytest.raises(ValueError, match='older formats are never silently upgraded'):
        store_api.inspect(context['store'])
    after = {str(p.relative_to(context['store'])): p.read_bytes() for p in context['store'].rglob('*') if p.is_file()}
    assert after == before


@pytest.mark.parametrize('corruption', ['missing-proposal', 'resealed-false-history'])
def test_next_inspect_revalidates_dependencies_after_a_successful_inspect(context, corruption):
    proposal, _ = enqueue(context)
    integrate(context, decision(context, proposal))
    first = store_api.inspect(context['store'])
    assert first['head']['version'] == 1 and first['pending'] == []
    if corruption == 'missing-proposal':
        (context['store'] / 'proposals' / f"{proposal['proposal_id']}.zip").unlink()
    else:
        version = store_api._version_path(context['store'], 1)
        files, _ = store_api._read_bundle(version)
        history = json.loads(files['edit-history.json'])
        history['changes'] = []  # Actual accepted XML still changed its lemma.
        files['edit-history.json'] = store_api._bytes(history)
        record = json.loads(files['provenance.json'])
        record['edit_history_sha256'] = hashlib.sha256(files['edit-history.json']).hexdigest()
        files['provenance.json'] = store_api._bytes(record)
        version.write_bytes(store_api._archive(files))
        # Reseal the superficial hashes; semantic observed-history replay must
        # still reject corruption instead of reusing the prior inspect result.
        store_api._write_head(context['store'], store_api._head(1, hashlib.sha256(version.read_bytes()).hexdigest(),
                                                               first['head']['source_sha256']))
    head_before_failure = (context['store'] / 'HEAD.json').read_bytes()
    with pytest.raises(ValueError, match='missing immutable proposal|edit history'):
        store_api.inspect(context['store'])
    assert (context['store'] / 'HEAD.json').read_bytes() == head_before_failure


@pytest.mark.parametrize('forgery', ['understated-workload', 'wrong-scope'])
def test_resealed_pending_identity_metadata_fails_before_inspect_or_candidate_publication(context, forgery):
    proposal, _ = enqueue(context)
    path = context['store'] / 'proposals' / f"{proposal['proposal_id']}.zip"
    files, _ = store_api._read_bundle(path)
    forged = json.loads(files['manifest.json'])
    if forgery == 'understated-workload':
        assert forged['workload_tokens'] == 2
        forged['workload_tokens'] = 1
    else:
        forged['changed_sentence_ids'] = ['2']
        forged['workload_tokens'] = 1
    forged['proposal_id'] = store_api._proposal_id(forged)
    files['manifest.json'] = store_api._bytes(forged)
    replacement = path.with_name(forged['proposal_id'] + '.zip')
    replacement.write_bytes(store_api._archive(files))
    path.unlink()
    before_head = (context['store'] / 'HEAD.json').read_bytes()
    before_versions = {p.name: p.read_bytes() for p in (context['store'] / 'versions').glob('*.zip')}
    review = decision(context, forged, name='synthetic-forged-decision')
    with pytest.raises(ValueError, match='scope/workload|exactly match'):
        store_api.inspect(context['store'])
    with pytest.raises(ValueError, match='scope/workload|exactly match'):
        integrate(context, review)
    assert (context['store'] / 'HEAD.json').read_bytes() == before_head
    assert {p.name: p.read_bytes() for p in (context['store'] / 'versions').glob('*.zip')} == before_versions
    assert not store_api._version_path(context['store'], 1).exists()


def test_audited_queue_rejects_fully_valid_disjoint_artifacts_above_its_configured_cap(context):
    small = context['tmp'] / 'small-cap-store'
    head = store_api.initialize(context['xml'], small, 2)
    first = candidate(context, '1', 'small-first')
    store_api.enqueue(small, first, 0, head['source_sha256'], ['1'])
    # Another independently valid artifact on the identical base is copied in;
    # no false count or invalid graph is needed to violate the retained budget.
    second, _ = enqueue(context, '2', 'valid-second')
    source = context['store'] / 'proposals' / f"{second['proposal_id']}.zip"
    (small / 'proposals' / source.name).write_bytes(source.read_bytes())
    before = (small / 'HEAD.json').read_bytes()
    with pytest.raises(ValueError, match='audited pending token budget'):
        store_api.inspect(small)
    assert (small / 'HEAD.json').read_bytes() == before
    assert len(list((small / 'versions').glob('*.zip'))) == 1


def test_valid_stale_identity_proposal_remains_rejectable_with_current_guard(context):
    first, _ = enqueue(context, '1', 'first-valid')
    second, _ = enqueue(context, '2', 'second-valid')
    integrate(context, decision(context, first, name='accept-first'))
    state = store_api.inspect(context['store'])
    assert state['head']['version'] == 1 and state['pending_tokens'] == 1
    result = integrate(context, decision(context, second, 'reject', 'reject-valid-stale'), state['head'])
    assert result['decision'] == 'reject'
    assert store_api.inspect(context['store'])['pending_tokens'] == 0
