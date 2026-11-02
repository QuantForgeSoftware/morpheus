#!/usr/bin/env python3
"""Prepare/verify TWO isolated DRAFT human-overlap task packs.

Only clean full baseline XML, the draft pilot selection, a common manual and two
caller-declared actor IDs are accepted. No submissions or suggestions are inputs.
Each pack holds full context XML, the common manual, and its own assignment;
steward.json is separate and published last as the bundle completion marker.
No human pilot is started, no human is qualified, and no gold/independence is
certified. Identical seed morphology/lemmas/POS and sentence boundaries remain
visible to both annotators; they are not independent annotations of those seeds.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'python'))
sys.path.insert(0, str(REPO / 'scripts'))
from morpheus_toolkit.proiel import _add_annotation  # noqa: E402
from morpheus_toolkit.proiel_xml import parse_xml  # noqa: E402
from prepare_proiel_pilot import _bytes, _load_json, verify as verify_pilot  # noqa: E402

ACTOR = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.@-]{0,127}\Z')
TOKEN_FIELDS = {'id', 'form', 'lemma', 'part-of-speech', 'morphology', 'citation-part',
                'presentation-after', 'presentation-before'}
SOURCE_HEADERS = {'title', 'author', 'citation-part', 'principal', 'date', 'license',
                  'license-url', 'reference-system', 'editor', 'electronic-text-title',
                  'electronic-text-original-url'}
PACK_FILES = {'base.xml', 'guidelines.md', 'assignment.json'}
LIMITATIONS = [
    'Draft and unfrozen; no annotator qualification, protocol approval, independent submissions, adjudication, or gold is certified.',
    'Both actors receive identical seed morphology, lemmas, POS and initial sentence boundaries; these seeds are not independently generated.',
    'The full baseline is provided as discourse/registry context; annotate only the listed whole sentences.',
    'Keep submissions and any parser/AI proposals outside these immutable task-input packs and isolated from the other annotator.',
    'Steward-controlled blinding, label access controls, and human scheduling remain separate unestablished requirements.',
]


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _signature(node):
    return (node.tag, sorted(node.attrib.items()), (node.text or '').strip(),
            tuple(_signature(child) for child in node))


def _clean_baseline(root: ET.Element) -> None:
    """Accept the initial converter's metadata and seeds, never strip answers."""
    if any(not isinstance(node.tag, str) for node in root.iter()):
        raise ValueError('clean baseline must not contain comments/PIs or embedded provenance notes')
    for node in root.iter():
        if (node.tail or '').strip() or ((node.text or '').strip() and node.tag not in SOURCE_HEADERS):
            raise ValueError('unsupported mixed text/annotation suggestions in clean baseline')
    if set(root.attrib) != {'export-time', 'schema-version'}:
        raise ValueError('unsupported root provenance/metadata in clean baseline')
    if [node.tag for node in root] != ['annotation', 'source']:
        raise ValueError('clean baseline requires only standard annotation definitions and one source')
    definitions = ET.Element('proiel')
    _add_annotation(definitions)
    if _signature(root.find('annotation')) != _signature(definitions.find('annotation')):
        raise ValueError('unexpected annotation definitions or suggestions in baseline')
    source = root.find('source')
    if set(source.attrib) != {'id', 'language'}:
        raise ValueError('unsupported source provenance/metadata in clean baseline')
    headers = [node for node in source if node.tag != 'div']
    if {node.tag for node in headers} != SOURCE_HEADERS or len(headers) != len(SOURCE_HEADERS):
        raise ValueError('unexpected source header/missing baseline attribution metadata')
    if any(node.attrib or len(node) for node in headers):
        raise ValueError('unsupported nested source provenance/metadata')
    for div in source.findall('div'):
        if set(div.attrib) != {'id'} or any(node.tag not in {'title', 'sentence'} for node in div):
            raise ValueError('unsupported chapter metadata/suggestions')
        titles = div.findall('title')
        if len(titles) != 1 or titles[0].attrib or len(titles[0]):
            raise ValueError('unsupported chapter title metadata')
        for sentence in div.findall('sentence'):
            if set(sentence.attrib) != {'id', 'status'} or sentence.get('status') != 'unannotated':
                raise ValueError('source contains annotation status/provenance; require a clean unannotated baseline')
            if (sentence.text or '').strip() or any(node.tag != 'token' for node in sentence):
                raise ValueError('source sentence contains annotation notes/suggestions')
            for token in sentence.findall('token'):
                if set(token.attrib) - TOKEN_FIELDS or len(token) or (token.text or '').strip():
                    raise ValueError('source contains syntax/info/empty/provenance/child annotations; refuse contaminated baseline')


