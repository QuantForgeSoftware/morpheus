#!/usr/bin/env python3
"""Validate caller-supplied tier evidence structure; NEVER certify gold or humans.

    validate_proiel_tiers.py --xml accepted.xml --manifest tiers.json [--out NEW-report.json]

Manifest JSON has EXACT fields:
  manifest_version: 1
  accepted_xml_sha256: exact accepted XML byte checksum
  manual: {path, sha256}
  enabled_layers: unique list drawn from syntax, lemma, pos, morph, info
  actors: [{actor_id, kind:"human", qualified:true|false}]
  claims: unique records per sentence_id/layer, with tier bronze|silver|gold

Bronze claim fields: {sentence_id, layer, tier}. Missing claims remain bronze.
Gold adds submissions:[TWO submission records] and adjudication:evidence link.
Submission: {actor_id,path,sha256,independent:true,layers:[...],token_ids:[...]}.
Each XML submission must preserve selected canonical surface IDs/forms/citations;
its sentence boundaries may differ. The claimed layer must be in its layers,
and every declared submission layer must be structurally complete on the scope.
The two actors must be distinct declared qualified humans. Qualification and
independence are declarations, NOT authenticated findings.

Silver adds review:evidence link and audited:true|false. If audited=true it
also requires audit:evidence link by a distinct qualified human. A silver review
must cover EVERY enabled layer. This does not establish book-level sampling,
independent error rates, statistical release acceptance, or human approval.

Evidence link: {path,sha256}. Its pinned JSON record has EXACT fields:
  evidence_version:1, kind:adjudication|review|audit, actor_id,
  accepted_xml_sha256, layers:[...], token_ids:[...], note:nonempty string.
Scope token_ids are exactly the accepted sentence's ordered SURFACE token IDs.
Evidence layers must include the claim (review covers all enabled layers).
Adjudicators may also be one of the annotators; the arrangement is declared.
All paths are local, relative to the manifest. Duplicate/unknown fields, actors,
identities, claims and hashes fail. Enabled non-bronze claims require complete
accepted annotations; undecided info status and unassigned POS are incomplete.
Morph completeness means valid ten-field tags plus explicit inflection i/n,
not linguistic correctness. Syntax uses complete validated primary graphs.

Output reports evidence_structure_valid=true, certification=false, claimed
counts, explicit missing/bronze and incomplete coverage, information-status
abstentions separately from substantive statuses, and remaining protocol,
audit and domain approval requirements. XML statuses never promote tiers.
Original inputs are untouched; an existing report is never overwritten.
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
from morpheus_toolkit.proiel import (  # noqa: E402
    INFORMATION_STATUSES, MORPHOLOGY_FIELDS, VALID_MORPH, VALID_POS, PRIMARY_RELATIONS, validate_source,
)
from morpheus_toolkit.proiel_xml import parse_xml  # noqa: E402

LAYERS = {'syntax', 'lemma', 'pos', 'morph', 'info'}
_HEX = re.compile(r'[0-9a-f]{64}\Z')


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _json(raw):
    def unique(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f'duplicate JSON field: {key}')
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=unique)


def _fields(record, expected, label):
    if not isinstance(record, dict) or set(record) != set(expected):
        raise ValueError(f'{label}: unexpected or missing fields')


def _layers(values, enabled, label):
    if (not isinstance(values, list) or not values or any(not isinstance(v, str) for v in values)
            or len(set(values)) != len(values) or not set(values) <= enabled):
        raise ValueError(f'{label}: duplicate/unknown/missing enabled layers')
    return set(values)


class Inputs:
    def __init__(self, base):
        self.base = base
        self.pinned = {}

    def read(self, path):
        path = Path(path)
        if not path.is_absolute():
            path = self.base / path
        path = path.resolve()
        if not path.is_file():
            raise ValueError(f'not an evidence input file: {path}')
        raw = path.read_bytes()
        if path in self.pinned and self.pinned[path] != raw:
            raise ValueError(f'input changed during validation: {path}')
        self.pinned[path] = raw
        return path, raw

    def link(self, link, label):
        _fields(link, {'path', 'sha256'}, label)
        if not isinstance(link['path'], str) or not link['path'] or not isinstance(link['sha256'], str) or not _HEX.fullmatch(link['sha256']):
            raise ValueError(f'{label}: explicit path and lowercase SHA-256 required')
        path, raw = self.read(link['path'])
        if _hash(raw) != link['sha256']:
            raise ValueError(f'{label}: checksum mismatch')
        return path, raw

    def recheck(self):
        for path, raw in self.pinned.items():
            if path.read_bytes() != raw:
                raise ValueError(f'input changed during validation: {path}')


def _xml(path, raw):
    root = parse_xml(raw)
    scratch = REPO / 'tmp'
    scratch.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=scratch, suffix='.xml') as handle:
        handle.write(raw)
        handle.flush()
        errors = validate_source(handle.name)
    if errors:
        raise ValueError('invalid evidence XML: ' + '; '.join(errors))
    sources = root.findall('source')
    if (root.get('schema-version') != '2.1' or len(sources) != 1 or not sources[0].get('id')
            or root.findall('.//source') != sources or root.findall('.//div') != sources[0].findall('div')
            or root.findall('.//sentence') != sources[0].findall('./div/sentence')
            or root.findall('.//token') != sources[0].findall('./div/sentence/token')):
        raise ValueError('evidence XML requires one identified native PROIEL 2.1 source')
    for kind in ('div', 'sentence', 'token'):
        ids = [node.get('id') for node in root.findall(f'.//{kind}')]
        if any(not isinstance(v, str) or not re.fullmatch(r'0|[1-9][0-9]*', v) for v in ids) or len(set(ids)) != len(ids):
            raise ValueError('duplicate or malformed canonical XML identities')
    return root


def _complete(root, scope, layer):
    by_id = {token.get('id'): token for token in root.findall('.//token')}
    tokens = [by_id[identifier] for identifier in scope]
    if layer == 'lemma':
        return all(t.get('lemma') and t.get('lemma').strip() not in {'', '_', '-'} for t in tokens)
    if layer == 'pos':
        return all(t.get('part-of-speech') in VALID_POS - {'X-'} for t in tokens)
    if layer == 'morph':
        return all(len(t.get('morphology', '')) == 10 and t.get('morphology')[-1] in {'i', 'n'}
                   and all(ch == '-' or ch in VALID_MORPH[field] for ch, (field, _) in zip(t.get('morphology'), MORPHOLOGY_FIELDS)) for t in tokens)
    if layer == 'info':
        statuses = {value for value, _ in INFORMATION_STATUSES} - {'no_info_status'}
        return all(t.get('information-status') in statuses for t in tokens)
    # Validation has already checked same-sentence heads and graph acyclicity.
    # Include every token (including empties/context) of each touched sentence.
    touched = [s for s in root.findall('.//sentence') if any(t.get('id') in scope for t in s.findall('token'))]
    return all(s.get('status') in {'annotated', 'reviewed'} and all(t.get('relation') in PRIMARY_RELATIONS for t in s.findall('token')) for s in touched)


def validate(xml, manifest_path):
    inputs = Inputs(manifest_path.resolve().parent)
    _, manifest_raw = inputs.read(manifest_path.resolve())
    manifest = _json(manifest_raw)
    _fields(manifest, {'manifest_version', 'accepted_xml_sha256', 'manual', 'enabled_layers', 'actors', 'claims'}, 'manifest')
    if type(manifest['manifest_version']) is not int or manifest['manifest_version'] != 1:
        raise ValueError('manifest_version must be 1')
    xml_path, raw_xml = inputs.read(xml.resolve())
    accepted_hash = _hash(raw_xml)
    if manifest['accepted_xml_sha256'] != accepted_hash:
        raise ValueError('accepted XML checksum mismatch')
    accepted = _xml(xml_path, raw_xml)
    _, manual_raw = inputs.link(manifest['manual'], 'manual')
    enabled = _layers(manifest['enabled_layers'], LAYERS, 'enabled_layers')
    if not isinstance(manifest['actors'], list) or not isinstance(manifest['claims'], list):
        raise ValueError('actors and claims must be arrays')
    actors = {}
    for actor in manifest['actors']:
        _fields(actor, {'actor_id', 'kind', 'qualified'}, 'actor')
        identifier = actor['actor_id']
        if (not isinstance(identifier, str) or not identifier.strip() or identifier in actors
                or actor['kind'] != 'human' or type(actor['qualified']) is not bool):
            raise ValueError('duplicate or malformed human actor declaration')
        actors[identifier] = actor

    def human(identifier):
        if not isinstance(identifier, str) or identifier not in actors or actors[identifier]['qualified'] is not True:
            raise ValueError('evidence requires a caller-declared qualified human actor')

    sentences = {s.get('id'): s for s in accepted.findall('.//sentence')}
    surfaces = {t.get('id'): (t.get('form'), t.get('citation-part')) for t in accepted.findall('.//token') if t.get('form') is not None}
    source_id = accepted.find('source').get('id')
    cache = {}

    def scope_for(sentence):
        scope = [t.get('id') for t in sentence.findall('token') if t.get('form') is not None]
        if not scope:
            raise ValueError('tier claims require a nonempty canonical surface-token scope')
        return scope

    def evidence(link, kind, scope, needed):
        path, raw = inputs.link(link, kind)
        record = _json(raw)
        _fields(record, {'evidence_version', 'kind', 'actor_id', 'accepted_xml_sha256', 'layers', 'token_ids', 'note'}, kind)
        if (type(record['evidence_version']) is not int or record['evidence_version'] != 1 or record['kind'] != kind
                or record['accepted_xml_sha256'] != accepted_hash or record['token_ids'] != scope
                or not isinstance(record['note'], str) or not record['note'].strip()):
            raise ValueError(f'{kind}: evidence record/version/hash/scope/note mismatch')
        human(record['actor_id'])
        covered = _layers(record['layers'], enabled, kind)
        if not needed <= covered:
            raise ValueError(f'{kind}: required enabled-layer coverage missing')
        if any(not _complete(accepted, scope, value) for value in covered):
            raise ValueError(f'{kind}: accepted annotation incomplete on declared evidence layer')
        return record['actor_id']

    def submission(record, scope, layer):
        _fields(record, {'actor_id', 'path', 'sha256', 'independent', 'layers', 'token_ids'}, 'submission')
        human(record['actor_id'])
        if record['independent'] is not True or record['token_ids'] != scope:
            raise ValueError('submission independence declaration or canonical token scope missing/mismatched')
        covered = _layers(record['layers'], enabled, 'submission')
        if layer not in covered:
            raise ValueError('submission does not cover claimed layer')
        path, raw = inputs.link({'path': record['path'], 'sha256': record['sha256']}, 'submission')
        if path not in cache:
            cache[path] = _xml(path, raw)
        tree = cache[path]
        if tree.find('source').get('id') != source_id:
            raise ValueError('submission source identity differs')
        provided = {t.get('id'): (t.get('form'), t.get('citation-part')) for t in tree.findall('.//token') if t.get('form') is not None}
        if any(identifier not in surfaces or values != surfaces[identifier] for identifier, values in provided.items()) or not set(scope) <= provided.keys():
            raise ValueError('submission canonical surfaces/citations differ or scope is missing')
        if any(not _complete(tree, scope, value) for value in covered):
            raise ValueError('submission annotation incomplete on declared enabled layer')
        return record['actor_id'], path, _hash(raw)

    claims = {}
    for claim in manifest['claims']:
        if not isinstance(claim, dict):
            raise ValueError('claim must be an object')
        tier = claim.get('tier')
        expected = {'sentence_id', 'layer', 'tier'}
        if tier == 'gold':
            expected |= {'submissions', 'adjudication'}
        elif tier == 'silver':
            expected |= {'review', 'audited'}
            if claim.get('audited') is True:
                expected.add('audit')
        elif tier != 'bronze':
            raise ValueError('unknown claimed tier')
        _fields(claim, expected, 'claim')
        sid, layer = claim['sentence_id'], claim['layer']
        if (not isinstance(sid, str) or sid not in sentences or not isinstance(layer, str) or layer not in enabled
                or (sid, layer) in claims):
            raise ValueError('duplicate or unknown sentence/layer claim identity')
        scope = scope_for(sentences[sid])
        if tier != 'bronze' and not _complete(accepted, scope, layer):
            raise ValueError('accepted annotation incomplete for non-bronze claimed layer')
        if tier == 'gold':
            if not isinstance(claim['submissions'], list) or len(claim['submissions']) != 2:
                raise ValueError('gold requires exactly two preserved independent human submissions')
            first, second = [submission(record, scope, layer) for record in claim['submissions']]
            if first[0] == second[0] or first[1].samefile(second[1]):
                raise ValueError('gold submissions require distinct qualified actors and preserved files')
            evidence(claim['adjudication'], 'adjudication', scope, {layer})
        elif tier == 'silver':
            if type(claim['audited']) is not bool:
                raise ValueError('silver audited must be an explicit boolean')
            if any(not _complete(accepted, scope, value) for value in enabled):
                raise ValueError('silver review requires complete accepted annotation on every enabled layer')
            reviewer = evidence(claim['review'], 'review', scope, enabled)
            if claim['audited']:
                auditor = evidence(claim['audit'], 'audit', scope, enabled)
                if auditor == reviewer:
                    raise ValueError('silver audit requires a distinct declared qualified second reviewer')
        claims[sid, layer] = tier

    counts = {layer: {tier: 0 for tier in ('bronze', 'silver', 'gold')} for layer in sorted(enabled)}
    missing, incomplete = [], []
    for sid, sentence in sentences.items():
        scope = scope_for(sentence)
        absent = []
        for layer in sorted(enabled):
            key = sid, layer
            counts[layer][claims.get(key, 'bronze')] += 1
            if key not in claims:
                absent.append(layer)
            if not _complete(accepted, scope, layer):
                incomplete.append({'sentence_id': sid, 'layer': layer})
        if absent:
            missing.append({'sentence_id': sid, 'layers': absent, 'default_tier': 'bronze'})
    info_coverage = {'surface_tokens': 0, 'substantive_statuses': 0, 'undecided': 0,
                     'unannotatable': 0, 'missing': 0, 'by_sentence': [],
                     'structural_completeness_includes_explicit_unannotatable': True}
    for sid, sentence in sentences.items():
        row = {'sentence_id': sid, 'surface_tokens': 0, 'substantive_statuses': 0,
               'undecided': 0, 'unannotatable': 0, 'missing': 0}
        for token in sentence.findall('token'):
            if token.get('form') is None:
                continue
            row['surface_tokens'] += 1
            status = token.get('information-status')
            category = ('missing' if status is None else 'undecided' if status == 'no_info_status'
                        else 'unannotatable' if status == 'info_unannotatable' else 'substantive_statuses')
            row[category] += 1
        for key in ('surface_tokens', 'substantive_statuses', 'undecided', 'unannotatable', 'missing'):
            info_coverage[key] += row[key]
        info_coverage['by_sentence'].append(row)
    inputs.recheck()
    return {'evidence_structure_valid': True, 'certification': False,
            'accepted_xml_sha256': accepted_hash, 'manual_sha256': _hash(manual_raw),
            'manifest_sha256': _hash(manifest_raw), 'claimed_counts': counts,
            'missing_claims': missing, 'incomplete_annotation': incomplete,
            'information_status_coverage': info_coverage,
            'remaining_requirements': {'qualification_and_independence_authentication': True,
                                       'domain_approval_and_tier_acceptance': True,
                                       'frozen_sampling_and_scoring_protocol': True,
                                       'silver_book_level_audit_rate_and_statistical_release_acceptance': True}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--xml', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--out', type=Path, help='NEW report file; existing paths are refused')
    args = parser.parse_args(argv)
    temporary = None
    try:
        if args.out and (args.out.exists() or args.out.is_symlink()):
            raise ValueError('output report already exists')
        result = validate(args.xml, args.manifest)
        raw = (json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')
        if args.out:
            with tempfile.NamedTemporaryFile(dir=args.out.parent, prefix='.tier-report-', delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
            os.link(temporary, args.out)
        else:
            print(raw.decode('utf-8'), end='')
    except (ValueError, OSError, ET.ParseError, KeyError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
