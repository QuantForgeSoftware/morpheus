#!/usr/bin/env python3
"""Migrate historical whole-chapter pilot XML to canonical full-corpus IDs.

Example::

    scripts/migrate_proiel_ids.py --legacy tmp/proiel/old-pilot.xml --canonical tmp/proiel/full.xml --out-dir tmp/proiel/migrated-pilot

Matching is deliberately strict: one identical source ID, unique exact chapter
titles, and identical ordered sentence surface forms/citations for every whole
legacy chapter. Empty nodes and changed tokenization/boundaries require a
separate persistent registry and are refused. Legacy annotation is retained;
IDs and local token references are rewritten using an audited complete map.

The new bundle contains migrated.xml and migration.json (input/output hashes
and ID maps). A new output directory is reserved exclusively; migration.json is
published last as the completion marker. Existing directories are never reused
or overwritten. This is not a persistent edit registry or a sidecar migrator.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'python'))
from morpheus_toolkit.proiel import validate_source  # noqa: E402


from morpheus_toolkit.proiel_xml import parse_xml


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load(path: Path) -> tuple[ET.ElementTree, bytes]:
    if not path.is_file():
        raise ValueError(f'not an input file: {path}')
    data = path.read_bytes()
    errors = validate_source(str(path))
    if errors:
        raise ValueError(f'invalid input {path}: ' + '; '.join(errors))
    if path.read_bytes() != data:
        raise ValueError(f'input changed while reading: {path}')
    tree = ET.ElementTree(parse_xml(data))
    if tree.getroot().get('schema-version') != '2.1':
        raise ValueError('migration requires PROIEL schema-version 2.1')
    sources = tree.findall('source')
    if len(sources) != 1 or not sources[0].get('id'):
        raise ValueError('migration requires exactly one explicitly identified source')
    return tree, data


def _divisions(source: ET.Element) -> dict[str, ET.Element]:
    divisions = {}
    for div in source.findall('div'):
        titles = div.findall('title')
        title = titles[0].text if len(titles) == 1 else None
        if not title or not title.strip() or title in divisions:
            raise ValueError(f'missing or ambiguous duplicate chapter title: {title!r}')
        if not div.findall('sentence'):
            raise ValueError(f'empty chapter: {title}')
        divisions[title] = div
    if not divisions:
        raise ValueError('source has no chapter divisions')
    return divisions


def _sentence_signature(sentence: ET.Element) -> list[tuple[str, str]]:
    tokens = sentence.findall('token')
    if not tokens:
        raise ValueError('empty sentences cannot be migrated')
    if any(t.get('form') is None or t.get('empty-token-sort') is not None for t in tokens):
        raise ValueError('empty tokens require a separately allocated persistent registry')
    return [(t.get('form'), t.get('citation-part')) for t in tokens]


def migrate(legacy: Path, canonical: Path, out_dir: Path) -> dict:
    """Publish a new migration bundle after validating all matches and references."""
    if out_dir.exists() or out_dir.is_symlink():
        raise ValueError(f'output directory already exists: {out_dir}')
    old_tree, old_bytes = _load(legacy)
    canonical_tree, canonical_bytes = _load(canonical)
    old_source = old_tree.find('source')
    new_source = canonical_tree.find('source')
    if old_source.get('id') != new_source.get('id'):
        raise ValueError('legacy and canonical source IDs must match')
    if old_source.get('language') != new_source.get('language'):
        raise ValueError('legacy and canonical source languages must match')
    old_divs, canonical_divs = _divisions(old_source), _divisions(new_source)
    maps = {'source': {old_source.get('id'): new_source.get('id')},
            'div': {}, 'sentence': {}, 'token': {}}
    for title, old_div in old_divs.items():
        if title not in canonical_divs:
            raise ValueError(f'canonical source has no chapter with exact title {title!r}')
        new_div = canonical_divs[title]
        old_sentences = old_div.findall('sentence')
        new_sentences = new_div.findall('sentence')
        if len(old_sentences) != len(new_sentences):
            raise ValueError(f'chapter {title!r}: sentence boundaries/count changed or incomplete chapter')
        maps['div'][old_div.get('id')] = new_div.get('id')
        for old_sentence, new_sentence in zip(old_sentences, new_sentences):
            if _sentence_signature(old_sentence) != _sentence_signature(new_sentence):
                raise ValueError(f'chapter {title!r}: sentence forms/citations/order or boundaries differ')
            maps['sentence'][old_sentence.get('id')] = new_sentence.get('id')
            for old_token, new_token in zip(old_sentence.findall('token'), new_sentence.findall('token')):
                maps['token'][old_token.get('id')] = new_token.get('id')
    for kind in ('div', 'sentence', 'token'):
        if len(set(maps[kind].values())) != len(maps[kind]):
            raise ValueError(f'ambiguous many-to-one {kind} ID mapping')
    for kind in ('div', 'sentence', 'token'):
        for node in old_source.findall(f'.//{kind}'):
            node.set('id', maps[kind][node.get('id')])
    for node in old_source.iter():
        for key, value in list(node.attrib.items()):
            if key in {'head-id', 'target-id', 'antecedent-id'}:
                if value not in maps['token']:
                    raise ValueError(f'unmapped local {key} reference: {value}')
                node.set(key, maps['token'][value])
            elif key.endswith('-id') and key != 'alignment-id':
                raise ValueError(f'unsupported local reference field: {key}')
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.proiel-migration-', dir=out_dir.parent))
    reserved = False
    published = False
    try:
        result = stage / 'migrated.xml'
        ET.indent(old_tree.getroot(), space='  ')
        old_tree.write(result, encoding='utf-8', xml_declaration=True)
        errors = validate_source(str(result))
        if errors:
            raise ValueError('migrated result failed validation: ' + '; '.join(errors))
        # Refuse inputs that changed after the matching/validation work.
        if legacy.read_bytes() != old_bytes or canonical.read_bytes() != canonical_bytes:
            raise ValueError('input changed during migration; restart from frozen inputs')
        audit = {'migration_version': 1,
                 'legacy': {'path': str(legacy.resolve()), 'sha256': _hash(old_bytes)},
                 'canonical': {'path': str(canonical.resolve()), 'sha256': _hash(canonical_bytes)},
                 'output': {'file': 'migrated.xml', 'sha256': _hash(result.read_bytes())},
                 'id_maps': maps,
                 'matched_chapters': list(old_divs),
                 'scope': 'whole chapters; surface tokens only; XML-local references; no external sidecars or persistent registry'}
        audit_path = stage / 'migration.json'
        audit_path.write_text(json.dumps(audit, ensure_ascii=False, sort_keys=True, indent=2) + '\n', encoding='utf-8')
        # mkdir is exclusive even when another process creates an empty output
        # directory concurrently. Publishing the audit last marks completeness.
        out_dir.mkdir()
        reserved = True
        os.replace(result, out_dir / result.name)
        os.replace(audit_path, out_dir / audit_path.name)
        published = True
        return audit
    finally:
        shutil.rmtree(stage)
        if reserved and not published:
            for name in ('migration.json', 'migrated.xml'):
                (out_dir / name).unlink(missing_ok=True)
            out_dir.rmdir()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--legacy', type=Path, required=True)
    parser.add_argument('--canonical', type=Path, required=True)
    parser.add_argument('--out-dir', type=Path, required=True, help='new isolated migration bundle directory; existing paths refused')
    args = parser.parse_args(argv)
    try:
        audit = migrate(args.legacy, args.canonical, args.out_dir)
    except (ValueError, OSError, ET.ParseError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    print(f"{args.out_dir}: migrated {len(audit['id_maps']['token'])} tokens; migration.json records input hashes and mappings")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
