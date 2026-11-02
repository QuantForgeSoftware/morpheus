#!/usr/bin/env python3
"""Read-only reconstruction of boundary/empty proposal bundles against a registry.

    verify_proiel_structural.py --xml BASE.xml --expected-source-sha256 HEX --bundle proposal-directory --registry SAME-live-ids [--out NEW-witness.json]

Verifies exact bundle files and hashes, explicit plan, registered allocation
receipt/request/counts, namespace membership and nonreuse, and deterministic
native output plus ancestry reconstructed from the plan. This is a diagnostic
witness, NOT accepted data, a quality tier, human approval, a global retirement
ledger, or proof that a registry directory has never been copied. Divergent or
unregistered fork receipts fail against the supplied live registry history;
byte-identical registry copies are indistinguishable with current receipts.

Registry files are read under a shared existing lock. No lock is created. The
verified hash-linked history must end EXACTLY at HEAD: interrupted successors,
gaps, corrupt records and symlinks fail rather than trigger recovery. No source,
registry, proposal, or store is written. Optional witness publication uses a new
file only. Bundle and member symlinks are refused. Only version-1 bundles from
the explicit boundary/empty tools and their exact native serialization are in
scope; manual reformatting must be regenerated, not rehashed into acceptance.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'python'))
from morpheus_toolkit.proiel import validate_source  # noqa: E402
from morpheus_toolkit.proiel_xml import parse_xml  # noqa: E402


def _module(name, filename):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


BOUNDARY = _module('verify_boundary_contract', 'edit_proiel_boundaries.py')
EMPTY = _module('verify_empty_contract', 'insert_proiel_empty.py')
REGISTRY = BOUNDARY.registry_api
_HEX = re.compile(r'[0-9a-f]{64}\Z')


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _fields(value, fields, name):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise ValueError(f'{name}: missing/unknown fields')


class Inputs:
    def __init__(self):
        self.files = {}

    def read(self, path):
        path = Path(path)
        if path.is_symlink() or not path.is_file():
            raise ValueError(f'regular non-symlink input required: {path}')
        raw = path.read_bytes()
        if path in self.files and self.files[path] != raw:
            raise ValueError('input changed during structural verification')
        self.files[path] = raw
        return raw

    def json(self, path, *, canonical=False):
        raw = self.read(path)
        value = BOUNDARY._json(raw)
        if canonical and (not isinstance(value, dict) or REGISTRY._bytes(value) != raw):
            raise ValueError('noncanonical registry JSON')
        return value

    def recheck(self):
        for path, raw in self.files.items():
            if path.is_symlink() or not path.is_file() or path.read_bytes() != raw:
                raise ValueError('input changed during structural verification')


@contextmanager
def _read_registry(registry, inputs):
    if registry.is_symlink() or not registry.is_dir() or (registry / 'snapshots').is_symlink():
        raise ValueError('registry directories must not be symlinks')
    lock = registry / 'lock'
    inputs.read(lock)
    with lock.open('rb') as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_SH)
        try:
            head = inputs.json(registry / 'head.json', canonical=True)
            _fields(head, {'sequence', 'sha256'}, 'registry HEAD')
            if (type(head['sequence']) is not int or head['sequence'] < 0
                    or not isinstance(head['sha256'], str) or not _HEX.fullmatch(head['sha256'])):
                raise ValueError('invalid registry HEAD')
            expected_names = {f'{sequence:010d}.json' for sequence in range(head['sequence'] + 1)}
            snapshots = registry / 'snapshots'
            if {path.name for path in snapshots.iterdir()} != expected_names:
                raise ValueError('registry HEAD/history incomplete, interrupted, or contains unexpected files; no recovery performed')
            chain, requests = [], set()
            for sequence in range(head['sequence'] + 1):
                path = REGISTRY._snapshot_path(registry, sequence)
                record = inputs.json(path, canonical=True)
                REGISTRY._validate_snapshot(record, sequence, chain[-1] if chain else None)
                request = record['request']
                if request is not None:
                    if request['id'] in requests:
                        raise ValueError('duplicate registry request ID')
                    requests.add(request['id'])
                chain.append((record, _hash(inputs.files[path])))
            if chain[-1][1] != head['sha256']:
                raise ValueError('registry HEAD checksum does not match verified history')
            yield head, chain
            inputs.recheck()
            if {path.name for path in snapshots.iterdir()} != expected_names:
                raise ValueError('registry history changed during verification')
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _membership(root, chain):
    initial = chain[0][0]['source']
    sources = root.findall('source')
    if (root.tag != 'proiel' or root.get('schema-version') != '2.1' or len(sources) != 1
            or sources[0].get('id') != initial['source_id'] or root.findall('.//source') != sources
            or root.findall('.//div') != sources[0].findall('div')
            or root.findall('.//sentence') != sources[0].findall('./div/sentence')
            or root.findall('.//token') != sources[0].findall('./div/sentence/token')):
        raise ValueError('XML source identity/schema/native hierarchy differs from registry')
    existing = {}
    for kind in REGISTRY.KINDS:
        values = [node.get('id') for node in root.findall(f'.//{kind}')]
        if any(not isinstance(value, str) or not re.fullmatch(r'0|[1-9][0-9]*', value) for value in values):
            raise ValueError('malformed canonical XML identity')
        ids = {int(value) for value in values}
        if len(ids) != len(values):
            raise ValueError('duplicate canonical XML identity')
        original = set(initial['ids'][kind])
        ranges = [snapshot['allocations'][kind] for snapshot, _ in chain[1:] if snapshot['allocations'][kind]]
        if any(identifier not in original and not any(r['first'] <= identifier <= r['last'] for r in ranges) for identifier in ids):
            raise ValueError(f'unknown/unregistered {kind} ID')
        if kind == 'token' and not original.issubset(ids):
            raise ValueError('full original token inventory missing')
        existing[kind] = ids
    return existing


def _receipt(receipt, chain, counts, request_id):
    _fields(receipt, {'head', 'allocation_sha256', 'snapshot', 'idempotent'}, 'allocation receipt')
    if type(receipt['idempotent']) is not bool:
        raise ValueError('receipt idempotent flag must be boolean')
    snapshot = receipt['snapshot']
    if not isinstance(snapshot, dict) or type(snapshot.get('sequence')) is not int or not 1 <= snapshot['sequence'] < len(chain):
        raise ValueError('allocation receipt is not registered in supplied live history')
    registered, digest = chain[snapshot['sequence']]
    if snapshot != registered or receipt['allocation_sha256'] != digest:
        raise ValueError('allocation receipt differs from registered immutable snapshot')
    _fields(receipt['head'], {'sequence', 'sha256'}, 'receipt head')
    position = receipt['head']['sequence']
    if (type(position) is not int or not snapshot['sequence'] <= position < len(chain)
            or receipt['head']['sha256'] != chain[position][1]):
        raise ValueError('receipt head is not in supplied live registry history')
    if snapshot['request'] != {'id': request_id, 'counts': counts}:
        raise ValueError('allocation request/counts do not bind exact source/plan or correct namespace')
    return snapshot


def encode_registry_proof(head, chain):
    """Canonical immutable namespace proof; records are not human acceptance."""
    return REGISTRY._bytes({'registry_proof_version': 1, 'head': head,
                            'records': [{'snapshot': snapshot, 'sha256': digest} for snapshot, digest in chain]})


def decode_registry_proof(raw):
    """Pure hash-linked registry validation with no paths, recovery or allocation."""
    proof = BOUNDARY._json(raw)
    _fields(proof, {'registry_proof_version', 'head', 'records'}, 'registry proof')
    if type(proof['registry_proof_version']) is not int or proof['registry_proof_version'] != 1 or REGISTRY._bytes(proof) != raw:
        raise ValueError('unsupported/noncanonical registry proof')
    _fields(proof['head'], {'sequence', 'sha256'}, 'registry proof HEAD')
    if (type(proof['head']['sequence']) is not int or proof['head']['sequence'] < 0
            or not isinstance(proof['head']['sha256'], str) or not _HEX.fullmatch(proof['head']['sha256'])):
        raise ValueError('malformed registry proof HEAD')
    if not isinstance(proof['records'], list) or not proof['records']:
        raise ValueError('registry proof records missing')
    chain, requests = [], set()
    for sequence, entry in enumerate(proof['records']):
        _fields(entry, {'snapshot', 'sha256'}, 'registry proof record')
        snapshot = entry['snapshot']
        if not isinstance(snapshot, dict):
            raise ValueError('malformed registry proof snapshot')
        REGISTRY._validate_snapshot(snapshot, sequence, chain[-1] if chain else None)
        digest = _hash(REGISTRY._bytes(snapshot))
        if entry['sha256'] != digest:
            raise ValueError('registry proof snapshot checksum mismatch')
        if snapshot['request'] is not None:
            if snapshot['request']['id'] in requests:
                raise ValueError('duplicate registry proof request')
            requests.add(snapshot['request']['id'])
        chain.append((snapshot, digest))
    if proof['head'] != REGISTRY._head(len(chain) - 1, chain[-1][1]):
        raise ValueError('registry proof HEAD does not match complete history')
    return proof['head'], chain


def capture_registry_proof(registry):
    """Capture verified live history read-only, without repairing interrupted HEAD."""
    inputs = Inputs()
    with _read_registry(registry, inputs) as (head, chain):
        return encode_registry_proof(head, chain)


def read_bundle_files(bundle):
    if bundle.is_symlink() or not bundle.is_dir() or {p.name for p in bundle.iterdir()} != {'edited.xml', 'plan.json', 'manifest.json'}:
        raise ValueError('bundle must be a non-symlink directory with exactly edited.xml/plan.json/manifest.json')
    inputs = Inputs()
    files = {name: inputs.read(bundle / name) for name in ('edited.xml', 'plan.json', 'manifest.json')}
    inputs.recheck()
    if bundle.is_symlink() or {p.name for p in bundle.iterdir()} != set(files):
        raise ValueError('bundle membership changed during verification')
    return files


def reconstruct_bytes(base_raw, bundle_files, proof_raw):
    """Pure namespace/plan reconstruction. Caller MUST validate both XML graphs.

    No filesystem access or acceptance is implied. Store/live wrappers perform
    graph validation separately against the exact pinned before/after bytes.
    """
    _fields(bundle_files, {'edited.xml', 'plan.json', 'manifest.json'}, 'structural payload')
    if not isinstance(base_raw, bytes) or any(not isinstance(raw, bytes) for raw in bundle_files.values()):
        raise ValueError('structural reconstruction requires immutable byte snapshots')
    output_raw, plan_raw = bundle_files['edited.xml'], bundle_files['plan.json']
    manifest = BOUNDARY._json(bundle_files['manifest.json'])
    root, output = parse_xml(base_raw), parse_xml(output_raw)
    head, chain = decode_registry_proof(proof_raw)
    common = {'source_sha256', 'canonical_registry_source_sha256', 'plan_sha256', 'output', 'caller_request_id', 'allocation_receipt', 'acceptance_status'}
    if isinstance(manifest, dict) and 'boundary_version' in manifest:
        kind = 'boundary'
        _fields(manifest, common | {'boundary_version', 'ancestry', 'retirement_scope'}, 'boundary manifest')
        if type(manifest['boundary_version']) is not int or manifest['boundary_version'] != 1:
            raise ValueError('unsupported boundary bundle version')
        plan = BOUNDARY._json(plan_raw)
        prepared, count = BOUNDARY._validate_plan(root, plan)
        counts = {'div': 0, 'sentence': count, 'token': 0}
    elif isinstance(manifest, dict) and 'empty_insert_version' in manifest:
        kind = 'empty'
        _fields(manifest, common | {'empty_insert_version', 'new_nodes', 'primary_edits', 'previous_sentence_statuses', 'annotation_status_meaning'}, 'empty manifest')
        if type(manifest['empty_insert_version']) is not int or manifest['empty_insert_version'] != 1:
            raise ValueError('unsupported empty bundle version')
        plan = EMPTY._plan(plan_raw)
        labels, _, _ = EMPTY._prepare(root, plan)
        counts = {'div': 0, 'sentence': 0, 'token': len(labels)}
    else:
        raise ValueError('unsupported structural bundle kind')
    _fields(manifest['output'], {'file', 'sha256'}, 'output record')
    source_hash, plan_hash, output_hash = _hash(base_raw), _hash(plan_raw), _hash(output_raw)
    if (manifest['source_sha256'] != source_hash or manifest['plan_sha256'] != plan_hash
            or manifest['output'] != {'file': 'edited.xml', 'sha256': output_hash}):
        raise ValueError('structural bundle source/plan/output checksum mismatch')
    caller = manifest['caller_request_id']
    if not isinstance(caller, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', caller):
        raise ValueError('invalid caller request ID')
    bound_request = ('boundary-' if kind == 'boundary' else 'empty-') + _hash(json.dumps([caller, source_hash, plan_hash]).encode('utf-8'))
    canonical_hash = chain[0][0]['source']['sha256']
    if manifest['canonical_registry_source_sha256'] != canonical_hash:
        raise ValueError('bundle canonical registry source differs from supplied live registry')
    baseline = _membership(root, chain)
    _membership(output, chain)
    snapshot = _receipt(manifest['allocation_receipt'], chain, counts, bound_request)
    namespace = 'sentence' if kind == 'boundary' else 'token'
    allocation = snapshot['allocations'][namespace]
    new_ids = list(range(allocation['first'], allocation['last'] + 1))
    if baseline[namespace].intersection(new_ids):
        raise ValueError('structural proposal reuses current IDs in its namespace')
    if kind == 'boundary':
        changed = sorted({sentence.get('id') for operation in prepared for sentence in operation['sentences']})
        workload = sum(len(sentence.findall('token')) for sentence in root.findall('.//sentence') if sentence.get('id') in changed)
        retired = [int(identifier) for identifier in changed]
        ancestry = BOUNDARY._apply(prepared, allocation['first'])
        if (manifest['ancestry'] != ancestry or manifest['acceptance_status'] != 'pending integrator acceptance'
                or manifest['retirement_scope'] != 'this output manifest only; no global retirement ledger'):
            raise ValueError('boundary ancestry/status differs from explicit reconstruction')
    else:
        changed = sorted({node['sentence_id'] for node in labels.values()})
        workload = sum(len(sentence.findall('token')) for sentence in root.findall('.//sentence') if sentence.get('id') in changed) + len(labels)
        retired = []
        applied = EMPTY.apply_plan(root, plan, allocation['first'])
        if (any(manifest[key] != value for key, value in applied.items())
                or manifest['acceptance_status'] != 'proposal pending domain policy and integrator acceptance'
                or manifest['annotation_status_meaning'] != 'complete validated graph; no human review or quality tier inferred'):
            raise ValueError('empty-node lineage/primary edits/status differ from explicit reconstruction')
    expected = io.BytesIO()
    ET.ElementTree(root).write(expected, encoding='utf-8', xml_declaration=True)
    if expected.getvalue() != output_raw:
        raise ValueError('undeclared XML edit or native serialization mismatch; exact reconstructed candidate differs')
    witness = {'structural_verification_version': 1, 'structural_proposal_verified': False, 'namespace_reconstruction_valid': True,
               'graph_validation': 'not performed by pure byte reconstruction',
               'certification': False, 'acceptance_status': 'unaccepted diagnostic witness', 'kind': kind,
               'source_sha256': source_hash, 'output_sha256': output_hash, 'plan_sha256': plan_hash,
               'manifest_sha256': _hash(bundle_files['manifest.json']),
               'registry': {'head': head,
                            'canonical_source_sha256': canonical_hash, 'allocation_sha256': manifest['allocation_receipt']['allocation_sha256']},
               'new_ids': {namespace: new_ids}, 'retired_ids': {'sentence': retired},
               'changed_sentence_ids': changed, 'workload_tokens': workload,
               'limitations': ['Namespace proof is relative to the supplied registry; identical copied registries cannot be distinguished.',
                               'No accepted tier, human/domain approval, global retirement or accepted lineage is established.',
                               'Exact native serialization and explicit version-1 plans only; no registry recovery is performed.']}
    return witness


def verify(xml, expected_source_sha256, bundle, registry):
    if not isinstance(expected_source_sha256, str) or not _HEX.fullmatch(expected_source_sha256):
        raise ValueError('exact lowercase source SHA-256 required')
    inputs = Inputs()
    base_raw = inputs.read(xml)
    if _hash(base_raw) != expected_source_sha256:
        raise ValueError('stale or wrong base source checksum')
    files = read_bundle_files(bundle)
    proof = capture_registry_proof(registry)
    result = reconstruct_bytes(base_raw, files, proof)
    for path in (xml, bundle / 'edited.xml'):
        errors = validate_source(str(path))
        if errors:
            raise ValueError('invalid source/output graph: ' + '; '.join(errors))
    inputs.recheck()
    if read_bundle_files(bundle) != files:
        raise ValueError('bundle changed during graph verification')
    result['structural_proposal_verified'] = True
    result['graph_validation'] = 'source/output file graphs validated'
    result['registry']['supplied_path'] = str(registry.resolve())
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--xml', type=Path, required=True)
    parser.add_argument('--expected-source-sha256', required=True)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--registry', type=Path, required=True)
    parser.add_argument('--out', type=Path, help='NEW diagnostic witness file only')
    args = parser.parse_args(argv)
    temporary = None
    try:
        if args.out and (args.out.exists() or args.out.is_symlink()):
            raise ValueError('witness output already exists')
        result = verify(args.xml, args.expected_source_sha256, args.bundle, args.registry)
        raw = (json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')
        if args.out:
            with tempfile.NamedTemporaryFile(dir=args.out.parent, prefix='.structural-witness-', delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
            os.link(temporary, args.out)
        else:
            print(raw.decode('utf-8'), end='')
    except (ValueError, OSError, ET.ParseError, KeyError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
