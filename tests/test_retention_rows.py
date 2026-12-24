"""Explicit retention has the same contract at every filing entry point."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from test_record_writes import item, requests, run
from test_durable_checkpoint import invoke
import checklist


@pytest.fixture(params=['claude', 'codex'])
def provider(request, monkeypatch):
    monkeypatch.setenv('HIPPOCAMPUS_HARNESS', request.param)
    if request.param == 'codex':
        sessions = Path(os.environ['CODEX_HOME']) / 'sessions'
        sessions.mkdir(parents=True, exist_ok=True)
        (sessions / 'fixture.jsonl').write_text(json.dumps({
            'type': 'session_meta', 'payload': {'id': 'fixture', 'source': 'cli'}}) + '\n')
        monkeypatch.setenv('CODEX_THREAD_ID', 'fixture')
    return request.param


@pytest.fixture(params=['record', 'file', 'durable'])
def entrypoint(request):
    return request.param


def bare(items):
    """The items without the keep record a durable pass adds."""
    return [{key: value for key, value in item.items() if key != 'keep_record'} for item in items]


def submit(tmp_path, provider, entrypoint, sources, rows):
    if entrypoint == 'durable':  # Only a durable pass requires a keep row's due date.
        due = (datetime.now(timezone.utc) + timedelta(days=3)).date().isoformat()
        rows = [dict(row, due=due) if checklist.explicit_retention(row) else row for row in rows]
    result = invoke(tmp_path, provider, durable=entrypoint == 'durable', items=[], loops=sources, rows=rows)
    if entrypoint == 'durable':
        data = json.loads((tmp_path / 'handoff.json').read_text())
        data['resume']['open_loops'] = bare(data['resume']['open_loops'])
        report = json.loads((tmp_path / 'report.json').read_text())
        report['unfiled'] = bare(report['unfiled'])
        report['items'] = [dict(row, item=bare([row['item']])[0]) for row in report.get('items', [])]
    else:
        source = json.loads((tmp_path / 'handoff.json').read_text())
        result = run(tmp_path, entrypoint, json.loads((tmp_path / 'profile.json').read_text()), source, rows)
        data = json.loads(result.stdout) if result.stdout else source
        report = {'items': data.get('filing', {}).get('items', []),
                  'errors': data.get('filing', {}).get('failures', []),
                  'unfiled': data['resume']['open_loops']}
    return result, data, report


def sources():
    decision = dict(item('Approved proposal'), type='decision', entry='record', author='Fixture user',
                    author_role='user', location='Fixture conversation', user_statement='Full approved proposal', disposition='File later',
                    decision_record={'title': 'Proposal', 'scope': {'area': 'fixture'},
                                     'text': 'Full approved proposal', 'options': [], 'why': 'User request'})
    return [item('Complete identity', disposition='File later'), {'context': 'Inherited without identity', 'disposition': 'Later'},
            {'context': 'Malformed anchor', 'anchor': 'example/project#7', 'disposition': 'Later'}, decision]


def test_retention_preserves_payload_and_reports_kept(tmp_path, provider, entrypoint):
    original = sources()
    rows = [dict(index=i, status='pending', reason=f'Wait for confirmation {i}') for i in range(len(original))]
    result, data, report = submit(tmp_path, provider, entrypoint, original, rows)
    assert result.returncode == 0, result.stdout + result.stderr
    assert requests(tmp_path) == []
    assert report['unfiled'] == original
    assert [r['item'] for r in report['items']] == original
    assert [r['reason'] for r in report['items']] == [r['reason'] for r in rows]
    assert all(r['status'] == 'pending' and 'receipt' not in r and 'destination' not in r for r in report['items'])
    profile = json.loads((tmp_path / 'profile.json').read_text())
    line, failures, _ = checklist.saved_state(checklist.compose([profile]), data)
    assert not failures
    assert 'Kept:' in line and 'Wait for confirmation' in line
    assert 'All saved' not in line
    # Ordinary checkpoint must not discard or settle any retained item.
    assert invoke(tmp_path, provider, durable=False, items=[], loops=report['unfiled']).returncode == 0
    assert bare(json.loads((tmp_path / 'handoff.json').read_text())['resume']['open_loops']) == original


@pytest.mark.parametrize('due', ['2000-01-01', '2999-01-01'])
def test_record_echoes_a_keep_due_without_judging_it(tmp_path, provider, due):
    original = [item('Kept at record', disposition='File later')]
    rows = [dict(index=0, status='pending', reason='Wait', due=due)]
    result, data, report = submit(tmp_path, provider, 'record', original, rows)
    assert result.returncode == 0, result.stdout + result.stderr
    assert report['items'][0]['due'] == due
    assert data['resume']['open_loops'] == original


def test_mixed_retention_files_only_selected_item_and_reuses_receipt(tmp_path, provider, entrypoint):
    original = [sources()[1], dict(item('Write progress', disposition='File later'), session_id='fixture'), sources()[2]]
    rows = [dict(index=0, status='pending', reason='Wait first'),
            dict(index=1, rule='R2', status='pending', read_status='ok', reason='Retain pending confirmation'),
            dict(index=2, status='pending', reason='Wait last')]
    for _ in range(2):
        result, data, report = submit(tmp_path, provider, entrypoint, original, rows)
        assert result.returncode == 0, result.stdout + result.stderr
        assert report['unfiled'] == [original[0], original[2]]
        assert all(r['item'] == original[1] for r in report['items'] if r['status'] == 'filed')
    calls = requests(tmp_path)
    assert sum(r['operation'] == 'write' for r in calls) == 1
    assert all(r['item'] == original[1] for r in calls)


@pytest.mark.parametrize('bad', [
    {'index': 1, 'status': 'pending'},
    {'index': 1, 'status': 'pending', 'reason': ''},
    {'index': 1, 'status': 'pending', 'reason': '  '},
    {'index': 1, 'status': 'pending', 'reason': 7},
    {'index': True, 'status': 'pending', 'reason': 'Later'},
    {'index': -1, 'status': 'pending', 'reason': 'Later'},
    {'index': 2, 'status': 'pending', 'reason': 'Later'},
    {'index': 0, 'status': 'pending', 'reason': 'Collision'},
])
def test_invalid_retention_refuses_before_valid_write(tmp_path, provider, entrypoint, bad):
    original = [dict(item('First write', disposition='File later'), session_id='fixture'), item('Retain', disposition='File later')]
    rows = [dict(index=0, rule='R2', status='pending', read_status='ok'), bad]
    result, data, report = submit(tmp_path, provider, entrypoint, original, rows)
    assert result.returncode == 1
    assert requests(tmp_path) == []
    assert report['unfiled'] == original
    assert 'filing' in result.stderr + str(report['errors'])


def test_duplicate_retention_indexes_refuse_before_writes(tmp_path, provider, entrypoint):
    original = [item('Write first', disposition='File later'), item('Keep next', disposition='File later')]
    rows = [dict(index=0, rule='R2', status='pending', read_status='ok'),
            dict(index=1, status='pending', reason='First keep'),
            dict(index=1, status='pending', reason='Repeated keep')]
    result, _, report = submit(tmp_path, provider, entrypoint, original, rows)
    assert result.returncode == 1
    assert requests(tmp_path) == []
    assert report['unfiled'] == original


def test_missing_identity_filing_fails_without_manufacturing_it(tmp_path, provider, entrypoint):
    original = [{'context': 'Inherited progress', 'disposition': 'File later'}]
    rows = [dict(index=0, rule='R2', status='pending', read_status='ok')]
    result, _, report = submit(tmp_path, provider, entrypoint, original, rows)
    assert result.returncode == 1
    assert requests(tmp_path) == []
    assert report['unfiled'] == original
    assert report['items'][0]['status'] == 'failed'


def test_retention_cannot_become_a_receipt_or_ask_delivery(tmp_path, provider, entrypoint):
    original = [dict(item('Deferred promise'), type='commitment', disposition='Later',
                     choices=['approve', 'defer'])]
    rows = [dict(index=0, status='pending', reason='Explicitly deferred', ask_delivery='requested',
                 ask_status='filed', destination='fake', receipt={'destination': 'fake'})]
    result, _, report = submit(tmp_path, provider, entrypoint, original, rows)
    assert result.returncode == 0, result.stdout + result.stderr
    assert requests(tmp_path) == []
    assert report['unfiled'] == original
    assert 'receipt' not in report['items'][0]
    assert 'ask_status' not in report['items'][0]
