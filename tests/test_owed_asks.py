"""Owed work files an ask beside its ticket, and pickup settles what the record read filed."""
import json
import shlex
import sys
from pathlib import Path

import pytest
from test_pickup_filing import checkpoint, configure, env, handoff, identity, pickup, run
from test_record_writes import requests, store
from test_sweep import sandbox, source, command, read_run  # noqa: F401 (sandbox is a fixture)
from test_sweep_results import complete

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts/lib'))
import record_read

PROVIDERS = pytest.mark.parametrize('tool', ['claude', 'codex'])
TICKET = 'example/project#7'


def owed_item(text, number=1, session='S', **extra):
    return {'type': 'progress', 'context': text, 'session_id': session, 'disposition': 'File in the fixture record',
            'produced_at': f'2026-11-0{number}T12:00:00Z', **extra}


def comment(index=0, **extra):
    return {'index': index, 'rule': 'R2', 'status': 'pending', 'read_status': 'ok', **extra}


def new_ticket(index=0, **extra):
    return {'index': index, 'rule': 'R5', 'status': 'pending', 'read_status': 'ok', 'priority': 'p2',
            'priority_reason': 'Stated outcome', **extra}


def user_profile(tmp_path, *, owed=True, ask='ok', **extra):
    """A user profile over stub writers; ``ask`` is the ask stub's mode, or None for no ask binding."""
    profile = {'name': 'user', 'record_writes': {'tickets': store(tmp_path, 'ok', 'tickets')}, **extra}
    if owed is not None:
        profile['owed_asks'] = owed
    if ask is not None:
        profile['ask'] = {'command': shlex.join(store(tmp_path, ask, 'asks')['command'])}
    configure(tmp_path, profile=profile)
    return tmp_path / 'config/hippocampus/checklist-profile.md'


def writes(tmp_path, name):
    return [request for request in requests(tmp_path, name) if request['operation'] == 'write']


def filing(tmp_path, items, rows, operation='file', tool='codex', extra=()):
    (tmp_path / 'items.json').write_text(json.dumps({
        'resume': {'open_loops': items, 'session_summary': 'Filed fixture work.', 'headline': 'Work'},
        'subject': {'session_id': 'S', 'working_directory': str(tmp_path)}}))
    (tmp_path / 'rows.json').write_text(json.dumps(rows))
    return run(tmp_path, 'S', 'scripts/lib/checklist.py', operation, '--user-profile',
               tmp_path / 'config/hippocampus/checklist-profile.md', '--handoff', tmp_path / 'items.json',
               '--filing', tmp_path / 'rows.json', *extra, tool=tool)


@pytest.mark.parametrize('setting', [None, False, True])
def test_setting_is_off_by_default(tmp_path, setting):
    user_profile(tmp_path, owed=setting)
    result = filing(tmp_path, [owed_item('Finish the report')], [comment(owed=True)])
    assert result.returncode == 0, result.stderr
    assert len(writes(tmp_path, 'tickets')) == 1
    assert len(writes(tmp_path, 'asks')) == (1 if setting else 0)
    assert bool(json.loads(result.stdout)['resume'].get('ask_links')) is bool(setting)
    if not setting:
        # With it off a row needs no owed field.
        assert filing(tmp_path, [owed_item('Another', 2)], [comment()]).returncode == 0
        assert not writes(tmp_path, 'asks')


def test_only_the_user_profile_sets_it(tmp_path):
    user_profile(tmp_path, owed=None)
    repository = tmp_path / 'repository.json'
    for value in (True, False):
        repository.write_text(json.dumps({'name': 'repository', 'owed_asks': value}))
        result = filing(tmp_path, [owed_item('Finish')], [comment(owed=True)],
                        extra=('--repository-profile', repository))
        assert result.returncode == 1
        assert 'repository profiles cannot set owed_asks' in result.stderr
    assert not writes(tmp_path, 'tickets')


@PROVIDERS
def test_comment_and_new_ticket_each_get_a_ticket_receipt_and_an_ask_receipt(tmp_path, tool):
    user_profile(tmp_path)
    items = [owed_item('Send the draft, all of it ' + 'word ' * 200, 1, anchor={'ticket': TICKET},
                       owed_by='the maintainer', choices=['done', 'later']),
             owed_item('Add the missing check', 2)]
    # The record step: the wrap's ticket re-read is not what this fixture's writer answers.
    result = filing(tmp_path, items, [comment(owed=True), new_ticket(1, owed=True)], operation='record', tool=tool)
    assert result.returncode == 0, result.stderr
    first, second = json.loads(result.stdout)['filing']['items']
    for row in (first, second):
        assert row['status'] == 'filed' and row['ask_status'] == 'filed'
        assert row['receipt']['destination'].startswith('tickets:')
        assert row['ask_receipt']['destination'].startswith('asks:')
    asks = [request['item'] for request in writes(tmp_path, 'asks')]
    assert [ask['ticket'] for ask in asks] == [TICKET, second['receipt']['destination']]
    for ask, item in zip(asks, items):
        assert {key: ask[key] for key in ('session_id', 'produced_at')} == {
            key: item[key] for key in ('session_id', 'produced_at')}
        assert ask['context'] == 'Owed work: ' + item['context']
        assert ask['text'] == item['context']
    assert asks[0]['owed_by'] == 'the maintainer' and asks[0]['choices'] == ['done', 'later']
    assert asks[1]['choices']


