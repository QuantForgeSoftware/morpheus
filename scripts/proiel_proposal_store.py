#!/usr/bin/env python3
"""Local, single-integrator annotation proposal queue and immutable version store.

    proiel_proposal_store.py init --xml canonical.xml --store queue --max-pending-tokens 500
    proiel_proposal_store.py enqueue --store queue --xml proposal.xml --expected-version 0 --expected-source-sha256 HEX --changed-sentence-ids 1,2
    proiel_proposal_store.py enqueue-structural --store queue --bundle structural-bundle --registry SAME-live-ids --expected-version 0 --expected-source-sha256 HEX
    proiel_proposal_store.py integrate --store queue --decision review.json --expected-version 0 --expected-source-sha256 HEX
    proiel_proposal_store.py show --store queue
    proiel_proposal_store.py lineage --store queue --expected-version 3 --expected-source-sha256 HEX [--out NEW-report.json]

Lineage reports expose ID joins and hashes only; they do not migrate sidecars or
certify annotation compatibility. Like inspection, report validation can recover
a previously completed commit. Optional output must be new and outside the store.

The token budget is REQUIRED at initialization; no human review capacity is
inferred. Workload counts all tokens in the exact changed sentences. Pending
proposals own their sentence IDs exclusively. Changed identity, surface forms,
citations and whole-source metadata are immutable for identity proposals. Explicit
boundary/empty proposals require archived registered proofs and exact plan
reconstruction. Their genesis must match store version0 and accepted namespace
proofs must extend one branch without retired-ID/allocation reuse. Archival replay
requires no live registry and never allocates IDs. This is store-local lineage,
not a global registry/fork or human qualification certification.

Review decision JSON must explicitly declare decision_version=1, proposal_id,
proposal_sha256, base_version, base_sha256, actor, decision=approve|reject, and
evidence={"note":"..."} or evidence={"path":"...","sha256":"..."} (both
forms may be combined). Evidence paths are relative to the decision file. The
actor and evidence are caller DECLARATIONS, not authenticated human approval or
gold certification. All versions retain bronze tier. No decisions are generated.

Each immutable ZIP bundle atomically pins XML/decision/evidence/provenance.
Store format 3 accepted bundles pin edit-history.json with exact observed
field/edge changes and observer/tool origin; reviewer declarations do not imply
proposal authorship. Older prototypes are rejected without fabricated historical
audits or lineage proofs. Genesis ID inventories/maxima are checked against the
actual version-zero XML, not trusted from its declared checksum alone.
Accepted version bundles are hash-linked; atomic HEAD commits and interrupted
successor recovery prevent duplicate accepted versions. Exact retries are
idempotent. Approvals require the proposal's base still be current. Rejections
may release stale proposals using an explicit CURRENT HEAD guard. Originals are
never overwritten. All cooperating writers must use this SAME local directory
and its Unix flock; local filesystem link/rename semantics are required. Copies
of the store do not coordinate. External edits bypassing locks are unsupported.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import copy
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'python'))
from morpheus_toolkit.proiel import validate_source  # noqa: E402
from morpheus_toolkit.proiel_xml import parse_xml  # noqa: E402
_spec = importlib.util.spec_from_file_location('store_native_contract', Path(__file__).with_name('apply_proiel_xml.py'))
native = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(native)
_audit_spec = importlib.util.spec_from_file_location('store_observed_audit', Path(__file__).with_name('audit_proiel_edits.py'))
observed_audit = importlib.util.module_from_spec(_audit_spec)
_audit_spec.loader.exec_module(observed_audit)
_struct_spec = importlib.util.spec_from_file_location('store_structural_contract', Path(__file__).with_name('verify_proiel_structural.py'))
STRUCTURAL = importlib.util.module_from_spec(_struct_spec)
_struct_spec.loader.exec_module(STRUCTURAL)
STORE_VERSION = 3
TYPE_LINKS = ('proposal_kind', 'structural_plan_sha256', 'structural_manifest_sha256', 'registry_proof_sha256')
TYPE_FILES = {'structural-plan.json', 'structural-manifest.json', 'registry-proof.json'}
AUDIT_ACTOR = 'proiel_proposal_store'
AUDIT_ORIGIN = 'proiel_proposal_store.integrate'
DECLARED_REVIEW_STATUS = 'operator declaration; unauthenticated; no gold certification'
_HEX = re.compile(r'[0-9a-f]{64}\Z')


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _bytes(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def _json(raw):
    def unique(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f'duplicate JSON field: {key}')
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=unique)


def _sync(path):
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _publish(path, raw, replace=False):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.proposal-store-', delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        if replace:
            os.replace(temporary, path)
        else:
            os.link(temporary, path)
        _sync(path.parent)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _archive(files):
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w') as bundle:
        for name, raw in sorted(files.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = 0o600 << 16
            bundle.writestr(info, raw)
    return output.getvalue()


def _read_bundle(path):
    raw = path.read_bytes()
    with zipfile.ZipFile(io.BytesIO(raw)) as bundle:
        names = bundle.namelist()
        if len(set(names)) != len(names) or any('/' in name or name.startswith('.') for name in names):
            raise ValueError('malformed store bundle entries')
        files = {name: bundle.read(name) for name in names}
    return files, _hash(raw)


def _version_path(store, version):
    return store / 'versions' / f'{version:010d}.zip'


def _head(version, bundle_sha256, source_sha256):
    return {'version': version, 'bundle_sha256': bundle_sha256, 'source_sha256': source_sha256}


def _write_head(store, head):
    _publish(store / 'HEAD.json', _bytes(head), replace=True)


@contextmanager
def _lock(store):
    with (store / 'lock').open('r+b') as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _validate_xml(raw, directory):
    root = parse_xml(raw)
    sources = root.findall('source')
    if (root.tag != 'proiel' or root.get('schema-version') != '2.1' or len(sources) != 1
            or not sources[0].get('id') or root.findall('.//source') != sources
            or root.findall('.//div') != sources[0].findall('div') or root.findall('.//sentence') != sources[0].findall('./div/sentence')
            or root.findall('.//token') != sources[0].findall('./div/sentence/token')):
        raise ValueError('store requires one identified native PROIEL 2.1 source')
    clean = copy.deepcopy(root)
    for token in clean.findall('.//token'):
        for child in list(token):
            if child.tag in {ET.Comment, ET.ProcessingInstruction}:
                token.remove(child)
    errors = native._edge_errors(clean)
    with tempfile.NamedTemporaryFile(dir=directory, suffix='.xml') as handle:
        handle.write(raw)
        handle.flush()
        errors += validate_source(handle.name)
    if errors:
        raise ValueError('invalid XML/graph: ' + '; '.join(errors))
    return root


def initialize(xml, store, max_pending_tokens):
    if type(max_pending_tokens) is not int or max_pending_tokens < 0:
        raise ValueError('explicit max pending token budget must be a nonnegative integer')
    raw = xml.read_bytes()
    _validate_xml(raw, store.parent if store.parent.is_dir() else xml.parent)
    if xml.read_bytes() != raw:
        raise ValueError('source changed during initialization')
    config = {'store_version': STORE_VERSION, 'max_pending_tokens': max_pending_tokens}
    provenance = {'version': 0, 'parent_bundle_sha256': None, 'source_sha256': _hash(raw),
                  'config_sha256': _hash(_bytes(config)), 'store_genesis_source_sha256': _hash(raw), 'quality_tier': 'bronze', 'review_status': 'unreviewed'}
    bundle = _archive({'source.xml': raw, 'provenance.json': _bytes(provenance)})
    store.parent.mkdir(parents=True, exist_ok=True)
    store.mkdir()
    handle = None
    try:
        handle = (store / 'lock').open('x+b')
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        for name in ('versions', 'proposals', 'rejections'):
            (store / name).mkdir()
        _publish(store / 'config.json', _bytes(config))
        _publish(_version_path(store, 0), bundle)
        head = _head(0, _hash(bundle), _hash(raw))
        _write_head(store, head)
    except BaseException:
        shutil.rmtree(store)
        raise
    finally:
        if handle is not None:
            handle.close()
    return head


def _load_version(store, version, parent, config_hash):
    files, digest = _read_bundle(_version_path(store, version))
    if not {'source.xml', 'provenance.json'} <= files.keys():
        raise ValueError('version bundle missing XML/provenance')
    record = _json(files['provenance.json'])
    if not isinstance(record, dict):
        raise ValueError('version provenance must be an object')
    if (record.get('version') != version or type(record.get('version')) is not int
            or record.get('source_sha256') != _hash(files['source.xml'])
            or record.get('config_sha256') != config_hash or record.get('quality_tier') != 'bronze'
            or record.get('parent_bundle_sha256') != (parent['head']['bundle_sha256'] if parent else None)
            or record.get('store_genesis_source_sha256') != (parent['record']['store_genesis_source_sha256'] if parent else record.get('source_sha256'))):
        raise ValueError('version provenance/hash chain mismatch')
    if version == 0:
        if (set(files) != {'source.xml', 'provenance.json'} or record.get('review_status') != 'unreviewed'
                or set(record) != {'version', 'parent_bundle_sha256', 'source_sha256', 'config_sha256',
                                   'store_genesis_source_sha256', 'quality_tier', 'review_status'}):
            raise ValueError('invalid initial version')
        _validate_xml(files['source.xml'], store)
    else:
        _check_committed_decision(files, record)
        if (record['decision'] != 'approve' or record['integration_guard'] != parent['head']
                or record['base_version'] != parent['head']['version']
                or record['base_sha256'] != parent['head']['source_sha256']
                or record['proposal_sha256'] != record['source_sha256']):
            raise ValueError('accepted decision does not match parent/source')
        _verify_history(files, record, parent['files']['source.xml'])
        if record.get('proposal_kind') == 'identity':
            _check_type_links(files, record)
            _, count = _compare(parent['files']['source.xml'], files['source.xml'], record['changed_sentence_ids'], store)
            if count != record['workload_tokens']:
                raise ValueError('accepted identity workload mismatch')
        else:
            _verify_typed(files, record, parent['files']['source.xml'], store, parent['genesis_bytes'])
    return {'head': _head(version, digest, record['source_sha256']), 'record': record, 'files': files,
            'genesis_bytes': parent['genesis_bytes'] if parent else files['source.xml']}


def _state(store, *, include_audit=False):
    config_raw = (store / 'config.json').read_bytes()
    config = _json(config_raw)
    if (not isinstance(config, dict) or set(config) != {'store_version', 'max_pending_tokens'} or type(config['store_version']) is not int or config['store_version'] != STORE_VERSION
            or type(config['max_pending_tokens']) is not int or config['max_pending_tokens'] < 0):
        raise ValueError('invalid/unsupported store configuration; format 3 requires archived typed lineage and observed edit history; older formats are never silently upgraded')
    head = _json((store / 'HEAD.json').read_bytes())
    if (not isinstance(head, dict) or set(head) != {'version', 'bundle_sha256', 'source_sha256'}
            or type(head['version']) is not int or head['version'] < 0):
        raise ValueError('invalid store HEAD')
    versions = []
    for version in range(head['version'] + 1):
        versions.append(_load_version(store, version, versions[-1] if versions else None, _hash(config_raw)))
    if versions[-1]['head'] != head:
        raise ValueError('store HEAD checksum mismatch')
    while _version_path(store, len(versions)).exists():
        successor = _load_version(store, len(versions), versions[-1], _hash(config_raw))
        versions.append(successor)
    if {p.name for p in (store / 'versions').glob('*.zip')} != {_version_path(store, n).name for n in range(len(versions))}:
        raise ValueError('version history has gaps/unexpected entries')
    # Audit the ENTIRE candidate history before advancing a recovered HEAD.
    # A complete ZIP alone cannot commit a dangling proposal/evidence chain.
    audit = _pending(store, versions)
    if sum(proposal['workload_tokens'] for proposal in audit[0]) > config['max_pending_tokens']:
        raise ValueError('audited pending token budget exceeded')
    if versions[-1]['head'] != head:
        _write_head(store, versions[-1]['head'])
    # Reuse only within the caller's same held flock; never persist/cache this
    # result across transactions or reuse it after publishing a new candidate.
    if include_audit:
        return config, versions, audit
    return config, versions


def _proposal_id(manifest):
    keys = ('base_version', 'base_sha256', 'proposal_sha256', 'changed_sentence_ids', 'workload_tokens') + TYPE_LINKS
    return _hash(_bytes({key: manifest[key] for key in keys}))


def _check_type_links(files, manifest):
    kind = manifest.get('proposal_kind')
    if not isinstance(kind, str) or kind not in {'identity', 'boundary', 'empty'}:
        raise ValueError('unknown proposal kind')
    if kind == 'identity':
        if any(manifest.get(key) is not None for key in TYPE_LINKS[1:]) or TYPE_FILES.intersection(files):
            raise ValueError('identity proposal cannot carry typed proof fields')
    else:
        for name, key in [('structural-plan.json', 'structural_plan_sha256'),
                          ('structural-manifest.json', 'structural_manifest_sha256'), ('registry-proof.json', 'registry_proof_sha256')]:
            if name not in files or manifest.get(key) != _hash(files[name]):
                raise ValueError('typed structural artifact/hash missing or mismatched')


def _proposal_payload(store, proposal_id):
    if not isinstance(proposal_id, str) or not _HEX.fullmatch(proposal_id):
        raise ValueError('invalid proposal ID')
    files, _ = _read_bundle(store / 'proposals' / f'{proposal_id}.zip')
    if not {'proposal.xml', 'manifest.json'} <= files.keys():
        raise ValueError('invalid proposal bundle files')
    manifest = _json(files['manifest.json'])
    fields = {'proposal_id', 'base_version', 'base_sha256', 'proposal_sha256', 'changed_sentence_ids', 'workload_tokens'} | set(TYPE_LINKS)
    if (not isinstance(manifest, dict) or set(manifest) != fields or manifest['proposal_id'] != proposal_id
            or _proposal_id(manifest) != proposal_id or _hash(files['proposal.xml']) != manifest['proposal_sha256']):
        raise ValueError('proposal bundle checksum mismatch')
    _check_type_links(files, manifest)
    if set(files) != ({'proposal.xml', 'manifest.json'} | (TYPE_FILES if manifest['proposal_kind'] != 'identity' else set())):
        raise ValueError('invalid proposal bundle files')
    if (type(manifest['base_version']) is not int or manifest['base_version'] < 0
            or type(manifest['workload_tokens']) is not int or manifest['workload_tokens'] <= 0
            or not isinstance(manifest['changed_sentence_ids'], list) or not manifest['changed_sentence_ids']
            or any(not isinstance(sid, str) for sid in manifest['changed_sentence_ids'])
            or manifest['changed_sentence_ids'] != sorted(set(manifest['changed_sentence_ids']))
            or any(not isinstance(manifest[key], str) or not _HEX.fullmatch(manifest[key])
                   for key in ('base_sha256', 'proposal_sha256'))):
        raise ValueError('malformed proposal workload/base/scope')
    return manifest, files


def _proposal(store, proposal_id):
    manifest, files = _proposal_payload(store, proposal_id)
    return manifest, files['proposal.xml']


def _verify_typed(files, manifest, base_raw, directory, genesis):
    _check_type_links(files, manifest)
    raw = files.get('proposal.xml', files.get('source.xml'))
    _validate_xml(base_raw, directory)
    _validate_xml(raw, directory)
    witness = STRUCTURAL.reconstruct_bytes(base_raw, {'edited.xml': raw, 'plan.json': files['structural-plan.json'],
        'manifest.json': files['structural-manifest.json']}, files['registry-proof.json'])
    if (witness['kind'] != manifest['proposal_kind'] or witness['changed_sentence_ids'] != manifest['changed_sentence_ids']
            or witness['workload_tokens'] != manifest['workload_tokens']
            or witness['registry']['canonical_source_sha256'] != _hash(genesis)):
        raise ValueError('typed source genesis/kind/scope/workload differs from pinned store lineage')
    _, chain = STRUCTURAL.decode_registry_proof(files['registry-proof.json'])
    claimed = chain[0][0]['source']
    canonical = parse_xml(genesis)
    if (claimed['source_id'] != canonical.find('source').get('id')
            or any(claimed['ids'][kind] != sorted(int(node.get('id')) for node in canonical.findall(f'.//{kind}'))
                   for kind in ('div', 'sentence', 'token'))):
        raise ValueError('registry genesis identity inventories differ from pinned store version zero')
    return witness


def _lineage(versions, extra=None):
    """Audit one store's accepted namespace branch, never global human acceptance."""
    initial = parse_xml(versions[0]['files']['source.xml'])
    used = {kind: {int(node.get('id')) for node in initial.findall(f'.//{kind}')} for kind in ('div', 'sentence', 'token')}
    retired, receipts, prefix = set(), set(), []
    entries = [(version['record'], version['files'], versions[index - 1]['files']['source.xml'])
               for index, version in enumerate(versions) if index]
    if extra is not None:
        entries.append(extra)
    for record, files, before in entries:
        if record['proposal_kind'] == 'identity':
            after = files.get('source.xml', files.get('proposal.xml'))
        else:
            _, chain = STRUCTURAL.decode_registry_proof(files['registry-proof.json'])
            digests = [digest for _, digest in chain]
            if len(digests) < len(prefix) or digests[:len(prefix)] != prefix:
                raise ValueError('typed registry proof forks or truncates previously accepted namespace history')
            witness = STRUCTURAL.reconstruct_bytes(before, {'edited.xml': files.get('source.xml', files.get('proposal.xml')),
                'plan.json': files['structural-plan.json'], 'manifest.json': files['structural-manifest.json']}, files['registry-proof.json'])
            receipt = witness['registry']['allocation_sha256']
            if receipt in receipts:
                raise ValueError('typed allocation receipt already consumed by accepted lineage')
            for kind, ids in witness['new_ids'].items():
                if used[kind].intersection(ids):
                    raise ValueError('typed IDs reuse existing or retired identities in accepted namespace lineage')
                used[kind].update(ids)
            old = set(witness['retired_ids']['sentence'])
            if retired.intersection(old):
                raise ValueError('typed boundary retires an already retired sentence ID')
            retired.update(old)
            receipts.add(receipt)
            prefix = digests
            after = files.get('source.xml', files.get('proposal.xml'))
        if retired.intersection(int(s.get('id')) for s in parse_xml(after).findall('.//sentence')):
            raise ValueError('accepted source contains a retired sentence identity')
    return {'retired_sentence_ids': sorted(retired), 'consumed_receipts': sorted(receipts), 'registry_prefix': prefix}


