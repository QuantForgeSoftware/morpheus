"""Strict raw-source, provenance, filter, and publication contract regressions."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit import proiel_input
from morpheus_toolkit.proiel import validate_source

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('strict_build_contract', ROOT / 'scripts/build_proiel_gnt.py')
BUILD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILD)
QUEUE_SPEC = importlib.util.spec_from_file_location('strict_review_contract', ROOT / 'scripts/review_proiel_mapping.py')
QUEUE = importlib.util.module_from_spec(QUEUE_SPEC)
QUEUE_SPEC.loader.exec_module(QUEUE)


def sha(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def corpus(tmp_path):
    directory = tmp_path / 'source'
    directory.mkdir()
    (directory / '61-test-morphgnt.txt').write_text(
        '010101 N- ----NSM- λόγος λόγος λόγος λόγος\n'
        '010101 V- 3PAI-S-- ἐστίν. ἐστίν. ἐστίν εἰμί\n'
        '\n'
        '010201 P- -------- ἐν. ἐν. ἐν ἐν\n')
    (directory / '62-test-morphgnt.txt').write_text(
        '020101 RA ----NSM- ὁ ὁ ὁ ὁ\n'
        '020101 C- -------- καί καί καί καί\n'
        '020101 N- ----NSM- κόσμος. κόσμος. κόσμος κόσμος\n')
    return directory


def args(corpus, xml):
    return ['--morphgnt-dir', str(corpus), '--out', str(xml), '--quiet',
            '--export-time', '2026-11-02T12:00:00+00:00', '--source-date', '2026-11-02']


def test_shared_strict_parser_preserves_origins_inventory_and_queue_api(corpus):
    tokens, origins, inventory = proiel_input.strict_source(corpus)
    other_tokens, other_origins, other_inventory = QUEUE._strict_source(corpus)
    assert tokens == other_tokens and origins == other_origins and inventory == other_inventory
    assert len(tokens) == 6
    assert origins[2] == {'file': '61-test-morphgnt.txt', 'line': 4, 'reference': '010201'}
    assert sum(entry['rows'] for entry in inventory) == 6
    for entry in inventory:
        data = (corpus / entry['file']).read_bytes()
        assert entry['sha256'] == sha(data) and entry['bytes'] == len(data)
    proiel_input.verify_inventory(corpus, inventory)


def test_build_manifest_binds_all_inputs_code_and_output_before_slice(corpus, tmp_path):
    full, view, manifest = [tmp_path / name for name in ('full.xml', 'full.conllu', 'build.json')]
    assert BUILD.main(args(corpus, full) + ['--conllu', str(view), '--manifest', str(manifest)]) == 0
    record = json.loads(manifest.read_bytes())
    assert record['state'] == 'seed_only_unannotated'
    assert record['annotation_approval'] is record['licensing_approval'] is False
    assert record['counts']['tokens'] == record['counts']['source_tokens'] == 6
    assert record['counts']['sentences'] == record['counts']['source_sentences'] == 3
    assert record['config']['status'] == 'unannotated'
    assert record['config']['export_time'] == '2026-11-02T12:00:00+00:00'
    assert len(record['source_files']) == 2
    for implementation in record['implementations'].values():
        assert implementation['sha256'] == sha(Path(implementation['path']).read_bytes())
    for kind, output in [('xml', full), ('conllu', view)]:
        assert record['outputs'][kind]['sha256'] == sha(output.read_bytes())
        assert record['outputs'][kind]['bytes'] == output.stat().st_size
    assert validate_source(str(full)) == []
    assert all(s.get('status') == 'unannotated' for s in ET.parse(full).findall('.//sentence'))
    assert len([line for line in view.read_text().splitlines() if line and not line.startswith('#')]) == 6
    selected = tmp_path / 'selected.xml'
    assert BUILD.main(args(corpus, selected) + ['--books', '62', '--passages', '62:1']) == 0
    selected_record = json.loads(Path(str(selected) + '.build.json').read_bytes())
    assert selected_record['source_files'] == record['source_files']
    full_tokens = {t.get('id'): dict(t.attrib) for t in ET.parse(full).findall('.//token')}
    selected_tokens = ET.parse(selected).findall('.//token')
    assert [t.get('id') for t in selected_tokens] == ['4', '5', '6']
    assert all(dict(t.attrib) == full_tokens[t.get('id')] for t in selected_tokens)
    assert selected_record['counts']['tokens'] == 3 and selected_record['counts']['source_tokens'] == 6
    queue = QUEUE.prepare(corpus, tmp_path / 'queue')
    assert queue['parser_sha256'] == sha(Path(proiel_input.__file__).read_bytes())


@pytest.mark.parametrize('row', ['bad fields\n', '010101 N- ----NSM- α α α α extra\n',
                                  '610101 N- ----NSM- α α α α\n', '020101 N- ----NSM- α α α α\n',
                                  '010001 N- ----NSM- α α α α\n', '010100 N- ----NSM- α α α α\n',
                                  '010101 N ----NSM- α α α α\n', '010101 N- short α α α α\n',
                                  '# comment is not a valid source record\n'])
def test_malformed_raw_rows_fail_without_outputs(corpus, tmp_path, row):
    (corpus / '61-test-morphgnt.txt').write_text(row)
    out = tmp_path / 'out.xml'
    assert BUILD.main(args(corpus, out)) == 1
    assert not out.exists() and not Path(str(out) + '.build.json').exists()


@pytest.mark.parametrize('selection', [['--books', '61,99'], ['--books', '61,63'],
                                       ['--books', ''], ['--passages', '61:1,62:99'],
                                       ['--passages', '61:0'], ['--passages', ''],
                                       ['--passages', '99:1'], ['--pilot'],
                                       ['--books', '61', '--passages', '61:1,62:1']])
def test_unknown_unavailable_or_partially_satisfied_filters_refused(corpus, tmp_path, selection):
    out = tmp_path / 'out.xml'
    assert BUILD.main(args(corpus, out) + selection) == 1
    assert not out.exists()


@pytest.mark.parametrize('status', ['annotated', 'reviewed'])
def test_seed_builder_cannot_promote_annotation_status(corpus, tmp_path, status):
    out = tmp_path / 'out.xml'
    assert BUILD.main(args(corpus, out) + ['--status', status]) == 1
    assert not out.exists()


def test_existing_output_refused_then_explicit_force_replaces_all_artifacts(corpus, tmp_path):
    out, view, manifest = [tmp_path / n for n in ('out.xml', 'view.conllu', 'manifest.json')]
    for p in (out, view, manifest): p.write_bytes(b'existing accepted evidence')
    before = {p: p.read_bytes() for p in (out, view, manifest)}
    command = args(corpus, out) + ['--conllu', str(view), '--manifest', str(manifest)]
    assert BUILD.main(command) == 1
    assert all(p.read_bytes() == data for p, data in before.items())
    assert BUILD.main(command + ['--force']) == 0
    record = json.loads(manifest.read_bytes())
    assert record['outputs']['xml']['sha256'] == sha(out.read_bytes())
    assert record['outputs']['conllu']['sha256'] == sha(view.read_bytes())


@pytest.mark.parametrize('alias', ['view_is_xml', 'manifest_is_xml', 'raw_input', 'hardlink_raw', 'hardlink_outputs'])
def test_resolved_output_aliases_cannot_clobber_sources_even_with_force(corpus, tmp_path, alias):
    out, view, manifest = [tmp_path / n for n in ('out.xml', 'view.conllu', 'manifest.json')]
    raw = corpus / '61-test-morphgnt.txt'
    before = raw.read_bytes()
    if alias == 'view_is_xml': view = out.parent / 'subdirectory' / '..' / out.name
    elif alias == 'manifest_is_xml': manifest = out
    elif alias == 'raw_input': out = raw
    elif alias == 'hardlink_raw': os.link(raw, out)
    else:
        out.write_bytes(b'old artifact')
        os.link(out, view)
    command = args(corpus, out) + ['--conllu', str(view), '--manifest', str(manifest), '--force']
    assert BUILD.main(command) == 1
    assert raw.read_bytes() == before
    if alias == 'hardlink_outputs': assert out.read_bytes() == view.read_bytes() == b'old artifact'


def test_failed_staged_validation_preserves_existing_outputs_under_force(corpus, tmp_path, monkeypatch):
    out, view, manifest = [tmp_path / n for n in ('out.xml', 'view.conllu', 'manifest.json')]
    before = {}
    for p in (out, view, manifest):
        p.write_bytes(('existing ' + p.name).encode())
        before[p] = p.read_bytes()
    monkeypatch.setattr(BUILD, 'validate_source', lambda *a, **k: ['synthetic failed structural validation'])
    assert BUILD.main(args(corpus, out) + ['--conllu', str(view), '--manifest', str(manifest), '--force']) == 1
    assert all(p.read_bytes() == data for p, data in before.items())
    assert not list(tmp_path.glob('.proiel-build-*'))


@pytest.mark.parametrize('drift', ['source_bytes', 'added_file', 'implementation'])
def test_inputs_are_rechecked_after_staging_before_publication(corpus, tmp_path, monkeypatch, drift):
    original = BUILD.build_source
    if drift == 'implementation':
        implementation = tmp_path / 'builder-copy.py'
        implementation.write_bytes(Path(BUILD.__file__).read_bytes())
        monkeypatch.setattr(BUILD, '__file__', str(implementation))
    def drifting_build(*a, **k):
        result = original(*a, **k)
        if drift == 'source_bytes':
            p = corpus / '61-test-morphgnt.txt'
            p.write_bytes(p.read_bytes() + b'\n')
        elif drift == 'added_file':
            (corpus / '63-test-morphgnt.txt').write_text('030101 N- ----NSM- α. α. α α\n')
        else:
            implementation.write_bytes(implementation.read_bytes() + b'\n# source changed\n')
        return result
    monkeypatch.setattr(BUILD, 'build_source', drifting_build)
    out = tmp_path / 'out.xml'
    assert BUILD.main(args(corpus, out)) == 1
    assert not out.exists() and not Path(str(out) + '.build.json').exists()


def test_completion_manifest_is_last_and_publication_failure_rolls_back(corpus, tmp_path, monkeypatch):
    out, view, manifest = [tmp_path / n for n in ('out.xml', 'view.conllu', 'manifest.json')]
    original_link = BUILD.os.link
    order = []
    def observe(source, target):
        order.append(Path(target))
        if Path(target) == manifest:
            assert out.is_file() and view.is_file()
            record = json.loads(Path(source).read_bytes())
            assert record['outputs']['xml']['sha256'] == sha(out.read_bytes())
            assert record['outputs']['conllu']['sha256'] == sha(view.read_bytes())
        return original_link(source, target)
    monkeypatch.setattr(BUILD.os, 'link', observe)
    command = args(corpus, out) + ['--conllu', str(view), '--manifest', str(manifest)]
    assert BUILD.main(command) == 0
    assert order == [out, view, manifest]
    prior = {p: p.read_bytes() for p in (out, view, manifest)}
    original_replace = BUILD.os.replace
    def fail_view_once(source, target):
        if Path(source).suffix == '.conllu' and Path(target) == view:
            raise OSError('synthetic publication failure')
        return original_replace(source, target)
    monkeypatch.setattr(BUILD.os, 'replace', fail_view_once)
    assert BUILD.main(command + ['--force']) == 1
    assert all(p.read_bytes() == data for p, data in prior.items())


def test_noclobber_publication_race_preserves_competing_owner(corpus, tmp_path, monkeypatch):
    out, view = tmp_path / 'out.xml', tmp_path / 'view.conllu'
    original_link = BUILD.os.link
    def other_owner(source, target):
        if Path(target) == view:
            view.write_bytes(b'competing accepted artifact')
        return original_link(source, target)
    monkeypatch.setattr(BUILD.os, 'link', other_owner)
    assert BUILD.main(args(corpus, out) + ['--conllu', str(view)]) == 1
    assert view.read_bytes() == b'competing accepted artifact'
    assert not out.exists() and not Path(str(out) + '.build.json').exists()


def complete_build(corpus, tmp_path):
    out, view, manifest = [tmp_path / n for n in ('complete.xml', 'complete.conllu', 'complete.build.json')]
    assert BUILD.main(args(corpus, out) + ['--conllu', str(view), '--manifest', str(manifest)]) == 0
    return out, view, manifest


def test_verify_manifest_is_read_only_and_needs_no_build_directory_flag(corpus, tmp_path, monkeypatch):
    _, _, manifest = complete_build(corpus, tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    monkeypatch.delenv('MORPHGNT_DIR', raising=False)
    def forbidden(*a, **k):
        raise AssertionError('read-only manifest verification attempted a filesystem mutation')
    monkeypatch.setattr(BUILD, '_temporary', forbidden)
    monkeypatch.setattr(BUILD, '_publish', forbidden)
    monkeypatch.setattr(Path, 'write_bytes', forbidden)
    monkeypatch.setattr(Path, 'write_text', forbidden)
    assert BUILD.verify_build_manifest(manifest)['counts']['tokens'] == 6
    assert BUILD.main(['--verify-manifest', str(manifest), '--quiet']) == 0
    assert {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()} == before


@pytest.mark.parametrize('conflict', [['--force'], ['--out', 'never-created.xml'],
                                     ['--morphgnt-dir', 'unused-directory'], ['--status', 'unannotated'],
                                     ['--source-id', 'unused'], ['--title', 'unused'],
                                     ['--sentence-mode', 'verse'], ['--books', '61'],
                                     ['--passages', '61:1'], ['--pilot'], ['--schema', 'unused.xsd'],
                                     ['--manifest', 'never-created.json'], ['--conllu', 'never-created.conllu'],
                                     ['--export-time', '2026-11-02T12:00:00Z'], ['--source-date', '2026-11-02']])
def test_read_only_mode_refuses_all_explicit_build_arguments(corpus, tmp_path, conflict):
    _, _, manifest = complete_build(corpus, tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    assert BUILD.main(['--verify-manifest', str(manifest), *conflict]) == 1
    assert {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()} == before


@pytest.mark.parametrize('problem', ['version_bool', 'version_unknown', 'extra_root', 'missing_root',
                                      'code_pin_missing', 'code_sha', 'schema_shape', 'schema_sha',
                                      'raw_rows_bool', 'raw_sha', 'output_missing', 'artifact_shape',
                                      'artifact_extra', 'artifact_bool_bytes', 'alias_outputs',
                                      'alias_manifest', 'alias_raw', 'alias_code', 'config_unknown',
                                      'counts_bool', 'counts_false', 'annotation_claim'])
def test_manifest_shape_aliases_and_all_component_drift_are_rejected(corpus, tmp_path, problem):
    out, view, manifest = complete_build(corpus, tmp_path)
    record = json.loads(manifest.read_bytes())
    if problem == 'version_bool': record['build_manifest_version'] = True
    elif problem == 'version_unknown': record['build_manifest_version'] = 99
    elif problem == 'extra_root': record['unexpected'] = 'value'
    elif problem == 'missing_root': record.pop('source_files')
    elif problem == 'code_pin_missing': record['implementations'].pop('parser')
    elif problem == 'code_sha': record['implementations']['builder']['sha256'] = '0' * 64
    elif problem == 'schema_shape': record['schema'] = True
    elif problem == 'schema_sha':
        schema = tmp_path / 'schema.xsd'
        schema.write_text('unchanged schema metadata')
        record['schema'] = {'path': str(schema), 'sha256': '0' * 64}
    elif problem == 'raw_rows_bool': record['source_files'][0]['rows'] = True
    elif problem == 'raw_sha': record['source_files'][0]['sha256'] = '0' * 64
    elif problem == 'output_missing': record['outputs']['conllu']['path'] = str(tmp_path / 'absent.conllu')
    elif problem == 'artifact_shape': record['outputs'] = []
    elif problem == 'artifact_extra': record['outputs']['mystery'] = record['outputs']['xml']
    elif problem == 'artifact_bool_bytes': record['outputs']['xml']['bytes'] = True
    elif problem == 'alias_outputs': record['outputs']['conllu']['path'] = str(out)
    elif problem == 'alias_manifest': record['outputs']['xml']['path'] = str(manifest)
    elif problem == 'alias_raw': record['outputs']['xml']['path'] = str(corpus / '61-test-morphgnt.txt')
    elif problem == 'alias_code': record['outputs']['xml']['path'] = str(Path(BUILD.__file__).resolve())
    elif problem == 'config_unknown': record['config']['future_flag'] = True
    elif problem == 'counts_bool': record['counts']['empty'] = False
    elif problem == 'counts_false': record['counts']['tokens'] += 1
    else: record['annotation_approval'] = True
    manifest.write_text(json.dumps(record))
    before = {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    with pytest.raises(ValueError):
        BUILD.verify_build_manifest(manifest)
    assert BUILD.main(['--verify-manifest', str(manifest)]) == 1
    assert {p: p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()} == before


@pytest.mark.parametrize('component', ['xml', 'conllu', 'unselected_raw_source', 'new_raw_file'])
def test_read_only_verify_detects_output_and_unselected_input_changes(corpus, tmp_path, component):
    out, view, manifest = complete_build(corpus, tmp_path)
    if component in {'xml', 'conllu'}:
        path = out if component == 'xml' else view
        path.write_bytes(path.read_bytes() + b'\n')
    elif component == 'unselected_raw_source':
        # Rebuild a book-only output, then change the other source book.
        single = tmp_path / 'single.xml'
        assert BUILD.main(args(corpus, single) + ['--books', '62']) == 0
        manifest = Path(str(single) + '.build.json')
        raw = corpus / '61-test-morphgnt.txt'
        raw.write_bytes(raw.read_bytes() + b'\n')
    else:
        (corpus / '63-new-morphgnt.txt').write_text('030101 N- ----NSM- α. α. α α\n')
    with pytest.raises(ValueError, match='output|inventory'):
        BUILD.verify_build_manifest(manifest)


def test_verify_rejects_actual_implementation_drift_and_duplicate_json(corpus, tmp_path, monkeypatch):
    implementation = tmp_path / 'builder-copy.py'
    implementation.write_bytes(Path(BUILD.__file__).read_bytes())
    monkeypatch.setattr(BUILD, '__file__', str(implementation))
    _, _, manifest = complete_build(corpus, tmp_path)
    implementation.write_bytes(implementation.read_bytes() + b'\n# drift\n')
    with pytest.raises(ValueError, match='implementation builder'):
        BUILD.verify_build_manifest(manifest)
    manifest.write_text('{"build_manifest_version":1,"build_manifest_version":1}')
    assert BUILD.main(['--verify-manifest', str(manifest)]) == 1
    manifest.write_text('{"build_manifest_version":NaN}')
    assert BUILD.main(['--verify-manifest', str(manifest)]) == 1


def test_duplicate_verify_inputs_and_missing_output_hashes_fail_closed(corpus, tmp_path):
    out, view, manifest = complete_build(corpus, tmp_path)
    assert BUILD.main(['--verify-manifest', str(manifest), '--verify-manifest', str(manifest)]) == 1
    record = json.loads(manifest.read_bytes())
    record['outputs']['xml'].pop('sha256')
    manifest.write_text(json.dumps(record))
    with pytest.raises(ValueError, match='output xml'):
        BUILD.verify_build_manifest(manifest)
    assert out.is_file() and view.is_file()


@pytest.mark.parametrize('artifact', ['xml', 'conllu', 'manifest'])
@pytest.mark.parametrize('name', ['63-new-morphgnt.txt', 'generated/nested/output.xml'])
def test_generated_artifacts_cannot_pollute_raw_input_subtree(corpus, tmp_path, artifact, name):
    out, view, manifest = [tmp_path / n for n in ('safe.xml', 'safe.conllu', 'safe.build.json')]
    target = corpus / name
    if artifact == 'xml': out = target
    elif artifact == 'conllu': view = target
    else: manifest = target
    before = {p.relative_to(corpus): p.read_bytes() for p in corpus.rglob('*') if p.is_file()}
    command = args(corpus, out) + ['--conllu', str(view), '--manifest', str(manifest), '--force']
    assert BUILD.main(command) == 1
    assert {p.relative_to(corpus): p.read_bytes() for p in corpus.rglob('*') if p.is_file()} == before
    assert not target.exists() and not (corpus / 'generated').exists()
    assert not list(tmp_path.glob('.proiel-build-*'))


def test_raw_subtree_guard_resolves_directory_aliases_but_allows_sibling_prefix(corpus, tmp_path):
    alias = tmp_path / 'raw-alias'
    alias.symlink_to(corpus, target_is_directory=True)
    assert BUILD.main(args(corpus, alias / 'new.xml')) == 1
    assert not (corpus / 'new.xml').exists()
    out = corpus.with_name(corpus.name + '-exports') / 'new.xml'
    assert BUILD.main(args(corpus, out)) == 0
    assert BUILD.main(['--verify-manifest', str(out) + '.build.json', '--quiet']) == 0


def test_verifier_refuses_completion_marker_relocated_into_raw_input(corpus, tmp_path):
    _, _, manifest = complete_build(corpus, tmp_path)
    relocated = corpus / 'innocuous-build.json'
    relocated.write_bytes(manifest.read_bytes())
    before = relocated.read_bytes()
    with pytest.raises(ValueError, match='outside the raw input'):
        BUILD.verify_build_manifest(relocated)
    assert relocated.read_bytes() == before


def test_case_alias_of_raw_directory_cannot_bypass_output_boundary(corpus, tmp_path):
    alias = corpus.with_name(corpus.name.swapcase())
    if not alias.exists() or not alias.samefile(corpus):
        pytest.skip('filesystem is case-sensitive; no case alias exists')
    before = {p.name: p.read_bytes() for p in corpus.iterdir()}
    assert BUILD.main(args(corpus, alias / '63-new-morphgnt.txt')) == 1
    assert {p.name: p.read_bytes() for p in corpus.iterdir()} == before
    assert not (corpus / '63-new-morphgnt.txt').exists()
