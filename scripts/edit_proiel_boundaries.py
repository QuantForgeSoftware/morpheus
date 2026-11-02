#!/usr/bin/env python3
"""Propose explicit unannotated sentence splits/merges in a new native XML bundle.

Plan JSON (IDs are XML strings)::

    {"plan_version": 1, "operations": [
      {"type": "split", "sentence_id": "1", "before_token_ids": ["3"]},
      {"type": "merge", "sentence_ids": ["2", "3"]}
    ]}

    scripts/edit_proiel_boundaries.py --xml full.xml --plan plan.json --registry ids --expected-source-sha256 HEX --expected-registry-sha256 HEX --request-id edit-001 --out-dir new-bundle

Only disjoint operations are accepted. Merges currently require consecutive
sentences in the SAME division, compatible sentence provenance, and no interior
sentence presentation or intervening division metadata. Annotated sentences,
syntax, and empty tokens are refused. Surface IDs, token attributes, punctuation,
and in-root comments/PIs are retained. Unrelated sentences are preserved.

New sentence IDs are reserved through the shared registry. Reservations survive
failed publications and are never recycled. Request retries are hash-bound to
the exact source and plan. The bundle contains edited.xml, exact plan.json, and
manifest.json published last as completion marker. Originals/existing bundles
are never overwritten. Retired IDs and membership ancestry are recorded in this
manifest only; the registry allocates IDs and does NOT accept edits or maintain
a global retirement ledger. An integrator must accept one lineage explicitly.
"""
from __future__ import annotations

import argparse
import copy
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
from morpheus_toolkit.proiel import validate_source  # noqa: E402
from morpheus_toolkit.proiel_xml import editing_lock, parse_xml  # noqa: E402

_spec = importlib.util.spec_from_file_location('boundary_id_registry', Path(__file__).with_name('proiel_id_registry.py'))
registry_api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(registry_api)

_HEX = re.compile(r'[a-f0-9]{64}\Z')
_REQUEST = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z')


def _hash(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _json(raw: bytes):
    def unique(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f'duplicate plan field: {key}')
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=unique)


def _id(value) -> str:
    if not isinstance(value, str) or not re.fullmatch(r'0|[1-9][0-9]*', value):
        raise ValueError('plan IDs must be canonical nonnegative integer strings')
    return value


def _selected_sentence(sentence: ET.Element) -> None:
    if sentence.get('status') not in {None, 'unannotated'}:
        raise ValueError('selected sentences must be unannotated; annotation cannot be discarded')
    if any(key in sentence.attrib for key in ('reviewed-by', 'reviewed-at')):
        raise ValueError('selected sentences carry review certification; provenance migration requires explicit review')
    tokens = sentence.findall('token')
    if not tokens:
        raise ValueError('selected sentence has no tokens')
    if sentence.get('alignment-id') is not None:
        raise ValueError('selected sentence alignment-id requires an explicit alignment migration')
    for child in sentence:
        if child.tag not in {ET.Comment, ET.ProcessingInstruction, 'token'}:
            raise ValueError('unsupported selected sentence metadata element')
    for token in tokens:
        if token.get('form') is None or token.get('empty-token-sort') is not None:
            raise ValueError('selected sentences cannot contain empty tokens')
        if any(key in token.attrib for key in ('head-id', 'relation', 'antecedent-id')) or token.findall('slash'):
            raise ValueError('selected sentences cannot contain syntax or antecedent references')
    if ((sentence.text and sentence.text.strip())
            or (sentence.tail and sentence.tail.strip())):
        raise ValueError('non-whitespace sentence text/tail is unsupported')


