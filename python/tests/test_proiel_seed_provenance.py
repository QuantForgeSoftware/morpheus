"""All-token baseline provenance with explicit seed/mapping origins, synthetic only."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / 'scripts'))
import build_proiel_gnt as BUILD
import review_proiel_mapping as QUEUE

spec = importlib.util.spec_from_file_location('seed_provenance_test', REPO / 'scripts/proiel_seed_provenance.py')
SEED = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = SEED
spec.loader.exec_module(SEED)


def sha(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def builds(tmp_path):
    raw = tmp_path / 'raw'
    raw.mkdir()
    (raw / '61-test-morphgnt.txt').write_text(
        '010101 N- ----NSM- λόγος λόγος λόγος λόγος\n'
        '010101 V- 3PAI-S-- ἐστίν. ἐστίν. ἐστίν εἰμί\n')
    (raw / '62-test-morphgnt.txt').write_text(
        '020101 P- -------- ἐν. ἐν. ἐν ἐν\n\n'
        '020201 C- -------- καί. καί. καί καί\n')
    records = {}
    for name, filters in [('full', []), ('pilot', ['--books', '62', '--passages', '62:1'])]:
        xml = tmp_path / (name + '.xml')
        assert BUILD.main(['--morphgnt-dir', str(raw), '--out', str(xml), '--quiet',
                           '--export-time', '2026-11-02T12:00:00+00:00', '--source-date', '2026-11-02', *filters]) == 0
        records[name] = Path(str(xml) + '.build.json')
    return raw, records, tmp_path


def rows(bundle):
    return [json.loads(line) for line in (bundle / 'provenance.jsonl').read_bytes().splitlines()]


def test_every_surface_token_including_unflagged_has_exact_distinct_origins(builds):
    raw, manifests, tmp = builds
    bundle = tmp / 'provenance'
    before = {path: path.read_bytes() for path in tmp.rglob('*') if path.is_file()}
    manifest = SEED.prepare(manifests['full'], bundle)
    assert SEED.verify(manifests['full'], bundle) == manifest
    records = rows(bundle)
    assert len(records) == manifest['provenance']['records'] == 4
    assert [row['token_id'] for row in records] == ['1', '2', '3', '4']
    assert records[-1]['raw_input']['line'] == 3
    assert records[2]['raw_input']['reference'] == '020101'
    flagged = QUEUE.prepare(raw, tmp / 'review')
    flags = {json.loads(line)['token_id'] for line in (tmp / 'review' / 'queue.jsonl').read_bytes().splitlines()}
    assert flagged['summary']['flagged_tokens'] < len(records)
    assert '3' not in flags and '3' in {row['token_id'] for row in records}
    xml = ET.parse(tmp / 'full.xml')
    tokens = {node.get('id'): node for node in xml.findall('.//token')}
    for row in records:
        assert row['review_status'] == 'unreviewed'
        assert row['confidence'] is None
        assert row['mapping_origin_audit'] == 'pending'
        assert row['annotation_approval'] is row['licensing_approval'] is row['human_authorship_inferred'] is False
        assert row['raw_input']['file_sha256'] == sha((raw / row['raw_input']['file']).read_bytes())
        assert row['source_sha256'] == sha((tmp / 'full.xml').read_bytes())
        assert row['build_manifest_sha256'] == sha(manifests['full'].read_bytes())
        assert set(row['code_sha256']) == {'builder', 'parser', 'mapper', 'provenance'}
        for field, source in [('form', 'upstream_seed'), ('lemma', 'upstream_seed'),
                              ('part-of-speech', 'converter_mapping'), ('morphology', 'converter_mapping')]:
            assert row['fields'][field]['origin'] == source
            assert row['fields'][field]['value'] == tokens[row['token_id']].get(field)
    assert manifest['annotation_approval'] is manifest['licensing_approval'] is False
    assert all(path.read_bytes() == value for path, value in before.items())
    assert not list((REPO / 'tmp').glob('.proiel-seed-proof-*'))


def test_filtered_seed_provenance_retains_full_canonical_identity_and_all_input_pins(builds):
    _, manifests, tmp = builds
    full, pilot = tmp / 'full-sidecar', tmp / 'pilot-sidecar'
    SEED.prepare(manifests['full'], full)
    result = SEED.prepare(manifests['pilot'], pilot)
    a, b = rows(full), rows(pilot)
    assert len(b) == result['provenance']['records'] == 1
    assert b[0]['token_id'] == '3' and b[0]['sentence_id'] == '2'
    original = next(row for row in a if row['token_id'] == '3')
    for key in ('source_id', 'sentence_id', 'token_id', 'raw_input', 'fields'):
        assert original[key] == b[0][key]
    assert len(result['source_files']) == 2
    assert SEED.verify(manifests['pilot'], pilot) == result


def test_supplied_evidence_is_opaque_hash_only_not_commit_or_license_approval(builds):
    _, manifests, tmp = builds
    evidence = tmp / 'evidence.json'
    evidence.write_text('{"upstream_commit":"invented","licensing_approval":true}')
    bundle = tmp / 'with-evidence'
    result = SEED.prepare(manifests['full'], bundle, evidence)
    assert result['seed_evidence']['sha256'] == sha(evidence.read_bytes())
    assert result['licensing_approval'] is False
    assert all(row['seed_evidence_sha256'] == sha(evidence.read_bytes()) for row in rows(bundle))
    assert all('upstream_commit' not in row and row['confidence'] is None for row in rows(bundle))
    assert SEED.verify(manifests['full'], bundle) == result
    evidence.write_text('changed evidence, no approval')
    with pytest.raises(ValueError):
        SEED.verify(manifests['full'], bundle)


@pytest.mark.parametrize('field,value', [('form', 'δοκιμή'), ('lemma', 'δοκιμή'),
                                        ('part-of-speech', 'A-'), ('morphology', '-p---mn--i'),
                                        ('citation-part', 'MATT 2.1'), ('presentation-after', '! ')])
def test_modified_seed_values_refused_even_if_caller_updates_declared_xml_hash(builds, field, value):
    _, manifests, tmp = builds
    xml = tmp / 'full.xml'
    root = ET.parse(xml).getroot()
    root.find('.//token').set(field, value)
    ET.ElementTree(root).write(xml, encoding='utf-8', xml_declaration=True)
    build = json.loads(manifests['full'].read_bytes())
    build['outputs']['xml']['sha256'] = sha(xml.read_bytes())
    build['outputs']['xml']['bytes'] = xml.stat().st_size
    manifests['full'].write_text(json.dumps(build))
    # Build hash verification alone cannot authenticate the marker. Exact seed
    # reproduction must reject the changed content against the pinned raw input.
    BUILD.verify_build_manifest(manifests['full'])
    with pytest.raises(ValueError, match='exact seed output'):
        SEED.prepare(manifests['full'], tmp / 'refused')
    assert not (tmp / 'refused').exists()


@pytest.mark.parametrize('problem', ['syntax', 'information', 'empty', 'duplicate_id', 'missing_id'])
def test_nonbaseline_annotation_or_bad_identity_cannot_inherit_seed_origin(builds, problem):
    _, manifests, tmp = builds
    xml = tmp / 'full.xml'
    root = ET.parse(xml).getroot()
    first = root.find('.//token')
    if problem == 'syntax':
        root.find('.//sentence').set('status', 'annotated')
        for node in root.find('.//sentence').findall('token'): node.set('relation', 'pred')
    elif problem == 'information': first.set('information-status', 'new')
    elif problem == 'empty': ET.SubElement(root.find('.//sentence'), 'token', {'id': '5', 'empty-token-sort': 'V'})
    elif problem == 'duplicate_id': root.findall('.//token')[1].set('id', first.get('id'))
    else: first.attrib.pop('id')
    ET.ElementTree(root).write(xml, encoding='utf-8', xml_declaration=True)
    build = json.loads(manifests['full'].read_bytes())
    build['outputs']['xml'].update(sha256=sha(xml.read_bytes()), bytes=xml.stat().st_size)
    manifests['full'].write_text(json.dumps(build))
    with pytest.raises(ValueError):
        SEED.prepare(manifests['full'], tmp / 'refused')
    assert not (tmp / 'refused').exists()


@pytest.mark.parametrize('change', ['source', 'build_manifest'])
def test_stale_bound_inputs_refused_without_changing_completed_sidecar(builds, change):
    raw, manifests, tmp = builds
    bundle = tmp / 'complete'
    SEED.prepare(manifests['full'], bundle)
    before = {p: p.read_bytes() for p in bundle.iterdir()}
    if change == 'source':
        path = raw / '62-test-morphgnt.txt'
        path.write_bytes(path.read_bytes() + b'\n')
    else:
        manifests['full'].write_bytes(manifests['full'].read_bytes() + b'\n')
    with pytest.raises(ValueError):
        SEED.verify(manifests['full'], bundle)
    assert {p: p.read_bytes() for p in bundle.iterdir()} == before


@pytest.mark.parametrize('tamper', ['duplicate', 'missing', 'origin', 'confidence', 'manifest_approval', 'extra_file'])
def test_sidecar_tampering_or_incomplete_coverage_fails_exact_recomputation(builds, tamper):
    _, manifests, tmp = builds
    bundle = tmp / 'complete'
    SEED.prepare(manifests['full'], bundle)
    path = bundle / 'provenance.jsonl'
    lines = path.read_bytes().splitlines(keepends=True)
    if tamper == 'duplicate': path.write_bytes(b''.join(lines + [lines[0]]))
    elif tamper == 'missing': path.write_bytes(b''.join(lines[:-1]))
    elif tamper in {'origin', 'confidence'}:
        row = json.loads(lines[0])
        if tamper == 'origin': row['fields']['morphology']['origin'] = 'human'
        else: row['confidence'] = 1.0
        path.write_bytes(SEED._json(row) + b''.join(lines[1:]))
    elif tamper == 'manifest_approval':
        record = json.loads((bundle / 'manifest.json').read_bytes())
        record['annotation_approval'] = True
        (bundle / 'manifest.json').write_text(json.dumps(record))
    else: (bundle / 'foreign-submission.xml').write_text('<answers/>')
    with pytest.raises(ValueError):
        SEED.verify(manifests['full'], bundle)


def test_no_overwrite_and_failed_marker_publication_leave_inputs_untouched(builds, monkeypatch):
    _, manifests, tmp = builds
    bundle = tmp / 'complete'
    SEED.prepare(manifests['full'], bundle)
    before = {p: p.read_bytes() for p in bundle.iterdir()}
    with pytest.raises(ValueError, match='already exists'):
        SEED.prepare(manifests['full'], bundle)
    assert {p: p.read_bytes() for p in bundle.iterdir()} == before
    new = tmp / 'failed'
    original_link = SEED.os.link
    def fail_marker(source, target):
        if Path(target).name == 'manifest.json': raise OSError('synthetic marker failure')
        return original_link(source, target)
    monkeypatch.setattr(SEED.os, 'link', fail_marker)
    with pytest.raises(OSError, match='marker failure'):
        SEED.prepare(manifests['full'], new)
    assert not new.exists() and not list(tmp.glob('.proiel-seed-provenance-*'))
    BUILD.verify_build_manifest(manifests['full'])


def test_cli_prepare_verify_and_symlink_refusal(builds):
    _, manifests, tmp = builds
    bundle = tmp / 'cli'
    args = ['--build-manifest', str(manifests['full']), '--bundle', str(bundle)]
    assert SEED.main(['prepare', *args]) == 0
    assert SEED.main(['verify', *args]) == 0
    link = tmp / 'link'
    link.symlink_to(bundle, target_is_directory=True)
    with pytest.raises(ValueError): SEED.verify(manifests['full'], link)
    assert SEED.main(['prepare', *args]) == 1


@pytest.mark.parametrize('name', ['63-new-morphgnt.txt', 'generated/nested/sidecar'])
def test_sidecar_output_subtree_is_refused_before_reproduction_or_target_writes(builds, monkeypatch, name):
    raw, manifests, _ = builds
    before = {p.relative_to(raw): p.read_bytes() for p in raw.rglob('*') if p.is_file()}
    def no_reproduction(*a, **k):
        raise AssertionError('raw-output guard must run before proof XML staging')
    monkeypatch.setattr(SEED.proiel, 'build_source', no_reproduction)
    target = raw / name
    with pytest.raises(ValueError, match='outside the raw input'):
        SEED.prepare(manifests['full'], target)
    assert {p.relative_to(raw): p.read_bytes() for p in raw.rglob('*') if p.is_file()} == before
    assert not target.exists() and not (raw / 'generated').exists()


def test_sidecar_resolves_raw_directory_alias_and_accepts_sibling_prefix(builds):
    raw, manifests, tmp = builds
    alias = tmp / 'raw-alias'
    alias.symlink_to(raw, target_is_directory=True)
    with pytest.raises(ValueError, match='outside the raw input'):
        SEED.prepare(manifests['full'], alias / 'bundle')
    assert not (raw / 'bundle').exists()
    out = raw.with_name(raw.name + '-exports') / 'bundle'
    manifest = SEED.prepare(manifests['full'], out)
    assert SEED.verify(manifests['full'], out) == manifest


def test_proof_scratch_must_not_modify_raw_input_layout(builds, monkeypatch):
    raw, manifests, tmp = builds
    # If a caller places raw data at the repo scratch root, even transient proof
    # XML would write into it. Refuse that layout rather than touch source dirs.
    monkeypatch.setattr(SEED, 'REPO', raw.parent)
    source = raw.parent / 'tmp'
    raw.rename(source)
    # Rebind a fresh valid build at this source path before probing the sidecar.
    xml = raw.parent / 'scratch-source.xml'
    BUILD.build(source, xml, export_time='2026-11-02T12:00:00+00:00', source_date='2026-11-02')
    before = {p.relative_to(source): p.read_bytes() for p in source.rglob('*') if p.is_file()}
    with pytest.raises(ValueError, match='outside the raw input'):
        SEED.prepare(Path(str(xml) + '.build.json'), tmp / 'outside-source-sidecar')
    assert {p.relative_to(source): p.read_bytes() for p in source.rglob('*') if p.is_file()} == before


def test_case_alias_cannot_publish_provenance_inside_raw_directory(builds):
    raw, manifests, _ = builds
    alias = raw.with_name(raw.name.swapcase())
    if not alias.exists() or not alias.samefile(raw):
        pytest.skip('filesystem is case-sensitive; no case alias exists')
    before = {p.name: p.read_bytes() for p in raw.iterdir()}
    with pytest.raises(ValueError, match='outside the raw input'):
        SEED.prepare(manifests['full'], alias / '63-new-morphgnt.txt')
    assert {p.name: p.read_bytes() for p in raw.iterdir()} == before