def test_the_row_says_whether_the_item_is_owed(tmp_path):
    user_profile(tmp_path)
    items = [owed_item('Owed', 1), owed_item('Progress note', 2), owed_item('Unsaid', 3)]
    result = filing(tmp_path, items, [comment(0, owed=True), comment(1, owed=False), comment(2)])
    assert result.returncode == 1
    output = json.loads(result.stdout)
    assert [row['status'] for row in output['filing']['items']] == ['filed', 'filed', 'failed']
    assert 'owed' in output['filing']['items'][2]['error']
    assert [request['item']['context'] for request in writes(tmp_path, 'tickets')] == ['Owed', 'Progress note']
    assert [request['item']['text'] for request in writes(tmp_path, 'asks')] == ['Owed']
    assert [loop['context'] for loop in output['resume']['open_loops']] == ['Unsaid']


@PROVIDERS
@pytest.mark.parametrize('row', [comment(owed=True), new_ticket(owed=True)], ids=['R2', 'R5'])
def test_a_failed_ask_is_the_only_thing_the_next_attempt_files(tmp_path, tool, row):
    user_profile(tmp_path, ask='failed')
    item = owed_item('Finish the report')
    failed = filing(tmp_path, [item], [row], tool=tool)
    assert failed.returncode == 1
    output = json.loads(failed.stdout)
    assert [{k: v for k, v in loop.items() if k != 'original_request'}
            for loop in output['resume']['open_loops']] == [item]
    assert output['resume']['open_loops'][0]['original_request'] == output['filing']['items'][0]['original_request']
    assert 'ask' in output['filing']['items'][0]['error'] and 'ask_links' not in output['resume']
    user_profile(tmp_path)
    again = filing(tmp_path, [item], [row], tool=tool)
    assert again.returncode == 0, again.stderr
    assert json.loads(again.stdout)['resume']['open_loops'] == []
    assert len(writes(tmp_path, 'tickets')) == 1
    assert len(json.loads((tmp_path / 'tickets.json').read_text())) == 1
    assert len(json.loads((tmp_path / 'asks.json').read_text())) == 1
    assert filing(tmp_path, [item], [row], tool=tool).returncode == 0
    assert len(writes(tmp_path, 'asks')) == 2  # the refused one and the saved one


@PROVIDERS
def test_the_wrap_handoff_links_each_ask_instead_of_the_text(tmp_path, tool):
    user_profile(tmp_path)
    items = [owed_item('Send the draft', 1), owed_item('Add the check', 2)]
    filed = filing(tmp_path, items, [comment(0, owed=True), new_ticket(1, owed=True)], tool=tool)
    assert filed.returncode == 0, filed.stderr
    payload = json.loads(filed.stdout)
    # The checkpoint is not given the links: the session ledger keeps them.
    payload['resume'].pop('ask_links')
    payload['resume'].pop('session_history', None)
    payload['session_items'] = items
    written = run(tmp_path, 'S', 'scripts/lib/handoff.py', 'checkpoint', '--cwd', tmp_path,
                  '--session-id', 'S', payload=payload, tool=tool)
    assert written.returncode == 0, written.stderr
    data = handoff(tmp_path, 'S')
    assert data['resume']['open_loops'] == []
    assert [link['ask'] for link in data['resume']['ask_links']] == ['asks:0', 'asks:1']
    assert all(link['ticket'].startswith('tickets:') for link in data['resume']['ask_links'])
    shown = '\n'.join(line['line'] for line in pickup(tmp_path, 'T', 'S', tool)['briefing'])
    assert 'Ask from handoff' in shown and 'asks:1' in shown


@pytest.mark.parametrize('operation', ['file', 'record'])
def test_missing_ask_binding_keeps_the_item_at_wrap_and_record(tmp_path, operation):
    user_profile(tmp_path, ask=None)
    result = filing(tmp_path, [owed_item('Finish')], [comment(owed=True)], operation=operation)
    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    assert output['resume']['open_loops'][0]['context'] == 'Finish'
    assert any('missing ask binding' in warning for warning in output['filing']['warnings'])
    assert output['filing']['items'][0]['missing_binding'] == 'ask'
    if operation == 'file':
        (tmp_path / 'results.json').write_text('[]')
        (tmp_path / 'written.json').write_text(json.dumps(output))
        report = run(tmp_path, 'S', 'scripts/lib/checklist.py', 'report', '--user-profile',
                     tmp_path / 'config/hippocampus/checklist-profile.md', '--handoff', tmp_path / 'written.json',
                     '--results', tmp_path / 'results.json')
        assert 'missing ask binding' in json.loads(report.stdout)['saved_line']


def test_record_step_files_the_ask(tmp_path):
    user_profile(tmp_path)
    result = filing(tmp_path, [owed_item('Finish')], [comment(owed=True)], operation='record')
    assert result.returncode == 0, result.stderr
    assert len(writes(tmp_path, 'asks')) == 1


OWNER = 'fixture-agent'


def owned_profile(tmp_path, **extra):
    """An ask binding with an owner, whose stub acknowledges it in each receipt."""
    path = user_profile(tmp_path, **extra)
    profile = json.loads(path.read_text().split('\n', 1)[1].rsplit('```', 1)[0])
    stub = tmp_path / 'asks.py'
    stub.write_text(stub.read_text().replace("'identity': r['identity'], 'destination'",
                                             f"'identity': r['identity'], 'owner_agent': '{OWNER}', 'destination'"))
    profile['ask']['owner_agent'] = OWNER
    configure(tmp_path, profile=profile)
    return path


