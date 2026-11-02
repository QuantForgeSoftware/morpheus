#!/usr/bin/env python3
"""Prepare and verify immutable PROIEL worker input manifests.

Examples::

    scripts/proiel_batch.py prepare --xml tmp/proiel/pilot.xml \
        --guidelines docs/proiel-gnt-guidelines.md --out tmp/proiel/job-a/manifest.json
    scripts/proiel_batch.py verify tmp/proiel/job-a/manifest.json \
        --xml tmp/proiel/pilot.xml

A manifest pins exact source bytes, schema version and ordered sentence/token
identities. Give each worker its own output directory. This tool never edits
accepted annotations, approves training inputs, or determines licensing.

Optional --allowed-inputs JSON is an explicit array of local input declarations:
[{"path": "relative/to/allowlist.json", "sha256": "expected digest", ...}].
Every declared digest must match. Other declaration fields are retained without
interpretation; they do not become license approval. No supplied list means no
additional allowed inputs. Verification checks these files and any pinned manual
again. Manifest JSON is immutable and bound to a deterministic batch ID.
"""
from __future__ import annotations

import argparse
import hashlib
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


VERSION = 1
_DIGEST = re.compile(r'[a-f0-9]{64}\Z')


def _read_file(path: Path) -> bytes:
    if not path.is_file():
        raise ValueError(f'not a regular input file: {path}')
    return path.read_bytes()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')


def _load_json(path: Path):
    def unique_pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f'duplicate JSON key: {key}')
            result[key] = value
        return result
    def reject_constant(value):
        raise ValueError(f'non-finite JSON number: {value}')
    return json.loads(_read_file(path), object_pairs_hook=unique_pairs, parse_constant=reject_constant)


def _source_snapshot(path: Path) -> dict:
    data = _read_file(path)
    # Validate before exposing a malformed graph/identity set to a worker.
    errors = validate_source(str(path))
    if errors:
        raise ValueError('invalid PROIEL source: ' + '; '.join(errors))
    if _read_file(path) != data:
        raise ValueError('source changed while preparing snapshot')
    root = ET.fromstring(data)
    if root.get('schema-version') != '2.1':
        raise ValueError('batch exchange requires PROIEL schema-version 2.1')
    sources = []
    for source in root.findall('source'):
        if not source.get('id'):
            raise ValueError('source must have an explicit nonempty ID')
        sentences = source.findall('./div/sentence')
        if not sentences or any(not sentence.findall('token') for sentence in sentences):
            raise ValueError('batch source must contain nonempty sentences')
        sources.append({
            'source_id': source.get('id'),
            'sentences': [{'sentence_id': sentence.get('id'),
                           'token_ids': [token.get('id') for token in sentence.findall('token')]}
                          for sentence in source.findall('./div/sentence')],
        })
    return {'sha256': _sha256(data), 'schema_version': root.get('schema-version'), 'sources': sources}


def _pinned_file(path: Path) -> dict:
    path = path.resolve()
    return {'path': str(path), 'sha256': _sha256(_read_file(path))}


def _allowed_inputs(path: Path | None) -> list[dict]:
    if path is None:
        return []
    supplied = _load_json(path)
    if not isinstance(supplied, list):
        raise ValueError('allowed-inputs JSON must be an array of declarations')
    entries = []
    seen = set()
    for declaration in supplied:
        if not isinstance(declaration, dict) or not isinstance(declaration.get('path'), str):
            raise ValueError('each allowed-input declaration needs a local path')
        expected = declaration.get('sha256')
        if not isinstance(expected, str) or not _DIGEST.fullmatch(expected):
            raise ValueError('each allowed-input declaration needs an explicit lowercase SHA-256')
        candidate = Path(declaration['path'])
        if not candidate.is_absolute():
            candidate = path.parent / candidate
        entry = {**declaration, **_pinned_file(candidate)}
        if entry['sha256'] != expected:
            raise ValueError(f'allowed input checksum mismatch: {candidate}')
        if entry['path'] in seen:
            raise ValueError(f'duplicate allowed input path: {candidate}')
        seen.add(entry['path'])
        entries.append(entry)
    return entries