def _check_committed_decision(files, record):
    if not isinstance(record, dict):
        raise ValueError('committed provenance must be an object')
    fields = {'proposal_id', 'proposal_sha256', 'base_version', 'base_sha256', 'actor', 'decision',
              'decision_sha256', 'evidence_sha256', 'integration_guard', 'changed_sentence_ids',
              'workload_tokens', 'quality_tier', 'review_status'} | set(TYPE_LINKS)
    if record.get('decision') == 'approve':
        fields |= {'version', 'parent_bundle_sha256', 'source_sha256', 'config_sha256',
                   'store_genesis_source_sha256', 'edit_history_sha256'}
    if set(record) != fields or record.get('review_status') != DECLARED_REVIEW_STATUS:
        raise ValueError('committed provenance fields/status cannot imply undeclared certification')
    if record.get('quality_tier') != 'bronze':
        raise ValueError('store decision cannot certify a higher quality tier')
    expected_files = {'source.xml', 'provenance.json', 'decision.json', 'edit-history.json'} if record.get('decision') == 'approve' else {'provenance.json', 'decision.json'}
    if record.get('decision') == 'approve' and record.get('proposal_kind') != 'identity':
        expected_files |= TYPE_FILES
    if record.get('evidence_sha256') is not None:
        expected_files.add('evidence.bin')
    if set(files) != expected_files or record.get('decision_sha256') != _hash(files['decision.json']):
        raise ValueError('committed decision files/hash mismatch')
    decision = _json(files['decision.json'])
    _decision_fields(decision)
    for key in ('proposal_id', 'proposal_sha256', 'base_version', 'base_sha256', 'actor', 'decision'):
        if record.get(key) != decision[key]:
            raise ValueError('decision/provenance mismatch')
    expected_evidence = decision['evidence'].get('sha256')
    if record.get('evidence_sha256') != expected_evidence or (expected_evidence and _hash(files['evidence.bin']) != expected_evidence):
        raise ValueError('committed evidence checksum mismatch')



