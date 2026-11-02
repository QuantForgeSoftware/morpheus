"""Cross-tool regressions using independently fabricated surface annotations.

Optional upstream validation: set PROIEL_TEST_CLI to a local executable wrapper.
No restricted corpus, network, system installations, or CI is used by tests.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import BOOKS, MorphToken, build_source, segment_sentences, validate_source

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / 'scripts'))


def load(name):
    spec = importlib.util.spec_from_file_location('workflow_' + name, REPO / 'scripts' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


VIEW = load('validate_proiel_gnt')
IMPORT = load('apply_proiel_conllu')
NATIVE = load('apply_proiel_xml')
MIGRATE = load('migrate_proiel_ids')
AUDIT = load('audit_proiel_edits')
BATCH = load('proiel_batch')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def token(chapter, word):
    return MorphToken(BOOKS['62'], chapter, 1, 'N-', '----NSM-', word, word, word.rstrip('.'), word.rstrip('.'))


@pytest.fixture
def workflow(tmp_path):
    source, view, imported, patch, accepted = [tmp_path / n for n in (
        'source.xml', 'edit.conllu', 'imported.xml', 'patch.xml', 'accepted.xml')]
    rows = [token(1, 'λόγος.'), token(2, 'κόσμος'), token(2, 'ἄνθρωπος.')]
    build_source(segment_sentences(rows), str(source), source_id='synthetic',
                 export_time='2026-11-02T12:00:00+00:00', source_date='2026-11-02')
    manual = tmp_path / 'manual.md'
    manual.write_text('Independent synthetic annotation policy.\n')
    return {'dir': tmp_path, 'source': source, 'view': view, 'imported': imported,
            'patch': patch, 'accepted': accepted, 'rows': rows, 'manual': manual}


def annotate_view(view):
    lines = []
    for line in view.read_text().splitlines():
        if line and not line.startswith('#'):
            row = line.split('\t')
            row[6], row[7] = ('0', 'pred') if row[0] == '1' else ('1', 'sub')
            if 'TokenId=2|' in row[9]:
                row[2] = 'λέξις'
            line = '\t'.join(row)
        lines.append(line)
    view.write_text('\n'.join(lines) + '\n')


def import_stage(w):
    assert VIEW.main([str(w['source']), '--conllu', str(w['view']), '--quiet']) == 0
    annotate_view(w['view'])
    assert IMPORT.apply_conllu(str(w['source']), str(w['view']), str(w['imported']), 'annotated') == []


def native_stage(w):
    root = NATIVE._parse(w['imported'].read_bytes())
    second, third = root.findall('.//token')[1:]
    second.set('information-status', 'new')
    ET.SubElement(third, 'slash', {'target-id': second.get('id'), 'relation': 'xsub'})
    for sentence in root.findall('.//sentence'):
        sentence.set('status', 'reviewed')
    ET.ElementTree(root).write(w['patch'], encoding='utf-8', xml_declaration=True)
    assert NATIVE.apply_xml(str(w['imported']), str(w['patch']), str(w['accepted']), digest(w['imported'])) == []


def test_build_edit_native_audit_and_immutable_manifest(workflow):
    w = workflow
    original_bytes = w['source'].read_bytes()
    import_stage(w)
    native_stage(w)
    assert w['source'].read_bytes() == original_bytes
    assert validate_source(str(w['accepted'])) == []
    source = ET.parse(w['source']).getroot()
    accepted = ET.parse(w['accepted']).getroot()
    assert [t.get('form') for t in source.findall('.//token')] == [t.get('form') for t in accepted.findall('.//token')]
    assert [t.get('presentation-after') for t in source.findall('.//token')] == [t.get('presentation-after') for t in accepted.findall('.//token')]
    assert accepted.find('source/title').text == source.find('source/title').text
    assert accepted.findall('.//token')[1].get('lemma') == 'λέξις'
    assert accepted.find('.//token/slash').get('relation') == 'xsub'
    report = AUDIT.audit(w['imported'], w['accepted'], actor='synthetic-test', origin='tool')
    assert report['before_sha256'] == digest(w['imported'])
    assert report['after_sha256'] == digest(w['accepted'])
    assert any('child_annotations' in change.get('fields', {}) for change in report['changes'])
    assert any(change.get('fields', {}).get('information-status') == {'before': None, 'after': 'new'} for change in report['changes'])
    manifest_path = w['dir'] / 'worker' / 'manifest.json'
    manifest = BATCH.prepare(w['accepted'], manifest_path, w['manual'])
    assert BATCH.verify(manifest_path, w['accepted']) == manifest
    assert BATCH.prepare(w['accepted'], manifest_path, w['manual']) == manifest
    # This worker revision cannot be reused against a subsequent accepted edit.
    tree = ET.parse(w['accepted'])
    tree.find('.//token').set('lemma', 'ἄλλος')
    tree.write(w['accepted'], encoding='utf-8', xml_declaration=True)
    with pytest.raises(ValueError, match='stale source'):
        BATCH.verify(manifest_path, w['accepted'])
    prior_manifest = manifest_path.read_bytes()
    with pytest.raises(ValueError, match='immutable'):
        BATCH.prepare(w['accepted'], manifest_path, w['manual'])
    assert manifest_path.read_bytes() == prior_manifest


def test_old_view_and_native_patch_cannot_reapply_to_new_revision(workflow):
    w = workflow
    import_stage(w)
    native_stage(w)
    accepted_bytes = w['accepted'].read_bytes()
    errors = IMPORT.apply_conllu(str(w['accepted']), str(w['view']), str(w['accepted']), 'reviewed')
    assert errors and any('fingerprint' in e for e in errors)
    assert w['accepted'].read_bytes() == accepted_bytes
    errors = NATIVE.apply_xml(str(w['accepted']), str(w['patch']), str(w['accepted']), digest(w['imported']))
    assert errors and any('SHA256' in e for e in errors)
    assert w['accepted'].read_bytes() == accepted_bytes


def test_secondary_native_layer_cannot_be_silently_projected_into_edit_view(workflow):
    w = workflow
    import_stage(w)
    native_stage(w)
    w['view'].write_text('an existing accepted editing artifact\n')
    prior = w['view'].read_bytes()
    assert VIEW.main([str(w['accepted']), '--conllu', str(w['view']), '--quiet']) == 1
    assert w['view'].read_bytes() == prior


@pytest.mark.parametrize('markup', ['<!-- retained provenance note -->', '<?review retained?>'])
def test_header_metadata_survives_export_import_native_and_migration(workflow, markup):
    w = workflow
    data = w['source'].read_text()
    data = data.replace('<annotation>', markup + '<annotation>', 1)
    w['source'].write_text(data)
    import_stage(w)
    assert markup in w['imported'].read_text()
    native_stage(w)
    assert markup in w['accepted'].read_text()
    # Reproduce the historical filtered build with locally allocated IDs.
    legacy = w['dir'] / 'legacy.xml'
    build_source(segment_sentences(w['rows'][1:]), str(legacy), source_id='synthetic')
    legacy.write_text(legacy.read_text().replace('<annotation>', markup + '<annotation>', 1))
    bundle = w['dir'] / 'migration'
    migration = MIGRATE.migrate(legacy, w['source'], bundle)
    migrated = bundle / 'migrated.xml'
    assert markup in migrated.read_text()
    assert migration['id_maps']['token'] == {'1': '2', '2': '3'}
    assert migration['output']['sha256'] == digest(migrated)
    manifest_path = w['dir'] / 'migrated-manifest.json'
    BATCH.prepare(migrated, manifest_path, w['manual'])
    assert BATCH.verify(manifest_path, migrated)['source']['sha256'] == digest(migrated)


@pytest.mark.parametrize('markup', ['<!-- outer provenance -->', '<?outer provenance?>', '<!DOCTYPE proiel>'])
def test_document_metadata_is_refused_without_silent_loss(workflow, markup):
    w = workflow
    import_stage(w)
    w['source'].write_text(w['source'].read_text().replace('<proiel ', markup + '<proiel ', 1))
    before = w['imported'].read_bytes()
    assert VIEW.main([str(w['source']), '--conllu', str(w['view']), '--quiet']) == 1
    assert IMPORT.apply_conllu(str(w['source']), str(w['view']), str(w['imported']), 'annotated')
    assert w['imported'].read_bytes() == before
    bundle = w['dir'] / 'bad-migration'
    with pytest.raises(ValueError):
        MIGRATE.migrate(w['source'], w['source'], bundle)
    assert not bundle.exists()


def test_migration_invalidates_historical_patch_and_manifest(workflow):
    w = workflow
    legacy = w['dir'] / 'legacy.xml'
    build_source(segment_sentences(w['rows'][1:]), str(legacy), source_id='synthetic')
    old_view = w['dir'] / 'legacy.conllu'
    assert VIEW.main([str(legacy), '--conllu', str(old_view), '--quiet']) == 0
    annotate_view(old_view)
    legacy_manifest = w['dir'] / 'legacy-manifest.json'
    BATCH.prepare(legacy, legacy_manifest, w['manual'])
    result = w['dir'] / 'canonicalized'
    MIGRATE.migrate(legacy, w['source'], result)
    canonicalized = result / 'migrated.xml'
    with pytest.raises(ValueError, match='stale source'):
        BATCH.verify(legacy_manifest, canonicalized)
    before = canonicalized.read_bytes()
    assert IMPORT.apply_conllu(str(canonicalized), str(old_view), str(canonicalized), 'annotated')
    assert canonicalized.read_bytes() == before
    fresh_view = w['dir'] / 'fresh.conllu'
    assert VIEW.main([str(canonicalized), '--conllu', str(fresh_view), '--quiet']) == 0
    annotate_view(fresh_view)
    assert IMPORT.apply_conllu(str(canonicalized), str(fresh_view), str(canonicalized), 'annotated') == []
    assert validate_source(str(canonicalized)) == []


def test_audit_publication_cannot_replace_prior_evidence(workflow):
    w = workflow
    import_stage(w)
    native_stage(w)
    out = w['dir'] / 'audit.json'
    argv = [str(w['imported']), str(w['accepted']), '--out', str(out), '--actor', 'synthetic-test', '--origin', 'tool']
    assert AUDIT.main(argv) == 0
    prior = out.read_bytes()
    assert json.loads(prior)['after_sha256'] == digest(w['accepted'])
    assert AUDIT.main(argv) == 1
    assert out.read_bytes() == prior


def test_optional_upstream_cli_validates_complete_workflow(workflow):
    cli = os.environ.get('PROIEL_TEST_CLI')
    if not cli:
        pytest.skip('set PROIEL_TEST_CLI to a preinstalled local CLI wrapper for upstream validation')
    w = workflow
    import_stage(w)
    native_stage(w)
    result = subprocess.run([cli, 'validate', str(w['source']), str(w['imported']), str(w['accepted'])],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


def _competing_writer(mode, source, view, patch, expected_hash,
                      started, validating, release, results):
    """Spawn-safe worker; pause one accepted job during candidate validation."""
    module = load('apply_proiel_conllu' if mode == 'conllu' else 'apply_proiel_xml')
    if validating is not None:
        validate = module.validate_source

        def held_validation(*args, **kwargs):
            validating.set()
            if not release.wait(15):
                return ['test controller did not release validation']
            return validate(*args, **kwargs)

        module.validate_source = held_validation
    started.set()
    try:
        if mode == 'conllu':
            errors = module.apply_conllu(source, view, source, 'annotated')
        else:
            errors = module.apply_xml(source, patch, source, expected_hash)
        results.put((mode, errors))
    except BaseException as exc:
        results.put((mode, [f'worker exception: {exc!r}']))


@pytest.mark.skipif(os.name != 'posix', reason='shared writer lock is explicitly POSIX')
@pytest.mark.parametrize('first_mode,second_mode', [('conllu', 'conllu'), ('native', 'native'),
                                                   ('conllu', 'native'), ('native', 'conllu')])
def test_cooperating_in_place_writers_serialize_and_reject_stale_revision(workflow, first_mode, second_mode):
    import fcntl
    import multiprocessing

    w = workflow
    assert VIEW.main([str(w['source']), '--conllu', str(w['view']), '--quiet']) == 0
    annotate_view(w['view'])
    patch = NATIVE._parse(w['source'].read_bytes())
    for sentence in patch.findall('.//sentence'):
        sentence.set('status', 'annotated')
        for i, node in enumerate(sentence.findall('token')):
            node.set('relation', 'pred' if i == 0 else 'sub')
            if i:
                node.set('head-id', sentence.find('token').get('id'))
    patch.find('.//token').set('lemma', 'πρῶτος')
    ET.ElementTree(patch).write(w['patch'], encoding='utf-8', xml_declaration=True)
    initial_hash = digest(w['source'])
    context = multiprocessing.get_context('spawn')
    first_started, second_started, validating, release = [context.Event() for _ in range(4)]
    first_result, second_result = context.Queue(), context.Queue()
    common = (str(w['source']), str(w['view']), str(w['patch']), initial_hash)
    first = context.Process(target=_competing_writer, args=(first_mode, *common,
                            first_started, validating, release, first_result))
    second = context.Process(target=_competing_writer, args=(second_mode, *common,
                             second_started, None, release, second_result))
    processes = [first, second]
    try:
        first.start()
        assert validating.wait(15), 'first writer did not reach validation'
        # The lock must already be held across validation, before inode replace.
        # A nonblocking OS probe avoids racing two fast toy fixture imports.
        lock_path = Path(str(w['source'].resolve()) + '.proiel.lock')
        with lock_path.open('r+b') as lock:
            with pytest.raises(BlockingIOError):
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        second.start()
        assert second_started.wait(15), 'second writer did not start'
        release.set()
        first.join(15)
        second.join(15)
        assert first.exitcode == second.exitcode == 0
        _, first_errors = first_result.get(timeout=3)
        _, second_errors = second_result.get(timeout=3)
        assert first_errors == []
        assert second_errors and any('fingerprint' in e or 'SHA256' in e for e in second_errors)
        assert validate_source(str(w['source'])) == []
        accepted = ET.parse(w['source'])
        if first_mode == 'native':
            assert accepted.find('.//token').get('lemma') == 'πρῶτος'
        else:
            assert accepted.findall('.//token')[1].get('lemma') == 'λέξις'
    finally:
        release.set()
        for process in processes:
            if process.pid is not None:
                process.join(2)
                if process.is_alive():
                    process.terminate()
                    process.join(3)
        first_result.close()
        second_result.close()


@pytest.mark.skipif(not hasattr(os, 'O_NOFOLLOW'), reason='requires no-follow file-open flag')
@pytest.mark.parametrize('mode', ['conllu', 'native'])
def test_writer_refuses_symlink_lock_without_touching_other_files(workflow, mode):
    w = workflow
    assert VIEW.main([str(w['source']), '--conllu', str(w['view']), '--quiet']) == 0
    annotate_view(w['view'])
    w['patch'].write_bytes(w['source'].read_bytes())
    before = w['source'].read_bytes()
    sentinel = w['dir'] / 'unrelated-file.txt'
    sentinel.write_bytes(b'unrelated immutable evidence')
    Path(str(w['source'].resolve()) + '.proiel.lock').symlink_to(sentinel)
    if mode == 'conllu':
        errors = IMPORT.apply_conllu(str(w['source']), str(w['view']), str(w['accepted']), 'annotated')
    else:
        errors = NATIVE.apply_xml(str(w['source']), str(w['patch']), str(w['accepted']), digest(w['source']))
    assert errors
    assert not w['accepted'].exists()
    assert w['source'].read_bytes() == before
    assert sentinel.read_bytes() == b'unrelated immutable evidence'
