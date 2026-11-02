#!/usr/bin/env python3
"""Propose explicit V/C empty nodes in a new registry-backed native XML bundle.

Plan JSON example (no linguistic choices are generated)::

    {"plan_version": 1, "nodes": [
      {"label": "new:verb1", "sentence_id": "1", "after_token_id": "2",
       "empty-token-sort": "V", "head": null, "relation": "pred"}
    ], "reattachments": [
      {"token_id": "1", "head": "new:verb1", "relation": "sub"},
      {"token_id": "2", "head": "new:verb1", "relation": "obj"}
    ]}

    scripts/insert_proiel_empty.py --xml full.xml --plan plan.json --registry ids --expected-source-sha256 HEX --expected-registry-sha256 HEX --request-id empty-001 --out-dir new-bundle

Heads are existing same-sentence token ID strings, new symbolic labels, or null
(virtual root). Optional new-node information-status must be explicit. P nodes
are refused pending domain policy. Existing empties are preserved. Reattachments
may change only explicit primary head/relation fields. Reviewed sentences or
review certifications require an explicit review/provenance migration and fail.

Every affected graph must be complete and valid; its structural status becomes
annotated, which confers no human approval or quality tier. New token IDs are
reserved monotonically through the SAME shared registry. Failed publications
consume reservations; identical source/plan/request retries recover them. A NEW
bundle contains edited.xml, exact plan.json, and manifest.json published last.
Originals and existing bundles are never overwritten. New-node anchor lineage,
hashes and allocation receipt support integrator review. Domain-policy freeze,
annotation acceptance and global lineage/retirement acceptance remain pending.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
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
from morpheus_toolkit.proiel import PRIMARY_RELATIONS, VALID_INFO, validate_source  # noqa: E402
from morpheus_toolkit.proiel_xml import editing_lock, parse_xml  # noqa: E402

_spec = importlib.util.spec_from_file_location('empty_id_registry', Path(__file__).with_name('proiel_id_registry.py'))
registry_api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(registry_api)

_HEX = re.compile(r'[0-9a-f]{64}\Z')
_LABEL = re.compile(r'new:[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\Z')
_REQUEST = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z')


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _plan(data: bytes) -> dict:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f'duplicate plan field: {key}')
            result[key] = value
        return result
    plan = json.loads(data, object_pairs_hook=unique)
    if (not isinstance(plan, dict) or set(plan) != {'plan_version', 'nodes', 'reattachments'}
            or type(plan['plan_version']) is not int or plan['plan_version'] != 1
            or not isinstance(plan['nodes'], list) or not plan['nodes']
            or not isinstance(plan['reattachments'], list)):
        raise ValueError('plan requires plan_version=1, nonempty nodes, and explicit reattachments array')
    return plan


def _prepare(root: ET.Element, plan: dict) -> tuple[dict, dict, dict]:
    sentences = {sentence.get('id'): sentence for sentence in root.findall('.//sentence')}
    tokens = {token.get('id'): token for token in root.findall('.//token')}
    owners = {token.get('id'): sentence.get('id') for sentence in sentences.values() for token in sentence.findall('token')}
    labels = {}
    affected = {}
    for node in plan['nodes']:
        required = {'label', 'sentence_id', 'after_token_id', 'empty-token-sort', 'head', 'relation'}
        if not isinstance(node, dict) or not required <= set(node) or set(node) - required - {'information-status'}:
            raise ValueError('new-node fields must be explicit label/sentence/anchor/sort/head/relation and optional information-status')
        label = node['label']
        if not isinstance(label, str) or not _LABEL.fullmatch(label) or label in labels:
            raise ValueError('duplicate or malformed symbolic node label')
        sid, anchor = node['sentence_id'], node['after_token_id']
        if not isinstance(sid, str) or sid not in sentences or not isinstance(anchor, str) or owners.get(anchor) != sid:
            raise ValueError('unknown or cross-sentence node anchor')
        if not isinstance(node['empty-token-sort'], str) or node['empty-token-sort'] not in {'V', 'C'}:
            raise ValueError('only explicit V/C nodes are supported; P insertion awaits domain policy')
        if 'information-status' in node and (not isinstance(node['information-status'], str) or node['information-status'] not in VALID_INFO):
            raise ValueError('invalid new-node information-status')
        labels[label] = node
        affected[sid] = sentences[sid]
    seen_reattachments = set()
    for edit in plan['reattachments']:
        if not isinstance(edit, dict) or set(edit) != {'token_id', 'head', 'relation'}:
            raise ValueError('reattachments may contain only token_id/head/relation')
        tid = edit['token_id']
        if not isinstance(tid, str) or tid not in tokens or tid in seen_reattachments:
            raise ValueError('unknown or duplicate reattachment token')
        if owners[tid] not in affected:
            raise ValueError('reattachments must belong to a sentence receiving explicit nodes')
        seen_reattachments.add(tid)
    for sid, sentence in affected.items():
        if sentence.get('status') == 'reviewed' or any(key in sentence.attrib for key in ('reviewed-by', 'reviewed-at')):
            raise ValueError('affected sentence carries review certification; explicit provenance migration required')
    for proposal, sid in ([(node, node['sentence_id']) for node in labels.values()]
                          + [(edit, owners[edit['token_id']]) for edit in plan['reattachments']]):
        relation, head = proposal['relation'], proposal['head']
        if not isinstance(relation, str) or relation not in PRIMARY_RELATIONS:
            raise ValueError('each proposal must specify a valid primary relation')
        if head is not None:
            if not isinstance(head, str):
                raise ValueError('head must be null, an existing token ID string, or symbolic new label')
            head_sid = labels[head]['sentence_id'] if head in labels else owners.get(head)
            if head_sid != sid:
                raise ValueError('unknown or cross-sentence primary head')
    return labels, tokens, affected


def _set_primary(token: ET.Element, proposal: dict, allocated: dict[str, str]) -> None:
    head = proposal['head']
    if head is None:
        token.attrib.pop('head-id', None)
    else:
        token.set('head-id', allocated.get(head, head))
    token.set('relation', proposal['relation'])


def _apply_prepared(plan, labels, tokens, affected, first):
    """Apply an already validated explicit plan without I/O or allocation."""
    allocated = {label: str(first + index) for index, label in enumerate(labels)}
    groups = {}
    lineage = []
    for label, proposal in labels.items():
        attrs = {'id': allocated[label], 'empty-token-sort': proposal['empty-token-sort']}
        if 'information-status' in proposal:
            attrs['information-status'] = proposal['information-status']
        token = ET.Element('token', attrs)
        _set_primary(token, proposal, allocated)
        groups.setdefault((proposal['sentence_id'], proposal['after_token_id']), []).append(token)
        lineage.append({'label': label, 'token_id': allocated[label], 'sentence_id': proposal['sentence_id'],
                        'anchor_token_id': proposal['after_token_id'], 'position': 'after',
                        'empty-token-sort': proposal['empty-token-sort']})
    for (sid, anchor), nodes in groups.items():
        sentence = affected[sid]
        position = list(sentence).index(tokens[anchor]) + 1
        for offset, node in enumerate(nodes):
            sentence.insert(position + offset, node)
    changed = []
    for proposal in plan['reattachments']:
        token = tokens[proposal['token_id']]
        changed.append({'token_id': proposal['token_id'],
                        'before': {key: token.get(key) for key in ('head-id', 'relation')},
                        'after': {'head-id': allocated.get(proposal['head'], proposal['head']), 'relation': proposal['relation']}})
        _set_primary(token, proposal, allocated)
    old_statuses = {sid: sentence.get('status') for sid, sentence in affected.items()}
    for sentence in affected.values():
        sentence.set('status', 'annotated')
    return {'new_nodes': lineage, 'primary_edits': changed, 'previous_sentence_statuses': old_statuses}


def apply_plan(root: ET.Element, plan: dict, first_token_id: int) -> dict:
    """Pure explicit-plan application for proposal construction/reconstruction."""
    if type(first_token_id) is not int or first_token_id < 1:
        raise ValueError('first reserved token ID must be a positive integer')
    labels, tokens, affected = _prepare(root, plan)
    existing = {int(identifier) for identifier in tokens}
    if existing.intersection(range(first_token_id, first_token_id + len(labels))):
        raise ValueError('new token IDs would reuse existing identities')
    return _apply_prepared(plan, labels, tokens, affected, first_token_id)


def insert(xml: Path, plan_path: Path, registry: Path, expected_source_sha256: str,
           expected_registry_sha256: str, request_id: str, out_dir: Path, *, schema: Path | None = None) -> dict:
    if out_dir.exists() or out_dir.is_symlink():
        raise ValueError('output bundle already exists')
    if not _HEX.fullmatch(expected_source_sha256) or not _HEX.fullmatch(expected_registry_sha256):
        raise ValueError('expected checksums must be lowercase SHA-256 values')
    if not _REQUEST.fullmatch(request_id):
        raise ValueError('invalid request ID')
    with editing_lock(str(xml)):
        original = xml.read_bytes()
        source_hash = _hash(original)
        if source_hash != expected_source_sha256:
            raise ValueError('stale source checksum')
        raw_plan = plan_path.read_bytes()
        plan_hash = _hash(raw_plan)
        plan = _plan(raw_plan)
        root = parse_xml(original)
        errors = validate_source(str(xml), xsd_path=str(schema) if schema else None)
        if errors:
            raise ValueError('invalid source: ' + '; '.join(errors))
        membership = registry_api.validate_xml_membership(root, registry)
        labels, tokens, affected = _prepare(root, plan)
        if xml.read_bytes() != original or plan_path.read_bytes() != raw_plan:
            raise ValueError('source or plan changed before reservation')
        allocation_request = 'empty-' + _hash(json.dumps([request_id, source_hash, plan_hash]).encode('utf-8'))
        receipt = registry_api.allocate(registry, expected_registry_sha256, allocation_request, tokens=len(labels))
        first = receipt['snapshot']['allocations']['token']['first']
        applied = _apply_prepared(plan, labels, tokens, affected, first)
        lineage, changed, old_statuses = applied['new_nodes'], applied['primary_edits'], applied['previous_sentence_statuses']
        out_dir.parent.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix='.proiel-empty-', dir=out_dir.parent))
        reserved = published = False
        try:
            result = stage / 'edited.xml'
            ET.ElementTree(root).write(result, encoding='utf-8', xml_declaration=True)
            errors = validate_source(str(result), xsd_path=str(schema) if schema else None)
            if errors:
                raise ValueError('affected annotated graph/result failed validation: ' + '; '.join(errors))
            if xml.read_bytes() != original or plan_path.read_bytes() != raw_plan:
                raise ValueError('source or plan changed during validation; reserved IDs remain consumed')
            manifest = {'empty_insert_version': 1, 'source_sha256': source_hash, 'plan_sha256': plan_hash,
                        'canonical_registry_source_sha256': membership['canonical_source_sha256'],
                        'output': {'file': 'edited.xml', 'sha256': _hash(result.read_bytes())},
                        'caller_request_id': request_id, 'allocation_receipt': receipt,
                        'new_nodes': lineage, 'primary_edits': changed, 'previous_sentence_statuses': old_statuses,
                        'acceptance_status': 'proposal pending domain policy and integrator acceptance',
                        'annotation_status_meaning': 'complete validated graph; no human review or quality tier inferred'}
            (stage / 'plan.json').write_bytes(raw_plan)
            (stage / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + '\n', encoding='utf-8')
            out_dir.mkdir()
            reserved = True
            for name in ('edited.xml', 'plan.json', 'manifest.json'):
                os.replace(stage / name, out_dir / name)
            published = True
            return manifest
        finally:
            shutil.rmtree(stage)
            if reserved and not published:
                for name in ('manifest.json', 'plan.json', 'edited.xml'):
                    (out_dir / name).unlink(missing_ok=True)
                out_dir.rmdir()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ('xml', 'plan', 'registry', 'out-dir'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--expected-source-sha256', required=True)
    parser.add_argument('--expected-registry-sha256', required=True)
    parser.add_argument('--request-id', required=True)
    parser.add_argument('--schema', type=Path, help='optional pinned PROIEL 2.1 XSD; validation must succeed')
    args = parser.parse_args(argv)
    try:
        manifest = insert(args.xml, args.plan, args.registry, args.expected_source_sha256,
                          args.expected_registry_sha256, args.request_id, args.out_dir, schema=args.schema)
    except (ValueError, OSError, ET.ParseError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    print(f"{args.out_dir}: proposed {len(manifest['new_nodes'])} explicit empty nodes; acceptance pending")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