def _history(before, after, proposal_id):
    return observed_audit.audit_bytes(before, after, actor=AUDIT_ACTOR, origin='tool',
                                      proposal_id=proposal_id, integration_origin=AUDIT_ORIGIN)


def _verify_history(files, record, before):
    """Replay exact permitted observed changes; reviewer never becomes author."""
    raw = files.get('edit-history.json')
    if raw is None or record.get('edit_history_sha256') != _hash(raw):
        raise ValueError('accepted edit history missing or checksum mismatch')
    history = _json(raw)
    if not isinstance(history, dict):
        raise ValueError('accepted edit history must be an audit object')
    if (history.get('before_sha256') != _hash(before)
            or history.get('after_sha256') != record['source_sha256']
            or history.get('proposal_id') != record['proposal_id']
            or history.get('declared_actor') != AUDIT_ACTOR or history.get('declared_origin') != 'tool'
            or history.get('integration_origin') != AUDIT_ORIGIN
            or history.get('actor_role') != 'declared observer'
            or history.get('authorship_inferred') is not False or history.get('human_certification') is not False
            or history != _history(before, files['source.xml'], record['proposal_id'])):
        raise ValueError('accepted edit history does not match source/proposal/observer or exact observed changes')

def _outcomes(store, versions):
    outcomes = {}
    for entry in versions[1:]:
        record = entry['record']
        identifier = record['proposal_id']
        if identifier in outcomes:
            raise ValueError('proposal accepted more than once')
        outcomes[identifier] = record
    for path in sorted((store / 'rejections').glob('*.zip')):
        files, _ = _read_bundle(path)
        record = _json(files.get('provenance.json', b'{}'))
        _check_committed_decision(files, record)
        guard = record.get('integration_guard')
        if (not isinstance(guard, dict) or type(guard.get('version')) is not int
                or not 0 <= guard['version'] < len(versions)
                or guard != versions[guard['version']]['head']
                or guard['version'] < record['base_version']):
            raise ValueError('rejection HEAD guard does not match accepted history')
        if record['decision'] != 'reject' or path.stem != record['proposal_id'] or path.stem in outcomes:
            raise ValueError('duplicate/invalid rejection outcome')
        outcomes[path.stem] = record
    return outcomes


