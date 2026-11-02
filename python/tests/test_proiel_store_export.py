"""Workers must start from exact accepted snapshots, without overwriting work."""
from pathlib import Path
import sys
import hashlib
import json
import xml.etree.ElementTree as ET
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import proiel_proposal_store as store_api
from morpheus_toolkit.proiel import BOOKS, MorphToken, build_source, segment_sentences


@pytest.fixture
def fixture(tmp_path):
    source = tmp_path / 'source.xml'
    token = MorphToken(BOOKS['61'], 1, 1, 'N-', '----NSM-', 'λόγος.', 'λόγος.', 'λόγος', 'λόγος')
    build_source(segment_sentences([token]), str(source))
    store = tmp_path / 'store'
    head = store_api.initialize(source, store, 10)
    return source, store, head


def test_initial_export_is_exact_and_not_a_tier_certificate(tmp_path, fixture):
    source, store, head = fixture
    output = tmp_path / 'work' / 'base.xml'
    result = store_api.export_snapshot(store, output, 0, head['source_sha256'])
    assert output.read_bytes() == source.read_bytes()
    assert result['quality_tier'] == 'bronze' and result['certification'] is False


def test_export_after_acceptance_preserves_prior_integrated_changes(tmp_path, fixture):
    source, store, head = fixture
    tree = ET.parse(source)
    tree.find('.//token').set('lemma', 'λέξις')
    proposal = tmp_path / 'proposal.xml'
    tree.write(proposal, encoding='utf-8', xml_declaration=True)
    queued = store_api.enqueue(store, proposal, 0, head['source_sha256'], ['1'])
    decision = tmp_path / 'decision.json'
    decision.write_text(json.dumps({'decision_version': 1, 'proposal_id': queued['proposal_id'],
        'proposal_sha256': queued['proposal_sha256'], 'base_version': 0, 'base_sha256': head['source_sha256'],
        'actor': 'synthetic operator declaration', 'decision': 'approve',
        'evidence': {'note': 'synthetic engineering test; no human qualification'}}))
    store_api.integrate(store, decision, 0, head['source_sha256'])
    current = store_api.inspect(store)['head']
    output = tmp_path / 'current.xml'
    store_api.export_snapshot(store, output, current['version'], current['source_sha256'])
    assert output.read_bytes() == proposal.read_bytes()
    assert output.read_bytes() != source.read_bytes()
    assert hashlib.sha256(output.read_bytes()).hexdigest() == current['source_sha256']
    with pytest.raises(ValueError, match='HEAD|stale'):
        store_api.export_snapshot(store, tmp_path / 'stale.xml', 0, head['source_sha256'])
    assert not (tmp_path / 'stale.xml').exists()


@pytest.mark.parametrize('kind', ['file', 'symlink', 'source', 'bundle'])
def test_export_never_overwrites_existing_artifacts(tmp_path, fixture, kind):
    source, store, head = fixture
    if kind == 'source':
        output = source
    elif kind == 'bundle':
        output = Path(store_api.inspect(store)['accepted_bundle'])
    else:
        output = tmp_path / 'out.xml'
        if kind == 'file':
            output.write_bytes(b'preserve')
        else:
            output.symlink_to(source)
    before = output.read_bytes()
    with pytest.raises(ValueError if kind == 'bundle' else OSError):
        store_api.export_snapshot(store, output, 0, head['source_sha256'])
    assert output.read_bytes() == before
    assert output.is_symlink() == (kind == 'symlink')


@pytest.mark.parametrize('location', ['versions/0000000001.zip', 'proposals/' + '0' * 64 + '.zip',
                                      'rejections/' + '0' * 64 + '.zip', 'new-parent/working.xml', '.'])
def test_export_cannot_publish_into_managed_store_or_create_internal_parents(tmp_path, fixture, monkeypatch, location):
    source, store, head = fixture
    before = {str(p.relative_to(store)): p.read_bytes() for p in store.rglob('*') if p.is_file()}
    output = store / location
    def no_state_or_publish(*args, **kwargs):
        raise AssertionError('invalid export path reached state recovery or publication')
    with monkeypatch.context() as patch:
        patch.setattr(store_api, '_state', no_state_or_publish)
        patch.setattr(store_api, '_publish', no_state_or_publish)
        with pytest.raises(ValueError, match='outside the store'):
            store_api.export_snapshot(store, output, 0, head['source_sha256'])
    after = {str(p.relative_to(store)): p.read_bytes() for p in store.rglob('*') if p.is_file()}
    assert before == after and not (store / 'new-parent').exists()
    assert store_api.inspect(store)['head'] == head
    assert source.is_file()


@pytest.mark.parametrize('alias_kind', ['parent-symlink', 'store-symlink', 'dangling-leaf-symlink', 'relative-dotdot'])
def test_export_rejects_resolved_store_aliases_before_writing(tmp_path, fixture, monkeypatch, alias_kind):
    _, store, head = fixture
    target = store / 'versions/0000000001.zip'
    output, selected_store = target, store
    if alias_kind == 'parent-symlink':
        alias = tmp_path / 'store-alias'
        alias.symlink_to(store, target_is_directory=True)
        output = alias / 'versions/0000000001.zip'
    elif alias_kind == 'store-symlink':
        alias = tmp_path / 'store-alias'
        alias.symlink_to(store, target_is_directory=True)
        selected_store = alias
    elif alias_kind == 'dangling-leaf-symlink':
        output = tmp_path / 'working-link.xml'
        output.symlink_to(target)
    else:
        monkeypatch.chdir(tmp_path)
        selected_store = Path('store')
        output = Path('store/versions/../versions/0000000001.zip')
    before = (store / 'HEAD.json').read_bytes()
    with pytest.raises(ValueError, match='outside the store'):
        store_api.export_snapshot(selected_store, output, 0, head['source_sha256'])
    assert not target.exists()
    assert (store / 'HEAD.json').read_bytes() == before
    assert store_api.inspect(store)['head'] == head


def test_export_allows_distinct_sibling_with_common_name_prefix(tmp_path, fixture):
    source, store, head = fixture
    output = tmp_path / 'store-working-copy' / 'base.xml'
    store_api.export_snapshot(store, output, 0, head['source_sha256'])
    assert output.read_bytes() == source.read_bytes()
    assert store_api.inspect(store)['head'] == head


def test_export_rejects_case_alias_of_store_when_filesystem_supports_it(tmp_path, fixture):
    _, store, head = fixture
    case_alias = store.with_name(store.name.swapcase())
    if case_alias == store or not case_alias.exists() or not case_alias.samefile(store):
        pytest.skip('filesystem does not provide this case alias')
    output = case_alias / 'versions/0000000001.zip'
    before = (store / 'HEAD.json').read_bytes()
    with pytest.raises(ValueError, match='outside the store'):
        store_api.export_snapshot(store, output, 0, head['source_sha256'])
    assert not (store / 'versions/0000000001.zip').exists()
    assert (store / 'HEAD.json').read_bytes() == before
    assert store_api.inspect(store)['head'] == head
