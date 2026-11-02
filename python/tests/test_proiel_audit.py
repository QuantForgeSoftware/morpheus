"""Synthetic edit provenance: declarations and observed differences stay distinct."""
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from audit_proiel_edits import audit, main


def pair(tmp_path):
    before = tmp_path / 'before.xml'
    before.write_text('<proiel><source id="test"><div><sentence id="1" status="annotated">'
                      '<token id="1" form="x" lemma="a" relation="pred"/>'
                      '</sentence></div></source></proiel>')
    after = tmp_path / 'after.xml'
    root = ET.parse(before)
    root.find('.//token').set('lemma', 'b')
    root.write(after)
    return before, after


def test_observed_edit_and_hashes(tmp_path):
    before, after = pair(tmp_path)
    result = audit(before, after, actor='fixture', origin='tool')
    assert result['changes'] == [{'source_id': 'test', 'kind': 'token', 'id': '1',
                                 'operation': 'edited', 'fields': {'lemma': {'before': 'a', 'after': 'b'}}}]
    assert result['before_sha256'] != result['after_sha256']
    assert 'reviewed' not in result


def test_no_change_has_no_edits(tmp_path):
    before, _ = pair(tmp_path)
    assert audit(before, before, actor='fixture', origin='tool')['changes'] == []


def test_model_declaration_required(tmp_path):
    before, after = pair(tmp_path)
    with pytest.raises(ValueError, match='model'):
        audit(before, after, actor='fixture', origin='llm')


def test_existing_output_and_inputs_preserved(tmp_path):
    before, after = pair(tmp_path)
    original = before.read_bytes()
    assert main([str(before), str(after), '--out', str(before), '--actor', 'fixture', '--origin', 'tool']) == 1
    assert before.read_bytes() == original


def test_duplicate_identity_rejected(tmp_path):
    before, after = pair(tmp_path)
    after.write_text(before.read_text().replace('</sentence>', '<token id="1"/></sentence>'))
    with pytest.raises(ValueError, match='duplicate'):
        audit(before, after, actor='fixture', origin='tool')


def test_additions_and_removals_are_explicit(tmp_path):
    before, after = pair(tmp_path)
    root = ET.parse(after)
    root.find('.//token').set('id', '2')
    root.write(after)
    operations = [x['operation'] for x in audit(before, after, actor='fixture', origin='tool')['changes']]
    assert operations == ['removed', 'added']


def test_child_formatting_is_not_an_annotation_edit(tmp_path):
    before, after = pair(tmp_path)
    root = ET.parse(before)
    ET.SubElement(root.find('.//token'), 'slash', {'target-id': '2', 'relation': 'xsub'})
    root.write(before)
    ET.indent(root, space='  ')
    root.write(after)
    assert audit(before, after, actor='fixture', origin='tool')['changes'] == []


def test_pure_byte_api_matches_path_wrapper_without_file_access(tmp_path, monkeypatch):
    from audit_proiel_edits import audit_bytes
    before, after = pair(tmp_path)
    left, right = before.read_bytes(), after.read_bytes()
    expected = audit(before, after, actor='observer fixture', origin='tool', proposal_id='a' * 64,
                     integration_origin='synthetic integration')
    def no_reads(*args):
        raise AssertionError('pure-byte audit attempted filesystem access')
    monkeypatch.setattr(Path, 'read_bytes', no_reads)
    observed = audit_bytes(left, right, actor='observer fixture', origin='tool', proposal_id='a' * 64,
                           integration_origin='synthetic integration')
    assert observed == expected
    assert observed['audit_version'] == 2
    assert observed['authorship_inferred'] is False and observed['human_certification'] is False


def test_exact_sentence_attributes_and_ordered_edge_changes_are_observed(tmp_path):
    from audit_proiel_edits import audit_bytes
    before, after = pair(tmp_path)
    tree = ET.parse(before)
    ET.SubElement(tree.find('.//token'), 'slash', {'target-id': '2', 'relation': 'xsub'})
    tree.write(before)
    tree.find('.//sentence').set('status', 'reviewed')
    tree.find('.//token/slash').set('relation', 'pid')
    tree.write(after)
    observed = audit_bytes(before.read_bytes(), after.read_bytes(), actor='fixture observer', origin='tool')
    sentence, token = observed['changes']
    assert sentence['kind'] == 'sentence'
    assert sentence['fields']['status'] == {'before': 'annotated', 'after': 'reviewed'}
    assert token['fields']['child_annotations']['before'][0]['attributes']['relation'] == 'xsub'
    assert token['fields']['child_annotations']['after'][0]['attributes']['relation'] == 'pid'


def test_token_comments_and_pis_are_serializable_and_preserved_in_child_observations(tmp_path):
    import json
    from audit_proiel_edits import audit_bytes
    before, _ = pair(tmp_path)
    left = before.read_bytes()
    # Fixture token is self-closing; add explicit native children via shared parser.
    from morpheus_toolkit.proiel_xml import parse_xml
    root = parse_xml(left)
    token = root.find('.//token')
    token.append(ET.Comment('  exact comment text  '))
    token.append(ET.ProcessingInstruction('origin', 'synthetic observer'))
    left = ET.tostring(root)
    token[-2].text = '  changed comment text  '
    right = ET.tostring(root)
    observed = audit_bytes(left, right, actor='fixture observer', origin='tool')
    encoded = json.dumps(observed)
    children = observed['changes'][0]['fields']['child_annotations']
    assert children['before'][0]['tag'] == '#comment'
    assert children['before'][0]['text'] == '  exact comment text  '
    assert children['after'][0]['text'] == '  changed comment text  '
    assert children['before'][1]['tag'] == '#processing-instruction'