def _pending(store, versions):
    _lineage(versions)
    outcomes = _outcomes(store, versions)
    pending = []
    seen = set()
    owned = set()
    for path in sorted((store / 'proposals').glob('*.zip')):
        manifest, payload = _proposal_payload(store, path.stem)
        seen.add(path.stem)
        base = manifest['base_version']
        if type(base) is not int or not 0 <= base < len(versions) or manifest['base_sha256'] != versions[base]['head']['source_sha256']:
            raise ValueError('proposal refers to unknown base version')
        outcome = outcomes.get(path.stem)
        if outcome is not None:
            for key in manifest:
                if outcome.get(key) != manifest[key]:
                    raise ValueError('committed decision differs from immutable proposal manifest')
        # _proposal_payload freshly hashed every actual payload member. Only an
        # APPROVED exact match is the same bytes already checked by _load_version
        # and global _lineage in this held-lock audit. Rejections have no accepted
        # source/proof validation to reuse; they retain full historical replay.
        approved_match = outcome is not None and outcome['decision'] == 'approve'
        if manifest['proposal_kind'] != 'identity' and not approved_match:
            _verify_typed(payload, manifest, versions[base]['files']['source.xml'], store, versions[0]['files']['source.xml'])
            _lineage(versions[:base + 1], (manifest, payload, versions[base]['files']['source.xml']))
        elif manifest['proposal_kind'] == 'identity' and outcome is None:
            # Pending ownership and WIP must reflect actual historical-base
            # changes, even if an archive's shallow hashes were resealed.
            _, actual_workload = _compare(versions[base]['files']['source.xml'], payload['proposal.xml'],
                                          manifest['changed_sentence_ids'], store)
            if actual_workload != manifest['workload_tokens']:
                raise ValueError('pending identity proposal scope/workload mismatch')
        if outcome is None:
            if owned.intersection(manifest['changed_sentence_ids']):
                raise ValueError('pending proposal sentence ownership overlaps')
            owned.update(manifest['changed_sentence_ids'])
            pending.append(manifest)
    if set(outcomes) - seen:
        raise ValueError('committed decision refers to a missing immutable proposal')
    return pending, outcomes


