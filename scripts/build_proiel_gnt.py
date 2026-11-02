#!/usr/bin/env python3
"""Strict seed-only MorphGNT -> PROIEL build with provenance and staged outputs.

IDs are allocated across ALL supplied source files before requested slices.
Existing outputs are refused unless --force is explicit. Every artifact is
staged and validated first; the build manifest is published last. Publication
is atomic per file, not a global transaction across distinct output paths.
The manifest's hashes must match every artifact before the build is complete.
Generated artifacts must remain outside the raw input directory/subtree.
This command certifies neither annotation, licensing, nor full-corpus coverage.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import hashlib
import json
import os
import re
from pathlib import Path
import sys
import tempfile
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'python'))
sys.path.insert(0, str(REPO / 'scripts'))
from morpheus_toolkit import proiel, proiel_input  # noqa: E402
from morpheus_toolkit.proiel import BOOKS, build_source, segment_sentences, validate_source  # noqa: E402
import validate_proiel_gnt as exporter  # noqa: E402
import apply_proiel_conllu as exchange  # noqa: E402

PILOT_PASSAGES = '62:1,66:1,83:1,82:1,87:1,80:1'
DEFAULT_TITLE = 'The Greek New Testament (SBLGNT)'


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _json(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')


def _parse_passages(value: str) -> set[tuple[str, int]]:
    passages = set()
    for item in value.split(','):
        book, separator, chapter = item.strip().partition(':')
        if not separator or book not in BOOKS or not chapter.isascii() or not chapter.isdigit() or int(chapter) < 1:
            raise ValueError(f'bad passage {item!r}; expected known BOOK:positive-CHAPTER')
        passages.add((book, int(chapter)))
    return passages


def _filters(books, passages, tokens):
    books = sorted(set(books or []))
    if any(not isinstance(book, str) or book not in BOOKS for book in books):
        raise ValueError('unknown book filter')
    passages = sorted(set(tuple(p) for p in (passages or [])))
    if any(len(p) != 2 or p[0] not in BOOKS or type(p[1]) is not int or p[1] < 1 for p in passages):
        raise ValueError('passage filters require known book and positive integer chapter')
    available_books = {t.book.code for t in tokens}
    available_passages = {(t.book.code, t.chapter) for t in tokens}
    if set(books) - available_books:
        raise ValueError(f'requested books unavailable in source: {sorted(set(books) - available_books)}')
    if set(passages) - available_passages:
        raise ValueError(f'requested passages unavailable in source: {sorted(set(passages) - available_passages)}')
    if books and any(p[0] not in books for p in passages):
        raise ValueError('requested passages conflict with book filters; no requested passage may be silently dropped')
    return books, passages


def _implementations():
    return {name: {'path': str(Path(path).resolve()), 'sha256': _sha(Path(path).read_bytes())}
            for name, path in {'builder': __file__, 'parser': proiel_input.__file__, 'mapper_validator': proiel.__file__,
                               'conllu_exporter': exporter.__file__, 'exchange_fingerprint': exchange.__file__}.items()}



def _reject_source_namespace(outputs, directory):
    """Keep generated files/directories out of the complete raw input subtree.

    A new output need not alias an existing input to pollute discovery: a
    generated '*-morphgnt.txt' file (or directory) becomes a future source member.
    The stricter subtree boundary also avoids surprising source-folder writes.
    """
    source = Path(directory).resolve()
    for output in outputs:
        target = Path(output).resolve()
        # Existing-ancestor identity also covers Darwin case aliases/bind paths
        # whose resolved spelling does not equal the input directory spelling.
        aliased_ancestor = any(parent.exists() and parent.samefile(source)
                               for parent in (target, *target.parents))
        if target == source or source in target.parents or aliased_ancestor:
            raise ValueError(f'generated outputs must stay outside the raw input directory/subtree: {output}')

def _preflight(outputs, protected, force):
    if len({p.resolve() for p in outputs}) != len(outputs):
        raise ValueError('XML, CoNLL-U, and manifest output paths must be distinct; aliases are refused')
    for index, path in enumerate(outputs):
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f'output must be a regular non-symlink file path: {path}')
        if path.exists() and not force:
            raise ValueError(f'output already exists: {path}; use explicit --force to replace it')
        if any(path.resolve() == p.resolve() or (path.exists() and p.exists() and os.path.samefile(path, p)) for p in protected):
            raise ValueError(f'output aliases a raw source or implementation input: {path}')
        if any(path.exists() and other.exists() and os.path.samefile(path, other) for other in outputs[:index]):
            raise ValueError('output artifacts are aliases of the same existing file')


def _temporary(target, suffix):
    target.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(dir=target.parent, prefix='.proiel-build-', suffix=suffix, delete=False)
    handle.close()
    return Path(handle.name)


def _publish(staged, manifest, force):
    """Per-file publication, marker last; best-effort rollback on I/O failure."""
    previous = {p: p.read_bytes() if p.exists() else None for p in staged}
    expected_hashes = {p: _sha(temporary.read_bytes()) for p, temporary in staged.items()}
    published = []
    marker_removed = False
    try:
        if force and manifest.exists():
            manifest.unlink()  # Never leave the former completion marker over a partial forced replacement.
            marker_removed = True
        for target, temporary in staged.items():  # insertion order: XML, optional view, manifest
            if force:
                os.replace(temporary, target)
            else:
                os.link(temporary, target)  # atomic no-clobber, including a concurrent new output
            published.append(target)
    except OSError as exc:
        rollback_errors = []
        for target in reversed(published):
            try:
                # Do not undo an uncooperative writer's different replacement.
                if _sha(target.read_bytes()) != expected_hashes[target]:
                    rollback_errors.append(f'external change prevented rollback of {target}')
                    continue
                old = previous[target]
                if old is None:
                    target.unlink(missing_ok=True)
                else:
                    backup = _temporary(target, '.rollback')
                    try:
                        backup.write_bytes(old)
                        os.replace(backup, target)
                    finally:
                        backup.unlink(missing_ok=True)
            except OSError as rollback:
                rollback_errors.append(str(rollback))
        if marker_removed and not rollback_errors and previous[manifest] is not None:
            backup = _temporary(manifest, '.rollback')
            try:
                backup.write_bytes(previous[manifest])
                os.replace(backup, manifest)
            finally:
                backup.unlink(missing_ok=True)
        detail = '; '.join(rollback_errors)
        raise OSError(f'build publication failed: {exc}' + (f'; rollback incomplete: {detail}' if detail else '')) from exc


def build(directory: Path, out: Path, *, conllu: Path | None = None, manifest: Path | None = None,
          source_id='sblgnt', title=DEFAULT_TITLE, books=None, passages=None,
          sentence_mode='punctuation', status='unannotated', export_time=None, source_date=None,
          schema: Path | None = None, force=False) -> dict:
    if status != 'unannotated':
        raise ValueError('seed converter produces only unannotated sentences; annotation/review status requires actual annotation')
    if not isinstance(source_id, str) or not source_id.strip():
        raise ValueError('source ID must be nonempty')
    now = datetime.now(timezone.utc)
    export_time = export_time or now.strftime('%Y-%m-%dT%H:%M:%S+00:00')
    source_date = source_date or now.strftime('%Y-%m-%d')
    if len(source_date) != 10:
        raise ValueError('source date must be YYYY-MM-DD')
    date.fromisoformat(source_date)
    if datetime.fromisoformat(export_time.replace('Z', '+00:00')).tzinfo is None:
        raise ValueError('export time requires an explicit timezone')
    directory, out = Path(directory), Path(out)
    conllu = Path(conllu) if conllu is not None else None
    manifest = Path(manifest) if manifest is not None else Path(str(out) + '.build.json')
    implementations = _implementations()
    tokens, _, inventory = proiel_input.strict_source(directory)
    books, passages = _filters(books, passages, tokens)
    all_sentences = segment_sentences(tokens, mode=sentence_mode)
    sentences = [s for s in all_sentences if (not books or s.book.code in books)
                 and (not passages or (s.book.code, s.chapter) in passages)]
    if not sentences:
        raise ValueError('no source sentences matched filters')
    outputs = [out] + ([conllu] if conllu is not None else []) + [manifest]
    _reject_source_namespace(outputs, directory)
    protected = [directory / entry['file'] for entry in inventory] + [Path(row['path']) for row in implementations.values()]
    schema_record = None
    if schema is not None:
        schema = Path(schema)
        schema_record = {'path': str(schema.resolve()), 'sha256': _sha(schema.read_bytes())}
        protected.append(schema)
    _preflight(outputs, protected, force)
    staged = {}
    try:
        staged[out] = _temporary(out, '.xml')
        counts = build_source(sentences, str(staged[out]), source_id=source_id, title=title,
                              status='unannotated', export_time=export_time, source_date=source_date)
        errors = validate_source(str(staged[out]), xsd_path=str(schema) if schema is not None else None)
        if errors:
            raise ValueError('staged XML failed validation: ' + '; '.join(errors))
        if conllu is not None:
            staged[conllu] = _temporary(conllu, '.conllu')
            exporter._write_conllu(ET.parse(staged[out]).getroot(), str(staged[conllu]))
        provenance = {'build_manifest_version': 1, 'state': 'seed_only_unannotated',
                      'licensing_approval': False, 'annotation_approval': False,
                      'input_directory': str(directory.resolve()), 'source_files': inventory,
                      'implementations': implementations, 'schema': schema_record,
                      'config': {'source_id': source_id, 'title': title, 'status': 'unannotated',
                                 'sentence_mode': sentence_mode, 'books': books,
                                 'passages': [list(p) for p in passages],
                                 'export_time': export_time, 'source_date': source_date},
                      'counts': {**counts, 'source_tokens': len(tokens), 'source_sentences': len(all_sentences)},
                      'outputs': {('xml' if p == out else 'conllu'): {'path': str(p.resolve()),
                                  'sha256': _sha(t.read_bytes()), 'bytes': t.stat().st_size} for p, t in staged.items()},
                      'runtime': {'python': sys.version, 'platform': sys.platform},
                      'limitations': ['IDs are allocated over the complete supplied inventory before filtering; partial inventories are separate source versions.',
                                      'No annotation, license approval, or canonical registry across later boundary/input edits is certified.',
                                      'Publication is atomic per file, not across all paths. This manifest is published last; its output hashes determine completeness.']}
        staged[manifest] = _temporary(manifest, '.json')
        staged[manifest].write_bytes(_json(provenance))
        proiel_input.verify_inventory(directory, inventory)
        if _implementations() != implementations or (schema is not None and _sha(schema.read_bytes()) != schema_record['sha256']):
            raise ValueError('build implementation or schema changed during preparation')
        _preflight(outputs, protected, force)
        _publish(staged, manifest, force)
        return provenance
    finally:
        for temporary in staged.values():
            temporary.unlink(missing_ok=True)



def _read_manifest(path):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f'build manifest contains duplicate field {key!r}')
            result[key] = value
        return result
    def constant(value):
        raise ValueError(f'build manifest contains non-finite JSON value {value}')
    return json.loads(Path(path).read_bytes(), object_pairs_hook=pairs, parse_constant=constant)


def _digest(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value) is not None


def _bound_path(value, component):
    if not isinstance(value, str) or not value or not Path(value).is_absolute():
        raise ValueError(f'{component}: expected an absolute recorded path')
    return Path(value)


def _read_bound(path, checksum, component):
    if not _digest(checksum):
        raise ValueError(f'{component}: malformed SHA256 binding')
    if not path.is_file():
        raise ValueError(f'{component}: recorded file is missing/not regular: {path}')
    data = path.read_bytes()
    if _sha(data) != checksum:
        raise ValueError(f'{component}: SHA256 drift: {path}')
    return data


def verify_build_manifest(manifest_path: Path) -> dict:
    """Read-only verification of inputs, implementation/schema pins and outputs.

    No staging, output publication, repair, status promotion or filesystem lock
    is performed. A marker file alone never establishes artifact completeness.
    """
    manifest_path = Path(manifest_path)
    record = _read_manifest(manifest_path)
    required = {'build_manifest_version', 'state', 'licensing_approval', 'annotation_approval',
                'input_directory', 'source_files', 'implementations', 'schema', 'config',
                'counts', 'outputs', 'runtime', 'limitations'}
    if not isinstance(record, dict) or set(record) != required:
        raise ValueError('build manifest has malformed/missing/unknown top-level fields')
    if type(record['build_manifest_version']) is not int or record['build_manifest_version'] != 1:
        raise ValueError('unsupported build manifest version')
    if (record['state'] != 'seed_only_unannotated' or record['licensing_approval'] is not False
            or record['annotation_approval'] is not False):
        raise ValueError('build manifest is not an unapproved unannotated-seed build')
    runtime = record['runtime']
    if (not isinstance(runtime, dict) or set(runtime) != {'python', 'platform'}
            or any(not isinstance(v, str) or not v for v in runtime.values())):
        raise ValueError('build manifest runtime record is malformed')
    if (not isinstance(record['limitations'], list) or not record['limitations']
            or any(not isinstance(v, str) for v in record['limitations'])):
        raise ValueError('build manifest limitations are malformed')
    supplied = record['implementations']
    current = _implementations()
    if not isinstance(supplied, dict) or set(supplied) != set(current):
        raise ValueError('build manifest implementation pins are malformed/missing')
    for name, pin in supplied.items():
        if (not isinstance(pin, dict) or set(pin) != {'path', 'sha256'}
                or not isinstance(pin['path'], str) or not _digest(pin['sha256'])):
            raise ValueError(f'implementation {name}: malformed pin')
        if pin != current[name]:
            raise ValueError(f'implementation {name}: path or SHA256 drift')
    directory = _bound_path(record['input_directory'], 'raw source inventory')
    inventory = record['source_files']
    if not isinstance(inventory, list) or not inventory:
        raise ValueError('raw source inventory is malformed/empty')
    for entry in inventory:
        if (not isinstance(entry, dict) or set(entry) != {'file', 'sha256', 'bytes', 'rows'}
                or not isinstance(entry['file'], str) or not _digest(entry['sha256'])
                or any(type(entry[k]) is not int or entry[k] < 0 for k in ('bytes', 'rows'))):
            raise ValueError('raw source inventory contains a malformed file binding')
    tokens, _, actual_inventory = proiel_input.strict_source(directory)
    if actual_inventory != inventory:
        raise ValueError('raw source inventory: file membership, SHA256, byte count or row count drift')
    config = record['config']
    config_keys = {'source_id', 'title', 'status', 'sentence_mode', 'books', 'passages', 'export_time', 'source_date'}
    if not isinstance(config, dict) or set(config) != config_keys:
        raise ValueError('build configuration is malformed/missing fields')
    if (any(not isinstance(config[k], str) for k in config_keys - {'books', 'passages'})
            or not config['source_id'].strip() or config['status'] != 'unannotated'
            or config['sentence_mode'] not in {'punctuation', 'verse'}
            or not isinstance(config['books'], list) or any(not isinstance(b, str) for b in config['books'])
            or not isinstance(config['passages'], list)
            or any(not isinstance(p, list) or len(p) != 2 or not isinstance(p[0], str) or type(p[1]) is not int for p in config['passages'])):
        raise ValueError('build configuration has invalid seed/filter values')
    if len(config['source_date']) != 10:
        raise ValueError('build configuration source date is malformed')
    date.fromisoformat(config['source_date'])
    if datetime.fromisoformat(config['export_time'].replace('Z', '+00:00')).tzinfo is None:
        raise ValueError('build configuration export time requires a timezone')
    books, passages = _filters(config['books'], config['passages'], tokens)
    if books != config['books'] or [list(p) for p in passages] != config['passages']:
        raise ValueError('build configuration filters are not canonical/unique')
    all_sentences = segment_sentences(tokens, mode=config['sentence_mode'])
    selected = [s for s in all_sentences if (not books or s.book.code in books)
                and (not passages or (s.book.code, s.chapter) in passages)]
    schema_pin = record['schema']
    schema = None
    protected = [directory / entry['file'] for entry in inventory] + [Path(pin['path']) for pin in current.values()]
    if schema_pin is not None:
        if not isinstance(schema_pin, dict) or set(schema_pin) != {'path', 'sha256'}:
            raise ValueError('schema: malformed pin')
        schema = _bound_path(schema_pin['path'], 'schema')
        _read_bound(schema, schema_pin['sha256'], 'schema')
        protected.append(schema)
    outputs = record['outputs']
    if not isinstance(outputs, dict) or set(outputs) not in ({'xml'}, {'xml', 'conllu'}):
        raise ValueError('build manifest artifact entries are malformed/missing/unknown')
    paths = {}
    for name, pin in outputs.items():
        if (not isinstance(pin, dict) or set(pin) != {'path', 'sha256', 'bytes'}
                or not _digest(pin['sha256']) or type(pin['bytes']) is not int or pin['bytes'] < 0):
            raise ValueError(f'output {name}: malformed artifact binding')
        paths[name] = _bound_path(pin['path'], f'output {name}')
        if not paths[name].is_file():
            raise ValueError(f'output {name}: recorded artifact is missing/not regular')
    _reject_source_namespace([*paths.values(), manifest_path], directory)
    _preflight([*paths.values(), manifest_path], protected, True)
    raw_outputs = {}
    for name, path in paths.items():
        data = _read_bound(path, outputs[name]['sha256'], f'output {name}')
        if len(data) != outputs[name]['bytes']:
            raise ValueError(f'output {name}: byte count differs')
        raw_outputs[name] = data
    root = ET.fromstring(raw_outputs['xml'])
    errors = validate_source(str(paths['xml']), xsd_path=str(schema) if schema is not None else None)
    if errors:
        raise ValueError('output xml: structural/schema validation failed: ' + '; '.join(errors))
    sources = root.findall('source')
    if (root.get('schema-version') != '2.1' or root.get('export-time') != config['export_time']
            or len(sources) != 1 or sources[0].get('id') != config['source_id'] or sources[0].get('language') != 'grc'
            or (sources[0].findtext('title') or '') != config['title']
            or sources[0].findtext('date') != config['source_date']):
        raise ValueError('output xml: source identity/version/configuration differs')
    sentences = root.findall('.//sentence')
    xml_tokens = root.findall('.//token')
    if (any(s.get('status') != 'unannotated' for s in sentences)
            or any(t.get('form') is None or any(k in t.attrib for k in ('head-id', 'relation', 'information-status', 'empty-token-sort'))
                   or len(t) for t in xml_tokens)):
        raise ValueError('output xml: contains annotation/empty nodes instead of an unannotated seed')
    membership = [(s.get('id'), [t.get('id') for t in s.findall('token')]) for s in sentences]
    expected_membership = [(str(s.canonical_id), [str(t.canonical_id) for t in s.tokens]) for s in selected]
    if membership != expected_membership:
        raise ValueError('output xml: canonical sentence/token membership differs from bound input/filter')
    expected_counts = {'divs': len(sources[0].findall('div')), 'sentences': len(sentences), 'tokens': len(xml_tokens),
                       'empty': 0, 'source_tokens': len(tokens), 'source_sentences': len(all_sentences)}
    counts = record['counts']
    if (not isinstance(counts, dict) or set(counts) != set(expected_counts)
            or any(type(value) is not int or value < 0 for value in counts.values()) or counts != expected_counts):
        raise ValueError('build manifest counts differ from exact input/output coverage')
    if 'conllu' in raw_outputs:
        lines = raw_outputs['conllu'].decode('utf-8').splitlines()
        rows = [line.split('\t') for line in lines if line and not line.startswith('#')]
        fingerprint = f'# source_sha256 = {exchange.source_fingerprint(root)}'
        if (lines.count(fingerprint) != 1 or len(rows) != len(xml_tokens) or any(len(row) != 10 for row in rows)):
            raise ValueError('output conllu: source fingerprint, token count or row structure differs')
    # Detect drift during this read-only audit as well as before it started.
    proiel_input.verify_inventory(directory, inventory)
    if _implementations() != current:
        raise ValueError('implementation changed during build verification')
    if schema is not None:
        _read_bound(schema, schema_pin['sha256'], 'schema')
    for name, path in paths.items():
        _read_bound(path, outputs[name]['sha256'], f'output {name}')
    if _read_manifest(manifest_path) != record:
        raise ValueError('build manifest changed during verification')
    return record

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify-manifest', type=Path, help='read-only verify a completed build; conflicts with all build flags')
    parser.add_argument('--morphgnt-dir', default=os.environ.get('MORPHGNT_DIR'))
    parser.add_argument('--out', default='tmp/proiel/sblgnt.xml')
    parser.add_argument('--conllu')
    parser.add_argument('--manifest', help='completion/provenance JSON (default OUT.build.json)')
    parser.add_argument('--force', action='store_true', help='explicitly replace existing regular output artifacts')
    parser.add_argument('--source-id', default='sblgnt')
    parser.add_argument('--title', default=DEFAULT_TITLE)
    parser.add_argument('--status', default='unannotated', choices=['unannotated', 'annotated', 'reviewed'])
    parser.add_argument('--sentence-mode', default='punctuation', choices=['punctuation', 'verse'])
    parser.add_argument('--books')
    parser.add_argument('--passages')
    parser.add_argument('--pilot', action='store_true')
    parser.add_argument('--schema', help='optional XSD required to pass if supplied')
    parser.add_argument('--export-time')
    parser.add_argument('--source-date')
    parser.add_argument('--quiet', action='store_true')
    raw_args = list(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(raw_args)
    try:
        if args.verify_manifest is not None:
            if sum(item.partition('=')[0] == '--verify-manifest' for item in raw_args) != 1:
                raise ValueError('supply exactly one --verify-manifest input')
            build_flags = {'--morphgnt-dir', '--out', '--conllu', '--manifest', '--force', '--source-id', '--title',
                           '--status', '--sentence-mode', '--books', '--passages', '--pilot', '--schema', '--export-time', '--source-date'}
            conflicts = sorted({item.partition('=')[0] for item in raw_args} & build_flags)
            if conflicts:
                raise ValueError('read-only --verify-manifest conflicts with build arguments: ' + ', '.join(conflicts))
            verify_build_manifest(args.verify_manifest)
            if not args.quiet:
                print(f'{args.verify_manifest}: verified source/code/schema and all output hashes; no files modified')
            return 0
        if not args.morphgnt_dir:
            parser.error('--morphgnt-dir or MORPHGNT_DIR is required')
        if args.passages is not None and args.pilot:
            raise ValueError('use --passages or --pilot, not both')
        books = [b.strip() for b in args.books.split(',')] if args.books is not None else None
        passages = _parse_passages(args.passages if args.passages is not None else PILOT_PASSAGES) if args.passages is not None or args.pilot else None
        result = build(Path(args.morphgnt_dir), Path(args.out), conllu=Path(args.conllu) if args.conllu else None,
                       manifest=Path(args.manifest) if args.manifest else None, source_id=args.source_id, title=args.title,
                       books=books, passages=passages, sentence_mode=args.sentence_mode, status=args.status,
                       export_time=args.export_time, source_date=args.source_date,
                       schema=Path(args.schema) if args.schema else None, force=args.force)
    except (ValueError, OSError, ET.ParseError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    if not args.quiet:
        print(f"{args.out}: {result['counts']['tokens']} unannotated tokens; provenance manifest published last")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