def durable(tmp_path, tool, item, row):
    (tmp_path / 'rows.json').write_text(json.dumps([row]))
    payload = {'resume': {'headline': 'Work', 'next_action': 'Continue', 'session_summary': 'Worked.',
                          'open_loops': []},
               'session_items': [item], 'decision_capture': {'found': 0, 'reason': 'No user decision'}}
    return run(tmp_path, 'S', 'scripts/lib/handoff.py', 'checkpoint', '--cwd', tmp_path, '--session-id', 'S',
               '--durable', '--user-profile', tmp_path / 'config/hippocampus/checklist-profile.md',
               '--filing', tmp_path / 'rows.json', '--report', tmp_path / 'report.json', payload=payload, tool=tool)


@PROVIDERS
def test_durable_checkpoint_files_the_ask_or_keeps_the_item(tmp_path, tool):
    item = owed_item('Finish')
    user_profile(tmp_path, ask=None)
    kept = durable(tmp_path, tool, item, comment(owed=True))
    assert kept.returncode == 1 and 'missing ask binding' in kept.stderr
    assert handoff(tmp_path, 'S')['resume']['open_loops'][0]['context'] == 'Finish'
    owned_profile(tmp_path)
    filed = durable(tmp_path, tool, item, comment(owed=True))
    assert filed.returncode == 0, filed.stderr
    data = handoff(tmp_path, 'S')
    assert data['resume']['open_loops'] == []
    assert data['resume']['ask_links'] == [{'ask': 'asks:0', 'ticket': 'tickets:0'}]
    assert len(writes(tmp_path, 'tickets')) == 1 and len(writes(tmp_path, 'asks')) == 1


def test_catchup_files_the_ask_beside_its_comment(tmp_path, monkeypatch):
    import checklist
    import filing_catchup
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    profile = checklist.load_profile(user_profile(tmp_path, ask=None))
    source_row = {'item': owed_item('Finish', anchor={'ticket': TICKET}),
                  'subject': {'session_id': 'S', 'working_directory': str(tmp_path)}}
    kept = filing_catchup.file_item(source_row, {'rule': 'R2', 'read_status': 'ok', 'owed': True},
                                    checklist.compose([profile]), None, anchored_commitments=True)
    assert kept['status'] == 'pending' and 'missing ask binding' in kept['reason']
    profile = checklist.load_profile(owned_profile(tmp_path))
    filed = filing_catchup.file_item(source_row, {'rule': 'R2', 'read_status': 'ok', 'owed': True},
                                     checklist.compose([profile]), checklist.ask_binding(profile))
    assert filed['status'] == 'filed' and filed['ask']['ticket'] == TICKET
    assert len(writes(tmp_path, 'tickets')) == 1 and len(writes(tmp_path, 'asks')) == 1


def sweep_run(sandbox, *, ask=True, routed=False, **row):
    """An act plan for one abandoned session's owed item, judged R2."""
    config = json.loads(sandbox[2].read_text())
    config['sweep']['mode'] = 'act'
    sandbox[2].write_text(json.dumps(config))
    binding = {'command': 'false'}
    profile = sandbox[0] / 'profile.json'
    profile.write_text(json.dumps({'name': 'test', 'owed_asks': True, 'record_writes': {'tickets': binding},
                                   **({'ask': dict(binding, **({'routed_owner': True} if routed else {}))} if ask else {})}))
    inspected = json.loads(command(sandbox, 'inspect', '--scope', 'all').stdout)
    judged = [{**dict(handoff=candidate['path'], identity=item['identity'], rule='R2', destination=TICKET,
                     read_status='ok'), **row}
              for candidate in inspected['candidates'] for item in candidate['items']
              if not item.get('judged')]
    (sandbox[0] / 'decisions.json').write_text(json.dumps(judged))
    result = command(sandbox, 'run', '--scope', 'all', '--decisions', str(sandbox[0] / 'decisions.json'),
                     '--user-profile', str(profile))
    return read_run(json.loads(result.stdout)['report'])


def filed_row(sandbox, done):
    return done['directories'][str(sandbox[0])]['filing_outcomes'][0]


def test_sweep_settles_an_owed_item_only_with_both_receipts(sandbox):
    path = source(sandbox, loops=[owed_item('Finish the report', session='source')])
    planned = complete(sandbox, sweep_run(sandbox, owed=True))
    assert planned['phase'] == 'planned' and path.exists()
    assert [work['operation'] for work in planned['work']] == ['comment', 'ask']
    ask = planned['work'][1]['ask']
    assert ask['ticket'] == TICKET and ask['text'] == 'Finish the report'
    failed = complete(sandbox, planned, [None, 'failed'])
    assert failed['phase'] == 'completed' and path.exists()
    assert filed_row(sandbox, failed)['outcome'] == 'failed'
    section = failed['directories'][str(sandbox[0])]
    assert len(section['comments_added']) == 1 and not section['items_dropped']
    retry = sweep_run(sandbox, owed=True)
    assert [work['operation'] for work in retry['work']] == ['comment']
    retry = complete(sandbox, retry, ['already_written'])
    done = complete(sandbox, retry, [None, 'written'])
    assert done['phase'] == 'completed' and not path.exists()
    row = filed_row(sandbox, done)
    assert row['outcome'] == 'already_written' and row['ask_status'] == 'filed'


@pytest.mark.parametrize('ask_status', ['written', 'failed'])
def test_sweep_copies_of_an_owed_item_share_its_write_and_its_ask(sandbox, ask_status):
    paths = [source(sandbox, name, loops=[owed_item('Finish the report', session='origin')])
             for name in ('source', 'successor')]
    run_ = sweep_run(sandbox, owed=True)
    assert [work['operation'] for work in run_['work']] == ['comment']
    planned = complete(sandbox, run_)
    assert [work['operation'] for work in planned['work']] == ['comment', 'ask']
    done = complete(sandbox, planned, [None, ask_status])
    assert done['phase'] == 'completed'
    assert [path.exists() for path in paths] == [ask_status == 'failed'] * 2


