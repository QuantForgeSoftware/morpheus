"""Immutable worker input manifest tests, using only synthetic sources."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import Book, MorphToken, build_source, segment_sentences

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/proiel_batch.py'
spec = importlib.util.spec_from_file_location('proiel_batch', SCRIPT)
batch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(batch)


@pytest.fixture
def source(tmp_path):
    token = MorphToken(book=Book('61', 'Matthew', 'MATT'), chapter=1, verse=1,
                       pos='N-', parse='----NSM-', text='λόγος.', word='λόγος.',
                       normalized='λόγος', lemma='λόγος')
    xml = tmp_path / 'source.xml'
    build_source(segment_sentences([token]), str(xml), source_id='synthetic')
    return xml


def test_prepare_verify_identities_determinism_and_no_implicit_inputs(source):
    out = source.parent / 'isolated-worker' / 'manifest.json'
    before = source.read_bytes()
    manifest = batch.prepare(source, out)
    assert manifest == batch.verify(out, source)
    assert manifest['source']['sha256'] == hashlib.sha256(before).hexdigest()
    root = ET.parse(source).getroot()
    sentence = root.find('.//sentence')
    assert manifest['source']['sources'] == [{'source_id': 'synthetic', 'sentences': [
        {'sentence_id': sentence.get('id'), 'token_ids': [root.find('.//token').get('id')]}]}]
    assert manifest['source']['schema_version'] == '2.1'
    assert manifest['allowed_inputs'] == [] and manifest['guidelines'] is None
    first_bytes = out.read_bytes()
    assert batch.prepare(source, out) == manifest
    assert out.read_bytes() == first_bytes
    assert source.read_bytes() == before
    assert not list(out.parent.glob('.proiel-manifest-*'))


def test_immutable_manifest_cannot_replace_existing_different_content(source):
    out = source.parent / 'manifest.json'
    out.write_bytes(b'already occupied')
    with pytest.raises(ValueError, match='immutable'):
        batch.prepare(source, out)
    assert out.read_bytes() == b'already occupied'
    assert not list(out.parent.glob('.proiel-manifest-*'))


def test_stale_source_rejected_even_for_whitespace_only_changes(source):
    out = source.parent / 'manifest.json'
    batch.prepare(source, out)
    source.write_bytes(source.read_bytes() + b'\n')
    with pytest.raises(ValueError, match='stale source'):
        batch.verify(out, source)
    with pytest.raises(ValueError, match='immutable'):
        batch.prepare(source, out)


@pytest.mark.parametrize('identity', ['sentence', 'token'])
def test_duplicate_identities_rejected_before_manifest_creation(source, identity):
    import copy
    root = ET.parse(source).getroot()
    if identity == 'sentence':
        root.find('.//div').append(copy.deepcopy(root.find('.//sentence')))
    else:
        root.find('.//sentence').append(copy.deepcopy(root.find('.//token')))
    ET.ElementTree(root).write(source, encoding='utf-8')
    out = source.parent / 'manifest.json'
    with pytest.raises(ValueError, match='duplicate'):
        batch.prepare(source, out)
    assert not out.exists()


def test_malformed_xml_and_missing_input_rejected(source):
    out = source.parent / 'manifest.json'
    source.write_text('<broken')
    with pytest.raises(ValueError, match='invalid PROIEL'):
        batch.prepare(source, out)
    with pytest.raises(ValueError, match='regular input file'):
        batch.prepare(source.parent / 'absent.xml', out)
    with pytest.raises(ValueError, match='regular input file'):
        batch.prepare(source.parent, out)
    assert not out.exists()


def test_guidelines_pinned_and_relocation_checked_by_digest(source):
    manual = source.parent / 'manual.md'
    manual.write_text('frozen draft; human approval remains pending')
    out = source.parent / 'manifest.json'
    batch.prepare(source, out, guidelines=manual)
    moved = source.parent / 'relocated.md'
    moved.write_bytes(manual.read_bytes())
    assert batch.verify(out, source, guidelines=moved)
    manual.write_text('changed rules')
    with pytest.raises(ValueError, match='stale guidelines'):
        batch.verify(out, source)


def test_allowed_inputs_are_explicit_digest_checked_declarations(source):
    local = source.parent / 'data.txt'
    local.write_bytes(b'synthetic data only')
    digest = hashlib.sha256(local.read_bytes()).hexdigest()
    declarations = source.parent / 'allowlist.json'
    declarations.write_text(json.dumps([{'path': 'data.txt', 'sha256': digest,
                                         'rights_status': 'pending external decision'}]))
    out = source.parent / 'manifest.json'
    result = batch.prepare(source, out, allowed_inputs=declarations)
    assert result['allowed_inputs'] == [{'path': str(local), 'sha256': digest,
                                        'rights_status': 'pending external decision'}]
    assert batch.verify(out, source) == result
    local.write_bytes(b'changed')
    with pytest.raises(ValueError, match='stale allowed input'):
        batch.verify(out, source)


@pytest.mark.parametrize('declarations', [
    {}, [None], [{'path': 'missing'}], [{'path': 'missing', 'sha256': 'not-a-digest'}],
    [{'path': 'missing', 'sha256': '0' * 64}],
])
def test_invalid_allowed_input_declarations_fail_closed(source, declarations):
    path = source.parent / 'allowlist.json'
    path.write_text(json.dumps(declarations))
    out = source.parent / 'manifest.json'
    with pytest.raises(ValueError):
        batch.prepare(source, out, allowed_inputs=path)
    assert not out.exists()


def test_wrong_allowed_input_checksum_does_not_approve_file(source):
    path = source.parent / 'allowlist.json'
    path.write_text(json.dumps([{'path': source.name, 'sha256': '0' * 64}]))
    with pytest.raises(ValueError, match='checksum mismatch'):
        batch.prepare(source, source.parent / 'manifest.json', allowed_inputs=path)


def test_duplicate_allowed_paths_rejected(source):
    declaration = {'path': source.name, 'sha256': hashlib.sha256(source.read_bytes()).hexdigest()}
    path = source.parent / 'allowlist.json'
    path.write_text(json.dumps([declaration, declaration]))
    with pytest.raises(ValueError, match='duplicate allowed input'):
        batch.prepare(source, source.parent / 'manifest.json', allowed_inputs=path)


def test_symlink_output_refused_without_touching_target(source):
    target = source.parent / 'target.json'
    target.write_bytes(b'existing')
    out = source.parent / 'manifest.json'
    out.symlink_to(target)
    with pytest.raises(ValueError, match='immutable'):
        batch.prepare(source, out)
    assert target.read_bytes() == b'existing'


def test_manifest_tampering_and_duplicate_json_keys_rejected(source):
    out = source.parent / 'manifest.json'
    manifest = batch.prepare(source, out)
    manifest['source']['sources'][0]['sentences'][0]['token_ids'] = ['999']
    out.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match='batch ID'):
        batch.verify(out, source)
    out.write_text('{"manifest_version":1,"manifest_version":2}')
    with pytest.raises(ValueError, match='duplicate JSON key'):
        batch.verify(out, source)


def test_cli_error_exit_and_success(source, capsys):
    out = source.parent / 'worker' / 'manifest.json'
    assert batch.main(['prepare', '--xml', str(source), '--out', str(out)]) == 0
    assert batch.main(['verify', str(out), '--xml', str(source)]) == 0
    source.write_bytes(source.read_bytes() + b'\n')
    assert batch.main(['verify', str(out), '--xml', str(source)]) == 1
    assert 'stale source' in capsys.readouterr().err


@pytest.mark.parametrize('malformation', ['missing-source-id', 'empty-source', 'empty-sentence'])
def test_empty_or_unidentified_batches_rejected(source, malformation):
    root = ET.parse(source).getroot()
    if malformation == 'missing-source-id':
        root.find('source').attrib.pop('id')
    elif malformation == 'empty-source':
        div = root.find('.//div')
        div.remove(div.find('sentence'))
    else:
        sentence = root.find('.//sentence')
        sentence.remove(sentence.find('token'))
    ET.ElementTree(root).write(source, encoding='utf-8')
    with pytest.raises(ValueError):
        batch.prepare(source, source.parent / 'manifest.json')


def test_nonfinite_declaration_metadata_rejected(source):
    declarations = source.parent / 'allowlist.json'
    declarations.write_text('[{"path":"x","score":NaN}]')
    with pytest.raises(ValueError, match='non-finite'):
        batch.prepare(source, source.parent / 'manifest.json', allowed_inputs=declarations)