def _actors(actors) -> tuple[str, str]:
    if not isinstance(actors, (list, tuple)) or len(actors) != 2 or any(not isinstance(a, str) or not ACTOR.fullmatch(a) for a in actors):
        raise ValueError('supply exactly two nonempty simple annotator IDs (1-128 ASCII identifier characters)')
    if actors[0].casefold() == actors[1].casefold():
        raise ValueError('annotator IDs must be distinct; IDs do not establish distinct qualified humans')
    return tuple(actors)


def _expected(xml: Path, pilot_path: Path, guidelines: Path, actors) -> tuple[dict, list[dict], bytes, bytes, bytes]:
    actors = _actors(actors)
    source_bytes, manual_bytes, pilot_bytes = xml.read_bytes(), guidelines.read_bytes(), pilot_path.read_bytes()
    if not manual_bytes.decode('utf-8').strip():
        raise ValueError('current common guidelines must be nonempty UTF-8 text')
    root = parse_xml(source_bytes)
    _clean_baseline(root)
    pilot = verify_pilot(pilot_path, xml, guidelines)
    if pilot.get('guidelines') is None:
        raise ValueError('pilot must pin the current common annotation manual')
    if _sha(source_bytes) != pilot['source']['sha256'] or _sha(manual_bytes) != pilot['guidelines']['sha256']:
        raise ValueError('source/manual changed while checking pilot bindings')
    assigned = {sid for c in pilot['chapters'] for sid in c['independent_overlap_proposal']['sentence_ids']}
    sentences = [{'sentence_id': sentence.get('id'), 'token_ids': [token.get('id') for token in sentence.findall('token')]}
                 for sentence in root.findall('.//sentence') if sentence.get('id') in assigned]
    if not assigned or len(sentences) != len(assigned):
        raise ValueError('pilot overlap assignment has missing/duplicate source sentences')
    token_ids = [tid for row in sentences for tid in row['token_ids']]
    if len(token_ids) != len(set(token_ids)) or len(token_ids) != pilot['counts']['independent_overlap_surface_tokens']:
        raise ValueError('pilot overlap token coverage differs from the clean full baseline')
    workset = {'source_id': pilot['source']['source_id'], 'source_sha256': _sha(source_bytes),
               'guidelines_sha256': _sha(manual_bytes), 'pilot_manifest_sha256': _sha(pilot_bytes),
               'sentences': sentences, 'sentence_count': len(sentences), 'surface_tokens': len(token_ids)}
    workset_sha = _sha(_bytes(workset))
    assignments = []
    pack_records = []
    for index, actor in enumerate(actors, 1):
        payload = {'assignment_version': 1, 'state': 'draft_unfrozen', 'declared_annotator_id': actor,
                   'qualified_human_approval': None, 'independence_certified': False,
                   'workset': workset, 'workset_sha256': workset_sha,
                   'assignment_hash_scope': 'canonical JSON payload excluding assignment_sha256',
                   'limitations': list(LIMITATIONS)}
        assignment = {**payload, 'assignment_sha256': _sha(_bytes(payload))}
        assignments.append(assignment)
        pack_records.append({'directory': f'annotator-{index}', 'declared_annotator_id': actor,
                             'assignment_payload_sha256': assignment['assignment_sha256'],
                             'files': {'base.xml': _sha(source_bytes), 'guidelines.md': _sha(manual_bytes),
                                       'assignment.json': _sha(_bytes(assignment))}})
    steward_payload = {'bundle_version': 1, 'state': 'draft_unfrozen', 'human_approval': None,
                       'pilot_manifest_id': pilot['manifest_id'], 'pilot_manifest_sha256': _sha(pilot_bytes),
                       'source_sha256': _sha(source_bytes), 'guidelines_sha256': _sha(manual_bytes),
                       'workset': workset, 'shared_workset_sha256': workset_sha, 'sentence_count': len(sentences),
                       'surface_tokens': len(token_ids), 'packs': pack_records,
                       'limitations': list(LIMITATIONS)}
    steward = {**steward_payload, 'bundle_id': 'proiel-overlap-' + _sha(_bytes(steward_payload))}
    if xml.read_bytes() != source_bytes or guidelines.read_bytes() != manual_bytes or pilot_path.read_bytes() != pilot_bytes:
        raise ValueError('source/manual/pilot manifest changed while preparing tasks')
    return steward, assignments, source_bytes, manual_bytes, pilot_bytes