def test_sweep_missing_ask_binding_keeps_the_item(sandbox):
    path = source(sandbox, loops=[owed_item('Finish the report', session='source')])
    done = complete(sandbox, sweep_run(sandbox, ask=False, owed=True))
    assert done['phase'] == 'completed' and path.exists()
    assert filed_row(sandbox, done)['missing_binding'] == 'ask'


def test_sweep_refuses_a_row_without_the_owed_field(sandbox):
    path = source(sandbox, loops=[owed_item('Finish the report', session='source')])
    run_ = sweep_run(sandbox)
    assert not run_['work'] and path.exists()
    assert 'owed' in filed_row(sandbox, run_)['error']


IDENTITY = {'session_id': 'A', 'produced_at': '2026-11-01T12:00:00Z', 'type': 'progress', 'text': 'work'}
SETTLEMENT = {'identity': IDENTITY, 'disposition': 'filed', 'destination': 'asks:1'}


@pytest.mark.parametrize('settlements,reason', [
    ([SETTLEMENT], None),
    ([], None),
    (None, None),
    ([{'identity': IDENTITY, 'disposition': 'filed'}], 'missing fields destination'),
    ([dict(SETTLEMENT, identity={k: v for k, v in IDENTITY.items() if k != 'type'})], 'missing fields type'),
    ([dict(SETTLEMENT, note='x')], 'unknown fields note'),
    ([dict(SETTLEMENT, identity=dict(IDENTITY, position='0'))], 'unknown fields position'),
    ([dict(SETTLEMENT, disposition='applied')], 'disposition must be one of'),
    ([dict(SETTLEMENT, destination=' ')], 'destination must be a non-empty string'),
    ([SETTLEMENT, dict(SETTLEMENT, disposition='done')], 'duplicate identity'),
    ({}, 'settlements must be an array'),
])
def test_settlements_validator(settlements, reason):
    response = {'kind': 'commitments', 'rows': []}
    if settlements is not None:
        response['settlements'] = settlements
    status, message = record_read.verdict(json.dumps(response), 'commitments')
    assert (status, message) == (0, 'valid') if reason is None else status == 1 and reason in message


def test_only_commitments_take_settlements():
    response = {'kind': 'ticket_status', 'rows': [], 'settlements': []}
    assert 'unknown fields settlements' in record_read.verdict(json.dumps(response))[1]


ITEMS = [owed_item(text, number, 'A') for number, text in
         enumerate(['Already filed', 'No longer wanted', 'Still open'], 1)]


def settlement(loop, disposition, destination):
    return {'identity': dict(zip(('session_id', 'produced_at', 'type', 'text'), identity(loop))),
            'disposition': disposition, 'destination': destination}


def source_handoff(tmp_path, tool, next_action='Continue', **config):
    configure(tmp_path, {'pickup': {'filing': True}, **config}, {
        'name': 'user', 'record_read': {'command': '/read-work'},
        'record_writes': {'tickets': store(tmp_path, 'ok', 'tickets')}})
    payload = {'resume': {'headline': 'Work', 'next_action': next_action, 'session_summary': 'Worked.',
                          'open_loops': []}, 'session_items': ITEMS}
    assert run(tmp_path, 'A', 'scripts/lib/handoff.py', 'checkpoint', '--cwd', tmp_path, '--session-id', 'A',
               payload=payload, tool=tool).returncode == 0


def finish(tmp_path, session, report, response, tool):
    path = tmp_path / 'commitments.json'
    path.write_text(response if isinstance(response, str) else json.dumps(response))
    result = run(tmp_path, session, 'scripts/lib/pickup_record.py', '--commitments', path, payload=report, tool=tool)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def open_texts(report):
    """Every place a pickup report offers an item: the briefing, the loops, the request and the filing list."""
    return json.dumps([report['briefing'][:], report['resume']['open_loops'], report['handoff']['resume'],
                       report.get('inherited_to_file', {}).get('items', []),
                       report['record_read']['requests']['commitments']['handoff']['resume']['open_loops']])


def receipts(tmp_path):
    path = tmp_path / 'ledger/settled-identities.jsonl'
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


@PROVIDERS
def test_pickup_settles_filed_and_dropped_rows_and_reports_an_unmatched_one(tmp_path, tool):
    source_handoff(tmp_path, tool)
    first = pickup(tmp_path, 'B', 'A', tool)
    stranger = owed_item('Never carried', 9, 'Z')
    done = finish(tmp_path, 'B', first, {'kind': 'commitments', 'rows': [], 'settlements': [
        settlement(ITEMS[0], 'filed', 'asks:4'), settlement(ITEMS[1], 'dropped', 'Superseded'),
        settlement(stranger, 'done', 'tickets:9')]}, tool)
    assert [(row['identity']['text'], row['disposition'], row['destination']) for row in receipts(tmp_path)] == [
        ('Already filed', 'filed', 'asks:4'), ('No longer wanted', 'dropped', None)]
    assert 'Superseded' in receipts(tmp_path)[1]['reason']
    unmatched = [row['line'] for row in done['briefing'] if 'matched no item' in row['line']]
    assert len(unmatched) == 1 and 'Never carried' in unmatched[0]
    assert [loop['context'] for loop in done['resume']['open_loops']] == ['Still open']
    assert [loop['context'] for loop in done['inherited_to_file']['items']] == ['Still open']
    assert done['inherited_to_file']['count'] == 1
    assert not [row for row in done['briefing']
                if row['provenance'] == 'inferred: handoff open loop' and 'Already filed' in row['line']]
    # The successor's own handoff carries only the open item.
    assert run(tmp_path, 'B', 'scripts/lib/handoff.py', 'checkpoint', '--cwd', tmp_path, '--session-id', 'B',
               payload={'resume': {'headline': 'Work', 'next_action': 'Continue', 'session_summary': 'Resumed.',
                                   'open_loops': []}}, tool=tool).returncode == 0
    assert [loop['context'] for loop in handoff(tmp_path, 'B')['resume']['open_loops']] == ['Still open']
    second = pickup(tmp_path, 'C', 'A', tool)
    offered = open_texts(second)
    assert 'Still open' in offered and 'Already filed' not in offered and 'No longer wanted' not in offered


