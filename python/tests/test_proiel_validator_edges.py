"""Malformed project XML must fail even when optional XSD is unavailable."""
import xml.etree.ElementTree as ET
import pytest
from morpheus_toolkit.proiel import validate_source


def root():
    return ET.fromstring('<proiel schema-version="2.1"><source id="test" language="grc">'
                         '<title>Test</title><citation-part>Test</citation-part>'
                         '<div id="1"><title>Test</title><sentence id="1" status="annotated">'
                         '<token id="1" form="x" lemma="x" part-of-speech="Nb" morphology="----------" citation-part="T 1.1" relation="pred"/>'
                         '<token id="2" empty-token-sort="V" head-id="1" relation="xobj"/>'
                         '</sentence></div></source></proiel>')


def errors(tmp_path, doc):
    path = tmp_path / 'fixture.xml'
    ET.ElementTree(doc).write(path, encoding='utf-8')
    return validate_source(str(path))


def test_empty_annotation_values_are_optional(tmp_path):
    assert errors(tmp_path, root()) == []


@pytest.mark.parametrize('key,value', [('part-of-speech', 'bogus'), ('morphology', 'bogus'), ('lemma', ' ')])
def test_supplied_empty_annotation_values_are_validated(tmp_path, key, value):
    doc = root()
    doc.findall('.//token')[1].set(key, value)
    assert errors(tmp_path, doc)


def test_missing_source_identity_rejected(tmp_path):
    doc = root()
    doc.find('source').attrib.pop('id')
    assert any('missing id' in e for e in errors(tmp_path, doc))


def test_annotated_empty_sentence_rejected(tmp_path):
    doc = root()
    sentence = doc.find('.//sentence')
    for token in list(sentence):
        sentence.remove(token)
    assert any('no tokens' in e for e in errors(tmp_path, doc))


def test_unknown_token_child_rejected(tmp_path):
    doc = root()
    ET.SubElement(doc.find('.//token'), 'unpreserved')
    assert any('unsupported child' in e for e in errors(tmp_path, doc))


def test_malformed_secondary_edge_rejected(tmp_path):
    doc = root()
    ET.SubElement(doc.find('.//token'), 'slash', {'target-id': '2', 'relation': 'xsub', 'ignored': 'data'})
    assert any('malformed secondary' in e for e in errors(tmp_path, doc))


def test_antecedent_can_cross_sentences_but_must_exist(tmp_path):
    doc = root()
    first, second = doc.findall('.//token')
    first.set('antecedent-id', '2')
    second.attrib.pop('head-id')
    second.set('relation', 'pred')
    doc.find('.//sentence').remove(second)
    other = ET.SubElement(doc.find('.//div'), 'sentence', {'id': '2', 'status': 'annotated'})
    other.append(second)
    assert errors(tmp_path, doc) == []
    first.set('antecedent-id', '999')
    assert any('antecedent-id' in e for e in errors(tmp_path, doc))