def prepare(xml: Path, pilot_path: Path, guidelines: Path, out_dir: Path, actors) -> dict:
    """Reserve a new bundle exclusively; steward.json is the completion marker."""
    if out_dir.exists() or out_dir.is_symlink():
        raise ValueError('task bundle output already exists; never overwrite or reuse it')
    steward, assignments, source_bytes, manual_bytes, pilot_bytes = _expected(xml, pilot_path, guidelines, actors)
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.proiel-overlap-', dir=out_dir.parent))
    reserved = published = False
    try:
        for index, assignment in enumerate(assignments, 1):
            pack = stage / f'annotator-{index}'
            pack.mkdir()
            (pack / 'base.xml').write_bytes(source_bytes)
            (pack / 'guidelines.md').write_bytes(manual_bytes)
            (pack / 'assignment.json').write_bytes(_bytes(assignment))
        (stage / 'steward.json').write_bytes(_bytes(steward))
        if xml.read_bytes() != source_bytes or guidelines.read_bytes() != manual_bytes or pilot_path.read_bytes() != pilot_bytes:
            raise ValueError('source/manual/pilot manifest changed before task publication')
        out_dir.mkdir()
        reserved = True
        for name in ('annotator-1', 'annotator-2', 'steward.json'):
            os.replace(stage / name, out_dir / name)
        published = True
        return steward
    finally:
        shutil.rmtree(stage)
        if reserved and not published:
            for name in ('annotator-1', 'annotator-2'):
                pack = out_dir / name
                if pack.exists():
                    shutil.rmtree(pack)
            (out_dir / 'steward.json').unlink(missing_ok=True)
            out_dir.rmdir()


def verify(out_dir: Path, xml: Path, pilot_path: Path, guidelines: Path) -> dict:
    """Verify against current bound inputs, not merely self-declared file hashes."""
    if out_dir.is_symlink() or not out_dir.is_dir() or {p.name for p in out_dir.iterdir()} != {'annotator-1', 'annotator-2', 'steward.json'}:
        raise ValueError('incomplete or unexpected task bundle inventory')
    if (out_dir / 'steward.json').is_symlink():
        raise ValueError('steward record must be a regular owned bundle file')
    steward = _load_json(out_dir / 'steward.json')
    if not isinstance(steward, dict) or not isinstance(steward.get('packs'), list) or len(steward['packs']) != 2:
        raise ValueError('malformed steward task record')
    try:
        actors = [row['declared_annotator_id'] for row in steward['packs']]
    except (KeyError, TypeError):
        raise ValueError('malformed steward actor records') from None
    expected, assignments, source_bytes, manual_bytes, _ = _expected(xml, pilot_path, guidelines, actors)
    if steward != expected:
        raise ValueError('altered/stale steward bindings or overlap assignments')
    for index, assignment in enumerate(assignments, 1):
        pack = out_dir / f'annotator-{index}'
        if pack.is_symlink() or not pack.is_dir() or {p.name for p in pack.iterdir()} != PACK_FILES:
            raise ValueError('unexpected/missing annotator pack files; submissions/suggestions must stay separate')
        for name, data in {'base.xml': source_bytes, 'guidelines.md': manual_bytes, 'assignment.json': _bytes(assignment)}.items():
            path = pack / name
            if path.is_symlink() or not path.is_file() or path.read_bytes() != data:
                raise ValueError(f'altered/stale task input or assignment: annotator-{index}/{name}')
    return steward


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('prepare', 'verify'):
        command = commands.add_parser(name)
        command.add_argument('--xml', required=True, type=Path)
        command.add_argument('--pilot', required=True, type=Path)
        command.add_argument('--guidelines', required=True, type=Path)
        command.add_argument('--bundle', required=True, type=Path)
        if name == 'prepare':
            command.add_argument('--annotator', action='append', required=True, help='repeat exactly twice with distinct caller-declared IDs')
    args = parser.parse_args(argv)
    try:
        if args.command == 'prepare':
            result = prepare(args.xml, args.pilot, args.guidelines, args.bundle, args.annotator)
        else:
            result = verify(args.bundle, args.xml, args.pilot, args.guidelines)
    except (ValueError, OSError, ET.ParseError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    print(f"{result['bundle_id']}: draft {args.command} OK; {result['surface_tokens']} assigned tokens per actor; no human independence certified")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