@PROVIDERS
@pytest.mark.parametrize('ask,disposition,destination,settles', [
    ('failed', 'filed', 'tickets:0', False), ('failed', 'filed', TICKET, False),
    ('failed', 'filed', 'asks:9', True), ('failed', 'done', 'tickets:0', True),
    ('ok', 'filed', 'tickets:0', True)])
def test_pickup_does_not_let_a_ticket_replace_a_missing_ask(tmp_path, tool, ask, disposition, destination, settles):
    user_profile(tmp_path, ask=ask, record_read={'command': '/read-work'})
    configure(tmp_path, {'pickup': {'filing': True}})
    item = owed_item('Finish the report', session='A', anchor={'ticket': TICKET})
    filing(tmp_path, [item], [comment(owed=True)], tool=tool)
    assert checkpoint(tmp_path, 'A', [item], tool=tool).returncode == 0
    done = finish(tmp_path, 'B', pickup(tmp_path, 'B', 'A', tool), {
        'kind': 'commitments', 'rows': [], 'settlements': [settlement(item, disposition, destination)]}, tool)
    assert [row['destination'] for row in receipts(tmp_path)] == ([destination] if settles else [])
    assert [loop['context'] for loop in done['resume']['open_loops']] == ([] if settles else [item['context']])
    assert any('still has no ask' in row['line'] for row in done['briefing']) is not settles


@PROVIDERS
def test_commitments_request_leaves_out_settled_items(tmp_path, tool):
    source_handoff(tmp_path, tool)
    path = tmp_path / 'receipts.jsonl'
    path.write_text(''.join(json.dumps({
        'identity': settlement(loop, 'done', 'x')['identity'], 'disposition': disposition, 'reason': 'Settled',
        'destination': None, 'settled_at': '2026-11-20T12:00:00Z', 'settled_by': 'X'}) + '\n'
        for loop, disposition in [(ITEMS[0], 'done'), (ITEMS[1], 'dropped')]))
    assert run(tmp_path, 'X', 'scripts/lib/handoff.py', 'settle-identity', '--receipts', path).returncode == 0
    report = pickup(tmp_path, 'B', 'A', tool)
    request = report['record_read']['requests']['commitments']['handoff']
    assert [loop['context'] for loop in request['resume']['open_loops']] == ['Still open']


@pytest.mark.parametrize('response', [
    {'kind': 'error', 'reason': 'record offline'},
    {'kind': 'commitments', 'rows': [], 'settlements': [settlement(ITEMS[0], 'filed', 'asks:4'),
                                                        settlement(ITEMS[1], 'lost', 'x')]},
], ids=['error', 'invalid-row'])
def test_failed_or_invalid_response_settles_nothing(tmp_path, response):
    source_handoff(tmp_path, 'codex')
    first = pickup(tmp_path, 'B', 'A')
    done = finish(tmp_path, 'B', first, response, 'codex')
    assert receipts(tmp_path) == []
    assert done['resume']['open_loops'] == first['resume']['open_loops']
    assert any('record read unavailable: commitments' in row['line'] for row in done['briefing'])


def saved(tmp_path, name):
    path = tmp_path / (name + '.json')
    return json.loads(path.read_text()) if path.exists() else []


@PROVIDERS
def test_an_answered_question_about_the_item_is_no_receipt_for_its_owed_ask(tmp_path, tool):
    user_profile(tmp_path)
    item = owed_item('Finish the report')
    # A writer's scope ask, already delivered: it has the item's own identity.
    key = {'session_id': item['session_id'], 'produced_at': item['produced_at'], 'text': item['context']}
    (tmp_path / 'asks.json').write_text(json.dumps([{'identity': key, 'destination': 'asks:question'}]))
    result = filing(tmp_path, [item], [comment(owed=True)], tool=tool)
    assert result.returncode == 0, result.stderr
    assert [row['item']['text'] for row in writes(tmp_path, 'asks')] == ['Finish the report']
    assert json.loads(result.stdout)['resume']['ask_links'][0]['ask'] == 'asks:1'


@PROVIDERS
def test_ask_links_survive_a_second_pickup(tmp_path, tool):
    user_profile(tmp_path)
    filed = filing(tmp_path, [owed_item('Send the draft')], [comment(owed=True)], tool=tool)
    assert filed.returncode == 0, filed.stderr
    empty = {'resume': {'headline': 'Work', 'next_action': 'Continue', 'session_summary': 'Worked.',
                        'open_loops': []}}
    for session, source_session in [('S', None), ('B', 'S'), ('C', 'B')]:
        if source_session:
            pickup(tmp_path, session, source_session, tool)
        # No session copies the links by hand.
        assert run(tmp_path, session, 'scripts/lib/handoff.py', 'checkpoint', '--cwd', tmp_path,
                   '--session-id', session, payload=empty, tool=tool).returncode == 0
        assert [link['ask'] for link in handoff(tmp_path, session)['resume']['ask_links']] == ['asks:0']


