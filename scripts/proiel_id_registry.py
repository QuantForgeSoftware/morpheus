#!/usr/bin/env python3
"""Reserve canonical PROIEL IDs through a shared, append-only registry.

Initialize once from the full pinned canonical source::

    scripts/proiel_id_registry.py init --xml tmp/proiel/full.xml --registry tmp/proiel/ids
    scripts/proiel_id_registry.py show --registry tmp/proiel/ids

Reserve IDs using the current head checksum returned by init/show::

    scripts/proiel_id_registry.py allocate --registry tmp/proiel/ids --expected-sha256 HEX --request-id worker-a-001 --tokens 3 --sentences 1

Every writer must use this SAME registry directory. An exclusive OS file lock
serializes writers; a stale expected checksum rejects competing allocations.
Retry with the same request ID, counts, and original expected checksum to recover
a committed reservation. Newly reserved IDs are positive and monotonically increasing within each
namespace and never recycled, including unused reservations. Numeric IDs may
coincide across token/sentence/div namespaces, as in PROIEL XML.

Snapshots are immutable and hash-linked; head.json is the atomic commit pointer.
A completed successor snapshot left by a process interrupted before head update
is recovered under the lock. Never copy a registry to create another writer:
forked directories cannot coordinate. This tool reserves IDs only. XML boundary
edits, retirement records, split/merge ancestry, and human review remain pending.
The lock uses Unix fcntl and requires a local filesystem supporting flock/link.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'python'))
from morpheus_toolkit.proiel import validate_source  # noqa: E402

FORMAT = 1
KINDS = ('div', 'sentence', 'token')
_HEX = re.compile(r'[0-9a-f]{64}\Z')
_REQUEST = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z')


def _bytes(value: dict) -> bytes:
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json(path: Path) -> tuple[dict, str]:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f'duplicate JSON field: {key}')
            result[key] = value
        return result
    data = path.read_bytes()
    value = json.loads(data, object_pairs_hook=unique)
    if not isinstance(value, dict) or _bytes(value) != data:
        raise ValueError(f'noncanonical registry JSON: {path}')
    return value, _hash(data)


def _sync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _publish(path: Path, value: dict, *, replace: bool = False) -> None:
    """Publish complete bytes; immutable snapshot paths are exclusive links."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.registry-', delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(_bytes(value))
            handle.flush()
            os.fsync(handle.fileno())
        if replace:
            os.replace(temporary, path)
        else:
            os.link(temporary, path)
        _sync_directory(path.parent)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _snapshot_path(registry: Path, sequence: int) -> Path:
    return registry / 'snapshots' / f'{sequence:010d}.json'


def _head(sequence: int, digest: str) -> dict:
    return {'sequence': sequence, 'sha256': digest}


def _write_head(registry: Path, sequence: int, digest: str) -> None:
    _publish(registry / 'head.json', _head(sequence, digest), replace=True)


def _initial_source(xml: Path) -> dict:
    raw = xml.read_bytes()
    errors = validate_source(str(xml))
    if errors:
        raise ValueError('invalid canonical source: ' + '; '.join(errors))
    if xml.read_bytes() != raw:
        raise ValueError('canonical source changed while reading')
    root = ET.fromstring(raw)
    sources = root.findall('source')
    if root.get('schema-version') != '2.1' or len(sources) != 1 or not sources[0].get('id'):
        raise ValueError('registry requires one identified PROIEL 2.1 source')
    source = sources[0]
    inventory = {}
    for kind in KINDS:
        nodes = source.findall(f'.//{kind}')
        ids = [int(node.get('id')) for node in nodes]
        if not ids or any(identifier < 0 for identifier in ids) or len(set(ids)) != len(ids):
            raise ValueError(f'canonical {kind} IDs must be unique nonnegative integers and nonempty')
        inventory[kind] = sorted(ids)
    return {'sha256': _hash(raw), 'schema_version': '2.1', 'source_id': source.get('id'), 'ids': inventory}