def _validate_plan(root: ET.Element, plan: dict) -> tuple[list[dict], int]:
    if (not isinstance(plan, dict) or set(plan) != {'plan_version', 'operations'}
            or type(plan['plan_version']) is not int or plan['plan_version'] != 1
            or not isinstance(plan['operations'], list) or not plan['operations']):
        raise ValueError('plan needs plan_version=1 and a nonempty operations array')
    sentences = {s.get('id'): s for s in root.findall('.//sentence')}
    parents = {s.get('id'): div for div in root.findall('.//div') for s in div.findall('sentence')}
    touched = set()
    prepared = []
    count = 0
    for operation in plan['operations']:
        if not isinstance(operation, dict):
            raise ValueError('each operation must be an object')
        kind = operation.get('type')
        if kind == 'split':
            if set(operation) != {'type', 'sentence_id', 'before_token_ids'}:
                raise ValueError('split requires sentence_id and before_token_ids only')
            ids = [_id(operation['sentence_id'])]
            cuts = operation['before_token_ids']
            if not isinstance(cuts, list) or not cuts:
                raise ValueError('split needs at least one before_token_id')
            cuts = [_id(value) for value in cuts]
        elif kind == 'merge':
            if set(operation) != {'type', 'sentence_ids'} or not isinstance(operation['sentence_ids'], list):
                raise ValueError('merge requires sentence_ids only')
            ids = [_id(value) for value in operation['sentence_ids']]
            if len(ids) < 2:
                raise ValueError('merge requires at least two sentences')
        else:
            raise ValueError(f'unknown boundary operation: {kind!r}')
        if len(set(ids)) != len(ids) or touched.intersection(ids):
            raise ValueError('operations must have disjoint sentence IDs without repeats')
        if any(identifier not in sentences for identifier in ids):
            raise ValueError('operation references an unknown sentence ID')
        chosen = [sentences[identifier] for identifier in ids]
        for sentence in chosen:
            _selected_sentence(sentence)
        if kind == 'split':
            token_ids = [t.get('id') for t in chosen[0].findall('token')]
            if (len(set(cuts)) != len(cuts) or any(value not in token_ids[1:] for value in cuts)
                    or [token_ids.index(value) for value in cuts] != sorted(token_ids.index(value) for value in cuts)):
                raise ValueError('split cuts must be unique ordered noninitial token IDs in the sentence')
            created_count = len(cuts) + 1
        else:
            div = parents[ids[0]]
            if any(parents[identifier] is not div for identifier in ids):
                raise ValueError('cross-division merges require an explicit division metadata migration')
            children = list(div)
            positions = [children.index(sentence) for sentence in chosen]
            if positions != list(range(positions[0], positions[0] + len(chosen))):
                raise ValueError('merge sentences must be consecutive in document order without intervening metadata')
            ignored = {'id', 'status', 'presentation-before', 'presentation-after'}
            metadata = [{key: value for key, value in sentence.attrib.items() if key not in ignored} for sentence in chosen]
            if any(value != metadata[0] for value in metadata):
                raise ValueError('merge sentence provenance metadata differs; resolve explicitly')
            if any(s.get('presentation-after') for s in chosen[:-1]) or any(s.get('presentation-before') for s in chosen[1:]):
                raise ValueError('merge would discard interior sentence presentation')
            created_count = 1
        prepared.append({'kind': kind, 'sentences': chosen, 'div': parents[ids[0]],
                         'cuts': cuts if kind == 'split' else [], 'count': created_count})
        count += created_count
        touched.update(ids)
    return prepared, count


