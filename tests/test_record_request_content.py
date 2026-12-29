"""A record write or ask request carries the item as filing judged it, kept earlier or not."""
import json
import shlex

import pytest

from test_record_writes import item, payload, requests, row, run, store  # Puts scripts/lib on the path.
from test_durable_checkpoint import invoke
from test_durable_keeps import PROVIDERS, filed, keep, loops, record, report, seed, source
import test_filing_catchup as catchup

REASON = 'private reason'


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch, provider):
    path = tmp_path / 'config.json'
    path.write_text('{}')
    monkeypatch.setenv('HIPPOCAMPUS_CONFIG', str(path))
    monkeypatch.setenv('HIPPOCAMPUS_HARNESS', provider)
    if provider == 'codex':
        # A Codex checklist run is interactive only when its session record says so.
        sessions = tmp_path / 'codex-home/sessions'
        sessions.mkdir(parents=True)
        (sessions / 'fixture.jsonl').write_text(json.dumps(
            {'type': 'session_meta', 'payload': {'id': 'fixture', 'source': 'cli'}}) + '\n')
        monkeypatch.setenv('CODEX_HOME', str(tmp_path / 'codex-home'))
        monkeypatch.setenv('CODEX_THREAD_ID', 'fixture')


def directories(tmp_path):
    paths = [tmp_path / name for name in ('kept', 'plain')]
    for path in paths:
        path.mkdir()
    return paths


def assert_no_keep_record(calls):
    assert calls and 'keep_record' not in json.dumps(calls)


SCOPE = {'repository': 'example/project'}
R7 = {'index': 0, 'rule': 'R7', 'status': 'pending', 'read_status': 'ok'}
KINDS = {
    'tickets': ({}, filed(0)),
    'decisions': ({'type': 'decision', 'entry': 'agent_log', 'author': 'fixture agent', 'author_role': 'agent',
                   'decision_record': {'scope': SCOPE, 'text': 'Use the fixture', 'why': 'Fixture reason'}}, R7),
    'documents': ({'record_kind': 'documents'}, R7),
    'scheduled_jobs': ({'type': 'commitment', 'due_at': '2030-01-01T00:00:00Z'}, filed(0)),
    'logs': ({'author': 'fixture agent',
              'change_log': {'scope': SCOPE, 'subject': 'fixture', 'text': 'Changed the fixture'}}, R7),
}


@PROVIDERS
@pytest.mark.parametrize('kind', KINDS)
def test_a_kept_item_files_with_the_same_requests_as_one_never_kept(tmp_path, provider, kind):
    extra, filing = KINDS[kind]
    loop = source('Kept then filed', **extra)
    profile = lambda binding: {'name': 'fixture', 'record_writes': {kind: binding}}
    kept, plain = directories(tmp_path)
    first = invoke(kept, provider, items=[loop], rows=[dict(keep(0), reason=REASON)], profile=profile)
    assert first.returncode == 0, first.stdout + first.stderr
    assert requests(kept) == []
    for directory in (kept, plain):
        result = invoke(directory, provider, items=[loop], rows=[filing], profile=profile)
        assert result.returncode == 0, result.stdout + result.stderr
    assert_no_keep_record(requests(kept))
    assert [call['operation'] for call in requests(kept)] == ['lookup', 'write']
    assert requests(kept) == requests(plain)
    [done] = report(kept)['filed']
    assert done['receipt']['identity']['text'] == 'Kept then filed'
    assert done['item']['keep_record']['reason'] == REASON
    assert loops(kept) == []


@PROVIDERS
def test_a_kept_project_item_files_with_the_same_requests_as_one_never_kept(tmp_path, provider):
    loop = item('Project history', record_kind='projects')
    requested = []
    for directory, source_loop in zip(directories(tmp_path), (dict(loop, keep_record=record(1, 3)), loop)):
        profile = {'name': 'user', 'record_writes': {'projects': store(directory)}}
        result = run(directory, 'file', profile, payload([source_loop]), [row()])
        assert result.returncode == 0, result.stdout + result.stderr
        assert json.loads(result.stdout)['filing']['items'][0]['receipt']
        requested.append(requests(directory))
    assert_no_keep_record(requested[0])
    assert requested[0] == requested[1]


