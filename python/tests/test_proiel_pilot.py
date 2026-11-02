"""Synthetic whole-chapter tests for draft pilot sampling and stale protection."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import BOOKS, MorphToken, build_source, segment_sentences

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts' / 'prepare_proiel_pilot.py'
SPEC = importlib.util.spec_from_file_location('pilot_draft_test', SCRIPT)
PILOT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PILOT)
BOOK_VERSES = [('62', 45), ('66', 32), ('80', 27), ('82', 21), ('83', 10), ('87', 20)]


def build(tmp_path, huge_core=False):
    rows = []
    for code, last in BOOK_VERSES:
        for verse in range(1, last + 1):
            count = 1300 if huge_core and code == '62' and verse == 1 else 1 + verse % 4
            for index in range(count):
                end = index == count - 1 and not (code == '62' and verse == 20)
                word = 'λόγος.' if end else 'λόγος'
                rows.append(MorphToken(BOOKS[code], 1, verse, 'N-', '----NSM-', word, word, 'λόγος', 'λόγος'))
    xml = tmp_path / 'full.xml'
    build_source(segment_sentences(rows), str(xml), source_id='sblgnt',
                 export_time='2026-11-02T12:00:00+00:00', source_date='2026-11-02')
    manual = tmp_path / 'manual.md'
    manual.write_text('Synthetic policy; no human approval.\n')
    return xml, manual, tmp_path / 'draft.json'


@pytest.fixture
def inputs(tmp_path):
    return build(tmp_path)


def write(root, xml):
    ET.ElementTree(root).write(xml, encoding='utf-8', xml_declaration=True)


def renumber(root):
    for kind in ('div', 'sentence', 'token'):
        for i, node in enumerate(root.findall('.//' + kind), 1):
            node.set('id', str(i))


def chapter(root, title):
    return next(div for div in root.findall('.//div') if div.findtext('title') == title)


def test_deterministic_immutable_draft_has_exact_coverage_and_no_text_copies(inputs):
    xml, manual, out = inputs
    first = PILOT.prepare(xml, out, manual)
    inode, initial = out.stat().st_ino, out.read_bytes()
    assert PILOT.prepare(xml, out, manual) == first
    assert out.stat().st_ino == inode and out.read_bytes() == initial
    assert PILOT.verify(out, xml) == first
    assert first['state'] == 'draft_unfrozen'
    assert first['human_approval'] is None
    assert first['source']['sha256'] == hashlib.sha256(xml.read_bytes()).hexdigest()
    assert first['guidelines']['sha256'] == hashlib.sha256(manual.read_bytes()).hexdigest()
    assert 'λόγος' not in out.read_text()
    assert len(first['chapters']) == 6
    selected_ids = []
    overlap_count = 0
    for c in first['chapters']:
        rows = c['sentences']
        all_sentences = [r['sentence_id'] for r in rows]
        flattened = [tid for r in rows for tid in r['token_ids']]
        split_sentences, split_tokens = [], []
        for name in ('calibration', 'development', 'proposed_test'):
            group = c['splits'][name]
            assert group['sentence_count'] > 0
            assert group['surface_tokens'] == len(group['token_ids'])
            split_sentences.extend(group['sentence_ids'])
            split_tokens.extend(group['token_ids'])
        assert split_sentences == all_sentences
        assert len(split_sentences) == len(set(split_sentences))
        assert split_tokens == flattened
        assert len(split_tokens) == len(set(split_tokens))
        overlap = c['independent_overlap_proposal']
        assert set(c['splits']['proposed_test']['sentence_ids']) <= set(overlap['sentence_ids'])
        assert set(c['core_sentence_ids']) <= set(overlap['sentence_ids'])
        assert overlap['includes_all_proposed_test_sentences']
        assert overlap['token_ids'] == [tid for r in rows if r['sentence_id'] in overlap['sentence_ids'] for tid in r['token_ids']]
        overlap_count += overlap['surface_tokens']
        selected_ids.extend(flattened)
    assert len(selected_ids) == len(set(selected_ids))
    assert first['counts']['pilot_surface_tokens'] == len(selected_ids)
    assert sum(first['counts']['split_surface_tokens'].values()) == len(selected_ids)
    assert first['counts']['independent_overlap_surface_tokens'] == overlap_count


def test_core_span_uses_whole_sentence_when_crossing_verse_endpoint(inputs):
    xml, manual, out = inputs
    result = PILOT.prepare(xml, out, manual)
    mark = next(c for c in result['chapters'] if c['passage'] == 'Mark 1')
    crossing = next(r for r in mark['sentences'] if 'MARK 1.20' in r['citations'])
    assert crossing['citations'] == ['MARK 1.20', 'MARK 1.21']
    assert crossing['sentence_id'] in mark['core_sentence_ids']
    assert set(crossing['token_ids']) <= set(mark['independent_overlap_proposal']['token_ids'])
    assert any('cross' in text for text in result['limitations'])


def test_small_sample_and_giant_sentence_disclose_target_miss(inputs, tmp_path):
    xml, manual, out = inputs
    result = PILOT.prepare(xml, out, manual)
    assert result['counts']['independent_overlap_surface_tokens'] < 900
    assert result['counts']['overlap_target_status'] == 'below_target'
    # All four noncore genres are exhausted without pretending to reach 900.
    for c in result['chapters'][2:]:
        assert c['independent_overlap_proposal']['surface_tokens'] == c['surface_tokens']
    large = tmp_path / 'large'
    large.mkdir()
    xml, manual, out = build(large, huge_core=True)
    result = PILOT.prepare(xml, out, manual)
    assert result['counts']['independent_overlap_surface_tokens'] > 1200
    assert result['counts']['overlap_target_status'] == 'above_target'


@pytest.mark.parametrize('which', ['source', 'guidelines'])
def test_verify_rejects_stale_source_and_manual(inputs, which):
    xml, manual, out = inputs
    PILOT.prepare(xml, out, manual)
    if which == 'source':
        root = ET.parse(xml).getroot()
        root.find('source/title').text = 'Changed baseline metadata'
        write(root, xml)
    else:
        manual.write_text('A revised annotation policy\n')
    prior = out.read_bytes()
    with pytest.raises(ValueError, match='stale or altered'):
        PILOT.verify(out, xml)
    assert out.read_bytes() == prior


@pytest.mark.parametrize('change', ['leakage', 'test_not_overlap', 'missing_genre', 'wrong_count', 'approval', 'freeze'])
def test_verify_recomputes_structural_coverage_even_after_rehash(inputs, change):
    xml, manual, out = inputs
    manifest = PILOT.prepare(xml, out, manual)
    if change == 'leakage':
        manifest['chapters'][0]['splits']['development']['token_ids'].append(manifest['chapters'][0]['splits']['proposed_test']['token_ids'][0])
    elif change == 'test_not_overlap':
        manifest['chapters'][0]['independent_overlap_proposal']['sentence_ids'].pop()
    elif change == 'missing_genre':
        manifest['chapters'].pop()
    elif change == 'wrong_count':
        manifest['counts']['pilot_surface_tokens'] += 1
    elif change == 'approval':
        manifest['human_approval'] = 'invented'
    else:
        manifest['state'] = 'frozen'
    payload = {k: v for k, v in manifest.items() if k != 'manifest_id'}
    manifest['manifest_id'] = 'proiel-pilot-' + PILOT._sha(PILOT._bytes(payload))
    out.write_text(json.dumps(manifest))
    with pytest.raises(ValueError):
        PILOT.verify(out, xml)


@pytest.mark.parametrize('problem', ['missing_genre', 'missing_verse', 'wrong_citation', 'wrong_source',
                                      'wrong_language', 'duplicate_id', 'noncanonical_ids', 'empty_node',
                                      'out_of_order_verses', 'too_few_sentences'])
def test_incomplete_or_mismatched_baseline_refused(inputs, problem):
    xml, manual, out = inputs
    root = ET.parse(xml).getroot()
    mark = chapter(root, 'Mark 1')
    if problem == 'missing_genre':
        root.find('source').remove(chapter(root, 'James 1'))
        renumber(root)
    elif problem == 'missing_verse':
        node = next(s for s in mark.findall('sentence') if s.find('token').get('citation-part') == 'MARK 1.2')
        mark.remove(node)
        renumber(root)
    elif problem == 'wrong_citation':
        mark.find('.//token').set('citation-part', 'ROM 1.1')
    elif problem == 'wrong_source':
        root.find('source').set('id', 'other')
    elif problem == 'wrong_language':
        root.find('source').set('language', 'lat')
    elif problem == 'duplicate_id':
        root.findall('.//token')[1].set('id', '1')
    elif problem == 'noncanonical_ids':
        root.find('.//token').set('id', '99999')
    elif problem == 'empty_node':
        ET.SubElement(mark.find('sentence'), 'token', {'id': '99999', 'empty-token-sort': 'V'})
        renumber(root)
    elif problem == 'out_of_order_verses':
        mark.find('.//token').set('citation-part', 'MARK 1.2')
    else:
        first, *others = mark.findall('sentence')
        for sentence in others:
            for node in sentence.findall('token'):
                first.append(node)
            mark.remove(sentence)
        renumber(root)
    write(root, xml)
    with pytest.raises(ValueError):
        PILOT.prepare(xml, out, manual)
    assert not out.exists()


def test_changed_output_and_symlink_are_never_overwritten(inputs, tmp_path):
    xml, manual, out = inputs
    out.write_text('Existing project evidence\n')
    before = out.read_bytes()
    with pytest.raises(ValueError, match='immutable'):
        PILOT.prepare(xml, out, manual)
    assert out.read_bytes() == before
    link = tmp_path / 'link.json'
    link.symlink_to(out)
    with pytest.raises(ValueError, match='immutable'):
        PILOT.prepare(xml, link, manual)
    assert link.is_symlink() and out.read_bytes() == before


def test_cli_prepare_verify_and_duplicate_json_key_refusal(inputs):
    xml, manual, out = inputs
    assert PILOT.main(['prepare', '--xml', str(xml), '--out', str(out), '--guidelines', str(manual)]) == 0
    assert PILOT.main(['verify', str(out), '--xml', str(xml)]) == 0
    out.write_text('{"state":"draft_unfrozen","state":"draft_unfrozen"}')
    assert PILOT.main(['verify', str(out), '--xml', str(xml)]) == 1


def test_prior_annotations_are_disclosed_without_claiming_heldout_status(inputs):
    xml, manual, out = inputs
    root = ET.parse(xml).getroot()
    sentence = root.find('.//sentence')
    sentence.set('status', 'annotated')
    for token in sentence.findall('token'):
        token.set('relation', 'pred')
        token.set('information-status', 'new')
    write(root, xml)
    manifest = PILOT.prepare(xml, out, manual)
    counts = manifest['source']['existing_annotation_counts']
    assert counts['annotated_or_reviewed_sentences'] == 1
    assert counts['tokens_with_primary_syntax'] == len(sentence.findall('token'))
    assert counts['tokens_with_information_status'] == len(sentence.findall('token'))
    assert manifest['state'] == 'draft_unfrozen' and manifest['human_approval'] is None
    assert any('held-out' in text for text in manifest['limitations'])