def _guard(head, expected_version, expected_sha256):
    if type(expected_version) is not int or not isinstance(expected_sha256, str) or not _HEX.fullmatch(expected_sha256):
        raise ValueError('explicit version and source SHA-256 HEAD guard required')
    if head['version'] != expected_version or head['source_sha256'] != expected_sha256:
        raise ValueError('stale expected store HEAD')


def _compare(base_raw, proposal_raw, declared, directory):
    if (not isinstance(declared, list) or not declared or any(not isinstance(s, str) for s in declared)
            or len(set(declared)) != len(declared)):
        raise ValueError('changed sentence IDs must be explicit, nonempty, and unique')
    original = parse_xml(base_raw)
    edited = _validate_xml(proposal_raw, directory)
    if native._fixed_metadata(original) != native._fixed_metadata(edited):
        raise ValueError('unsupported identity/surface/boundary/new-node/whole-source metadata change')
    changed = []
    workload = 0
    for before, after in zip(original.findall('.//sentence'), edited.findall('.//sentence')):
        if native._signature(before) != native._signature(after):
            changed.append(before.get('id'))
            workload += len(before.findall('token'))
    if not changed or set(changed) != set(declared):
        raise ValueError('declared changed sentence IDs do not exactly match annotation changes')
    return sorted(changed), workload


def enqueue(store, xml, expected_version, expected_sha256, changed_sentence_ids):
    if (not isinstance(changed_sentence_ids, list) or not changed_sentence_ids
            or any(not isinstance(value, str) for value in changed_sentence_ids)
            or len(set(changed_sentence_ids)) != len(changed_sentence_ids)):
        raise ValueError('changed sentence IDs must be explicit, nonempty, and unique')
    raw = xml.read_bytes()
    with _lock(store):
        config, versions = _state(store)
        head = versions[-1]['head']
        # Existing immutable proposal retries may outlive their original HEAD.
        for path in (store / 'proposals').glob('*.zip'):
            old, old_raw = _proposal(store, path.stem)
            if (old['proposal_kind'] == 'identity' and old_raw == raw and old['base_version'] == expected_version and old['base_sha256'] == expected_sha256
                    and set(old['changed_sentence_ids']) == set(changed_sentence_ids) and len(changed_sentence_ids) == len(old['changed_sentence_ids'])):
                return old
        _guard(head, expected_version, expected_sha256)
        changed, workload = _compare(versions[-1]['files']['source.xml'], raw, changed_sentence_ids, store)
        pending, _ = _pending(store, versions)
        owned = {sid for item in pending for sid in item['changed_sentence_ids']}
        if owned.intersection(changed):
            raise ValueError('changed sentences already owned by pending proposals')
        if sum(item['workload_tokens'] for item in pending) + workload > config['max_pending_tokens']:
            raise ValueError('explicit pending token budget exceeded')
        manifest = {'base_version': expected_version, 'base_sha256': expected_sha256,
                    'proposal_sha256': _hash(raw), 'changed_sentence_ids': changed, 'workload_tokens': workload,
                    'proposal_kind': 'identity', 'structural_plan_sha256': None, 'structural_manifest_sha256': None, 'registry_proof_sha256': None}
        manifest['proposal_id'] = _proposal_id(manifest)
        if xml.read_bytes() != raw:
            raise ValueError('proposal changed while validating')
        _publish(store / 'proposals' / f"{manifest['proposal_id']}.zip",
                 _archive({'proposal.xml': raw, 'manifest.json': _bytes(manifest)}))
        return manifest



