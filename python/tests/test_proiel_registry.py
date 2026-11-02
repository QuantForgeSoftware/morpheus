"""Shared registry serialization and monotonic, immutable ID allocation tests."""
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

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/proiel_id_registry.py'
spec = importlib.util.spec_from_file_location('proiel_id_registry', SCRIPT)
registry_api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(registry_api)


@pytest.fixture
def canonical(tmp_path):
    rows = [MorphToken(BOOKS['61'], chapter, 1, 'N-', '----NSM-', 'λόγος.', 'λόγος.', 'λόγος', 'λόγος')
            for chapter in (1, 2)]
    xml = tmp_path / 'canonical.xml'
    build_source(segment_sentences(rows), str(xml), source_id='test')
    return xml


@pytest.fixture
def initialized(canonical):
    path = canonical.parent / 'registry'
    state = registry_api.initialize(canonical, path)
    return path, state


def test_initial_snapshot_pins_source_inventory_and_never_overwrites(canonical):
    before = canonical.read_bytes()
    path = canonical.parent / 'registry'
    state = registry_api.initialize(canonical, path)
    source = state['snapshot']['source']
    assert source['sha256'] == hashlib.sha256(before).hexdigest()
    assert source['schema_version'] == '2.1' and source['source_id'] == 'test'
    assert source['ids'] == {'div': [1, 2], 'sentence': [1, 2], 'token': [1, 2]}
    assert registry_api.inspect(path) == state
    initial_bytes = (path / 'snapshots' / '0000000000.json').read_bytes()
    with pytest.raises(FileExistsError):
        registry_api.initialize(canonical, path)
    assert (path / 'snapshots' / '0000000000.json').read_bytes() == initial_bytes
    assert canonical.read_bytes() == before


def test_allocations_are_disjoint_monotonic_and_idempotent(initialized):
    path, initial = initialized
    initial_hash = initial['head']['sha256']
    first = registry_api.allocate(path, initial_hash, 'worker-a', tokens=3, sentences=1)
    first_bytes = (path / 'snapshots' / '0000000001.json').read_bytes()
    assert first['snapshot']['allocations'] == {'token': {'first': 3, 'last': 5, 'count': 3},
                                               'sentence': {'first': 3, 'last': 3, 'count': 1}, 'div': None}
    second = registry_api.allocate(path, first['head']['sha256'], 'worker-b', tokens=2, divs=1)
    assert second['snapshot']['allocations']['token'] == {'first': 6, 'last': 7, 'count': 2}
    assert second['snapshot']['high_watermarks'] == {'token': 7, 'sentence': 3, 'div': 3}
    assert second['snapshot']['parent_sha256'] == first['allocation_sha256']
    retry = registry_api.allocate(path, initial_hash, 'worker-a', tokens=3, sentences=1)
    assert retry['idempotent'] is True
    assert retry['snapshot'] == first['snapshot']
    assert retry['allocation_sha256'] == first['allocation_sha256']
    assert retry['head'] == second['head']
    assert (path / 'snapshots' / '0000000001.json').read_bytes() == first_bytes
    assert registry_api.inspect(path)['head'] == second['head']


def test_stale_parent_and_conflicting_request_retry_rejected(initialized):
    path, initial = initialized
    parent = initial['head']['sha256']
    first = registry_api.allocate(path, parent, 'request-one', tokens=2)
    with pytest.raises(ValueError, match='stale'):
        registry_api.allocate(path, parent, 'request-two', tokens=2)
    with pytest.raises(ValueError, match='already used'):
        registry_api.allocate(path, parent, 'request-one', tokens=3)
    with pytest.raises(ValueError, match='already used'):
        registry_api.allocate(path, first['head']['sha256'], 'request-one', tokens=2)
    assert registry_api.inspect(path)['head'] == first['head']


@pytest.mark.parametrize('counts', [{'tokens': 0}, {'tokens': -1}, {'tokens': True}, {'tokens': 1.5}])
def test_invalid_reservation_counts_rejected(initialized, counts):
    path, initial = initialized
    with pytest.raises(ValueError, match='counts'):
        registry_api.allocate(path, initial['head']['sha256'], 'request', **counts)
    assert registry_api.inspect(path) == initial


@pytest.mark.parametrize('request_id', ['', '../escape', 'a/b', 'a' * 129])
def test_invalid_request_ids_cannot_become_paths(initialized, request_id):
    path, initial = initialized
    with pytest.raises(ValueError, match='request ID'):
        registry_api.allocate(path, initial['head']['sha256'], request_id, tokens=1)


