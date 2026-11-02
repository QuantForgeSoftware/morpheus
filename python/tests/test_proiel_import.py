"""Adversarial tests for atomic complete-sentence annotation patches."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import Book, MorphToken, build_source, segment_sentences

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts' / 'apply_proiel_conllu.py'
spec = importlib.util.spec_from_file_location('apply_proiel_conllu', SCRIPT)
exchange = importlib.util.module_from_spec(spec)
spec.loader.exec_module(exchange)


@pytest.fixture
def patch(tmp_path):
    book = Book('61', 'Matthew', 'MATT')
    tokens = [MorphToken(book=book, chapter=1, verse=1, pos='N-', parse='----NSM-',
                         text=w, word=w, normalized=w.rstrip('.'), lemma=w.rstrip('.'))
              for w in ['λόγος', 'ἄνθρωπος.']]
    xml = tmp_path / 'source.xml'
    build_source(segment_sentences(tokens), str(xml), source_id='test')
    root = ET.parse(xml).getroot()
    sentence = root.find('.//sentence')
    rows = []
    for index, token in enumerate(sentence.findall('token'), 1):
        rows.append([str(index), token.get('form'), token.get('lemma'), 'NOUN', 'Nb',
                     'Number=Sing|Gender=Masc|Case=Nom|Inflection=Infl',
                     '0' if index == 1 else '1', 'pred' if index == 1 else 'sub', '_',
                     f"TokenId={token.get('id')}|SentenceId={sentence.get('id')}|Citation={token.get('citation-part')}"])
    return xml, root, rows


def run_patch(patch, rows=None, header=True, output=None):
    xml, root, original_rows = patch
    conllu = xml.with_suffix('.conllu')
    header_text = f'# source_sha256 = {exchange.source_fingerprint(root)}\n' if header else ''
    conllu.write_text(header_text + '\n'.join('\t'.join(r) for r in (original_rows if rows is None else rows)) + '\n')
    out = output or xml.with_name('result.xml')
    return exchange.apply_conllu(str(xml), str(conllu), str(out), 'reviewed'), out


def test_supported_layers_persist_and_original_untouched(patch):
    xml, root, rows = patch
    original = xml.read_bytes()
    rows[0][2] = 'λέξις'
    rows[0][3:6] = ['PROPN', 'Ne', 'Number=Plur|Gender=Fem|Case=Acc|Inflection=Infl']
    rows[0][9] += '|InfoStatus=new'
    errors, out = run_patch(patch)
    assert errors == []
    assert xml.read_bytes() == original
    sentence = ET.parse(out).find('.//sentence')
    first, second = sentence.findall('token')
    assert sentence.get('status') == 'reviewed'
    assert first.get('lemma') == 'λέξις'
    assert first.get('part-of-speech') == 'Ne'
    assert first.get('morphology') == '-p---fa--i'
    assert first.get('information-status') == 'new'
    assert second.get('head-id') == first.get('id')


@pytest.mark.parametrize('mutation', [
    lambda rows: rows[0].pop(),
    lambda rows: rows[0].append('extra'),
    lambda rows: rows[0].__setitem__(0, '1.1'),
    lambda rows: rows[0].__setitem__(0, '1-2'),
    lambda rows: rows.pop(),
    lambda rows: rows.append(rows[0][:]),
    lambda rows: rows[0].__setitem__(1, 'changed'),
    lambda rows: rows[0].__setitem__(3, 'VERB'),
    lambda rows: rows[0].__setitem__(5, 'Typo=Yes'),
    lambda rows: rows[0].__setitem__(6, '99'),
    lambda rows: rows[0].__setitem__(6, '01'),
    lambda rows: rows[0].__setitem__(9, rows[0][9].replace('SentenceId=', 'SentenceId=999')),
    lambda rows: rows[0].__setitem__(6, '_'),
    lambda rows: rows[0].__setitem__(7, '_'),
    lambda rows: rows[0].__setitem__(8, '1:xsub'),
    lambda rows: rows[0].__setitem__(9, rows[0][9] + '|Unknown=value'),
    lambda rows: rows[0].__setitem__(9, rows[0][9] + '|TokenId=999'),
    lambda rows: rows[0].__setitem__(9, rows[0][9].replace('TokenId=', 'Missing=')),
    lambda rows: rows[0].__setitem__(9, rows[0][9].replace('TokenId=', 'TokenId=999')),
    lambda rows: rows[0].__setitem__(9, rows[0][9].replace('Citation=', 'Citation=wrong')),
])
def test_invalid_patch_does_not_create_output_or_promote_source(patch, mutation):
    xml, _, rows = patch
    original = xml.read_bytes()
    mutation(rows)
    errors, out = run_patch(patch)
    assert errors
    assert not out.exists()
    assert xml.read_bytes() == original


def test_stale_fingerprint_and_missing_fingerprint_rejected(patch):
    errors, out = run_patch(patch, header=False)
    assert errors and not out.exists()
    xml, _, _ = patch
    tree = ET.parse(xml)
    tree.find('.//token').set('lemma', 'fresh')
    tree.write(xml, encoding='utf-8', xml_declaration=True)
    errors, out = run_patch(patch)
    assert any('stale' in e for e in errors)
    assert not out.exists()


def test_invalid_graph_preserves_existing_output_and_in_place_source(patch):
    xml, _, rows = patch
    rows[0][6] = '2'  # disconnected/rootless cycle
    original = xml.read_bytes()
    errors, out = run_patch(patch, output=xml)
    assert errors
    assert out.read_bytes() == original
    out = xml.with_name('existing.xml')
    out.write_bytes(b'previous result')
    errors, _ = run_patch(patch, output=out)
    assert errors and out.read_bytes() == b'previous result'
    assert not list(xml.parent.glob('.proiel-import-*'))


@pytest.mark.parametrize('kind', ['empty', 'secondary'])
def test_unsupported_native_features_fail_explicitly(patch, kind):
    xml, root, _ = patch
    token = root.find('.//token')
    if kind == 'empty':
        token.attrib.pop('form')
        token.set('empty-token-sort', 'P')
    else:
        ET.SubElement(token, 'slash', {'target-id': '1', 'relation': 'xsub'})
    ET.ElementTree(root).write(xml, encoding='utf-8', xml_declaration=True)
    # Reparse so the exchange fingerprint includes the exact source tree.
    patch = xml, ET.parse(xml).getroot(), patch[2]
    errors, out = run_patch(patch)
    assert any('native XML' in e for e in errors)
    assert not out.exists()


def test_unprojected_morphology_survives_unchanged_view():
    assert exchange._edited_morphology('-x---mn--i', 'Gender=Masc|Case=Nom|Inflection=Infl') == '-x---mn--i'
    assert exchange._edited_morphology('-s---mn--i', '_') == '----------'


def test_repeated_sentence_block_rejected_atomically(patch):
    xml, root, rows = patch
    conllu = xml.with_suffix('.conllu')
    block = '\n'.join('\t'.join(r) for r in rows)
    conllu.write_text(f'# source_sha256 = {exchange.source_fingerprint(root)}\n{block}\n\n{block}\n')
    out = xml.with_name('repeated.xml')
    errors = exchange.apply_conllu(str(xml), str(conllu), str(out), 'reviewed')
    assert any('repeated sentence' in e for e in errors)
    assert not out.exists()


def test_information_status_can_be_removed_without_losing_metadata(patch):
    xml, root, rows = patch
    sentence = root.find('.//sentence')
    sentence.set('annotated-by', 'independent-worker')
    token = sentence.find('token')
    token.set('information-status', 'old')
    token.set('presentation-after', '· ')
    ET.ElementTree(root).write(xml, encoding='utf-8', xml_declaration=True)
    patch = xml, ET.parse(xml).getroot(), rows
    errors, out = run_patch(patch)
    assert errors == []
    sentence = ET.parse(out).find('.//sentence')
    assert sentence.get('annotated-by') == 'independent-worker'
    token = sentence.find('token')
    assert token.get('information-status') is None
    assert token.get('presentation-after') == '· '


@pytest.mark.parametrize('target', ['token', 'sentence'])
def test_duplicate_source_ids_rejected(patch, target):
    xml, root, rows = patch
    if target == 'token':
        first, second = root.findall('.//token')
        second.set('id', first.get('id'))
    else:
        div = root.find('.//div')
        ET.SubElement(div, 'sentence', root.find('.//sentence').attrib.copy())
    ET.ElementTree(root).write(xml, encoding='utf-8', xml_declaration=True)
    patch = xml, ET.parse(xml).getroot(), rows
    errors, out = run_patch(patch)
    assert any('duplicate' in e for e in errors)
    assert not out.exists()


def test_complete_sentence_subset_keeps_other_sentences_untouched(patch):
    import copy
    xml, root, rows = patch
    first = root.find('.//sentence')
    other = copy.deepcopy(first)
    other.set('id', '10001')
    for index, token in enumerate(other.findall('token'), 10001):
        token.set('id', str(index))
    root.find('.//div').append(other)
    ET.ElementTree(root).write(xml, encoding='utf-8', xml_declaration=True)
    patch = xml, ET.parse(xml).getroot(), rows
    errors, out = run_patch(patch)
    assert errors == []
    untouched = ET.parse(out).findall('.//sentence')[1]
    # ElementTree indentation normalizes whitespace; compare attributes and tokens.
    assert untouched.attrib == other.attrib
    assert [t.attrib for t in untouched.findall('token')] == [t.attrib for t in other.findall('token')]
    assert untouched.get('status') == 'unannotated'


@pytest.mark.parametrize('output_mode', ['new', 'existing', 'in-place'])
def test_source_change_during_validation_blocks_publication(patch, monkeypatch, output_mode):
    xml, _, _ = patch
    original_source = xml.read_bytes()
    concurrent_source = original_source + b'\n'
    out = xml if output_mode == 'in-place' else xml.with_name('result.xml')
    if output_mode == 'existing':
        out.write_bytes(b'previous accepted result')
    original_validate = exchange.validate_source
    def validate_and_change_source(path):
        errors = original_validate(path)
        xml.write_bytes(concurrent_source)
        return errors
    monkeypatch.setattr(exchange, 'validate_source', validate_and_change_source)
    errors, _ = run_patch(patch, output=out)
    assert any('source changed during validation' in error for error in errors)
    assert xml.read_bytes() == concurrent_source
    if output_mode == 'new':
        assert not out.exists()
    elif output_mode == 'existing':
        assert out.read_bytes() == b'previous accepted result'
    else:
        assert out.read_bytes() == concurrent_source
    assert not list(xml.parent.glob('.proiel-import-*'))


@pytest.mark.parametrize('output_mode', ['new', 'existing', 'in-place'])
@pytest.mark.parametrize('source_shape', ['multiple', 'nested', 'unidentified'])
def test_forged_source_scope_cannot_bypass_single_source_editing_contract(patch, output_mode, source_shape):
    """Even complete, fingerprinted rows cannot enlarge the exchange scope."""
    import copy
    xml, root, rows = patch
    blocks = [rows]
    if source_shape == 'unidentified':
        root.find('source').attrib.pop('id')
    else:
        second = copy.deepcopy(root.find('source'))
        second.set('id', 'independent-synthetic-source')
        second.find('.//sentence').set('id', '101')
        for index, token in enumerate(second.findall('.//token'), 101):
            token.set('id', str(index))
        second_rows = copy.deepcopy(rows)
        for index, row in enumerate(second_rows, 101):
            row[9] = (row[9].replace(f'TokenId={index - 100}|', f'TokenId={index}|')
                      .replace('SentenceId=1|', 'SentenceId=101|'))
        blocks.append(second_rows)
        if source_shape == 'multiple':
            root.append(second)
        else:
            root.find('source').append(second)
    ET.ElementTree(root).write(xml, encoding='utf-8', xml_declaration=True)
    original = xml.read_bytes()
    root = exchange.parse_xml(original)
    conllu = xml.with_suffix('.conllu')
    conllu.write_text(f'# source_sha256 = {exchange.source_fingerprint(root)}\n' +
                      '\n\n'.join('\n'.join('\t'.join(row) for row in block) for block in blocks) + '\n')
    out = xml if output_mode == 'in-place' else xml.with_name('scope-result.xml')
    if output_mode == 'existing':
        out.write_bytes(b'previous accepted result')
    errors = exchange.apply_conllu(str(xml), str(conllu), str(out), 'reviewed')
    assert any('exactly one identified direct source' in error for error in errors)
    assert xml.read_bytes() == original
    if output_mode == 'new':
        assert not out.exists()
    elif output_mode == 'existing':
        assert out.read_bytes() == b'previous accepted result'
    else:
        assert out.read_bytes() == original
    assert not list(xml.parent.glob('.proiel-import-*'))
