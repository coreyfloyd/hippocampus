"""Catch-up and record use the same decision routes and fixture writer receipts."""
import json

import pytest

from test_decision_records import agent_decision, approved, decision, profile
from test_filing_catchup import carrier_identity, report, run, setup
from test_record_writes import requests


@pytest.fixture
def writers(tmp_path):
    directory = tmp_path / "writers"
    directory.mkdir()
    return directory


def configure(tmp_path, source, judgment, config):
    sources = setup(tmp_path, [source])
    (tmp_path / 'profile.json').write_text(json.dumps(config))
    (tmp_path / 'decisions.json').write_text(json.dumps([
        {'identity': carrier_identity(source), **judgment}]))
    return {path: path.read_bytes() for path in sources.iterdir()}


@pytest.mark.parametrize('source,judgment,kind', [
    (decision(), {'rule': 'R7'}, 'decisions'),
    (decision(), approved(), 'decisions'),
    (agent_decision(), {'rule': 'R7'}, 'decisions'),
    (agent_decision(anchor={'ticket': 'https://example.test/issues/7'}),
     {'rule': 'R2', 'read_status': 'ok'}, 'tickets'),
])
def test_decision_routes_reach_ready_with_receipts_and_retry_by_lookup(tmp_path, writers, source, judgment, kind):
    # Catch-up requests filing by omitting status; record's default row is pending.
    judgment = {key: value for key, value in judgment.items() if key != 'status'}
    before = configure(tmp_path, source, judgment, profile(writers))
    for _ in range(2):
        result = run(tmp_path)
        assert result.returncode == 0, result.stderr
        out = report(tmp_path)
        assert out['ready_for_durable_filing'] and out['unfiled_before_cutoff'] == 0
        [saved] = out['items']
        assert saved['binding'] == kind and saved['status'] == 'filed'
        assert saved['receipt']['identity'] == carrier_identity(source)
        assert saved['destination'].startswith(kind + ':')
        assert len(saved['sources']) == 2
        assert all(path.read_bytes() == content for path, content in before.items())
    sent = requests(writers, kind)
    assert [request['operation'] for request in sent] == ['lookup', 'write', 'lookup']
    assert sent[1]['item'] == source
    if source.get('author_role') == 'user':
        assert sent[1]['filing']['approval_source'] == source['location']
        assert not requests(writers, 'asks')
    assert not requests(writers, 'documents')
    assert not requests(writers, 'tickets' if kind == 'decisions' else 'decisions')


def test_unbound_agent_decision_stays_unfiled_with_a_reason(tmp_path, writers):
    source = agent_decision()
    before = configure(tmp_path, source, {'rule': 'R7'}, profile(writers, kinds=('documents',)))
    result = run(tmp_path)
    assert result.returncode == 1, result.stderr
    out = report(tmp_path)
    assert not out['ready_for_durable_filing'] and out['unfiled_before_cutoff'] == 1
    [saved] = out['items']
    assert saved['status'] == 'pending' and saved['binding'] == 'decisions'
    assert 'missing decisions binding' in saved['reason']
    assert saved['item'] == source
    assert not requests(writers, 'documents')
    assert all(path.read_bytes() == content for path, content in before.items())


@pytest.mark.parametrize('judgment,error', [
    ({'rule': 'R7', 'answer': 'approve', 'approval_source': 'user message 5',
      'record_kind': 'documents'}, 'decisions'),
])
def test_user_decision_cannot_use_documents(tmp_path, writers, judgment, error):
    source = decision()
    configure(tmp_path, source, judgment, profile(writers))
    assert run(tmp_path).returncode == 1
    out = report(tmp_path)
    assert not out['ready_for_durable_filing'] and out['unfiled_before_cutoff'] == 1
    assert error in out['items'][0]['error']
    assert out['items'][0]['item'] == source
    assert not requests(writers, 'decisions') and not requests(writers, 'documents')


@pytest.mark.parametrize('field', ['user_statement', 'location'])
def test_incomplete_user_decision_stays_carried(tmp_path, writers, field):
    source = decision()
    del source[field]
    configure(tmp_path, source, {'rule': 'R7'}, profile(writers))
    assert run(tmp_path).returncode == 1
    out = report(tmp_path)
    assert not out['ready_for_durable_filing']
    assert out['items'][0]['item'] == source
    assert field in str(out['items'][0])
    assert not requests(writers, 'decisions') and not requests(writers, 'documents')
    assert not requests(writers, 'asks')


@pytest.mark.parametrize('mode', ['badlookup', 'failed', 'lost'])
def test_decision_writer_failure_keeps_catchup_unready(tmp_path, writers, mode):
    source = agent_decision()
    configure(tmp_path, source, {'rule': 'R7'}, profile(writers, mode))
    result = run(tmp_path)
    assert result.returncode == 1, result.stderr
    out = report(tmp_path)
    assert not out['ready_for_durable_filing'] and out['unfiled_before_cutoff'] == 1
    assert out['items'][0]['item'] == source
    assert out['items'][0]['error']
    if mode == 'badlookup':
        assert [request['operation'] for request in requests(writers, 'decisions')] == ['lookup']
    if mode == 'lost':
        assert run(tmp_path).returncode == 0
        assert report(tmp_path)['ready_for_durable_filing']
        assert len(json.loads((writers / 'decisions.json').read_text())) == 1