def _apply(prepared: list[dict], first_id: int) -> list[dict]:
    ancestry = []
    next_id = first_id
    for index, operation in enumerate(prepared):
        old = operation['sentences']
        div = operation['div']
        position = list(div).index(old[0])
        if operation['kind'] == 'split':
            children = list(old[0])
            boundary_positions = [0] + [next(i for i, child in enumerate(children) if child.tag == 'token' and child.get('id') == cut)
                                      for cut in operation['cuts']] + [len(children)]
            groups = [children[a:b] for a, b in zip(boundary_positions, boundary_positions[1:])]
        else:
            groups = [[child for sentence in old for child in sentence]]
        created = []
        for group_index, group in enumerate(groups):
            attrs = dict(old[0].attrib)
            attrs.update({'id': str(next_id), 'status': 'unannotated'})
            attrs.pop('presentation-before', None)
            attrs.pop('presentation-after', None)
            if group_index == 0 and old[0].get('presentation-before') is not None:
                attrs['presentation-before'] = old[0].get('presentation-before')
            if group_index == len(groups) - 1 and old[-1].get('presentation-after') is not None:
                attrs['presentation-after'] = old[-1].get('presentation-after')
            sentence = ET.Element('sentence', attrs)
            sentence.text = old[0].text if group_index == 0 else None
            sentence.tail = old[-1].tail if group_index == len(groups) - 1 else None
            for child in group:
                sentence.append(copy.deepcopy(child))
            created.append(sentence)
            next_id += 1
        ancestry.append({'operation_index': index, 'type': operation['kind'],
                         'retired': [{'sentence_id': s.get('id'), 'attributes': dict(s.attrib),
                                      'token_ids': [t.get('id') for t in s.findall('token')]} for s in old],
                         'created': [{'sentence_id': s.get('id'),
                                      'token_ids': [t.get('id') for t in s.findall('token')],
                                      'ancestor_sentence_ids': [ancestor.get('id') for ancestor in old]} for s in created]})
        for sentence in old:
            div.remove(sentence)
        for offset, sentence in enumerate(created):
            div.insert(position + offset, sentence)
    return ancestry


def edit(xml: Path, plan_path: Path, registry: Path, expected_source_sha256: str,
         expected_registry_sha256: str, request_id: str, out_dir: Path) -> dict:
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
        plan = _json(raw_plan)
        root = parse_xml(original)
        errors = validate_source(str(xml))
        if errors:
            raise ValueError('invalid source: ' + '; '.join(errors))
        if root.get('schema-version') != '2.1':
            raise ValueError('boundary editing requires PROIEL 2.1')
        membership = registry_api.validate_xml_membership(root, registry)
        canonical_hash = membership['canonical_source_sha256']
        prepared, count = _validate_plan(root, plan)
        if xml.read_bytes() != original or plan_path.read_bytes() != raw_plan:
            raise ValueError('source or plan changed before reservation')
        actual_request = 'boundary-' + _hash(json.dumps([request_id, source_hash, plan_hash]).encode('utf-8'))
        receipt = registry_api.allocate(registry, expected_registry_sha256, actual_request, sentences=count)
        ancestry = _apply(prepared, receipt['snapshot']['allocations']['sentence']['first'])
        out_dir.parent.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix='.proiel-boundaries-', dir=out_dir.parent))
        reserved = published = False
        try:
            result = stage / 'edited.xml'
            ET.ElementTree(root).write(result, encoding='utf-8', xml_declaration=True)
            errors = validate_source(str(result))
            if errors:
                raise ValueError('edited result failed validation: ' + '; '.join(errors))
            if xml.read_bytes() != original or plan_path.read_bytes() != raw_plan:
                raise ValueError('source or plan changed during validation; reserved IDs remain consumed')
            manifest = {'boundary_version': 1, 'source_sha256': source_hash,
                        'canonical_registry_source_sha256': canonical_hash, 'plan_sha256': plan_hash,
                        'output': {'file': 'edited.xml', 'sha256': _hash(result.read_bytes())},
                        'caller_request_id': request_id, 'allocation_receipt': receipt,
                        'ancestry': ancestry, 'acceptance_status': 'pending integrator acceptance',
                        'retirement_scope': 'this output manifest only; no global retirement ledger'}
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
    parser.add_argument('--xml', type=Path, required=True)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--registry', type=Path, required=True)
    parser.add_argument('--expected-source-sha256', required=True)
    parser.add_argument('--expected-registry-sha256', required=True)
    parser.add_argument('--request-id', required=True)
    parser.add_argument('--out-dir', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        manifest = edit(args.xml, args.plan, args.registry, args.expected_source_sha256,
                        args.expected_registry_sha256, args.request_id, args.out_dir)
    except (ValueError, OSError, ET.ParseError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    print(f"{args.out_dir}: {len(manifest['ancestry'])} boundary operations proposed; integrator acceptance pending")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