@PROVIDERS
@pytest.mark.parametrize('operation', ['file', 'record'])
def test_the_wrap_and_record_step_leave_a_carried_keep_record_out(tmp_path, provider, operation):
    loop = item('Carried', keep_record=record(1, 3))
    data = payload([loop])
    assert data['resume']['open_loops'][0]['keep_record']
    result = run(tmp_path, operation, {'name': 'user', 'record_writes': {'tickets': store(tmp_path)}}, data, [row()])
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout)['filing']['items'][0]['receipt']
    assert_no_keep_record(requests(tmp_path))


@PROVIDERS
def test_catch_up_leaves_a_carried_keep_record_out(tmp_path, provider):
    loop = item('Carried', keep_record=record(1, 3))
    catchup.setup(tmp_path, [loop])
    result = catchup.run(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert [call['operation'] for call in requests(tmp_path)].count('write') == 1
    assert_no_keep_record(requests(tmp_path))
    [done] = catchup.report(tmp_path)['items']
    assert (done['status'], done['receipt']['identity']['text']) == ('filed', 'Carried')


def with_asks(tmp_path):
    def profile(binding):
        asks = store(tmp_path, name='asks')
        script = tmp_path / 'asks.py'
        script.write_text(script.read_text().replace(
            'data.append(receipt);', "receipt['owner_agent'] = r['item'].get('owner_agent'); data.append(receipt);"))
        return {'name': 'fixture', 'record_writes': {'tickets': binding},
                'ask': {'command': shlex.join(asks['command']), 'owner_agent': 'fixture-owner'}}
    return profile


REQUESTED = {'index': 0, 'status': 'pending', 'ask_delivery': 'requested', 'read_status': 'ok',
             'choices': ['yes', 'no']}


@PROVIDERS
@pytest.mark.parametrize('mode,filing', [('ok', dict(REQUESTED, rule='R3')),
                                         ('ok', dict(REQUESTED, rule='R4', destination='ask')),
                                         ('ask', filed(0))],
                         ids=['requested-R3', 'requested-R4', 'writer-question'])
def test_a_delivered_ask_for_a_kept_item_holds_no_carry_bookkeeping(tmp_path, provider, mode, filing):
    # The item also holds an earlier writer's ask, as one carried after a failed write does.
    loop = source('Kept then asked')
    if mode != 'ask':
        loop['writer_ask'] = {'text': 'Which earlier scope?', 'choices': ['this', 'that']}
    seed(tmp_path, loop, record(1, 3))
    result = invoke(tmp_path, provider, mode, items=[loop], rows=[filing], profile=with_asks(tmp_path))
    [entry] = report(tmp_path)['items']
    assert entry['ask_status' if mode == 'ask' else 'status'] == 'filed', result.stdout + result.stderr
    assert entry['ask_receipt' if mode == 'ask' else 'receipt']['owner_agent'] == 'fixture-owner'
    calls = requests(tmp_path, 'asks')
    assert [call['operation'] for call in calls] == ['lookup', 'write']
    assert all(call['filing']['item']['context'] == 'Kept then asked' for call in calls)
    assert_no_keep_record(calls)
    assert 'writer_ask' not in json.dumps(calls)
    if mode == 'ask':
        assert_no_keep_record(requests(tmp_path))


@PROVIDERS
def test_an_earlier_receipt_still_settles_a_kept_item(tmp_path, provider):
    loop = source('Already written')
    seed(tmp_path, loop, record(1, 3))
    identity = {'session_id': loop['session_id'], 'produced_at': loop['produced_at'], 'text': loop['context']}
    (tmp_path / 'store.json').write_text(json.dumps([{'identity': identity, 'destination': 'tickets:earlier'}]))
    result = invoke(tmp_path, provider, items=[loop], rows=[filed(0)])
    assert result.returncode == 0, result.stdout + result.stderr
    assert [call['operation'] for call in requests(tmp_path)] == ['lookup']
    [done] = report(tmp_path)['filed']
    assert (done['status'], done['destination']) == ('filed', 'tickets:earlier')


@PROVIDERS
@pytest.mark.parametrize('mode', ['failed', 'lost', 'ask'])
def test_an_unfiled_kept_item_keeps_its_record(tmp_path, provider, mode):
    loop = source('Not filed')
    kept = record(1, 3)
    seed(tmp_path, loop, kept)
    result = invoke(tmp_path, provider, mode, items=[loop], rows=[filed(0)])
    assert result.returncode == 1, result.stdout + result.stderr
    [carried] = loops(tmp_path)
    assert carried['keep_record'] == kept
    assert_no_keep_record(requests(tmp_path))
