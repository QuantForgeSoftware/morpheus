#!/usr/bin/env python3
"""Prepare or verify an immutable DRAFT six-genre PROIEL pilot selection.

This selects whole canonical sentences, not annotation or gold. Proposed test
labels are not protected merely by writing this manifest. Human protocol review,
freeze, blinding, access controls, independent annotation, and adjudication are
separate prerequisites. No corpus text, forms, or labels are copied to JSON.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'python'))
from morpheus_toolkit.proiel import validate_source  # noqa: E402
from morpheus_toolkit.proiel_xml import parse_xml  # noqa: E402

# Exact chapter/verse coverage of the six Route-3 pilot passages.
GENRES = (
    ('narrative', 'Mark 1', 'MARK', 45, 20),
    ('argument', 'Romans 1', 'ROM', 32, 15),
    ('epistle', '1 John 1', '1JOHN', 10, None),
    ('dense_epistle', '2 Peter 1', '2PET', 21, None),
    ('vision', 'Revelation 1', 'REV', 20, None),
    ('paraenesis', 'James 1', 'JAS', 27, None),
)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')


def _load_json(path: Path):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f'duplicate JSON key {key!r}')
            result[key] = value
        return result
    def constant(value):
        raise ValueError(f'non-finite JSON value {value}')
    return json.loads(path.read_bytes(), object_pairs_hook=pairs, parse_constant=constant)


def _group(rows: list[dict]) -> dict:
    tokens = [tid for row in rows for tid in row['token_ids']]
    return {'sentence_ids': [row['sentence_id'] for row in rows], 'token_ids': tokens,
            'sentence_count': len(rows), 'surface_tokens': len(tokens)}


def _cuts(rows: list[dict]) -> tuple[int, int]:
    if len(rows) < 3:
        raise ValueError('each genre needs at least three whole sentences for nonempty proposed splits')
    cumulative = [0]
    for row in rows:
        cumulative.append(cumulative[-1] + row['surface_tokens'])
    total = cumulative[-1]
    # Joint nearest whole-sentence cuts at 20% and 80%; integer errors avoid
    # floating-point ties. Lexicographic tie-breaks are part of this draft rule.
    return min(((a, b) for a in range(1, len(rows) - 1) for b in range(a + 1, len(rows))),
               key=lambda pair: (abs(5 * cumulative[pair[0]] - total) + abs(5 * cumulative[pair[1]] - 4 * total),
                                 abs(5 * cumulative[pair[0]] - total), pair))


def _build(xml: Path, guidelines: Path | None = None, source_id: str = 'sblgnt') -> dict:
    data = xml.read_bytes()
    errors = validate_source(str(xml))
    if errors:
        raise ValueError('invalid source: ' + '; '.join(errors))
    if xml.read_bytes() != data:
        raise ValueError('source changed during validation')
    root = parse_xml(data)
    sources = root.findall('source')
    if root.get('schema-version') != '2.1' or len(sources) != 1:
        raise ValueError('pilot requires PROIEL 2.1 with exactly one source')
    source = sources[0]
    if not source_id or source.get('id') != source_id or source.get('language') != 'grc':
        raise ValueError('source identity/language differs from the requested canonical Greek source')
    # A full baseline build has contiguous ordinal IDs. Refuse a filtered pilot,
    # ad-hoc renumbering, boundary edits, and inserted empty-node registries here.
    for kind in ('div', 'sentence', 'token'):
        nodes = source.findall(f'.//{kind}')
        if [n.get('id') for n in nodes] != [str(i) for i in range(1, len(nodes) + 1)]:
            raise ValueError(f'expected complete canonical full-build ordinal {kind} IDs')
    if any(t.get('form') is None or t.get('empty-token-sort') is not None for t in source.findall('.//token')):
        raise ValueError('pilot allocation requires the surface-only canonical baseline, not inserted empty nodes')
    by_title = {}
    for div in source.findall('div'):
        titles = div.findall('title')
        title = titles[0].text if len(titles) == 1 else None
        if not title or title in by_title:
            raise ValueError('missing or ambiguous duplicate chapter title')
        by_title[title] = div
    chapters = []
    overlap_sets = []
    for genre, title, abbr, last_verse, core_end in GENRES:
        if title not in by_title:
            raise ValueError(f'missing complete pilot passage: {title}')
        div = by_title[title]
        rows, seen_verses, verse_sequence = [], set(), []
        core_ids = set()
        for sentence in div.findall('sentence'):
            tokens = sentence.findall('token')
            if not tokens:
                raise ValueError(f'{title}: empty sentence')
            verses, citations = [], []
            for token in tokens:
                citation = token.get('citation-part', '')
                match = re.fullmatch(re.escape(abbr) + r' 1\.([1-9][0-9]*)', citation)
                if not match:
                    raise ValueError(f'{title}: mismatched chapter/citation identity')
                verse = int(match.group(1))
                verses.append(verse)
                if citation not in citations:
                    citations.append(citation)
            seen_verses.update(verses)
            verse_sequence.extend(verses)
            row = {'sentence_id': sentence.get('id'), 'token_ids': [t.get('id') for t in tokens],
                   'citations': citations, 'surface_tokens': len(tokens)}
            rows.append(row)
            if core_end is not None and any(v <= core_end for v in verses):
                core_ids.add(row['sentence_id'])
        if seen_verses != set(range(1, last_verse + 1)) or verse_sequence != sorted(verse_sequence):
            raise ValueError(f'{title}: incomplete, out-of-range or out-of-order verse coverage')
        first, second = _cuts(rows)
        splits = {'calibration': _group(rows[:first]), 'development': _group(rows[first:second]),
                  'proposed_test': _group(rows[second:])}
        test_ids = set(splits['proposed_test']['sentence_ids'])
        overlap_sets.append(core_ids | test_ids)
        chapters.append({'genre': genre, 'passage': title, 'div_id': div.get('id'),
                         'sentences': rows, 'surface_tokens': sum(r['surface_tokens'] for r in rows),
                         'splits': splits, 'core_sentence_ids': [r['sentence_id'] for r in rows if r['sentence_id'] in core_ids]})
    def overlap_total():
        return sum(row['surface_tokens'] for chapter, selected in zip(chapters, overlap_sets)
                   for row in chapter['sentences'] if row['sentence_id'] in selected)
    # Supplement the four noncore genres by extending their selected suffixes
    # backwards one whole sentence per genre per pass, only if below 900 tokens.
    while overlap_total() < 900:
        changed = False
        for i in range(2, len(chapters)):
            remaining = [row for row in chapters[i]['sentences'] if row['sentence_id'] not in overlap_sets[i]]
            if remaining:
                overlap_sets[i].add(remaining[-1]['sentence_id'])
                changed = True
                if overlap_total() >= 900:
                    break
        if not changed:
            break
    for chapter, selected in zip(chapters, overlap_sets):
        rows = chapter['sentences']
        test = set(chapter['splits']['proposed_test']['sentence_ids'])
        core = set(chapter['core_sentence_ids'])
        chapter['independent_overlap_proposal'] = {
            **_group([row for row in rows if row['sentence_id'] in selected]),
            'supplement_sentence_ids': [row['sentence_id'] for row in rows if row['sentence_id'] in selected - core - test],
            'includes_all_proposed_test_sentences': test <= selected,
        }
    split_totals = {name: sum(chapter['splits'][name]['surface_tokens'] for chapter in chapters)
                    for name in ('calibration', 'development', 'proposed_test')}
    total = sum(chapter['surface_tokens'] for chapter in chapters)
    overlap = overlap_total()
    manual = None
    if guidelines is not None:
        manual = {'path': str(guidelines.resolve()), 'sha256': _sha(guidelines.read_bytes())}
    payload = {
        'manifest_version': 1, 'state': 'draft_unfrozen', 'human_approval': None,
        'source': {'path': str(xml.resolve()), 'sha256': _sha(data), 'source_id': source_id,
                   'schema_version': '2.1', 'surface_tokens': len(source.findall('.//token')),
                   'sentence_count': len(source.findall('.//sentence')), 'div_count': len(source.findall('div')),
                   'existing_annotation_counts': {
                       'annotated_or_reviewed_sentences': sum(s.get('status') in {'annotated', 'reviewed'} for s in source.findall('.//sentence')),
                       'tokens_with_primary_syntax': sum(t.get('relation') is not None or t.get('head-id') is not None for t in source.findall('.//token')),
                       'tokens_with_information_status': sum(t.get('information-status') is not None for t in source.findall('.//token'))}},
        'guidelines': manual, 'chapters': chapters,
        'selection_protocol': {'split_order': ['calibration', 'development', 'proposed_test'],
                               'target_fractions': [0.2, 0.6, 0.2],
                               'cuts': 'joint nearest token-count cuts at 20%/80%; nonempty contiguous whole-sentence blocks; integer L1 error then first-cut error then earliest cuts',
                               'overlap': 'whole sentences touching Mark 1:1-20/Romans 1:1-15 plus all proposed tests; supplement other four genres backwards round-robin to 900 if needed'},
        'counts': {'pilot_surface_tokens': total, 'pilot_sentences': sum(len(c['sentences']) for c in chapters),
                   'split_surface_tokens': split_totals,
                   'split_fractions': {name: count / total for name, count in split_totals.items()},
                   'independent_overlap_surface_tokens': overlap, 'overlap_target_min': 900, 'overlap_target_max': 1200,
                   'overlap_target_status': 'below_target' if overlap < 900 else 'above_target' if overlap > 1200 else 'within_target'},
        'limitations': ['Draft selection only: no annotation, independent gold, blinding, freeze, or held-out certification.',
                        'Proposed tests require steward-controlled labels and must be excluded from tuning after protocol approval.',
                        'Complete required chapter verses and full-build ordinal IDs are checked; source edition/version/canonical allocation still require input-manifest approval.',
                        'Whole sentences can cross the requested core verse endpoint; included citations and exact counts disclose this.',
                        'Discourse context, qualified annotator booking, eligibility/scoring rules, and human-time protocols remain unapproved.'],
    }
    if xml.read_bytes() != data or (guidelines is not None and _sha(guidelines.read_bytes()) != manual['sha256']):
        raise ValueError('source or guidelines changed during selection')
    return {**payload, 'manifest_id': 'proiel-pilot-' + _sha(_bytes(payload))}


def prepare(xml: Path, out: Path, guidelines: Path | None = None, source_id: str = 'sblgnt') -> dict:
    manifest = _build(xml, guidelines, source_id)
    data = _bytes(manifest)
    out.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=out.parent, prefix='.proiel-pilot-', delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temporary, out)
        except FileExistsError:
            if out.is_symlink() or not out.is_file() or out.read_bytes() != data:
                raise ValueError('immutable pilot manifest output already exists with different content')
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return manifest


def verify(manifest_path: Path, xml: Path, guidelines: Path | None = None) -> dict:
    manifest = _load_json(manifest_path)
    if not isinstance(manifest, dict) or manifest.get('state') != 'draft_unfrozen' or manifest.get('human_approval') is not None:
        raise ValueError('not an unapproved draft pilot manifest')
    source = manifest.get('source')
    manual = manifest.get('guidelines')
    if not isinstance(source, dict) or not isinstance(source.get('source_id'), str):
        raise ValueError('malformed pilot source binding')
    if manual is not None:
        if not isinstance(manual, dict) or set(manual) != {'path', 'sha256'} or not isinstance(manual['path'], str):
            raise ValueError('malformed guideline binding')
        guidelines = guidelines or Path(manual['path'])
    elif guidelines is not None:
        raise ValueError('manifest does not pin guidelines')
    expected = _build(xml, guidelines, source['source_id'])
    if manifest != expected:
        raise ValueError('stale or altered pilot manifest: source/guidelines hashes, structural coverage, or selection differ')
    return manifest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    create = commands.add_parser('prepare')
    create.add_argument('--xml', type=Path, required=True)
    create.add_argument('--out', type=Path, required=True)
    create.add_argument('--guidelines', type=Path)
    create.add_argument('--source-id', default='sblgnt')
    check = commands.add_parser('verify')
    check.add_argument('manifest', type=Path)
    check.add_argument('--xml', type=Path, required=True)
    check.add_argument('--guidelines', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == 'prepare':
            result = prepare(args.xml, args.out, args.guidelines, args.source_id)
        else:
            result = verify(args.manifest, args.xml, args.guidelines)
    except (ValueError, OSError, ET.ParseError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    print(f"{result['manifest_id']}: draft {args.command} OK; overlap {result['counts']['independent_overlap_surface_tokens']} tokens ({result['counts']['overlap_target_status']})")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
