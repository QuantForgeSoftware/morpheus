#!/usr/bin/env python3
"""Measure local proposal-store costs on synthetic repeated Greek; no accuracy claims.

Small default smoke::

    python benchmarks/proiel_store_scale.py

Explicit GNT-sized synthetic workload (5 versions recommended)::

    python benchmarks/proiel_store_scale.py --full-size --versions 5 --max-seconds 240

Every artifact is created in a NEW directory under this repository's tmp/.
No actual corpus data, accepted source, human approval or quality tier is used.
The synthetic source/title and decision notes say so explicitly. This measures
compute elapsed time and logical artifact bytes, not annotation throughput or
scientific accuracy. Peak RSS is the process lifetime high-water mark at each
checkpoint, not phase-specific allocated memory. The zip_materialization phase
is direct trusted ZIP extraction AFTER inspect; it is not the guarded public
export_snapshot API, which re-audits history. The wall budget is checked
between versions; one store operation is allowed to finish atomically.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import platform
import resource
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'python'))
from morpheus_toolkit.proiel import Book, MorphToken, build_source, segment_sentences  # noqa: E402
from morpheus_toolkit.proiel_xml import parse_xml  # noqa: E402

_spec = importlib.util.spec_from_file_location('scale_proposal_store', REPO / 'scripts/proiel_proposal_store.py')
STORE = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(STORE)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def rss_bytes():
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(peak if sys.platform == 'darwin' else peak * 1024)


def synthetic_source(path, tokens, sentences):
    """Generate exact sizes without reading any external treebank or base edition."""
    book = Book('61', 'SYNTHETIC repeated Greek fixture', 'SYNTH')
    rows = []
    quotient, remainder = divmod(tokens, sentences)
    for index in range(sentences):
        length = quotient + (index < remainder)
        for offset in range(length):
            word = 'λόγος.' if offset == length - 1 else 'λόγος'
            rows.append(MorphToken(book, 1, index + 1, 'N-', '----NSM-', word, word, 'λόγος', 'λόγος'))
    counts = build_source(segment_sentences(rows), str(path), source_id='synthetic-store-scale',
        title='SYNTHETIC repeated Greek store performance fixture; no corpus text',
        author='Synthetic generator; no human annotations', principal='Synthetic compute benchmark',
        license_name='Synthetic structural fixture; no corpus text or accuracy evidence',
        license_url='urn:synthetic:store-scale', editor='Synthetic repeated-word generator',
        electronic_text_title='SYNTHETIC repeated Greek fixture', electronic_text_url='urn:synthetic:store-scale',
        export_time='2000-01-01T00:00:00+00:00', source_date='2000-01-01')
    root = parse_xml(path.read_bytes())
    root.find('source/citation-part').text = 'SYNTHETIC'
    ET.ElementTree(root).write(path, encoding='utf-8', xml_declaration=True)
    assert counts['tokens'] == tokens and counts['sentences'] == sentences, counts
    return counts


def run(args):
    token_count = 137554 if args.full_size else (2000 if args.tokens is None else args.tokens)
    sentence_count = 10511 if args.full_size else (150 if args.sentences is None else args.sentences)
    if (token_count < 1 or not 1 <= sentence_count <= token_count or args.versions < 1 or not math.isfinite(args.max_seconds) or args.max_seconds <= 0
            or (args.full_size and (args.tokens is not None or args.sentences is not None))):
        raise ValueError('positive sizes/budget required, sentences <= tokens; do not combine custom sizes with --full-size')
    scratch = REPO / 'tmp'
    scratch.mkdir(exist_ok=True)
    if args.out_dir is None:
        output = Path(tempfile.mkdtemp(prefix='proiel-store-scale-', dir=scratch))
    else:
        output = args.out_dir.resolve()
        if not output.is_relative_to(scratch.resolve()):
            raise ValueError('benchmark --out-dir must be inside repository tmp/')
        output.parent.mkdir(parents=True, exist_ok=True)
        output.mkdir()
    code_files = ['benchmarks/proiel_store_scale.py', 'scripts/proiel_proposal_store.py', 'scripts/audit_proiel_edits.py',
                  'scripts/apply_proiel_xml.py', 'python/morpheus_toolkit/proiel.py', 'python/morpheus_toolkit/proiel_xml.py']
    code_hashes = {name: sha((REPO / name).read_bytes()) for name in code_files}
    (output / 'executed-proiel_store_scale.py').write_bytes(Path(__file__).read_bytes())
    started = time.perf_counter()
    phases = []
    progress = output / 'timings.jsonl'

    def measured(name, function, *, version=None):
        before = time.perf_counter()
        result = function()
        record = {'phase': name, 'version': version, 'elapsed_seconds': time.perf_counter() - before,
                  'process_peak_rss_bytes': rss_bytes()}
        phases.append(record)
        with progress.open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(record, sort_keys=True) + '\n')
        print(json.dumps(record, sort_keys=True), flush=True)
        return result

    baseline_rss = rss_bytes()
    source = output / 'synthetic-source.xml'
    counts = measured('generate_synthetic_source', lambda: synthetic_source(source, token_count, sentence_count))
    store = output / 'store'
    # This deliberately generous synthetic compute cap is not human capacity.
    head = measured('init', lambda: STORE.initialize(source, store, token_count))
    current_source = source
    expected_lemmas = {}
    finished = 0
    stop_reason = 'requested versions completed'
    for version in range(1, args.versions + 1):
        if time.perf_counter() - started >= args.max_seconds:
            stop_reason = 'between-version wall budget reached'
            break
        proposal_path = output / f'proposal-{version:03d}.xml'
        selected = {}
        def prepare():
            root = parse_xml(current_source.read_bytes())
            sentence = root.findall('.//sentence')[(version - 1) % sentence_count]
            token = sentence.find('token')
            lemma = f'συνθετικόν{version}'
            token.set('lemma', lemma)
            selected.update(sentence_id=sentence.get('id'), token_id=token.get('id'), lemma=lemma)
            ET.ElementTree(root).write(proposal_path, encoding='utf-8', xml_declaration=True)
        measured('prepare_proposal', prepare, version=version)
        proposal = measured('enqueue', lambda: STORE.enqueue(store, proposal_path, head['version'], head['source_sha256'],
                                                             [selected['sentence_id']]), version=version)
        review = output / f'synthetic-tool-decision-{version:03d}.json'
        review.write_text(json.dumps({'decision_version': 1, 'proposal_id': proposal['proposal_id'],
            'proposal_sha256': proposal['proposal_sha256'], 'base_version': proposal['base_version'],
            'base_sha256': proposal['base_sha256'], 'actor': 'SYNTHETIC benchmark TOOL declaration; not a human reviewer',
            'decision': 'approve', 'evidence': {'note': 'SYNTHETIC structural performance test ONLY; no human review, linguistic accuracy or gold certification.'}},
            sort_keys=True, indent=2) + '\n', encoding='utf-8')
        measured('integrate', lambda: STORE.integrate(store, review, head['version'], head['source_sha256']), version=version)
        state = measured('inspect', lambda: STORE.inspect(store), version=version)
        head = state['head']
        export_path = output / f'accepted-export-{version:03d}.xml'
        def export():
            files, _ = STORE._read_bundle(Path(state['accepted_bundle']))
            export_path.write_bytes(files['source.xml'])
        measured('zip_materialization', export, version=version)
        expected_lemmas[selected['token_id']] = selected['lemma']
        current_source = export_path
        finished = version
    final_root = parse_xml(current_source.read_bytes())
    observed_lemmas = {token.get('id'): token.get('lemma') for token in final_root.findall('.//token')}
    assert all(observed_lemmas[identifier] == value for identifier, value in expected_lemmas.items())
    assert head['version'] == finished
    completed_code_hashes = {name: sha((REPO / name).read_bytes()) for name in code_files}
    artifact_files = [path for path in output.rglob('*') if path.is_file()]
    accepted = sorted((store / 'versions').glob('*.zip'))
    proposal_bundles = sorted((store / 'proposals').glob('*.zip'))
    history_sizes = []
    for path in accepted[1:]:
        files, _ = STORE._read_bundle(path)
        history_sizes.append(len(files['edit-history.json']))
    report = {'benchmark_version': 1, 'scope': 'SYNTHETIC compute scaling; no human annotation throughput or linguistic accuracy',
              'store_format': STORE.STORE_VERSION, 'source_counts': counts, 'requested_versions': args.versions,
              'completed_versions': finished, 'stop_reason': stop_reason,
              'elapsed_seconds': time.perf_counter() - started, 'between_version_wall_budget_seconds': args.max_seconds,
              'baseline_peak_rss_bytes': baseline_rss, 'process_peak_rss_bytes': rss_bytes(),
              'source_bytes': source.stat().st_size, 'artifact_logical_bytes_before_report': sum(p.stat().st_size for p in artifact_files),
              'accepted_bundle_bytes': sum(p.stat().st_size for p in accepted),
              'proposal_bundle_bytes': sum(p.stat().st_size for p in proposal_bundles),
              'edit_history_bytes_by_version': history_sizes, 'phases': phases,
              'platform': {'system': platform.system(), 'release': platform.release(), 'machine': platform.machine(),
                           'python': platform.python_version(), 'cpu_count': os.cpu_count()},
              'code_sha256': code_hashes, 'code_sha256_at_completion': completed_code_hashes,
              'code_changed_during_run': [name for name in code_files if code_hashes[name] != completed_code_hashes[name]],
              'source_sha256': sha(source.read_bytes()), 'head': head, 'preserved_prior_changes': True,
              'artifact_directory': str(output)}
    path = output / 'report.json'
    with path.open('x', encoding='utf-8') as handle:
        handle.write(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + '\n')
    print(json.dumps({'report': str(path), 'completed_versions': finished, 'elapsed_seconds': report['elapsed_seconds']}, sort_keys=True), flush=True)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--full-size', action='store_true')
    parser.add_argument('--tokens', type=int)
    parser.add_argument('--sentences', type=int)
    parser.add_argument('--versions', type=int, default=3)
    parser.add_argument('--max-seconds', type=float, default=240)
    parser.add_argument('--out-dir', type=Path)
    args = parser.parse_args(argv)
    try:
        run(args)
    except (ValueError, OSError, ET.ParseError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