@pytest.mark.parametrize('kind', ['div', 'sentence', 'token'])
@pytest.mark.parametrize('defect', ['missing', 'duplicate', 'negative'])
def test_initialization_rejects_bad_numeric_ids(canonical, kind, defect):
    root = ET.parse(canonical).getroot()
    node = root.find(f'.//{kind}')
    if defect == 'missing':
        node.attrib.pop('id')
    elif defect == 'negative':
        node.set('id', '-1')
    else:
        parent = next(p for p in root.iter() if node in list(p))
        parent.append(copy.deepcopy(node))
    ET.ElementTree(root).write(canonical, encoding='utf-8')
    path = canonical.parent / 'registry'
    with pytest.raises(ValueError):
        registry_api.initialize(canonical, path)
    assert not path.exists()


def _allocate_worker(path, expected, request, event, results):
    event.wait(timeout=15)
    try:
        result = registry_api.allocate(Path(path), expected, request, tokens=5, sentences=2)
        results.put(('ok', result))
    except Exception as exc:
        results.put(('error', str(exc)))


def test_multiprocess_competing_stale_writers_cannot_allocate_colliding_ranges(initialized):
    path, initial = initialized
    context = multiprocessing.get_context('spawn')
    event, results = context.Event(), context.Queue()
    workers = [context.Process(target=_allocate_worker,
                               args=(str(path), initial['head']['sha256'], request, event, results))
               for request in ('parallel-a', 'parallel-b')]
    for worker in workers:
        worker.start()
    event.set()
    received = [results.get(timeout=20) for _ in workers]
    for worker in workers:
        worker.join(timeout=20)
        assert worker.exitcode == 0
    assert sorted(result[0] for result in received) == ['error', 'ok']
    assert 'stale' in next(result[1] for result in received if result[0] == 'error')
    state = registry_api.inspect(path)
    assert state['head']['sequence'] == 1
    next_result = registry_api.allocate(path, state['head']['sha256'], 'next-worker', tokens=5)
    assert next_result['snapshot']['allocations']['token']['first'] == 8
    assert next_result['snapshot']['high_watermarks']['token'] == 12


def test_multiprocess_identical_retries_commit_once(initialized):
    path, initial = initialized
    context = multiprocessing.get_context('spawn')
    event, results = context.Event(), context.Queue()
    workers = [context.Process(target=_allocate_worker,
                               args=(str(path), initial['head']['sha256'], 'same-request', event, results))
               for _ in range(2)]
    for worker in workers:
        worker.start()
    event.set()
    received = [results.get(timeout=20) for _ in workers]
    for worker in workers:
        worker.join(timeout=20)
        assert worker.exitcode == 0
    assert all(result[0] == 'ok' for result in received)
    assert sorted(result[1]['idempotent'] for result in received) == [False, True]
    assert received[0][1]['allocation_sha256'] == received[1][1]['allocation_sha256']
    assert registry_api.inspect(path)['head']['sequence'] == 1


def test_complete_snapshot_recovers_after_crash_before_head_update(initialized, monkeypatch):
    path, initial = initialized
    original_write_head = registry_api._write_head
    def crash(*args):
        raise OSError('simulated interruption before head publication')
    monkeypatch.setattr(registry_api, '_write_head', crash)
    with pytest.raises(OSError, match='interruption'):
        registry_api.allocate(path, initial['head']['sha256'], 'recoverable', tokens=4)
    assert json.loads((path / 'head.json').read_text()) == initial['head']
    assert (path / 'snapshots' / '0000000001.json').exists()
    monkeypatch.setattr(registry_api, '_write_head', original_write_head)
    recovered = registry_api.inspect(path)
    assert recovered['head']['sequence'] == 1
    retry = registry_api.allocate(path, initial['head']['sha256'], 'recoverable', tokens=4)
    assert retry['idempotent'] and retry['head'] == recovered['head']
    later = registry_api.allocate(path, recovered['head']['sha256'], 'later', tokens=1)
    assert later['snapshot']['allocations']['token']['first'] == 7


def test_changed_snapshot_and_missing_history_fail_closed(initialized):
    path, initial = initialized
    first = registry_api.allocate(path, initial['head']['sha256'], 'first', tokens=1)
    snapshot = path / 'snapshots' / '0000000001.json'
    original = snapshot.read_bytes()
    snapshot.write_bytes(original + b'\n')
    with pytest.raises(ValueError, match='noncanonical'):
        registry_api.inspect(path)
    snapshot.write_bytes(original)
    (path / 'snapshots' / '0000000000.json').unlink()
    with pytest.raises(FileNotFoundError):
        registry_api.allocate(path, first['head']['sha256'], 'second', tokens=1)