def enqueue_structural(store, bundle, registry, expected_version, expected_sha256):
    """Archive a typed proposal and verified namespace proof, without allocation."""
    files = STRUCTURAL.read_bundle_files(bundle)
    with _lock(store):
        config, versions = _state(store)
        head = versions[-1]['head']
        for path in (store / 'proposals').glob('*.zip'):
            old, previous = _proposal_payload(store, path.stem)
            if (old['proposal_kind'] != 'identity' and old['base_version'] == expected_version
                    and old['base_sha256'] == expected_sha256 and previous['proposal.xml'] == files['edited.xml']
                    and previous['structural-plan.json'] == files['plan.json']
                    and previous['structural-manifest.json'] == files['manifest.json']):
                return old
        _guard(head, expected_version, expected_sha256)
        proof = STRUCTURAL.capture_registry_proof(registry)
        witness = STRUCTURAL.reconstruct_bytes(versions[-1]['files']['source.xml'], files, proof)
        payload = {'proposal.xml': files['edited.xml'], 'structural-plan.json': files['plan.json'],
                   'structural-manifest.json': files['manifest.json'], 'registry-proof.json': proof}
        manifest = {'base_version': expected_version, 'base_sha256': expected_sha256,
                    'proposal_sha256': _hash(files['edited.xml']), 'changed_sentence_ids': witness['changed_sentence_ids'],
                    'workload_tokens': witness['workload_tokens'], 'proposal_kind': witness['kind'],
                    'structural_plan_sha256': _hash(files['plan.json']),
                    'structural_manifest_sha256': _hash(files['manifest.json']), 'registry_proof_sha256': _hash(proof)}
        manifest['proposal_id'] = _proposal_id(manifest)
        _verify_typed(payload, manifest, versions[-1]['files']['source.xml'], store, versions[0]['files']['source.xml'])
        _lineage(versions, (manifest, payload, versions[-1]['files']['source.xml']))
        pending, _ = _pending(store, versions)
        owned = {sid for proposal in pending for sid in proposal['changed_sentence_ids']}
        if owned.intersection(manifest['changed_sentence_ids']):
            raise ValueError('changed sentences already owned by pending proposals')
        if sum(proposal['workload_tokens'] for proposal in pending) + manifest['workload_tokens'] > config['max_pending_tokens']:
            raise ValueError('explicit pending token budget exceeded')
        if STRUCTURAL.read_bundle_files(bundle) != files:
            raise ValueError('structural bundle changed while enqueueing')
        payload['manifest.json'] = _bytes(manifest)
        _publish(store / 'proposals' / f"{manifest['proposal_id']}.zip", _archive(payload))
        return manifest

def _decision_fields(decision):
    required = {'decision_version', 'proposal_id', 'proposal_sha256', 'base_version', 'base_sha256', 'actor', 'decision', 'evidence'}
    if (not isinstance(decision, dict) or set(decision) != required or type(decision['decision_version']) is not int
            or decision['decision_version'] != 1 or type(decision['base_version']) is not int or decision['base_version'] < 0
            or not isinstance(decision['actor'], str) or not decision['actor'].strip()
            or not isinstance(decision['decision'], str) or decision['decision'] not in {'approve', 'reject'}):
        raise ValueError('malformed explicit review decision')
    for key in ('proposal_id', 'proposal_sha256', 'base_sha256'):
        if not isinstance(decision[key], str) or not _HEX.fullmatch(decision[key]):
            raise ValueError('decision must pin exact proposal/base checksums')
    evidence = decision['evidence']
    if not isinstance(evidence, dict) or set(evidence) - {'note', 'path', 'sha256'}:
        raise ValueError('malformed review evidence declaration')
    note = evidence.get('note')
    if 'note' in evidence and (not isinstance(note, str) or not note.strip()):
        raise ValueError('evidence note must be nonempty')
    if ('path' in evidence) != ('sha256' in evidence):
        raise ValueError('evidence file requires path and expected checksum')
    if 'path' in evidence and (not isinstance(evidence['path'], str) or not evidence['path']
                               or not isinstance(evidence['sha256'], str) or not _HEX.fullmatch(evidence['sha256'])):
        raise ValueError('invalid evidence path/checksum')
    if not note and 'path' not in evidence:
        raise ValueError('explicit review evidence note or pinned file is required')


def integrate(store, decision_path, expected_version, expected_sha256):
    raw_decision = decision_path.read_bytes()
    decision = _json(raw_decision)
    _decision_fields(decision)
    with _lock(store):
        config, versions = _state(store)
        head = versions[-1]['head']
        proposal, proposal_files = _proposal_payload(store, decision['proposal_id'])
        proposal_raw = proposal_files['proposal.xml']
        for key in ('proposal_id', 'proposal_sha256', 'base_version', 'base_sha256'):
            if decision[key] != proposal[key]:
                raise ValueError('decision does not match exact proposal/base version')
        _, outcomes = _pending(store, versions)
        if decision['proposal_id'] in outcomes:
            previous = outcomes[decision['proposal_id']]
            if (previous['decision_sha256'] != _hash(raw_decision)
                    or previous['integration_guard']['version'] != expected_version
                    or previous['integration_guard']['source_sha256'] != expected_sha256):
                raise ValueError('proposal already decided with a different decision or HEAD guard')
            return previous
        _guard(head, expected_version, expected_sha256)
        evidence_raw = None
        if 'path' in decision['evidence']:
            evidence_path = Path(decision['evidence']['path'])
            if not evidence_path.is_absolute():
                evidence_path = decision_path.parent / evidence_path
            evidence_raw = evidence_path.read_bytes()
            if _hash(evidence_raw) != decision['evidence']['sha256']:
                raise ValueError('review evidence checksum mismatch')
        if decision['decision'] == 'approve':
            if proposal['base_version'] != head['version'] or proposal['base_sha256'] != head['source_sha256']:
                raise ValueError('proposal base is stale; rebase and re-enqueue before approval')
            if proposal['proposal_kind'] == 'identity':
                _, actual_workload = _compare(versions[-1]['files']['source.xml'], proposal_raw, proposal['changed_sentence_ids'], store)
                if actual_workload != proposal['workload_tokens']:
                    raise ValueError('identity proposal workload mismatch before publication')
            else:
                _verify_typed(proposal_files, proposal, versions[-1]['files']['source.xml'], store, versions[0]['files']['source.xml'])
                _lineage(versions, (proposal, proposal_files, versions[-1]['files']['source.xml']))
        record = {key: decision[key] for key in ('proposal_id', 'proposal_sha256', 'base_version', 'base_sha256', 'actor', 'decision')}
        record.update({'decision_sha256': _hash(raw_decision), 'evidence_sha256': _hash(evidence_raw) if evidence_raw is not None else None,
                       'integration_guard': head, 'changed_sentence_ids': proposal['changed_sentence_ids'],
                       'workload_tokens': proposal['workload_tokens'], 'quality_tier': 'bronze', 'review_status': DECLARED_REVIEW_STATUS})
        record.update({key: proposal[key] for key in TYPE_LINKS})
        files = {'decision.json': raw_decision}
        if evidence_raw is not None:
            files['evidence.bin'] = evidence_raw
        if decision_path.read_bytes() != raw_decision or (evidence_raw is not None and evidence_path.read_bytes() != evidence_raw):
            raise ValueError('decision/evidence changed during integration')
        if decision['decision'] == 'reject':
            files['provenance.json'] = _bytes(record)
            _publish(store / 'rejections' / f"{decision['proposal_id']}.zip", _archive(files))
        else:
            version = head['version'] + 1
            record.update({'version': version, 'parent_bundle_sha256': head['bundle_sha256'],
                           'source_sha256': proposal['proposal_sha256'], 'config_sha256': _hash((store / 'config.json').read_bytes()),
                           'store_genesis_source_sha256': versions[0]['head']['source_sha256']})
            history_raw = _bytes(_history(versions[-1]['files']['source.xml'], proposal_raw, proposal['proposal_id']))
            record['edit_history_sha256'] = _hash(history_raw)
            if proposal['proposal_kind'] != 'identity':
                files.update({name: proposal_files[name] for name in TYPE_FILES})
            files.update({'source.xml': proposal_raw, 'edit-history.json': history_raw, 'provenance.json': _bytes(record)})
            _verify_history(files, record, versions[-1]['files']['source.xml'])
            bundle = _archive(files)
            _publish(_version_path(store, version), bundle)
            candidate = _load_version(store, version, versions[-1], _hash((store / 'config.json').read_bytes()))
            _pending(store, versions + [candidate])
            _write_head(store, candidate['head'])
        return record