def initialize(xml: Path, registry: Path) -> dict:
    """Initialize a new directory; existing directories/files are never reused."""
    source = _initial_source(xml)
    initial = {'format_version': FORMAT, 'sequence': 0, 'parent_sha256': None,
               'source_sha256': source['sha256'], 'source': source,
               'high_watermarks': {kind: max(source['ids'][kind]) for kind in KINDS},
               'request': None, 'allocations': {}}
    registry.parent.mkdir(parents=True, exist_ok=True)
    registry.mkdir()  # exclusive reservation; head.json is published last
    handle = None
    try:
        handle = (registry / 'lock').open('x+b')
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        (registry / 'snapshots').mkdir()
        _publish(_snapshot_path(registry, 0), initial)
        digest = _hash(_bytes(initial))
        _write_head(registry, 0, digest)
    except BaseException:
        # Keep the initializer's lock held while removing an incomplete bundle;
        # waiting clients then see a missing registry, never a deleted commit.
        shutil.rmtree(registry)
        raise
    finally:
        if handle is not None:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            handle.close()
    return {'head': _head(0, digest), 'snapshot': initial}


@contextmanager
def _locked(registry: Path):
    # Never recreate a missing lock file in an existing/incomplete registry.
    with (registry / 'lock').open('r+b') as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _validate_snapshot(snapshot: dict, sequence: int, parent: tuple[dict, str] | None) -> None:
    required = {'format_version', 'sequence', 'parent_sha256', 'source_sha256', 'source',
                'high_watermarks', 'request', 'allocations'}
    if set(snapshot) != required or type(snapshot['format_version']) is not int or snapshot['format_version'] != FORMAT:
        raise ValueError('invalid registry snapshot format')
    if type(snapshot['sequence']) is not int or snapshot['sequence'] != sequence:
        raise ValueError('invalid registry snapshot sequence')
    marks = snapshot['high_watermarks']
    if not isinstance(marks, dict) or set(marks) != set(KINDS) or any(type(v) is not int or v < 0 for v in marks.values()):
        raise ValueError('invalid registry high-watermarks')
    if parent is None:
        source = snapshot['source']
        if (snapshot['parent_sha256'] is not None or snapshot['request'] is not None
                or snapshot['allocations'] != {} or not isinstance(source, dict)
                or set(source) != {'sha256', 'schema_version', 'source_id', 'ids'}
                or source['schema_version'] != '2.1' or not isinstance(source['source_id'], str)
                or not source['source_id'] or not isinstance(source['sha256'], str)
                or not _HEX.fullmatch(source['sha256']) or snapshot['source_sha256'] != source['sha256']):
            raise ValueError('invalid initial source snapshot')
        inventory = source['ids']
        if not isinstance(inventory, dict) or set(inventory) != set(KINDS):
            raise ValueError('invalid initial identity inventory')
        for kind in KINDS:
            ids = inventory[kind]
            if (not isinstance(ids, list) or not ids or any(type(i) is not int or i < 0 for i in ids)
                    or ids != sorted(set(ids)) or marks[kind] != max(ids)):
                raise ValueError('invalid initial identity inventory/high-watermarks')
        return
    previous, digest = parent
    if (snapshot['parent_sha256'] != digest or snapshot['source'] is not None
            or snapshot['source_sha256'] != previous['source_sha256']):
        raise ValueError('snapshot parent/source checksum mismatch')
    request = snapshot['request']
    if (not isinstance(request, dict) or set(request) != {'id', 'counts'}
            or not isinstance(request['id'], str) or not _REQUEST.fullmatch(request['id'])):
        raise ValueError('invalid registry request')
    counts = request['counts']
    _validate_counts(counts)
    expected = {}
    for kind in KINDS:
        count = counts[kind]
        old = previous['high_watermarks'][kind]
        expected[kind] = {'first': old + 1, 'last': old + count, 'count': count} if count else None
        if marks[kind] != old + count:
            raise ValueError('registry high-watermarks are not monotonic allocations')
    if snapshot['allocations'] != expected:
        raise ValueError('registry allocations do not match parent high-watermarks')


