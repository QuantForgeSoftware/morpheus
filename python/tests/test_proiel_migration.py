"""Exact legacy pilot identity migration, with synthetic Greek only."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import BOOKS, MorphToken, build_source, segment_sentences, validate_source

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/migrate_proiel_ids.py'
spec = importlib.util.spec_from_file_location('migrate_proiel_ids', SCRIPT)
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)


def token(chapter, word):
    return MorphToken(BOOKS['61'], chapter, 1, 'N-', '----NSM-', word, word, word.rstrip('.'), 'λόγος')


@pytest.fixture
def inputs(tmp_path):
    tokens = [token(1, 'λόγος.'), token(2, 'λόγος'), token(2, 'ἄνθρωπος.'), token(2, 'κόσμος.')]
    full_sentences = segment_sentences(tokens)
    canonical = tmp_path / 'canonical.xml'
    legacy = tmp_path / 'legacy.xml'
    build_source(full_sentences, str(canonical), source_id='test')
    # Segment a chapter in isolation, reproducing the historical pilot ID bug.
    build_source(segment_sentences(tokens[1:]), str(legacy), source_id='test')
    return legacy, canonical, tmp_path / 'new-bundle'


def write(root, path):
    ET.ElementTree(root).write(path, encoding='utf-8', xml_declaration=True)


def test_migration_remaps_all_ids_and_preserves_annotations_refs_and_originals(inputs):
    legacy, canonical, out = inputs
    root = ET.parse(legacy).getroot()
    first_sentence, second_sentence = root.findall('.//sentence')
    first_sentence.set('status', 'reviewed')
    first_sentence.set('reviewed-by', 'qualified-human')
    second_sentence.set('status', 'annotated')
    first, second, third = root.findall('.//token')
    first.set('relation', 'pred')
    first.set('lemma', 'λέξις')  # canonical morphology/lemma must not overwrite reviewed edits
    first.set('information-status', 'new')
    second.set('relation', 'sub')
    second.set('head-id', first.get('id'))
    ET.SubElement(second, 'slash', {'target-id': first.get('id'), 'relation': 'xsub'})
    third.set('relation', 'pred')
    third.set('antecedent-id', first.get('id'))
    write(root, legacy)
    old_bytes, canonical_bytes = legacy.read_bytes(), canonical.read_bytes()
    audit = migration.migrate(legacy, canonical, out)
    assert legacy.read_bytes() == old_bytes and canonical.read_bytes() == canonical_bytes
    assert validate_source(str(out / 'migrated.xml')) == []
    migrated = ET.parse(out / 'migrated.xml').getroot()
    assert [d.get('id') for d in migrated.findall('.//div')] == ['2']
    assert [s.get('id') for s in migrated.findall('.//sentence')] == ['2', '3']
    first, second, third = migrated.findall('.//token')
    assert [t.get('id') for t in (first, second, third)] == ['2', '3', '4']
    assert second.get('head-id') == first.get('id')
    assert second.find('slash').get('target-id') == first.get('id')
    assert third.get('antecedent-id') == first.get('id')
    assert first.get('lemma') == 'λέξις' and first.get('information-status') == 'new'
    assert migrated.find('.//sentence').get('reviewed-by') == 'qualified-human'
    assert json.loads((out / 'migration.json').read_text()) == audit
    assert audit['legacy']['sha256'] == hashlib.sha256(old_bytes).hexdigest()
    assert audit['canonical']['sha256'] == hashlib.sha256(canonical_bytes).hexdigest()
    assert audit['output']['sha256'] == hashlib.sha256((out / 'migrated.xml').read_bytes()).hexdigest()
    assert audit['id_maps'] == {'source': {'test': 'test'}, 'div': {'1': '2'},
                                'sentence': {'1': '2', '2': '3'}, 'token': {'1': '2', '2': '3', '3': '4'}}


@pytest.mark.parametrize('change', ['title', 'form', 'citation', 'boundary', 'incomplete-chapter', 'source-id', 'language'])
def test_mismatched_or_partial_legacy_input_rejected(inputs, change):
    legacy, canonical, out = inputs
    root = ET.parse(legacy).getroot()
    if change == 'title':
        root.find('.//div/title').text = 'unmatched chapter'
    elif change in {'form', 'citation'}:
        root.find('.//token').set('form' if change == 'form' else 'citation-part', 'changed')
    elif change == 'boundary':
        first, second = root.findall('.//sentence')
        moving = first.findall('token')[-1]
        first.remove(moving)
        second.insert(0, moving)
    elif change == 'incomplete-chapter':
        div = root.find('.//div')
        div.remove(div.findall('sentence')[-1])
    elif change == 'source-id':
        root.find('source').set('id', 'different-edition')
    else:
        root.find('source').set('language', 'other')
    write(root, legacy)
    with pytest.raises(ValueError):
        migration.migrate(legacy, canonical, out)
    assert not out.exists()


@pytest.mark.parametrize('which', ['legacy', 'canonical'])
def test_ambiguous_duplicate_titles_refused(inputs, which):
    legacy, canonical, out = inputs
    path = legacy if which == 'legacy' else canonical
    root = ET.parse(path).getroot()
    if which == 'canonical':
        root.findall('.//div/title')[0].text = root.findall('.//div/title')[1].text
    else:
        another = copy.deepcopy(root.find('.//div'))
        another.set('id', '99')
        for i, sentence in enumerate(another.findall('sentence'), 99):
            sentence.set('id', str(i))
        for i, node in enumerate(another.findall('.//token'), 99):
            node.set('id', str(i))
        root.find('source').append(another)
    write(root, path)
    with pytest.raises(ValueError, match='ambiguous'):
        migration.migrate(legacy, canonical, out)
    assert not out.exists()


@pytest.mark.parametrize('kind', ['div', 'sentence', 'token'])
def test_duplicate_ids_rejected(inputs, kind):
    legacy, canonical, out = inputs
    root = ET.parse(legacy).getroot()
    node = root.find(f'.//{kind}')
    parent = next(p for p in root.iter() if node in list(p))
    parent.append(copy.deepcopy(node))
    write(root, legacy)
    with pytest.raises(ValueError, match='duplicate'):
        migration.migrate(legacy, canonical, out)
    assert not out.exists()


@pytest.mark.parametrize('which', ['legacy', 'canonical'])
def test_empty_tokens_require_separate_registry(inputs, which):
    legacy, canonical, out = inputs
    path = legacy if which == 'legacy' else canonical
    root = ET.parse(path).getroot()
    selected_div = root.findall('.//div')[-1]
    token = selected_div.find('.//token')
    token.attrib.pop('form')
    token.set('empty-token-sort', 'P')
    write(root, path)
    with pytest.raises(ValueError, match='registry'):
        migration.migrate(legacy, canonical, out)
    assert not out.exists()


def test_unmapped_antecedent_reference_refused(inputs):
    legacy, canonical, out = inputs
    root = ET.parse(legacy).getroot()
    root.find('.//token').set('antecedent-id', '999')
    write(root, legacy)
    with pytest.raises(ValueError, match='antecedent'):
        migration.migrate(legacy, canonical, out)
    assert not out.exists()


def test_malformed_xml_stale_input_and_no_existing_output_overwrite(inputs, monkeypatch):
    legacy, canonical, out = inputs
    original_validate = migration.validate_source
    def changing_validate(path):
        errors = original_validate(path)
        if Path(path) == legacy:
            legacy.write_bytes(legacy.read_bytes() + b'\n')
        return errors
    monkeypatch.setattr(migration, 'validate_source', changing_validate)
    with pytest.raises(ValueError, match='changed while reading'):
        migration.migrate(legacy, canonical, out)
    monkeypatch.setattr(migration, 'validate_source', original_validate)
    out.mkdir()
    with pytest.raises(ValueError, match='already exists'):
        migration.migrate(legacy, canonical, out)
    assert list(out.iterdir()) == []
    out.rmdir()
    legacy.write_text('<broken')
    with pytest.raises(ValueError, match='invalid input'):
        migration.migrate(legacy, canonical, out)


def test_cli_exit_codes_and_refuse_second_publication(inputs, capsys):
    legacy, canonical, out = inputs
    args = ['--legacy', str(legacy), '--canonical', str(canonical), '--out-dir', str(out)]
    assert migration.main(args) == 0
    first = (out / 'migration.json').read_bytes()
    assert migration.main(args) == 1
    assert 'already exists' in capsys.readouterr().err
    assert (out / 'migration.json').read_bytes() == first
    assert not list(out.parent.glob('.proiel-migration-*'))


@pytest.mark.parametrize('kind', ['file', 'symlink'])
def test_occupied_output_paths_never_modified(inputs, kind):
    legacy, canonical, out = inputs
    target = out.with_name('keep.xml')
    target.write_bytes(b'keep existing content')
    if kind == 'file':
        out.write_bytes(b'occupied')
    else:
        out.symlink_to(target)
    with pytest.raises(ValueError, match='already exists'):
        migration.migrate(legacy, canonical, out)
    assert target.read_bytes() == b'keep existing content'
    if kind == 'file':
        assert out.read_bytes() == b'occupied'


def test_failed_publication_removes_incomplete_owned_bundle(inputs, monkeypatch):
    legacy, canonical, out = inputs
    original_replace = migration.os.replace
    def fail_completion(src, dst):
        if Path(dst).name == 'migration.json':
            raise OSError('simulated audit publication failure')
        return original_replace(src, dst)
    monkeypatch.setattr(migration.os, 'replace', fail_completion)
    with pytest.raises(OSError, match='publication failure'):
        migration.migrate(legacy, canonical, out)
    assert not out.exists()
    assert not list(out.parent.glob('.proiel-migration-*'))


def test_concurrent_output_reservation_is_not_replaced(inputs, monkeypatch):
    legacy, canonical, out = inputs
    original_mkdir = Path.mkdir
    def competing_mkdir(path, *args, **kwargs):
        if path == out:
            original_mkdir(path)
            (path / 'other-worker').write_bytes(b'claimed by another worker')
        return original_mkdir(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'mkdir', competing_mkdir)
    with pytest.raises(FileExistsError):
        migration.migrate(legacy, canonical, out)
    assert (out / 'other-worker').read_bytes() == b'claimed by another worker'
    assert not (out / 'migration.json').exists()
    assert not list(out.parent.glob('.proiel-migration-*'))