def inspect(store):
    with _lock(store):
        config, versions, (pending, outcomes) = _state(store, include_audit=True)
        return {'head': versions[-1]['head'], 'accepted_bundle': str(_version_path(store, versions[-1]['head']['version'])),
                'pending': pending, 'pending_tokens': sum(p['workload_tokens'] for p in pending),
                'max_pending_tokens': config['max_pending_tokens'], 'decided_proposals': len(outcomes), 'quality_tier': 'bronze'}


def _require_external_output(store, output):
    try:
        root, target = store.resolve(), output.resolve()
    except (OSError, RuntimeError) as exc:
        raise ValueError('cannot resolve store/export destination safely') from exc
    if target.is_relative_to(root):
        raise ValueError('export output must be outside the store directory')
    # resolve() may retain case spelling on case-insensitive filesystems.
    # Physical directory aliases (including case/mount aliases) need identity
    # checks on existing ancestors, even when lexical containment is false.
    for ancestor in (target, *target.parents):
        try:
            same_directory = ancestor.samefile(root)
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise ValueError('cannot establish external export destination') from exc
        if same_directory:
            raise ValueError('export output must be outside the store directory')


def export_snapshot(store, output, expected_version, expected_sha256):
    """Materialize a NEW working source outside the store under a HEAD guard."""
    # Reject aliases into managed namespaces before recovery or parent creation.
    _require_external_output(store, output)
    with _lock(store):
        _, versions = _state(store)
        current = versions[-1]
        _guard(current['head'], expected_version, expected_sha256)
        raw = current['files']['source.xml']
        if _hash(raw) != expected_sha256:
            raise ValueError('accepted source snapshot hash mismatch')
        _require_external_output(store, output)
        output.parent.mkdir(parents=True, exist_ok=True)
        _require_external_output(store, output)
        _publish(output, raw)  # Exclusive publication outside managed store paths.
        return {**current['head'], 'output': str(output), 'quality_tier': 'bronze',
                'certification': False}



def _sentence_memberships(raw):
    root = parse_xml(raw)
    memberships = {}
    for sentence in root.findall('.//sentence'):
        tokens = sentence.findall('token')
        memberships[sentence.get('id')] = {
            'sentence_id': sentence.get('id'), 'token_ids': [t.get('id') for t in tokens],
            'surface_token_ids': [t.get('id') for t in tokens if t.get('form') is not None],
            'empty_token_ids': [t.get('id') for t in tokens if t.get('form') is None]}
    return root.find('source').get('id'), memberships



def _membership_owners(memberships, sentence_ids):
    owners = {}
    for sid in sentence_ids:
        surfaces = set(memberships[sid]['surface_token_ids'])
        for tid in memberships[sid]['token_ids']:
            owners[tid] = (sid, 'surface' if tid in surfaces else 'empty')
    return owners

