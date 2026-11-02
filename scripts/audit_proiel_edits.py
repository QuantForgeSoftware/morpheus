#!/usr/bin/env python3
"""Produce an immutable field-level audit of a PROIEL editing step.

This records observed XML differences, not human acceptance or quality tiers.
Keep corpus-derived audit files in the same permitted data area as the XML.
Actor and origin identify a declared observer, not inferred proposal authorship
or authenticated human review. Audit format 2 supports pure-byte integration.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'python'))
from morpheus_toolkit.proiel_xml import parse_xml  # noqa: E402


def _annotation(element: ET.Element) -> dict:
    tag = ('#comment' if element.tag == ET.Comment else '#processing-instruction'
           if element.tag == ET.ProcessingInstruction else element.tag)
    text = element.text or ''
    if element.tag not in {ET.Comment, ET.ProcessingInstruction}:
        text = text.strip()
    return {'tag': tag, 'attributes': dict(element.attrib),
            'text': text,
            'children': [_annotation(child) for child in element]}


def _snapshot_bytes(data: bytes) -> tuple[str, dict]:
    if not isinstance(data, bytes):
        raise ValueError('audit snapshots must be immutable bytes')
    root = parse_xml(data)
    if root.tag != 'proiel':
        raise ValueError('expected PROIEL XML')
    entries = {}
    sources = set()
    for source in root.findall('source'):
        source_id = source.get('id')
        if not source_id or source_id in sources:
            raise ValueError('missing or duplicate source ID')
        sources.add(source_id)
        for kind in ('sentence', 'token'):
            for element in source.findall(f'.//{kind}'):
                identity = element.get('id')
                key = (source_id, kind, identity)
                if not identity or key in entries:
                    raise ValueError(f'missing or duplicate {kind} ID')
                record = {'attributes': dict(element.attrib)}
                if kind == 'token':
                    record['children'] = [_annotation(child) for child in element]
                entries[key] = record
    if not sources:
        raise ValueError('no sources')
    return hashlib.sha256(data).hexdigest(), entries


def audit_bytes(before: bytes, after: bytes, *, actor: str, origin: str,
                model: str | None = None, config_bytes: bytes | None = None,
                batch_id: str | None = None, proposal_id: str | None = None,
                integration_origin: str | None = None) -> dict:
    """Pure observed edit calculation; no file access, authorship or review inference."""
    if not isinstance(actor, str) or not actor.strip() or not isinstance(origin, str) or origin not in {'human', 'parser', 'llm', 'mapping', 'tool'}:
        raise ValueError('nonempty actor and supported origin required')
    if origin in {'parser', 'llm'} and (not isinstance(model, str) or not model.strip()):
        raise ValueError('parser/llm origins require model/version declaration')
    if config_bytes is not None and not isinstance(config_bytes, bytes):
        raise ValueError('config snapshot must be bytes')
    before_hash, left = _snapshot_bytes(before)
    after_hash, right = _snapshot_bytes(after)
    changes = []
    for key in sorted(left.keys() | right.keys()):
        a, b = left.get(key), right.get(key)
        if a == b:
            continue
        record = {'source_id': key[0], 'kind': key[1], 'id': key[2]}
        if a is None or b is None:
            record.update(operation='added' if a is None else 'removed', before=a, after=b)
        else:
            fields = {}
            for field in sorted(a['attributes'].keys() | b['attributes'].keys()):
                av, bv = a['attributes'].get(field), b['attributes'].get(field)
                if av != bv:
                    fields[field] = {'before': av, 'after': bv}
            if a.get('children') != b.get('children'):
                fields['child_annotations'] = {'before': a.get('children'), 'after': b.get('children')}
            record.update(operation='edited', fields=fields)
        changes.append(record)
    return {'audit_version': 2, 'before_sha256': before_hash, 'after_sha256': after_hash,
            'declared_actor': actor, 'declared_origin': origin, 'model_version': model,
            'config_sha256': hashlib.sha256(config_bytes).hexdigest() if config_bytes is not None else None,
            'batch_id': batch_id, 'proposal_id': proposal_id, 'integration_origin': integration_origin,
            'actor_role': 'declared observer', 'authorship_inferred': False, 'human_certification': False,
            'changes': changes,
            'limitations': ['Caller declarations are not authenticated.',
                            'This is an observed sentence/token edit log, not review acceptance.',
                            'Source/div metadata, sentence child comments/PIs and token movement require separate metadata/boundary history.']}


def audit(before: Path, after: Path, *, actor: str, origin: str,
          model: str | None = None, config: Path | None = None,
          batch_id: str | None = None, proposal_id: str | None = None,
          integration_origin: str | None = None) -> dict:
    """Path wrapper around the pure-byte API; reject changing input snapshots."""
    left, right = before.read_bytes(), after.read_bytes()
    config_bytes = config.read_bytes() if config is not None else None
    result = audit_bytes(left, right, actor=actor, origin=origin, model=model,
                         config_bytes=config_bytes, batch_id=batch_id, proposal_id=proposal_id,
                         integration_origin=integration_origin)
    if (before.read_bytes() != left or after.read_bytes() != right
            or (config is not None and config.read_bytes() != config_bytes)):
        raise ValueError('audit input changed during observation')
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--actor', required=True)
    parser.add_argument('--origin', required=True, choices=['human', 'parser', 'llm', 'mapping', 'tool'])
    parser.add_argument('--model', help='declared model/version for parser or llm')
    parser.add_argument('--config', type=Path)
    parser.add_argument('--batch-id')
    parser.add_argument('--proposal-id')
    parser.add_argument('--integration-origin')
    args = parser.parse_args(argv)
    try:
        result = audit(args.before, args.after, actor=args.actor, origin=args.origin,
                       model=args.model, config=args.config, batch_id=args.batch_id,
                       proposal_id=args.proposal_id, integration_origin=args.integration_origin)
        data = (json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()
        args.out.parent.mkdir(parents=True, exist_ok=True)
        # Publish fully written bytes without replacing an earlier audit/input.
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=args.out.parent, prefix='.proiel-audit-', delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.link(temporary, args.out)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    except (ValueError, OSError, ET.ParseError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