@pytest.mark.parametrize('rule', ['R1', 'R6'])
def test_an_item_whose_ask_failed_cannot_be_dropped(tmp_path, rule):
    user_profile(tmp_path, ask='failed')
    item = owed_item('Finish the report')
    assert filing(tmp_path, [item], [comment(owed=True)]).returncode == 1
    drop = {'index': 0, 'rule': rule, 'status': 'dropped', 'reason': 'Already on the ticket', 'read_status': 'ok'}
    output = json.loads(filing(tmp_path, [item], [drop]).stdout)
    assert [{k: v for k, v in loop.items() if k != 'original_request'}
            for loop in output['resume']['open_loops']] == [item]
    assert 'R2 or R5' in output['filing']['items'][0]['error']


@pytest.mark.parametrize('rule', ['R1', 'R6'])
def test_an_uncertain_ticket_write_blocks_a_drop_until_the_ask_is_filed(tmp_path, rule):
    user_profile(tmp_path)
    item = owed_item('Finish the report')
    # The writer saves the comment and answers nothing.
    store(tmp_path, 'lost', 'tickets')
    uncertain = filing(tmp_path, [item], [comment(owed=True)])
    assert json.loads(uncertain.stdout)['filing']['items'][0]['status'] == 'uncertain'
    drop = {'index': 0, 'rule': rule, 'status': 'dropped', 'reason': 'Already on the ticket', 'read_status': 'ok'}
    output = json.loads(filing(tmp_path, [item], [drop]).stdout)
    assert output['resume']['open_loops'] == [item]
    assert 'R2 or R5' in output['filing']['items'][0]['error']
    store(tmp_path, 'ok', 'tickets')
    again = filing(tmp_path, [item], [comment(owed=True)])
    assert again.returncode == 0, again.stderr
    assert len(writes(tmp_path, 'tickets')) == 1 and len(writes(tmp_path, 'asks')) == 1
    # With its ask receipt the item is free to drop.
    assert json.loads(filing(tmp_path, [item], [drop]).stdout)['resume']['open_loops'] == []


def test_a_confirmed_write_that_fails_afterwards_blocks_a_drop(tmp_path):
    user_profile(tmp_path)
    stub = tmp_path / 'tickets.py'
    # The receipt is good; the ticket states beside it are not.
    stub.write_text(stub.read_text().replace("'receipt': receipt}))", "'receipt': receipt, 'tickets': [7]}))"))
    item = owed_item('Finish the report')
    failed = json.loads(filing(tmp_path, [item], [comment(owed=True)]).stdout)
    assert 'ticket facts' in failed['filing']['items'][0]['error'] and not writes(tmp_path, 'asks')
    drop = {'index': 0, 'rule': 'R1', 'status': 'dropped', 'reason': 'Already on the ticket', 'read_status': 'ok'}
    assert json.loads(filing(tmp_path, [item], [drop]).stdout)['resume']['open_loops'] == [item]


@pytest.mark.parametrize('outcome', ['ask-failed', 'write-uncertain'])
@pytest.mark.parametrize('loop', [owed_item('Finish the report', session='source'),
                                  {'context': 'Finish the report'}], ids=['own-identity', 'none-of-its-own'])
def test_the_sweep_cannot_drop_an_item_whose_ask_is_missing(sandbox, loop, outcome):
    path = source(sandbox, loops=[loop])
    run_ = sweep_run(sandbox, owed=True)
    if outcome == 'write-uncertain':
        complete(sandbox, run_, ['uncertain'])
    else:
        advanced = complete(sandbox, run_)
        if 'session_id' in loop:
            complete(sandbox, advanced, [None, 'failed'])
        else:
            assert advanced['phase'] == 'completed'
            assert 'missing original request proof' in advanced['work'][0]['error']
            assert not any(row['operation'] == 'ask' for row in advanced['work'])
            assert path.exists()
    judged = sandbox[0] / 'decisions.json'
    inspected = json.loads(command(sandbox, 'inspect', '--scope', 'all').stdout)
    judged.write_text(json.dumps([
        dict(handoff=candidate['path'], identity=item['identity'], rule='R1', read_status='ok',
             reason='Already on the ticket')
        for candidate in inspected['candidates'] for item in candidate['items']]))
    result = command(sandbox, 'run', '--scope', 'all', '--decisions', str(judged),
                     '--user-profile', str(sandbox[0] / 'profile.json'))
    refused = read_run(json.loads(result.stdout)['report'])
    assert 'R2 or R5' in filed_row(sandbox, refused)['error'] and path.exists()


def test_sweep_settles_a_routed_owner_ask_only_with_its_owner(sandbox):
    path = source(sandbox, loops=[owed_item('Finish the report', session='source')])
    planned = complete(sandbox, sweep_run(sandbox, routed=True, owed=True))
    ask = planned['work'][1]
    assert ask['identity']['text'] == 'Owed work: Finish the report'
    results = sandbox[0] / 'results.json'
    saved = {'identity': ask['identity'], 'destination': 'asks:1'}
    answer = {'write_id': ask['write_id'], 'status': 'written', 'destination': 'asks:1', 'receipt': saved}
    results.write_text(json.dumps([answer]))
    refused = command(sandbox, 'complete', '--run-id', planned['run_id'], '--results', str(results), code=1)
    assert 'owner_agent' in refused.stdout + refused.stderr
    results.write_text(json.dumps([dict(answer, receipt=dict(saved, owner_agent='routed-agent'))]))
    done = read_run(json.loads(command(sandbox, 'complete', '--run-id', planned['run_id'],
                                       '--results', str(results)).stdout)['report'])
    assert done['phase'] == 'completed' and not path.exists()


