"""Independent synthetic input-pack isolation and contamination regressions."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import BOOKS, MorphToken, build_source, segment_sentences

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / 'scripts'))
spec = importlib.util.spec_from_file_location('overlap_tasks_test', REPO / 'scripts' / 'prepare_proiel_annotation_tasks.py')
TASKS = importlib.util.module_from_spec(spec)
spec.loader.exec_module(TASKS)
import prepare_proiel_pilot as PILOT

ACTORS = ['human-A-unique', 'human-B-unique']


def sha(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def inputs(tmp_path):
    rows = []
    for code, last_verse in [('62', 45), ('66', 32), ('80', 27), ('82', 21), ('83', 10), ('87', 20)]:
        for verse in range(1, last_verse + 1):
            word = 'λόγος.'
            rows.append(MorphToken(BOOKS[code], 1, verse, 'N-', '----NSM-', word, word, 'λόγος', 'λόγος'))
    source = tmp_path / 'source.xml'
    build_source(segment_sentences(rows), str(source), source_id='sblgnt',
                 export_time='2026-11-02T12:00:00+00:00', source_date='2026-11-02')
    manual = tmp_path / 'manual.md'
    manual.write_text('Common draft manual. Independent annotation is still pending.\n')
    pilot = tmp_path / 'pilot.json'
    PILOT.prepare(source, pilot, manual)
    return source, pilot, manual, tmp_path / 'tasks'


def prepare(inputs, actors=ACTORS):
    return TASKS.prepare(*inputs, actors)


def verify(inputs):
    source, pilot, manual, out = inputs
    return TASKS.verify(out, source, pilot, manual)


def test_two_packs_share_only_clean_base_manual_and_identical_workset(inputs):
    source, pilot, manual, out = inputs
    before = [p.read_bytes() for p in (source, pilot, manual)]
    steward = prepare(inputs)
    assert verify(inputs) == steward
    assert {p.name for p in out.iterdir()} == {'annotator-1', 'annotator-2', 'steward.json'}
    assert [p.read_bytes() for p in (source, pilot, manual)] == before
    pilot_data = json.loads(pilot.read_bytes())
    expected_sids = {sid for c in pilot_data['chapters'] for sid in c['independent_overlap_proposal']['sentence_ids']}
    assignments = []
    for index, own_actor in enumerate(ACTORS, 1):
        pack = out / f'annotator-{index}'
        assert {p.name for p in pack.iterdir()} == {'base.xml', 'guidelines.md', 'assignment.json'}
        assert (pack / 'base.xml').read_bytes() == source.read_bytes()
        assert (pack / 'guidelines.md').read_bytes() == manual.read_bytes()
        assignment = json.loads((pack / 'assignment.json').read_bytes())
        assignments.append(assignment)
        assert assignment['declared_annotator_id'] == own_actor
        assert assignment['state'] == 'draft_unfrozen'
        assert assignment['qualified_human_approval'] is None
        assert assignment['independence_certified'] is False
        assert assignment['workset']['source_sha256'] == sha(source.read_bytes())
        assert assignment['workset']['guidelines_sha256'] == sha(manual.read_bytes())
        assert assignment['workset']['pilot_manifest_sha256'] == sha(pilot.read_bytes())
        assert {r['sentence_id'] for r in assignment['workset']['sentences']} == expected_sids
        payload = {k: v for k, v in assignment.items() if k != 'assignment_sha256'}
        assert assignment['assignment_sha256'] == sha(TASKS._bytes(payload))
        assert steward['packs'][index - 1]['files']['assignment.json'] == sha((pack / 'assignment.json').read_bytes())
        assert assignment['workset_sha256'] == sha(TASKS._bytes(assignment['workset']))
        assert 'splits' not in assignment and 'proposed_test' not in (pack / 'assignment.json').read_text()
        other_actor = ACTORS[1] if index == 1 else ACTORS[0]
        assert all(other_actor.encode() not in path.read_bytes() for path in pack.iterdir())
        copied = ET.parse(pack / 'base.xml')
        assert all(s.get('status') == 'unannotated' for s in copied.findall('.//sentence'))
        assert all(t.get('relation') is None and t.get('head-id') is None and t.get('information-status') is None
                   for t in copied.findall('.//token'))
        assert any('seed morphology' in text for text in assignment['limitations'])
    assert assignments[0]['workset'] == assignments[1]['workset']
    assert assignments[0]['assignment_sha256'] != assignments[1]['assignment_sha256']
    assert steward['surface_tokens'] == pilot_data['counts']['independent_overlap_surface_tokens']
    assert steward['state'] == 'draft_unfrozen' and steward['human_approval'] is None


@pytest.mark.parametrize('actors', [None, 'ab', {'a': 1, 'b': 2}, [], ['only-one'], ['same', 'same'], ['same', 'SAME'],
                                    ['okay', ''], ['okay', '../escape'], ['okay', ' white'],
                                    ['one', 'two', 'three']])
def test_missing_duplicate_or_invalid_declared_actor_ids_refused(inputs, actors):
    with pytest.raises(ValueError):
        prepare(inputs, actors)
    assert not inputs[3].exists()


@pytest.mark.parametrize('contamination', ['head', 'relation', 'information', 'empty', 'annotator',
                                           'reviewer', 'model', 'confidence', 'antecedent',
                                           'secondary', 'token_note', 'sentence_note', 'comment',
                                           'pi', 'mixed_text', 'definition_suggestion', 'annotated_status'])
def test_annotations_and_provenance_are_refused_not_silently_stripped(inputs, contamination):
    source, _, _, out = inputs
    root = ET.parse(source).getroot()
    token, sentence = root.find('.//token'), root.find('.//sentence')
    if contamination == 'head': token.set('head-id', '1')
    elif contamination == 'relation': token.set('relation', 'pred')
    elif contamination == 'information': token.set('information-status', 'new')
    elif contamination == 'empty': ET.SubElement(sentence, 'token', {'id': '999', 'empty-token-sort': 'V'})
    elif contamination == 'annotator': sentence.set('annotated-by', 'another-human')
    elif contamination == 'reviewer': sentence.set('reviewed-by', 'another-human')
    elif contamination == 'model': token.set('model-version', 'suggestion-model')
    elif contamination == 'confidence': token.set('confidence', '0.99')
    elif contamination == 'antecedent': token.set('antecedent-id', '1')
    elif contamination == 'secondary': ET.SubElement(token, 'slash', {'target-id': '1', 'relation': 'xsub'})
    elif contamination == 'token_note': ET.SubElement(token, 'note').text = 'another annotation'
    elif contamination == 'sentence_note': ET.SubElement(sentence, 'note').text = 'another annotation'
    elif contamination == 'comment': root.insert(0, ET.Comment('private annotation suggestion'))
    elif contamination == 'pi': root.insert(0, ET.ProcessingInstruction('suggestion', 'private'))
    elif contamination == 'mixed_text': token.tail = 'A hidden answer after the token'
    elif contamination == 'definition_suggestion': root.find('.//annotation/relations/value').set('summary', 'private head proposal')
    else: sentence.set('status', 'annotated')
    ET.ElementTree(root).write(source, encoding='utf-8', xml_declaration=True)
    before = source.read_bytes()
    with pytest.raises(ValueError, match='baseline|suggestions|provenance|annotation'):
        prepare(inputs)
    assert source.read_bytes() == before and not out.exists()


@pytest.mark.parametrize('which', ['source', 'manual', 'pilot_bytes'])
def test_current_input_binding_changes_invalidate_prepared_packs(inputs, which):
    source, pilot, manual, out = inputs
    prepare(inputs)
    evidence = (out / 'steward.json').read_bytes()
    if which == 'source':
        root = ET.parse(source).getroot()
        root.find('.//token').set('lemma', 'ἄλλος')
        ET.ElementTree(root).write(source, encoding='utf-8', xml_declaration=True)
    elif which == 'manual':
        manual.write_text('Revised guideline policy\n')
    else:
        # JSON whitespace does not change draft selection semantics, but the pack
        # must still bind to the exact pilot-manifest revision supplied to actors.
        pilot.write_text(pilot.read_text() + '\n')
    with pytest.raises(ValueError):
        verify(inputs)
    assert (out / 'steward.json').read_bytes() == evidence


@pytest.mark.parametrize('target', ['base', 'manual', 'actor', 'assignment', 'steward', 'extra_submission'])
def test_tampering_or_foreign_answers_inside_a_pack_fail_verification(inputs, target):
    _, _, _, out = inputs
    prepare(inputs)
    pack = out / 'annotator-1'
    if target == 'base':
        (pack / 'base.xml').write_bytes((pack / 'base.xml').read_bytes() + b'\n')
    elif target == 'manual':
        (pack / 'guidelines.md').write_text('Unbound private instructions\n')
    elif target == 'extra_submission':
        (pack / 'other-annotator-submission.xml').write_text('<answers/>')
    elif target == 'steward':
        path = out / 'steward.json'
        data = json.loads(path.read_bytes())
        data['packs'][1]['declared_annotator_id'] = ACTORS[0]
        path.write_text(json.dumps(data))
    else:
        path = pack / 'assignment.json'
        data = json.loads(path.read_bytes())
        if target == 'actor': data['declared_annotator_id'] = ACTORS[1]
        else: data['workset']['sentences'].pop()
        path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        verify(inputs)


def test_existing_bundle_and_symlink_are_immutable(inputs, tmp_path):
    prepare(inputs)
    before = (inputs[3] / 'steward.json').read_bytes()
    with pytest.raises(ValueError, match='already exists'):
        prepare(inputs)
    assert (inputs[3] / 'steward.json').read_bytes() == before
    symlink = tmp_path / 'task-alias'
    symlink.symlink_to(inputs[3], target_is_directory=True)
    with pytest.raises(ValueError):
        TASKS.prepare(inputs[0], inputs[1], inputs[2], symlink, ACTORS)
    assert symlink.is_symlink()


def test_mismatched_source_id_and_unbound_manual_refused(inputs, tmp_path):
    source, _, manual, out = inputs
    unbound = tmp_path / 'unbound-pilot.json'
    PILOT.prepare(source, unbound)
    with pytest.raises(ValueError):
        TASKS.prepare(source, unbound, manual, out, ACTORS)
    root = ET.parse(source).getroot()
    root.find('source').set('id', 'different-source')
    ET.ElementTree(root).write(source, encoding='utf-8', xml_declaration=True)
    with pytest.raises(ValueError):
        prepare(inputs)
    assert not out.exists()


def test_failed_publication_leaves_no_partial_bundle_or_overwrite(inputs, monkeypatch):
    real = TASKS.os.replace
    publications = 0
    def fail_second_move(source, target):
        nonlocal publications
        publications += 1
        if publications == 2:
            raise OSError('synthetic publication failure')
        return real(source, target)
    monkeypatch.setattr(TASKS.os, 'replace', fail_second_move)
    with pytest.raises(OSError, match='synthetic'):
        prepare(inputs)
    assert not inputs[3].exists()
    assert not list(inputs[3].parent.glob('.proiel-overlap-*'))


def test_cli_prepare_verify_and_missing_completion_marker(inputs):
    source, pilot, manual, out = inputs
    args = ['--xml', str(source), '--pilot', str(pilot), '--guidelines', str(manual), '--bundle', str(out)]
    assert TASKS.main(['prepare', *args, '--annotator', ACTORS[0], '--annotator', ACTORS[1]]) == 0
    assert TASKS.main(['verify', *args]) == 0
    (out / 'steward.json').unlink()
    assert TASKS.main(['verify', *args]) == 1


def test_concurrent_output_reservation_never_replaces_another_bundle(inputs, monkeypatch):
    out = inputs[3]
    original_mkdir = Path.mkdir
    def competing_mkdir(path, *args, **kwargs):
        if path == out:
            original_mkdir(path)
            (out / 'other-worker-evidence').write_bytes(b'preserve another owner')
        return original_mkdir(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'mkdir', competing_mkdir)
    with pytest.raises(FileExistsError):
        prepare(inputs)
    assert (out / 'other-worker-evidence').read_bytes() == b'preserve another owner'
    assert {p.name for p in out.iterdir()} == {'other-worker-evidence'}
    assert not list(out.parent.glob('.proiel-overlap-*'))


def test_empty_guidelines_and_assignment_symlink_are_rejected(inputs):
    prepare(inputs)
    pack = inputs[3] / 'annotator-1'
    assignment = pack / 'assignment.json'
    assignment.unlink()
    assignment.symlink_to(inputs[3] / 'annotator-2' / 'assignment.json')
    with pytest.raises(ValueError):
        verify(inputs)
    inputs[2].write_text('   \n')
    other = inputs[3].parent / 'empty-guidelines-task'
    with pytest.raises(ValueError, match='nonempty UTF-8'):
        TASKS.prepare(inputs[0], inputs[1], inputs[2], other, ACTORS)
    assert not other.exists()
