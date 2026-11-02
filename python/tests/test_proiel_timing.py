"""Timing records never equate elapsed time with authenticated human effort."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import proiel_timing as timing

START = datetime(2026, 11, 2, 18, tzinfo=timezone.utc)
PAYLOAD = {'actor': 'synthetic', 'actor_kind': 'human', 'activity': 'syntax_annotation',
           'source_sha256': 'a' * 64, 'batch_id': 'fixture', 'declared_tokens': 200}


def begin(path, sid='one', payload=None):
    return timing.record(path, 'start', sid, payload=payload or dict(PAYLOAD), now=START)


def test_pause_resume_excludes_paused_time(tmp_path):
    path = tmp_path / 'time.jsonl'
    begin(path)
    timing.record(path, 'pause', 'one', now=START + timedelta(seconds=60))
    timing.record(path, 'resume', 'one', now=START + timedelta(seconds=180))
    timing.record(path, 'finish', 'one', now=START + timedelta(seconds=210))
    report = timing.summary(path)
    assert report['sessions'][0]['closed_active_seconds'] == 90
    assert report['sessions'][0]['seconds_per_1000_declared_tokens'] == 450
    assert report['human_attention_certified'] is False
    assert report['accepted_token_count_certified'] is False


def test_running_interval_is_pending(tmp_path):
    path = tmp_path / 'time.jsonl'
    begin(path)
    assert timing.summary(path)['sessions'][0]['closed_active_seconds'] == 0
    assert timing.summary(path)['sessions'][0]['seconds_per_1000_declared_tokens'] is None


def test_duplicate_finish_cannot_count_twice(tmp_path):
    path = tmp_path / 'time.jsonl'
    begin(path)
    timing.record(path, 'finish', 'one', now=START + timedelta(seconds=5))
    original = path.read_bytes()
    with pytest.raises(ValueError, match='transition'):
        timing.record(path, 'finish', 'one', now=START + timedelta(seconds=10))
    assert path.read_bytes() == original


def test_actor_cannot_run_two_timers(tmp_path):
    path = tmp_path / 'time.jsonl'
    begin(path)
    with pytest.raises(ValueError, match='running session'):
        begin(path, 'two')


def test_two_actors_have_separate_declared_kinds(tmp_path):
    path = tmp_path / 'time.jsonl'
    begin(path)
    begin(path, 'two', {**PAYLOAD, 'actor': 'synthetic-ai', 'actor_kind': 'ai'})
    timing.record(path, 'finish', 'one', now=START + timedelta(seconds=5))
    timing.record(path, 'finish', 'two', now=START + timedelta(seconds=10))
    assert timing.summary(path)['closed_seconds_by_declared_actor_kind'] == {'ai': 10, 'human': 5, 'tool': 0}


def test_backwards_clock_preserves_log(tmp_path):
    path = tmp_path / 'time.jsonl'
    begin(path)
    original = path.read_bytes()
    with pytest.raises(ValueError, match='backwards'):
        timing.record(path, 'pause', 'one', now=START - timedelta(seconds=1))
    assert path.read_bytes() == original


@pytest.mark.parametrize('damage', ['partial', 'tamper'])
def test_invalid_history_never_overwritten(tmp_path, damage):
    path = tmp_path / 'time.jsonl'
    begin(path)
    timing.record(path, 'pause', 'one', now=START + timedelta(seconds=10))
    data = path.read_bytes()
    data = data[:-1] if damage == 'partial' else data.replace(b'"actor":"synthetic"', b'"actor":"changed"')
    path.write_bytes(data)
    with pytest.raises(ValueError):
        timing.record(path, 'resume', 'one', now=START + timedelta(seconds=20))
    assert path.read_bytes() == data


def test_symlink_log_refused(tmp_path):
    other = tmp_path / 'other'
    other.write_text('preserved')
    path = tmp_path / 'time.jsonl'
    path.symlink_to(other)
    with pytest.raises(OSError):
        begin(path)
    assert other.read_text() == 'preserved'


def test_unknown_session_cannot_create_work(tmp_path):
    with pytest.raises(ValueError):
        timing.record(tmp_path / 'missing', 'finish', 'one', now=START)


def test_missing_workload_no_cli_start(tmp_path):
    path = tmp_path / 'time.jsonl'
    assert timing.main(['--log', str(path), 'start', '--session-id', 'one']) == 1
    assert path.read_bytes() == b''


def _race_start(path, sid, go, results):
    go.wait(10)
    try:
        timing.record(Path(path), 'start', sid, payload=dict(PAYLOAD))
        results.put('started')
    except ValueError:
        results.put('refused')


def test_competing_processes_cannot_double_count_one_actor(tmp_path):
    import multiprocessing
    context = multiprocessing.get_context('spawn')
    go, results = context.Event(), context.Queue()
    path = tmp_path / 'time.jsonl'
    workers = [context.Process(target=_race_start, args=(str(path), sid, go, results)) for sid in ['one', 'two']]
    for worker in workers:
        worker.start()
    go.set()
    observations = [results.get(timeout=15) for _ in workers]
    for worker in workers:
        worker.join(15)
        assert worker.exitcode == 0
    assert sorted(observations) == ['refused', 'started']
    assert len(timing.summary(path)['sessions']) == 1
