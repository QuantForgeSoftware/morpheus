"""Regression coverage for strict XML-backed editing exports."""
import sys
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from validate_proiel_gnt import _write_conllu, main
from apply_proiel_conllu import source_fingerprint
from morpheus_toolkit.proiel import Book, MorphToken, segment_sentences, build_source


def seed(tmp_path):
    token = MorphToken(Book('61', 'Matthew', 'MATT'), 1, 1, 'N-', '----NSM-',
                       'λόγος.', 'λόγος.', 'λόγος', 'λόγος')
    path = tmp_path / 'source.xml'
    build_source(segment_sentences([token]), str(path))
    return path, ET.parse(path).getroot()


def test_unannotated_export_has_no_fabricated_root(tmp_path):
    _, root = seed(tmp_path)
    out = tmp_path / 'view.conllu'
    _write_conllu(root, str(out))
    lines = out.read_text().splitlines()
    assert lines[0] == f'# source_sha256 = {source_fingerprint(root)}'
    row = next(line for line in lines if line and not line.startswith('#')).split('\t')
    assert row[6:9] == ['_', '_', '_']
    assert 'TokenId=1' in row[9] and 'SentenceId=1' in row[9]


@pytest.mark.parametrize('kind', ['empty', 'secondary', 'dangling'])
def test_unrepresentable_exports_do_not_overwrite(tmp_path, kind):
    _, root = seed(tmp_path)
    token = root.find('.//token')
    if kind == 'empty':
        token.attrib.pop('form')
        token.set('empty-token-sort', 'V')
    elif kind == 'secondary':
        ET.SubElement(token, 'slash', {'target-id': '1', 'relation': 'xsub'})
    else:
        token.set('head-id', '999')
    out = tmp_path / 'view.conllu'
    out.write_text('preserve me')
    with pytest.raises(ValueError):
        _write_conllu(root, str(out))
    assert out.read_text() == 'preserve me'


def test_invalid_xml_is_not_exported(tmp_path):
    path, root = seed(tmp_path)
    root.find('.//token').set('part-of-speech', 'invalid')
    ET.ElementTree(root).write(path, encoding='utf-8')
    out = tmp_path / 'view.conllu'
    assert main([str(path), '--conllu', str(out)]) == 1
    assert not out.exists()