def test_gap_after_head_cannot_hide_reserved_history(initialized):
    path, initial = initialized
    (path / 'snapshots' / '0000000002.json').write_text('{}\n')
    with pytest.raises(ValueError, match='gaps'):
        registry_api.allocate(path, initial['head']['sha256'], 'first', tokens=1)
    assert not (path / 'snapshots' / '0000000001.json').exists()


def test_cli_reports_json_head_and_rejects_stale_parent(canonical, capsys):
    path = canonical.parent / 'registry'
    assert registry_api.main(['init', '--xml', str(canonical), '--registry', str(path)]) == 0
    initial = json.loads(capsys.readouterr().out)
    args = ['allocate', '--registry', str(path), '--expected-sha256', initial['head']['sha256'], '--request-id', 'one', '--tokens', '1']
    assert registry_api.main(args) == 0
    assert registry_api.main(args[:-3] + ['two', '--tokens', '1']) == 1
    assert 'stale' in capsys.readouterr().err


def test_zero_numeric_source_id_is_supported_without_recycling_it(canonical):
    root = ET.parse(canonical).getroot()
    for kind in ('div', 'sentence', 'token'):
        root.find(f'.//{kind}').set('id', '0')
    ET.ElementTree(root).write(canonical, encoding='utf-8')
    path = canonical.parent / 'zero-registry'
    initial = registry_api.initialize(canonical, path)
    allocated = registry_api.allocate(path, initial['head']['sha256'], 'reserve', tokens=1)
    assert initial['snapshot']['source']['ids']['token'] == [0, 2]
    assert allocated['snapshot']['allocations']['token']['first'] == 3


@pytest.mark.parametrize('defect', ['malformed', 'missing-source-id', 'wrong-schema'])
def test_invalid_source_rejected_before_creating_registry(canonical, defect):
    if defect == 'malformed':
        canonical.write_text('<broken')
    else:
        root = ET.parse(canonical).getroot()
        if defect == 'missing-source-id':
            root.find('source').attrib.pop('id')
        else:
            root.set('schema-version', '2.0')
        ET.ElementTree(root).write(canonical, encoding='utf-8')
    path = canonical.parent / 'registry'
    with pytest.raises(ValueError):
        registry_api.initialize(canonical, path)
    assert not path.exists()


def test_recomputed_head_cannot_authorize_recycled_high_watermarks(initialized):
    path, initial = initialized
    first = registry_api.allocate(path, initial['head']['sha256'], 'first', tokens=5)
    snapshot = first['snapshot']
    snapshot['high_watermarks']['token'] = 2
    snapshot_path = path / 'snapshots' / '0000000001.json'
    snapshot_path.write_bytes(registry_api._bytes(snapshot))
    registry_api._write_head(path, 1, registry_api._hash(snapshot_path.read_bytes()))
    with pytest.raises(ValueError, match='monotonic'):
        registry_api.allocate(path, registry_api._hash(snapshot_path.read_bytes()), 'later', tokens=1)


def test_shared_membership_contract_accepts_only_original_or_reserved_ids(initialized, canonical):
    path, initial = initialized
    root = ET.parse(canonical).getroot()
    identity = registry_api.validate_xml_membership(root, path)
    assert identity == {'canonical_source_sha256': hashlib.sha256(canonical.read_bytes()).hexdigest(),
                        'head': initial['head']}
    reserve = registry_api.allocate(path, initial['head']['sha256'], 'new-token', tokens=1)
    new_token = copy.deepcopy(root.find('.//token'))
    new_token.set('id', '3')
    root.find('.//sentence').append(new_token)
    assert registry_api.validate_xml_membership(root, path)['head'] == reserve['head']
    new_token.set('id', '4')
    with pytest.raises(ValueError, match='unreserved'):
        registry_api.validate_xml_membership(root, path)


@pytest.mark.parametrize('defect', ['missing-original', 'wrong-source', 'duplicate', 'malformed-id', 'nested-identity'])
def test_shared_membership_contract_rejects_wrong_or_incomplete_identity_inventory(initialized, canonical, defect):
    path, _ = initialized
    root = ET.parse(canonical).getroot()
    if defect == 'missing-original':
        sentence = root.find('.//sentence')
        sentence.remove(sentence.find('token'))
    elif defect == 'wrong-source':
        root.find('source').set('id', 'other')
    elif defect == 'duplicate':
        root.find('.//sentence').append(copy.deepcopy(root.find('.//token')))
    elif defect == 'malformed-id':
        root.find('.//token').set('id', '01')
    else:
        ET.SubElement(ET.SubElement(root, 'metadata'), 'token', {'id': '1'})
    with pytest.raises(ValueError):
        registry_api.validate_xml_membership(root, path)