@pytest.mark.parametrize('path_', ['durable', 'catch-up'])
def test_a_durable_pass_files_no_ownerless_owed_ask(tmp_path, monkeypatch, path_):
    user_profile(tmp_path)
    item = owed_item('Finish', anchor={'ticket': TICKET})
    if path_ == 'durable':
        result = durable(tmp_path, 'codex', item, comment(owed=True))
        assert result.returncode == 1 and 'owner_agent' in result.stdout + result.stderr
    else:
        import checklist
        import filing_catchup
        monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
        profile = checklist.load_profile(tmp_path / 'config/hippocampus/checklist-profile.md')
        row = filing_catchup.file_item(
            {'item': item, 'subject': {'session_id': 'S', 'working_directory': str(tmp_path)}},
            {'rule': 'R2', 'read_status': 'ok', 'owed': True}, checklist.compose([profile]),
            checklist.ask_binding(profile))
        assert row['status'] == 'failed' and 'owner_agent' in row['error']
    assert len(writes(tmp_path, 'tickets')) == 1 and not saved(tmp_path, 'asks')


def test_null_ask_links_in_the_filing_handoff(tmp_path):
    user_profile(tmp_path)
    (tmp_path / 'items.json').write_text(json.dumps({
        'resume': {'open_loops': [owed_item('Finish')], 'ask_links': None},
        'subject': {'session_id': 'S', 'working_directory': str(tmp_path)}}))
    (tmp_path / 'rows.json').write_text(json.dumps([comment(owed=True)]))
    result = run(tmp_path, 'S', 'scripts/lib/checklist.py', 'record', '--user-profile',
                 tmp_path / 'config/hippocampus/checklist-profile.md', '--handoff', tmp_path / 'items.json',
                 '--filing', tmp_path / 'rows.json')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['resume']['ask_links'][0]['ask'] == 'asks:0'


@PROVIDERS
@pytest.mark.parametrize('config', [{}, {'carry_limit_mode': 'spill', 'carry_limit': 1}], ids=['written', 'spilled'])
def test_settled_items_leave_the_wraps_unfiled_line(tmp_path, tool, config):
    line = 'Unfiled items: ' + '; '.join(item['context'] for item in ITEMS)
    source_handoff(tmp_path, tool, next_action=line, **config)
    first = pickup(tmp_path, 'B', 'A', tool)
    done = finish(tmp_path, 'B', first, {'kind': 'commitments', 'rows': [], 'settlements': [
        settlement(ITEMS[0], 'filed', 'asks:4'), settlement(ITEMS[1], 'dropped', 'Superseded')]}, tool)
    second = pickup(tmp_path, 'C', 'A', tool)
    for report in (done, second):
        assert report['resume']['next_action'] == 'Unfiled items: Still open'
        # The line reporting what was just settled names the item; nothing else does.
        report['briefing'] = [row for row in report['briefing']
                              if not row['line'].startswith('Settlement from record ')]
        assert 'Unfiled items: Still open' in [row['line'] for row in report['briefing']]
        assert 'Already filed' not in open_texts(report) and 'No longer wanted' not in open_texts(report)
    third = finish(tmp_path, 'C', second, {'kind': 'commitments', 'rows': [], 'settlements': [
        settlement(ITEMS[2], 'done', 'tickets:1')]}, tool)
    assert third['resume']['next_action'] == 'Session finished.'


@pytest.mark.parametrize('ask', [None, 'failed'], ids=['unbound', 'failed'])
def test_a_resubmitted_returned_row_settles_and_links_the_commented_ticket(tmp_path, ask):
    user_profile(tmp_path, ask=ask)
    item = owed_item('Finish the report', anchor={'ticket': TICKET})
    # The record step: the wrap also rereads tickets, which this stub does not answer.
    first = json.loads(filing(tmp_path, [item], [comment(owed=True)], operation='record').stdout)
    returned = {key: value for key, value in first['filing']['items'][0].items() if key not in ('item', 'binding')}
    user_profile(tmp_path)
    again = filing(tmp_path, [item], [dict(returned, status='pending')], operation='record')
    assert again.returncode == 0, again.stderr
    output = json.loads(again.stdout)
    assert output['resume']['open_loops'] == [] and not output['filing']['warnings']
    assert output['resume']['ask_links'] == [{'ask': 'asks:0', 'ticket': TICKET}]

@PROVIDERS
@pytest.mark.parametrize('limit', [0, 2])
@pytest.mark.parametrize('retry_destination', [TICKET, 'https://github.com/example/project/issues/7#issuecomment-1', 'example/project#99'])
def test_existing_ticket_r5_retry_spends_no_new_ticket_quota(sandbox, tool, limit, retry_destination):
    from test_sweep import decisions
    from test_sweep_results import new_work
    sandbox[3]['HIPPOCAMPUS_HARNESS'] = tool
    path = source(sandbox, loops=[owed_item('Finish existing', session='source')])
    first = complete(sandbox, sweep_run(sandbox, rule='R5', priority='p2',
                                        priority_reason='Fixture work', owed=True))
    complete(sandbox, first, [None, 'failed'])
    data = json.loads(path.read_text())
    data['resume']['open_loops'].extend(owed_item('New ' + str(n), n + 2, 'source') for n in range(3))
    path.write_text(json.dumps(data))
    import os
    os.utime(path, (1, 1))
    config = json.loads(sandbox[2].read_text())
    config['sweep']['new_ticket_limit'] = limit
    sandbox[2].write_text(json.dumps(config))
    args = decisions(sandbox, [dict(new_work(), destination=retry_destination, owed=True),
                               dict(new_work(), owed=True), dict(new_work(), owed=True), dict(new_work(), owed=True)])
    result = command(sandbox, 'run', '--scope', 'all', *args, '--user-profile', str(sandbox[0] / 'profile.json'))
    planned = read_run(json.loads(result.stdout)['report'])
    tickets = [row for row in planned['work'] if row['operation'] == 'create_ticket']
    assert len(tickets) == limit + (retry_destination != 'example/project#99')
    if not tickets:
        return
    assert tickets[0]['identity']['text'] == 'Finish existing'