def _batch_id(payload: dict) -> str:
    return 'proiel-' + _sha256(_json_bytes(payload))


def prepare(xml: Path, out: Path, guidelines: Path | None = None,
            allowed_inputs: Path | None = None) -> dict:
    """Create an immutable manifest, or accept a byte-identical existing one."""
    payload = {'manifest_version': VERSION, 'source': _source_snapshot(xml),
               'guidelines': _pinned_file(guidelines) if guidelines else None,
               'allowed_inputs': _allowed_inputs(allowed_inputs)}
    manifest = {**payload, 'batch_id': _batch_id(payload)}
    data = _json_bytes(manifest)
    # Exclusive hard-link publication prevents concurrent prepares from replacing
    # another worker's manifest. Temporary bytes never appear at the final path.
    out.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=out.parent, prefix='.proiel-manifest-', delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temporary, out)
        except FileExistsError:
            if out.is_symlink() or not out.is_file() or out.read_bytes() != data:
                raise ValueError(f'immutable manifest already exists with different content: {out}')
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return manifest


def verify(manifest_path: Path, xml: Path, guidelines: Path | None = None) -> dict:
    """Check manifest integrity and exact current source/manual/allowed inputs."""
    manifest = _load_json(manifest_path)
    required = {'manifest_version', 'batch_id', 'source', 'guidelines', 'allowed_inputs'}
    if not isinstance(manifest, dict) or set(manifest) != required:
        raise ValueError('malformed manifest fields')
    if type(manifest['manifest_version']) is not int or manifest['manifest_version'] != VERSION:
        raise ValueError('unsupported manifest version')
    payload = {key: value for key, value in manifest.items() if key != 'batch_id'}
    if manifest['batch_id'] != _batch_id(payload):
        raise ValueError('manifest batch ID does not match its contents')
    if manifest['source'] != _source_snapshot(xml):
        raise ValueError('stale source: checksum, schema, or sentence/token identities differ')
    manual = manifest['guidelines']
    if manual is not None:
        if not isinstance(manual, dict) or set(manual) != {'path', 'sha256'} or not isinstance(manual['path'], str):
            raise ValueError('malformed guidelines entry')
        current = _pinned_file(guidelines or Path(manual['path']))
        if current['sha256'] != manual['sha256']:
            raise ValueError('stale guidelines checksum')
    elif guidelines is not None:
        raise ValueError('manifest does not pin guidelines')
    allowed = manifest['allowed_inputs']
    if not isinstance(allowed, list):
        raise ValueError('malformed allowed inputs')
    seen = set()
    for entry in allowed:
        if not isinstance(entry, dict) or not isinstance(entry.get('path'), str):
            raise ValueError('malformed allowed input entry')
        if entry['path'] in seen:
            raise ValueError('duplicate allowed input path')
        seen.add(entry['path'])
        if _pinned_file(Path(entry['path']))['sha256'] != entry.get('sha256'):
            raise ValueError(f"stale allowed input: {entry['path']}")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    create = commands.add_parser('prepare', help='pin immutable worker inputs; never approve rights or edit accepted data')
    create.add_argument('--xml', type=Path, required=True)
    create.add_argument('--out', type=Path, required=True, help='new manifest, normally in an isolated worker directory')
    create.add_argument('--guidelines', type=Path, help='optional manual to hash')
    create.add_argument('--allowed-inputs', type=Path, help='explicit JSON declarations with local paths and expected SHA-256 values')
    check = commands.add_parser('verify', help='reject stale source, manual, declared input, or changed manifest')
    check.add_argument('manifest', type=Path)
    check.add_argument('--xml', type=Path, required=True)
    check.add_argument('--guidelines', type=Path, help='optional relocated manual; checksum must match')
    args = parser.parse_args(argv)
    try:
        if args.command == 'prepare':
            result = prepare(args.xml, args.out, args.guidelines, args.allowed_inputs)
        else:
            result = verify(args.manifest, args.xml, args.guidelines)
    except (ValueError, OSError, ET.ParseError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    print(f"{result['batch_id']}: {args.command} OK")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