def _validate_counts(counts: dict) -> None:
    if (not isinstance(counts, dict) or set(counts) != set(KINDS)
            or any(type(n) is not int or n < 0 for n in counts.values()) or not any(counts.values())):
        raise ValueError('counts must be nonnegative integers, with at least one reserved ID')


def _read_chain(registry: Path) -> list[tuple[dict, str]]:
    head, _ = _json(registry / 'head.json')
    if (set(head) != {'sequence', 'sha256'} or type(head['sequence']) is not int or head['sequence'] < 0
            or not isinstance(head['sha256'], str) or not _HEX.fullmatch(head['sha256'])):
        raise ValueError('invalid registry head')
    chain = []
    request_ids = set()
    for sequence in range(head['sequence'] + 1):
        snapshot, digest = _json(_snapshot_path(registry, sequence))
        _validate_snapshot(snapshot, sequence, chain[-1] if chain else None)
        if snapshot['request'] is not None:
            if snapshot['request']['id'] in request_ids:
                raise ValueError('duplicate request ID in registry history')
            request_ids.add(snapshot['request']['id'])
        chain.append((snapshot, digest))
    if chain[-1][1] != head['sha256']:
        raise ValueError('registry head checksum mismatch')
    # A snapshot is durably published before the mutable head. Recover completed
    # successors left by interrupted writers; never recycle their reserved IDs.
    while _snapshot_path(registry, len(chain)).exists():
        snapshot, digest = _json(_snapshot_path(registry, len(chain)))
        _validate_snapshot(snapshot, len(chain), chain[-1])
        if snapshot['request']['id'] in request_ids:
            raise ValueError('duplicate request ID in registry history')
        request_ids.add(snapshot['request']['id'])
        _write_head(registry, len(chain), digest)
        chain.append((snapshot, digest))
    expected_names = {_snapshot_path(registry, index).name for index in range(len(chain))}
    if {path.name for path in (registry / 'snapshots').glob('*.json')} != expected_names:
        raise ValueError('registry snapshot history has gaps or unexpected files')
    return chain


def inspect(registry: Path) -> dict:
    with _locked(registry):
        snapshot, digest = _read_chain(registry)[-1]
        return {'head': _head(snapshot['sequence'], digest), 'snapshot': snapshot}



def validate_xml_membership(root: ET.Element, registry: Path) -> dict:
    """Validate a full XML identity inventory against the locked registry chain.

    Checks identity membership, not linguistic annotation or edit acceptance.
    Callers must separately validate XML/graphs and pin their exact input bytes.
    """
    with _locked(registry):
        chain = _read_chain(registry)
        initial = chain[0][0]['source']
        sources = root.findall('source')
        if (root.tag != 'proiel' or root.get('schema-version') != '2.1'
                or len(sources) != 1 or sources[0].get('id') != initial['source_id']):
            raise ValueError('XML source identity/schema differs from registry')
        source = sources[0]
        if (root.findall('.//source') != sources
                or root.findall('.//div') != source.findall('div')
                or root.findall('.//sentence') != source.findall('./div/sentence')
                or root.findall('.//token') != source.findall('./div/sentence/token')):
            raise ValueError('unsupported XML identity nesting outside source/div/sentence/token hierarchy')
        allowed = {kind: set(initial['ids'][kind]) for kind in KINDS}
        ranges = {kind: [] for kind in KINDS}
        for snapshot, _ in chain[1:]:
            for kind, allocation in snapshot['allocations'].items():
                if allocation:
                    ranges[kind].append((allocation['first'], allocation['last']))
        for kind in KINDS:
            nodes = source.findall(f'.//{kind}')
            if any(not isinstance(node.get('id'), str) or not re.fullmatch(r'0|[1-9][0-9]*', node.get('id')) for node in nodes):
                raise ValueError(f'XML {kind} IDs must be canonical nonnegative integer strings')
            ids = [int(node.get('id')) for node in nodes]
            if len(set(ids)) != len(ids):
                raise ValueError(f'duplicate numeric {kind} ID')
            if any(identifier not in allowed[kind] and not any(a <= identifier <= b for a, b in ranges[kind]) for identifier in ids):
                raise ValueError(f'XML {kind} IDs include unknown/unreserved identities')
            if kind == 'token' and not allowed[kind].issubset(ids):
                raise ValueError('XML requires the full original token inventory')
        snapshot, digest = chain[-1]
        return {'canonical_source_sha256': initial['sha256'], 'head': _head(snapshot['sequence'], digest)}