def lineage_report(store, expected_version, expected_sha256, output=None):
    """Guarded ID-only join witness; no sidecar migration or quality approval.

    Like inspect, full _state validation may recover a previously completed
    commit before checking the endpoint guard. This is not strictly read-only.
    """
    if output is not None:
        _require_external_output(store, output)
        if output.exists() or output.is_symlink():
            raise FileExistsError('lineage report output already exists')
    with _lock(store):
        _, versions = _state(store)
        endpoint = versions[-1]['head']
        _guard(endpoint, expected_version, expected_sha256)
        source_id, before = _sentence_memberships(versions[0]['files']['source.xml'])
        history, steps = [], []
        for index, version in enumerate(versions):
            record, files = version['record'], version['files']
            kind = record.get('proposal_kind', 'baseline')
            history.append({'version': index, 'kind': kind, 'bundle_sha256': version['head']['bundle_sha256'],
                'source_sha256': version['head']['source_sha256'], 'parent_bundle_sha256': record['parent_bundle_sha256'],
                'proposal_id': record.get('proposal_id'), 'changed_sentence_ids': record.get('changed_sentence_ids', []),
                'edit_history_sha256': record.get('edit_history_sha256'), 'decision_sha256': record.get('decision_sha256'),
                'structural_manifest_sha256': record.get('structural_manifest_sha256'),
                'structural_plan_sha256': record.get('structural_plan_sha256'),
                'registry_proof_sha256': record.get('registry_proof_sha256'),
                'membership_unchanged': None if kind == 'baseline' else kind == 'identity', 'annotation_compatibility_certified': False})
            if kind not in {'boundary', 'empty'}:
                continue  # Validated identity transitions preserve every membership.
            _, after = _sentence_memberships(files['source.xml'])
            old_ids = [sid for sid, row in before.items() if sid not in after or after[sid] != row]
            new_ids = [sid for sid, row in after.items() if sid not in before or before[sid] != row]
            old_tokens = _membership_owners(before, old_ids)
            new_tokens = _membership_owners(after, new_ids)
            # XML order is preserved. These are token-identity intersections,
            # not coarse sentence ancestry or lexical derivation from anchors.
            joins = [{'token_id': tid, 'kind': old_tokens[tid][1], 'old_sentence_id': old_tokens[tid][0],
                      'new_sentence_id': new_tokens[tid][0], 'relationship': 'preserved token identity'}
                     for tid in old_tokens if tid in new_tokens]
            manifest = _json(files['structural-manifest.json'])
            proof = _json(files['registry-proof.json'])
            steps.append({'version': index, 'kind': kind,
                'before_source_sha256': versions[index - 1]['head']['source_sha256'],
                'after_source_sha256': version['head']['source_sha256'],
                'proposal_id': record['proposal_id'], 'allocation_sha256': manifest['allocation_receipt']['allocation_sha256'],
                'registry_proof_sha256': record['registry_proof_sha256'], 'registry_proof_head': proof['head'],
                'structural_manifest_sha256': record['structural_manifest_sha256'],
                'structural_plan_sha256': record['structural_plan_sha256'], 'edit_history_sha256': record['edit_history_sha256'],
                'before_memberships': [before[sid] for sid in old_ids], 'after_memberships': [after[sid] for sid in new_ids],
                'preserved_token_joins': joins,
                'added_sentence_ids': [sid for sid in after if sid not in before],
                'retired_sentence_ids': [sid for sid in before if sid not in after],
                'added_surface_token_ids': [tid for tid in new_tokens if tid not in old_tokens and new_tokens[tid][1] == 'surface'],
                'added_empty_token_ids': [tid for tid in new_tokens if tid not in old_tokens and new_tokens[tid][1] == 'empty'],
                'retired_token_ids': [tid for tid in old_tokens if tid not in new_tokens],
                'before_sentence_count': len(before), 'after_sentence_count': len(after),
                'unchanged_sentence_count': sum(sid in after and after[sid] == row for sid, row in before.items()),
                'scope_is_exact_membership_difference': True,
                'empty_anchor_positions': [{key: node[key] for key in ('token_id', 'sentence_id', 'anchor_token_id', 'position', 'empty-token-sort')}
                                          for node in manifest.get('new_nodes', [])],
                'anchor_meaning': 'position evidence only; no lexical ancestry inferred'})
            before = after
        report = {'lineage_report_version': 1, 'purpose': 'external-sidecar join inspection only', 'source_id': source_id,
                  'genesis': versions[0]['head'], 'endpoint': endpoint, 'accepted_history': history, 'structural_steps': steps,
                  'certification': False, 'external_sidecars_migrated': False, 'quality_tier': 'bronze',
                  'store_inspection_may_recover_completed_commits': True,
                  'limitations': ['Only accepted versions are included; no pending/rejected proposal is promoted.',
                      'Token identity joins do not certify linguistic sidecar values; native annotation edits may invalidate them.',
                      'Operator rebinding/review and global coordination remain required; P2.4 remains open.']}
        if output is not None:
            _require_external_output(store, output)
            output.parent.mkdir(parents=True, exist_ok=True)
            _require_external_output(store, output)
            _publish(output, _bytes(report))
        return report

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    init = commands.add_parser('init')
    init.add_argument('--xml', type=Path, required=True)
    init.add_argument('--max-pending-tokens', type=int, required=True)
    enqueue_command = commands.add_parser('enqueue')
    enqueue_command.add_argument('--xml', type=Path, required=True)
    enqueue_command.add_argument('--changed-sentence-ids', required=True)
    structural_command = commands.add_parser('enqueue-structural', help='archive verified boundary/empty bundle plus immutable registry proof')
    structural_command.add_argument('--bundle', type=Path, required=True)
    structural_command.add_argument('--registry', type=Path, required=True)
    integrate_command = commands.add_parser('integrate')
    integrate_command.add_argument('--decision', type=Path, required=True)
    commands.add_parser('show')
    lineage_command = commands.add_parser('lineage', help='guarded ID-only accepted lineage report; may recover completed commits')
    lineage_command.add_argument('--out', type=Path, help='NEW report outside store; stdout if omitted')
    export_command = commands.add_parser('export', help='materialize current accepted source into a NEW file')
    export_command.add_argument('--out', type=Path, required=True)
    for name, command in commands.choices.items():
        command.add_argument('--store', type=Path, required=True)
        if name in {'enqueue', 'enqueue-structural', 'integrate', 'export', 'lineage'}:
            command.add_argument('--expected-version', type=int, required=True)
            command.add_argument('--expected-source-sha256', required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'init':
            result = initialize(args.xml, args.store, args.max_pending_tokens)
        elif args.command == 'show':
            result = inspect(args.store)
        elif args.command == 'lineage':
            result = lineage_report(args.store, args.expected_version, args.expected_source_sha256, args.out)
        elif args.command == 'export':
            result = export_snapshot(args.store, args.out, args.expected_version, args.expected_source_sha256)
        elif args.command == 'enqueue-structural':
            result = enqueue_structural(args.store, args.bundle, args.registry, args.expected_version, args.expected_source_sha256)
        elif args.command == 'enqueue':
            result = enqueue(args.store, args.xml, args.expected_version, args.expected_source_sha256, args.changed_sentence_ids.split(','))
        else:
            result = integrate(args.store, args.decision, args.expected_version, args.expected_source_sha256)
    except (ValueError, OSError, ET.ParseError, zipfile.BadZipFile, KeyError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
