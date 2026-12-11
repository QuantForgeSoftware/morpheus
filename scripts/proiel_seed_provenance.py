#!/usr/bin/env python3
"""Prepare or verify an immutable ALL-token seed provenance bundle.

Inputs derive from a verified build manifest. Raw seed content is copied only to
local generated provenance.jsonl. This describes the exact initial seed baseline;
later annotation edits need their own origin/evidence and never inherit these
seed declarations automatically. No human authorship, confidence, qualification,
independent gold, mapping-rule-origin audit, or license approval is inferred.

Exact seed reproduction uses transient XML under the repository's ignored tmp/;
verification leaves no permanent scratch XML and never edits source/build files.
Generated provenance bundles must remain outside the raw input subtree.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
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
sys.path.insert(0, str(REPO / 'scripts'))
from morpheus_toolkit import proiel, proiel_input  # noqa: E402
from build_proiel_gnt import verify_build_manifest, _reject_source_namespace  # noqa: E402

VERSION = 1
FILES = {'provenance.jsonl', 'manifest.json'}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json(value, *, pretty=False) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2 if pretty else None,
                       separators=None if pretty else (',', ':')) + '\n').encode('utf-8')


def _load(path: Path):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('duplicate seed provenance manifest JSON key')
            result[key] = value
        return result
    def constant(value):
        raise ValueError('non-finite seed provenance JSON value')
    return json.loads(path.read_bytes(), object_pairs_hook=pairs, parse_constant=constant)


@dataclass
class Context:
    build_path: Path
    build_raw: bytes
    build: dict
    sentences: list
    origins: list
    file_hashes: dict
    evidence: dict | None
    implementation_sha256: str


def _context(build_path: Path, evidence: Path | None = None, artifact_path: Path | None = None) -> Context:
    build_path = Path(build_path)
    raw = build_path.read_bytes()
    build = verify_build_manifest(build_path)
    if build_path.read_bytes() != raw:
        raise ValueError('build manifest changed during seed provenance verification')
    directory = Path(build['input_directory'])
    if artifact_path is not None:
        _reject_source_namespace([artifact_path], directory)
    tokens, origins, inventory = proiel_input.strict_source(directory)
    if inventory != build['source_files']:
        raise ValueError('raw seed inventory drift after build verification')
    config = build['config']
    all_sentences = proiel.segment_sentences(tokens, mode=config['sentence_mode'])
    books, passages = set(config['books']), {tuple(p) for p in config['passages']}
    sentences = [s for s in all_sentences if (not books or s.book.code in books)
                 and (not passages or (s.book.code, s.chapter) in passages)]
    # A content hash in an editable JSON marker alone cannot prove that XML is
    # the converter's output. Reproduce its exact bytes from the bound raw seed.
    scratch = REPO / 'tmp'
    _reject_source_namespace([scratch], directory)
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch, prefix='.proiel-seed-proof-') as temporary:
        expected = Path(temporary) / 'seed.xml'
        proiel.build_source(sentences, str(expected), source_id=config['source_id'], title=config['title'],
                            status='unannotated', export_time=config['export_time'], source_date=config['source_date'])
        if (expected.read_bytes() != Path(build['outputs']['xml']['path']).read_bytes()
                or _sha(expected.read_bytes()) != build['outputs']['xml']['sha256']):
            raise ValueError('XML is not the exact seed output of the bound source/config/mapper')
    pin = None
    if evidence is not None:
        evidence = Path(evidence)
        if not evidence.is_file():
            raise ValueError('supplied seed evidence is not a regular file')
        pin = {'path': str(evidence.resolve()), 'sha256': _sha(evidence.read_bytes()),
               'interpretation': 'opaque caller-supplied evidence; no approval or upstream-commit inference'}
    return Context(build_path.resolve(), raw, build, sentences, origins,
                   {entry['file']: entry['sha256'] for entry in inventory}, pin,
                   _sha(Path(__file__).read_bytes()))


def _records(context: Context):
    build = context.build
    implementation = build['implementations']
    build_sha256 = _sha(context.build_raw)
    code_hashes = {'builder': implementation['builder']['sha256'],
                   'parser': implementation['parser']['sha256'],
                   'mapper': implementation['mapper_validator']['sha256'],
                   'provenance': context.implementation_sha256}
    for sentence in context.sentences:
        for token in sentence.tokens:
            tid = token.canonical_id
            if type(tid) is not int or tid < 1 or tid > len(context.origins):
                raise ValueError('canonical token ordinal has no exact raw input origin')
            origin = context.origins[tid - 1]
            pos = proiel.map_pos(token)
            morphology = proiel.map_morphology(token, pos)
            yield {
                'provenance_version': VERSION, 'source_id': build['config']['source_id'],
                'sentence_id': str(sentence.canonical_id), 'token_id': str(tid),
                'source_sha256': build['outputs']['xml']['sha256'],
                'build_manifest_sha256': build_sha256, 'code_sha256': code_hashes,
                'seed_evidence_sha256': context.evidence['sha256'] if context.evidence else None,
                'raw_input': {**origin, 'file_sha256': context.file_hashes[origin['file']],
                              'pos': token.pos, 'parse': token.parse, 'text': token.text,
                              'word': token.word, 'normalized': token.normalized, 'lemma': token.lemma},
                'fields': {
                    'form': {'value': token.form, 'origin': 'upstream_seed', 'input_field': 'word', 'transform': 'token_form'},
                    'lemma': {'value': proiel.strip_editorial(token.lemma), 'origin': 'upstream_seed',
                              'input_field': 'lemma', 'transform': 'strip_editorial'},
                    'part-of-speech': {'value': pos, 'origin': 'converter_mapping',
                                       'input_fields': ['pos', 'lemma'], 'transform': 'map_pos'},
                    'morphology': {'value': morphology, 'origin': 'converter_mapping',
                                   'input_fields': ['parse', 'pos', 'lemma'], 'transform': 'map_morphology'},
                },
                'review_status': 'unreviewed', 'confidence': None, 'mapping_origin_audit': 'pending',
                'human_authorship_inferred': False, 'annotation_approval': False, 'licensing_approval': False,
            }


def _bindings_unchanged(context):
    if context.build_path.read_bytes() != context.build_raw or verify_build_manifest(context.build_path) != context.build:
        raise ValueError('bound build manifest/inputs/outputs changed during provenance work')
    if _sha(Path(__file__).read_bytes()) != context.implementation_sha256:
        raise ValueError('seed provenance implementation changed during preparation')
    if context.evidence and _sha(Path(context.evidence['path']).read_bytes()) != context.evidence['sha256']:
        raise ValueError('supplied seed evidence changed during provenance work')


def _manifest(context, row_count, digest, byte_count):
    if row_count != context.build['counts']['tokens']:
        raise ValueError('seed provenance does not cover every selected surface token exactly once')
    return {'provenance_manifest_version': VERSION, 'state': 'baseline_seed_only_unreviewed',
            'build_manifest': {'path': str(context.build_path), 'sha256': _sha(context.build_raw)},
            'source_xml': dict(context.build['outputs']['xml']),
            'source_files': context.build['source_files'],
            'source_id': context.build['config']['source_id'], 'build_config': context.build['config'],
            'implementation_sha256': context.implementation_sha256,
            'seed_evidence': context.evidence,
            'provenance': {'file': 'provenance.jsonl', 'sha256': digest, 'bytes': byte_count, 'records': row_count},
            'mapping_origin_audit': 'pending', 'licensing_approval': False, 'annotation_approval': False,
            'human_authorship_inferred': False,
            'limitations': ['Only the exact reproduced initial seed baseline is covered; later edits require explicit new origin/evidence.',
                            'Upstream seed origin does not establish a human author, independent annotation, gold, or approved training input.',
                            'Converter POS/morphology origins describe transformations, not an independent audit of historical rule origins.',
                            'Confidence is null and every token remains unreviewed, including tokens without review-queue flags.',
                            'Any supplied evidence file is pinned opaquely; its contents confer no automatic approval or inferred upstream commit.']}


def prepare(build_path: Path, out: Path, evidence: Path | None = None) -> dict:
    out = Path(out)
    if out.exists() or out.is_symlink():
        raise ValueError('seed provenance bundle already exists; never overwrite or reuse it')
    context = _context(Path(build_path), evidence, out)
    out.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.proiel-seed-provenance-', dir=out.parent))
    reserved = False
    created = []
    try:
        digest = hashlib.sha256()
        count = size = 0
        with (stage / 'provenance.jsonl').open('wb') as handle:
            for record in _records(context):
                data = _json(record)
                handle.write(data)
                digest.update(data)
                size += len(data)
                count += 1
            handle.flush()
            os.fsync(handle.fileno())
        manifest = _manifest(context, count, digest.hexdigest(), size)
        with (stage / 'manifest.json').open('wb') as handle:
            handle.write(_json(manifest, pretty=True))
            handle.flush()
            os.fsync(handle.fileno())
        _bindings_unchanged(context)
        out.mkdir()
        reserved = True
        # Exclusive links publish complete bytes. Manifest is the completion marker.
        for name in ('provenance.jsonl', 'manifest.json'):
            os.link(stage / name, out / name)
            created.append(name)
        return manifest
    except BaseException:
        for name in reversed(created):
            target = out / name
            if target.exists() and os.path.samefile(target, stage / name):
                target.unlink()
        if reserved:
            out.rmdir()
        raise
    finally:
        shutil.rmtree(stage)


def verify(build_path: Path, bundle: Path, evidence: Path | None = None) -> dict:
    bundle = Path(bundle)
    if bundle.is_symlink() or not bundle.is_dir() or {p.name for p in bundle.iterdir()} != FILES:
        raise ValueError('seed provenance bundle is missing/incomplete or has unexpected files')
    if any((bundle / name).is_symlink() or not (bundle / name).is_file() for name in FILES):
        raise ValueError('seed provenance entries must be regular non-symlink files')
    supplied = _load(bundle / 'manifest.json')
    if not isinstance(supplied, dict):
        raise ValueError('malformed seed provenance manifest')
    declared_evidence = supplied.get('seed_evidence')
    if declared_evidence is not None:
        if (not isinstance(declared_evidence, dict) or set(declared_evidence) != {'path', 'sha256', 'interpretation'}
                or not isinstance(declared_evidence['path'], str)):
            raise ValueError('malformed seed evidence binding')
        evidence = evidence or Path(declared_evidence['path'])
    elif evidence is not None:
        raise ValueError('bundle did not pin supplied seed evidence')
    context = _context(Path(build_path), evidence, bundle)
    count = size = 0
    digest = hashlib.sha256()
    with (bundle / 'provenance.jsonl').open('rb') as handle:
        for record in _records(context):
            expected = _json(record)
            actual = handle.readline()
            if actual != expected:
                raise ValueError(f'seed provenance row {count + 1}: identity/value/origin/binding mismatch')
            digest.update(actual)
            size += len(actual)
            count += 1
        if handle.read(1):
            raise ValueError('seed provenance contains extra/duplicate token records')
    expected_manifest = _manifest(context, count, digest.hexdigest(), size)
    if supplied != expected_manifest or (bundle / 'manifest.json').read_bytes() != _json(expected_manifest, pretty=True):
        raise ValueError('seed provenance manifest: coverage, source/code/evidence bindings or approval fields differ')
    _bindings_unchanged(context)
    return expected_manifest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('prepare', 'verify'):
        command = commands.add_parser(name)
        command.add_argument('--build-manifest', required=True, type=Path)
        command.add_argument('--bundle', required=True, type=Path)
        command.add_argument('--evidence', type=Path, help='optional opaque evidence file; hash pin only, no approval inference')
    args = parser.parse_args(argv)
    try:
        result = (prepare if args.command == 'prepare' else verify)(args.build_manifest, args.bundle, args.evidence)
    except (ValueError, OSError, ET.ParseError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    print(f"{args.bundle}: {args.command} verified {result['provenance']['records']} unreviewed seed records; no approvals inferred")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