@PROVIDERS
@pytest.mark.parametrize('destination', ['new ticket', 'unknown', 'example/project#nope', '',
                                        TICKET, 'https://github.com/example/project/issues/7'])
@pytest.mark.parametrize('status', ['uncertain', None, 'written', 'already_written', 'failed'])
@pytest.mark.parametrize('limit', [0, 2])
def test_quota_requires_confirmed_ticket_destination(sandbox, tool, destination, status, limit):
    """Completion evidence, not a proposed target, authorizes the retry exemption."""
    import os
    from test_sweep import decisions
    from test_sweep_results import new_work
    sandbox[3]['HIPPOCAMPUS_HARNESS'] = tool
    path = source(sandbox, loops=[owed_item('Retry', session='source')])
    first = sweep_run(sandbox, rule='R5', destination=destination, priority='p2',
                      priority_reason='Fixture', owed=True)
    done = complete(sandbox, first, [status])
    if status in ('written', 'already_written') and done['phase'] == 'planned':
        complete(sandbox, done, [None, 'failed'])
    os.utime(path, (1, 1))
    entries = [dict(new_work(), destination=destination, owed=True)]
    if limit:
        for n, name in enumerate(('second', 'third', 'fourth'), 2):
            source(sandbox, name, directory=sandbox[0]/name,
                   loops=[owed_item('New '+str(n), n, name)])
            entries.append(dict(new_work(), owed=True))
    cfg = json.loads(sandbox[2].read_text())
    cfg['sweep']['new_ticket_limit'] = limit
    sandbox[2].write_text(json.dumps(cfg))
    args = decisions(sandbox, entries)
    rows = json.loads((sandbox[0]/'decisions.json').read_text())
    for row in rows:
        row['destination'] = destination if row['identity']['text'] == 'Retry' else 'new ticket'
    (sandbox[0]/'decisions.json').write_text(json.dumps(rows))
    result = command(sandbox, 'run', '--scope', 'all', *args,
                     '--user-profile', str(sandbox[0]/'profile.json'))
    planned = read_run(json.loads(result.stdout)['report'])
    tickets = [w for w in planned['work'] if w['operation'] == 'create_ticket']
    exempt = status in ('written', 'already_written') and destination in (
        TICKET, 'https://github.com/example/project/issues/7')
    assert len(tickets) == limit + int(exempt)


@PROVIDERS
@pytest.mark.parametrize('enabled,destination,settles', [
    (True, TICKET, False), (True, 'asks:9', True), (False, TICKET, True)])
def test_carried_owed_request_guards_a_second_machine(tmp_path, tool, enabled, destination, settles):
    first, second = tmp_path / 'first', tmp_path / 'second'
    first.mkdir()
    second.mkdir()
    user_profile(first, ask='failed')
    item = owed_item('Finish on another machine', session='A', anchor={'ticket': TICKET})
    result = filing(first, [item], [comment(owed=True)], tool=tool)
    assert result.returncode == 1
    carried = json.loads(result.stdout)['resume']['open_loops'][0]
    assert 'original_request' in carried
    assert checkpoint(first, 'A', loops=[carried], tool=tool).returncode == 0
    # Only the handoff moves: neither machine's writer or debt ledgers are shared.
    (second / 'A.json').write_text((first / 'A.json').read_text())
    user_profile(second, owed=enabled, record_read={'command': '/read-work'})
    configure(second, {'pickup': {'filing': True}})
    marked = tmp_path / 'marked-machine'
    marked.mkdir()
    user_profile(marked, owed=enabled)
    assert checkpoint(marked, 'B', [dict(carried, recorded=True)], tool=tool).returncode == 0
    assert bool(handoff(marked, 'B')['resume']['open_loops']) is enabled
    done = finish(second, 'C', pickup(second, 'C', 'A', tool), {
        'kind': 'commitments', 'rows': [],
        'settlements': [settlement(item, 'filed', destination)]}, tool)
    assert bool(done['resume']['open_loops']) is not settles
    assert [row['destination'] for row in receipts(second)] == ([destination] if settles else [])
    assert not writes(second, 'asks') and not saved(second, 'asks')
    # A carried writer command is still refused, even though its debt is recognized.
    user_profile(second, owed=True, record_read={'command': '/read-work'})
    retry = filing(second, [carried], [comment(owed=True)], tool=tool)
    assert 'original writer not recorded locally' in retry.stdout + retry.stderr
    assert not writes(second, 'asks') and not saved(second, 'asks')


def test_sweep_cannot_drop_carried_debt_without_a_local_entry(sandbox):
    first = sandbox[0] / 'first-machine'
    first.mkdir()
    user_profile(first, ask='failed')
    item = owed_item('Finish elsewhere', session='source', anchor={'ticket': TICKET})
    result = filing(first, [item], [comment(owed=True)])
    assert result.returncode == 1
    carried = json.loads(result.stdout)['resume']['open_loops'][0]
    path = source(sandbox, loops=[carried])
    refused = sweep_run(sandbox, rule='R1', reason='Already on the ticket', owed=True)
    assert 'R2 or R5' in filed_row(sandbox, refused)['error']
    assert path.exists()