def allocate(registry: Path, expected_sha256: str, request_id: str, *, tokens: int = 0,
             sentences: int = 0, divs: int = 0) -> dict:
    counts = {'div': divs, 'sentence': sentences, 'token': tokens}
    _validate_counts(counts)
    if not isinstance(request_id, str) or not _REQUEST.fullmatch(request_id):
        raise ValueError('request ID must be 1-128 letters/digits/dot/underscore/hyphen, starting alphanumeric')
    if not isinstance(expected_sha256, str) or not _HEX.fullmatch(expected_sha256):
        raise ValueError('expected registry checksum must be a lowercase SHA-256')
    with _locked(registry):
        chain = _read_chain(registry)
        previous, parent_digest = chain[-1]
        current_head = _head(previous['sequence'], parent_digest)
        for snapshot, digest in chain[1:]:
            if snapshot['request']['id'] == request_id:
                if snapshot['request']['counts'] != counts or snapshot['parent_sha256'] != expected_sha256:
                    raise ValueError('request ID already used with different counts or parent checksum')
                return {'head': current_head, 'allocation_sha256': digest, 'snapshot': snapshot, 'idempotent': True}
        if expected_sha256 != parent_digest:
            raise ValueError('stale expected registry checksum; inspect current head before a new request')
        marks = {kind: previous['high_watermarks'][kind] + counts[kind] for kind in KINDS}
        ranges = {kind: {'first': previous['high_watermarks'][kind] + 1,
                         'last': marks[kind], 'count': counts[kind]} if counts[kind] else None for kind in KINDS}
        sequence = previous['sequence'] + 1
        snapshot = {'format_version': FORMAT, 'sequence': sequence, 'parent_sha256': parent_digest,
                    'source_sha256': previous['source_sha256'], 'source': None,
                    'high_watermarks': marks, 'request': {'id': request_id, 'counts': counts},
                    'allocations': ranges}
        _publish(_snapshot_path(registry, sequence), snapshot)
        digest = _hash(_bytes(snapshot))
        _write_head(registry, sequence, digest)
        return {'head': _head(sequence, digest), 'allocation_sha256': digest, 'snapshot': snapshot, 'idempotent': False}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    init = commands.add_parser('init', help='initialize a NEW shared registry from a full canonical source')
    init.add_argument('--xml', type=Path, required=True)
    init.add_argument('--registry', type=Path, required=True)
    show = commands.add_parser('show', help='verify history and print current head/snapshot')
    show.add_argument('--registry', type=Path, required=True)
    reserve = commands.add_parser('allocate', help='reserve never-recycled ID ranges under an exclusive writer lock')
    reserve.add_argument('--registry', type=Path, required=True)
    reserve.add_argument('--expected-sha256', required=True)
    reserve.add_argument('--request-id', required=True)
    reserve.add_argument('--tokens', type=int, default=0)
    reserve.add_argument('--sentences', type=int, default=0)
    reserve.add_argument('--divs', type=int, default=0)
    args = parser.parse_args(argv)
    try:
        if args.command == 'init':
            result = initialize(args.xml, args.registry)
        elif args.command == 'show':
            result = inspect(args.registry)
        else:
            result = allocate(args.registry, args.expected_sha256, args.request_id,
                              tokens=args.tokens, sentences=args.sentences, divs=args.divs)
    except (ValueError, OSError, ET.ParseError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
