#!/usr/bin/env python3
"""Record declared annotation activities without inventing human work evidence.

Start/pause/resume/finish commands append hash-linked UTC events under a POSIX
file lock. Summary counts only CLOSED active intervals; running intervals remain
pending. Labels, actor kind and workload are caller declarations, not verified
attention, accepted annotations, qualification or independent human evidence.
A partial/corrupt log or backwards clock fails closed; reconcile manually.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sys

ACTIVITIES = {'guideline_reading', 'mapping_review', 'syntax_annotation',
              'information_status', 'adjudication', 'import_validation',
              'prompting', 'failed_job_recovery', 'other'}
KINDS = {'human', 'ai', 'tool'}
IDENTIFIER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z')
DIGEST = re.compile(r'[a-f0-9]{64}\Z')


def _encoded(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')) + '\n').encode()


def _timestamp(value):
    if not isinstance(value, str):
        raise ValueError('event requires a UTC timestamp')
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset().total_seconds() != 0:
        raise ValueError('event timestamps must be UTC')
    return parsed


def _replay(records):
    sessions = {}
    previous = None
    for record in records:
        if set(record) != {'sequence', 'previous_sha256', 'timestamp', 'action', 'session_id', 'payload'}:
            raise ValueError('unknown/missing event fields')
        now = _timestamp(record['timestamp'])
        if previous is not None and now < previous:
            raise ValueError('clock moved backwards; reconcile log before continuing')
        previous = now
        sid, action, payload = record['session_id'], record['action'], record['payload']
        if not isinstance(sid, str) or not IDENTIFIER.fullmatch(sid) or not isinstance(payload, dict):
            raise ValueError('invalid session identity/payload')
        if action == 'start':
            if sid in sessions or set(payload) != {'actor', 'actor_kind', 'activity', 'source_sha256', 'batch_id', 'declared_tokens'}:
                raise ValueError('duplicate session or malformed start metadata')
            if (not isinstance(payload['actor'], str) or not payload['actor'].strip()
                    or not isinstance(payload['actor_kind'], str) or payload['actor_kind'] not in KINDS
                    or not isinstance(payload['activity'], str) or payload['activity'] not in ACTIVITIES
                    or not isinstance(payload['source_sha256'], str) or not DIGEST.fullmatch(payload['source_sha256'])
                    or not isinstance(payload['batch_id'], str) or not payload['batch_id'].strip()
                    or type(payload['declared_tokens']) is not int or payload['declared_tokens'] < 0):
                raise ValueError('invalid declared actor/activity/source/workload')
            if any(s['actor'] == payload['actor'] and s['state'] == 'running' for s in sessions.values()):
                raise ValueError('actor already has a running session; pause it first')
            sessions[sid] = {**payload, 'session_id': sid, 'state': 'running',
                             'closed_active_seconds': 0.0, '_active_since': now}
        else:
            if payload or sid not in sessions:
                raise ValueError('unknown session or unexpected transition metadata')
            session = sessions[sid]
            if action == 'pause' and session['state'] == 'running':
                session['closed_active_seconds'] += (now - session['_active_since']).total_seconds()
                session['_active_since'] = None
                session['state'] = 'paused'
            elif action == 'resume' and session['state'] == 'paused':
                if any(s['actor'] == session['actor'] and s['state'] == 'running' for s in sessions.values()):
                    raise ValueError('actor already has a running session')
                session['_active_since'] = now
                session['state'] = 'running'
            elif action == 'finish' and session['state'] in {'running', 'paused'}:
                if session['state'] == 'running':
                    session['closed_active_seconds'] += (now - session['_active_since']).total_seconds()
                session['_active_since'] = None
                session['state'] = 'finished'
            else:
                raise ValueError('invalid session state transition')
    return sessions


def _read(handle):
    handle.seek(0)
    raw = handle.read()
    if raw and not raw.endswith(b'\n'):
        raise ValueError('partial timing event; reconcile without overwriting history')
    records, head = [], None
    for line in raw.splitlines(keepends=True):
        value = json.loads(line)
        if not isinstance(value, dict) or _encoded(value) != line:
            raise ValueError('noncanonical timing event')
        if (type(value.get('sequence')) is not int or value['sequence'] != len(records) + 1
                or value.get('previous_sha256') != head):
            raise ValueError('timing history sequence/hash mismatch')
        records.append(value)
        head = hashlib.sha256(line).hexdigest()
    _replay(records)
    return records, head


def record(log: Path, action: str, session_id: str, *, payload=None, now=None):
    if action not in {'start', 'pause', 'resume', 'finish'}:
        raise ValueError('unknown timing action')
    if action != 'start' and not log.exists():
        raise ValueError('timing log does not exist')
    log.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(log, os.O_RDWR | os.O_APPEND | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    with os.fdopen(descriptor, 'r+b') as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        records, head = _read(handle)
        timestamp = now if now is not None else datetime.now(timezone.utc)
        if timestamp.tzinfo is None:
            raise ValueError('clock must be timezone-aware')
        event = {'sequence': len(records) + 1, 'previous_sha256': head,
                 'timestamp': timestamp.astimezone(timezone.utc).isoformat(timespec='microseconds'),
                 'action': action, 'session_id': session_id, 'payload': payload if payload is not None else {}}
        _replay(records + [event])
        data = _encoded(event)
        handle.seek(0, os.SEEK_END)
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
        return event


def summary(log: Path):
    descriptor = os.open(log, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
    with os.fdopen(descriptor, 'rb') as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_SH)
        records, head = _read(handle)
    sessions = _replay(records)
    totals = {kind: 0.0 for kind in sorted(KINDS)}
    output = []
    for sid, state in sorted(sessions.items()):
        item = {key: value for key, value in state.items() if not key.startswith('_')}
        totals[item['actor_kind']] += item['closed_active_seconds']
        item['seconds_per_1000_declared_tokens'] = (
            item['closed_active_seconds'] * 1000 / item['declared_tokens']
            if item['state'] == 'finished' and item['declared_tokens'] else None)
        output.append(item)
    return {'timing_version': 1, 'events': len(records), 'head_sha256': head,
            'sessions': output, 'closed_seconds_by_declared_actor_kind': totals,
            'human_attention_certified': False, 'accepted_token_count_certified': False,
            'limitations': ['Only closed intervals count; running work remains pending.',
                            'Actor kinds, activities and workload are caller declarations.',
                            'Elapsed intervals include unrecorded idle time; this is not verified human attention.',
                            'No annotation acceptance, independent gold, cost or quality is inferred.']}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--log', type=Path, required=True)
    parser.add_argument('action', choices=['start', 'pause', 'resume', 'finish', 'summary'])
    parser.add_argument('--session-id')
    parser.add_argument('--actor')
    parser.add_argument('--actor-kind', choices=sorted(KINDS))
    parser.add_argument('--activity', choices=sorted(ACTIVITIES))
    parser.add_argument('--source-sha256')
    parser.add_argument('--batch-id')
    parser.add_argument('--declared-tokens', type=int)
    args = parser.parse_args(argv)
    try:
        if args.action == 'summary':
            result = summary(args.log)
        else:
            payload = None
            if args.action == 'start':
                payload = {'actor': args.actor, 'actor_kind': args.actor_kind, 'activity': args.activity,
                           'source_sha256': args.source_sha256, 'batch_id': args.batch_id,
                           'declared_tokens': args.declared_tokens}
            result = record(args.log, args.action, args.session_id, payload=payload)
        print(json.dumps(result, sort_keys=True, ensure_ascii=False))
    except (OSError, ValueError, TypeError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
