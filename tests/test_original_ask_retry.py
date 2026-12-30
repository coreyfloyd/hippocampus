"""Original ask requests survive recovery without changing writer or optional fields."""
import json
import shlex

import pytest

from test_record_writes import item, requests, row, store
from test_owed_asks import (PROVIDERS, TICKET, comment, configure, filing, owed_item,
                            user_profile, writes)
from test_pickup_filing import checkpoint, handoff, pickup
import checklist
import record_write


@pytest.mark.parametrize('optional', [{}, {'default': None, 'deadline': None, 'ticket': None}])
def test_writer_ask_preserves_all_supplied_fields(tmp_path, monkeypatch, optional):
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    source = item('Choose scope', recommendation='Suggestion about routing')
    supplied = dict(text='Where?', choices=['here', 'there'], directory=None,
                    owner_agent='original-owner', item=source, extra={'nested': [None, 'value']}, **optional)
    binding = {'command': shlex.join(store(tmp_path, name='asks')['command'])}
    outcome = checklist.settle_writer_ask({'writer_ask': supplied}, source,
                                         {'session_id': 'new', 'working_directory': 'changed'}, binding)
    ask = outcome['ask']
    for key, value in supplied.items():
        assert ask[key] == value
    assert ('default' in ask) == ('default' in supplied)
    assert ('deadline' in ask) == ('deadline' in supplied)
    assert source['recommendation'] not in json.dumps(ask['original_request']['request'])
    assert ask['original_request']['request']['item']['extra'] == supplied['extra']


def test_retry_uses_original_writer_and_identical_request(tmp_path, monkeypatch):
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    binding = store(tmp_path, 'lost', 'asks')
    source = dict(item('Original'), text='Question?', choices=['yes', 'no'], owner_agent='agent', default=None)
    first = record_write.execute(binding, 'asks', source, row(rule='R3'))
    assert first['status'] == 'uncertain'
    envelope = first['original_request']
    retry = record_write.execute({'command': '/must-not-run'}, 'asks', source,
                                 dict(row(rule='R3'), original_request=envelope))
    assert retry['status'] == 'filed'
    calls = requests(tmp_path, 'asks')
    assert [call['operation'] for call in calls] == ['lookup', 'write', 'lookup']
    assert calls[-1] == calls[0]
    assert len(json.loads((tmp_path / 'asks.json').read_text())) == 1


@PROVIDERS
def test_lost_owed_reply_survives_checkpoint_pickup_and_retry(tmp_path, tool):
    user_profile(tmp_path, ask='lost')
    source = owed_item('Finish report', anchor={'ticket': TICKET}, default=None, deadline=None)
    first = filing(tmp_path, [source], [comment(owed=True)], operation='record', tool=tool)
    assert first.returncode == 1, first.stderr
    output = json.loads(first.stdout)
    [kept] = output['resume']['open_loops']
    envelope = kept['original_request']
    assert envelope == output['filing']['items'][0]['original_request']
    assert checkpoint(tmp_path, 'S', [kept], tool=tool).returncode == 0
    configure(tmp_path, {'pickup': {'filing': True}})
    resumed = pickup(tmp_path, 'B', 'S', tool)
    [inherited] = resumed['inherited_to_file']['items']
    assert inherited['original_request'] == envelope
    # The request survives the durable checkpoint before retry, including its original directory.
    assert checkpoint(tmp_path, 'B', [inherited], tool=tool).returncode == 0
    [reopened] = handoff(tmp_path, 'B')['resume']['open_loops']
    assert reopened['original_request'] == envelope
    again = filing(tmp_path, [reopened], [comment(owed=True)], operation='record', tool=tool)
    assert again.returncode == 0, again.stderr + again.stdout
    assert not json.loads(again.stdout)['resume']['open_loops']
    assert len(writes(tmp_path, 'asks')) == 1
    calls = requests(tmp_path, 'asks')
    assert calls[-1] == calls[0]
    assert calls[0]['item']['default'] is None and calls[0]['item']['deadline'] is None


def test_legacy_owed_request_without_proof_is_retained(tmp_path, monkeypatch):
    user_profile(tmp_path)
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    source = owed_item('Legacy work', anchor={'ticket': TICKET})
    path = tmp_path / 'ledger/owed-asks.jsonl'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'identity': record_write.identity(source), 'tickets': [TICKET]}) + '\n')
    result = filing(tmp_path, [source], [comment(owed=True)], operation='record')
    assert result.returncode == 1
    out = json.loads(result.stdout)
    assert out['resume']['open_loops'] == [source]
    assert 'original request' in out['filing']['items'][0]['error']
    assert not requests(tmp_path, 'asks')


@PROVIDERS
@pytest.mark.parametrize('pending_first', [True, False])
def test_text_pending_marker_never_authorizes_older_identity(tmp_path, monkeypatch, tool, pending_first):
    user_profile(tmp_path)
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    source = owed_item('Repeated work', session='older-producer')
    path = tmp_path / 'ledger/owed-asks.jsonl'
    path.parent.mkdir(parents=True, exist_ok=True)
    historical = {'identity': record_write.identity(source), 'tickets': [TICKET]}
    if not pending_first:
        path.write_text(json.dumps(historical) + '\n')
    checklist.note_owed_ask_due({'context': source['context']}, 'example/project#8')
    if pending_first:
        with path.open('a') as handle:
            handle.write(json.dumps(historical) + '\n')
    assert checklist.owed_ask_tickets(source) == {TICKET, 'example/project#8'}
    result = filing(tmp_path, [source], [comment(owed=True)], tool=tool)
    out = json.loads(result.stdout)
    assert result.returncode == 1, out
    assert out['resume']['open_loops'] == [source]
    assert 'missing original request proof' in out['filing']['items'][0]['error']
    assert requests(tmp_path, 'asks') == []
    assert checklist.owed_ask_due(source)


def test_repeated_ticket_fact_is_idempotent_without_losing_pending_authority(tmp_path, monkeypatch):
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    source = owed_item('Repeated debt')
    checklist.note_owed_ask_due(source, TICKET)
    first = checklist._owed_asks_lines(source)[2]
    assert first == [{'identity': record_write.identity(source), 'tickets': [TICKET], 'request_pending': True}]
    checklist.note_owed_ask_due(source, TICKET)
    checklist.note_owed_ask_due(source, TICKET)
    assert checklist._owed_asks_lines(source)[2] == first
    checklist.note_owed_ask_due(source, 'example/project#8')
    changed = checklist._owed_asks_lines(source)[2]
    assert len(changed) == 2 and changed[-1]['tickets'] == ['example/project#8']
    assert changed[0]['request_pending'] is True
    assert checklist.owed_ask_tickets(source) == {TICKET, 'example/project#8'}
    checklist.note_owed_ask_filed(source)
    confirmed = checklist._owed_asks_lines(source)[2]
    checklist.note_owed_ask_due(source, TICKET)
    assert checklist._owed_asks_lines(source)[2] == confirmed
    assert not checklist.owed_ask_due(source)


@PROVIDERS
@pytest.mark.parametrize('configuration', ['changed-owner', 'removed-binding'])
def test_durable_checkpoint_retries_the_original_owed_request(tmp_path, tool, configuration):
    from test_owed_asks import durable
    profile = user_profile(tmp_path, ask='lost')
    text = profile.read_text()
    # The fixture writer acknowledges ownership only after reading the saved ask.
    script = tmp_path / 'asks.py'
    script.write_text(script.read_text().replace('data.append(receipt);',
        "receipt['owner_agent'] = r['item'].get('owner_agent'); data.append(receipt);"))
    profile.write_text(text.replace('"ask": {', '"ask": {"owner_agent": "original-agent", '))
    source = owed_item('Durable report', anchor={'ticket': TICKET}, default=None)
    first = durable(tmp_path, tool, source, comment(owed=True))
    assert first.returncode == 1, first.stdout + first.stderr
    path = tmp_path / 'S.json'
    saved = json.loads(path.read_text())
    [kept] = saved['resume']['open_loops']
    original = kept['original_request']
    assert len(writes(tmp_path, 'asks')) == 1
    # A new owner configuration must not alter the retry or reject the old owner's receipt.
    if configuration == 'changed-owner':
        profile.write_text(profile.read_text().replace('original-agent', 'new-agent'))
    else:
        loaded = checklist.load_profile(profile)
        loaded.pop('ask')
        configure(tmp_path, profile=loaded)
    second = durable(tmp_path, tool, kept, comment(owed=True))
    assert second.returncode == 0, second.stdout + second.stderr
    assert json.loads(path.read_text())['resume']['open_loops'] == []
    assert len(writes(tmp_path, 'asks')) == 1
    calls = requests(tmp_path, 'asks')
    assert calls[-1] == original['request']


def test_legacy_writer_ask_without_proof_does_not_get_delivered(tmp_path, monkeypatch):
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    binding = store(tmp_path, name='asks')
    source = item('Legacy', writer_ask={'text': 'Where?', 'choices': ['here', 'there']})
    outcome = checklist.settle_writer_ask({'writer_ask': {'text': 'Where?', 'choices': ['here', 'there']}},
                                        source, {}, binding)
    assert 'original request' in outcome['error']
    assert 'ask_source' not in outcome
    assert not requests(tmp_path, 'asks')


@pytest.mark.parametrize('damage', ['missing-request', 'wrong-identity', 'null-binding', 'wrong-kind', 'null-proof', 'bad-command'])
def test_invalid_carried_request_never_reaches_writer(tmp_path, monkeypatch, damage):
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    binding = store(tmp_path, name='asks')
    source = dict(item('Proof'), text='Choose?', choices=['yes', 'no'])
    proof = {'binding': binding, 'request': record_write.lookup_request('asks', record_write.identity(source), source, {})}
    if damage == 'missing-request':
        proof.pop('request')
    elif damage == 'wrong-identity':
        proof['request']['identity']['session_id'] = 'other-session'
    elif damage == 'null-binding':
        proof['binding'] = None
    elif damage == 'wrong-kind':
        proof['request']['kind'] = 'tickets'
    elif damage == 'null-proof':
        proof = None
    else:
        proof['binding'] = {'command': 7}
    result = record_write.execute(binding, 'asks', source, {'original_request': proof})
    assert result['status'] == 'failed'
    assert 'original request' in result['error']
    assert not requests(tmp_path, 'asks')


def test_original_command_expansion_and_working_directory_survive_retry(tmp_path, monkeypatch):
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    monkeypatch.chdir(tmp_path)
    store(tmp_path, 'lost', 'asks')
    monkeypatch.setenv('FIXTURE_WRITER', str(tmp_path))
    binding = {'command': [__import__('sys').executable, '$FIXTURE_WRITER/asks.py']}
    source = dict(item('Relative command'), text='Choose?', choices=['yes', 'no'])
    first = record_write.execute(binding, 'asks', source, {})
    assert first['status'] == 'uncertain'
    monkeypatch.setenv('FIXTURE_WRITER', str(tmp_path / 'missing'))
    other = tmp_path / 'other'
    other.mkdir()
    monkeypatch.chdir(other)
    retry = record_write.execute(binding, 'asks', source, first)
    assert retry['status'] == 'filed', retry
    assert requests(tmp_path, 'asks')[-1] == requests(tmp_path, 'asks')[0]


@PROVIDERS
def test_requested_ask_carries_proof_through_durable_retry(tmp_path, tool):
    from test_durable_checkpoint import invoke, owned_ask_profile
    source = dict(item('Direct question'), type='commitment', session_id='fixture',
                  choices=['yes', 'no'], default=None, disposition='Wait for answer')
    decision = {'index': 0, 'rule': 'R3', 'status': 'pending', 'ask_delivery': 'requested'}
    first = invoke(tmp_path, tool, mode='lost', items=[source], rows=[decision], profile=owned_ask_profile)
    assert first.returncode == 1, first.stdout + first.stderr
    saved = json.loads((tmp_path / 'handoff.json').read_text())
    [kept] = saved['resume']['open_loops']
    original = kept['original_request']
    assert original['request']['item']['default'] is None
    second = invoke(tmp_path, tool, items=[kept], rows=[decision], profile=owned_ask_profile)
    assert second.returncode == 0, second.stdout + second.stderr
    calls = requests(tmp_path)
    assert calls[-1] == original['request']
    assert len(json.loads((tmp_path / 'store.json').read_text())) == 1


@PROVIDERS
def test_writer_question_survives_record_pickup_and_lost_delivery(tmp_path, tool):
    from test_owed_asks import durable
    config = user_profile(tmp_path, owed=False, ask='lost')
    store(tmp_path, 'ask', 'tickets')
    config.write_text(config.read_text().replace('"ask": {', '"ask": {"owner_agent": "original-owner", '))
    script = tmp_path / 'asks.py'
    script.write_text(script.read_text().replace('data.append(receipt);',
        "receipt['owner_agent'] = r['item'].get('owner_agent'); data.append(receipt);"))
    source = owed_item('Writer scope', anchor={'ticket': TICKET}, deadline=None)
    initial = filing(tmp_path, [source], [comment()], operation='record', tool=tool)
    [kept] = json.loads(initial.stdout)['resume']['open_loops']
    original = kept['writer_ask']['original_request']
    assert original['request']['item']['deadline'] is None
    assert 'default' not in original['request']['item']
    assert checkpoint(tmp_path, 'S', [kept], tool=tool).returncode == 0
    configure(tmp_path, {'pickup': {'filing': True}})
    [inherited] = pickup(tmp_path, 'B', 'S', tool)['inherited_to_file']['items']
    assert inherited['writer_ask']['original_request'] == original
    first = durable(tmp_path, tool, inherited, comment())
    assert first.returncode == 1, first.stdout + first.stderr
    [reopened] = handoff(tmp_path, 'S')['resume']['open_loops']
    assert reopened['writer_ask']['original_request'] == original
    config.write_text(config.read_text().replace('original-owner', 'new-owner'))
    second = durable(tmp_path, tool, reopened, comment())
    # The record writer still needs the user's answer, even though delivery now has a receipt.
    assert second.returncode == 1, second.stdout + second.stderr
    delivered = json.loads((tmp_path / 'report.json').read_text())['items'][0]
    assert delivered['ask_status'] == 'filed'
    assert delivered['ask_receipt']['owner_agent'] == 'original-owner'
    assert requests(tmp_path, 'asks')[-1] == original['request']
    assert len(writes(tmp_path, 'asks')) == 1


def test_concurrent_retries_produce_one_ask_write(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    binding = store(tmp_path, 'lost', 'asks')
    script = tmp_path / 'asks.py'
    script.write_text(script.read_text().replace("found = next", "__import__('time').sleep(0.1)\n    found = next"))
    source = dict(item('Concurrent delivery'), text='Choose?', choices=['yes', 'no'])
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(record_write.execute, binding, 'asks', source, {}) for _ in range(2)]
        outcomes = [future.result() for future in futures]
    assert sorted(outcome['status'] for outcome in outcomes) == ['filed', 'uncertain']
    assert len(writes(tmp_path, 'asks')) == 1
    calls = requests(tmp_path, 'asks')
    assert [call['operation'] for call in calls] == ['lookup', 'write', 'lookup']
    assert calls[0] == calls[-1]


def test_new_owed_request_matches_consumer_identity_contract(tmp_path, monkeypatch):
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    binding = store(tmp_path, name='asks')
    script = tmp_path / 'asks.py'
    script.write_text(script.read_text().replace("data = json.loads", """produced = {key: r['item'].get(field) for key, field in
            [('session_id', 'session_id'), ('produced_at', 'produced_at'), ('text', 'context')]}
if produced != r['identity']:
    print(json.dumps({'status': 'failed', 'error': 'item does not carry request identity'})); sys.exit(1)
data = json.loads"""))
    source = owed_item('Canonical owed work', anchor={'ticket': TICKET}, default=None,
                       kind='session-ask', building_anyway=False)
    decision = dict(comment(owed=True), status='filed', destination=TICKET, files_ask=True)
    outcome = checklist.file_owed_ask(decision, 'tickets', source,
                                     {'working_directory': str(tmp_path)}, binding)
    assert outcome['status'] == 'filed', outcome
    proof = outcome['original_request']
    request = proof['request']
    assert request['identity']['text'] == request['item']['context'] == 'Owed work: Canonical owed work'
    assert request['item']['text'] == source['context']
    assert source['context'] == 'Canonical owed work'
    assert request['item']['default'] is None
    assert request['item']['kind'] == 'session-ask' and request['item']['building_anyway'] is False
    retry = checklist.file_owed_ask(decision, 'tickets', dict(source, original_request=proof),
                                   {'working_directory': 'changed'}, binding)
    assert retry['status'] == 'filed', retry
    assert requests(tmp_path, 'asks')[-1] == request
    assert len(writes(tmp_path, 'asks')) == 1


def test_mismatched_retained_identity_is_refused_before_lookup(tmp_path, monkeypatch):
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    binding = store(tmp_path, name='asks')
    source = dict(item('Legacy identity'), text='Legacy identity', choices=['done', 'drop'], owed=True)
    key = checklist.owed_ask_identity(record_write.identity(source))
    proof = {'binding': binding, 'request': record_write.lookup_request('asks', key, source, {})}
    result = record_write.execute(binding, 'asks', source, {'original_request': proof}, key=key)
    assert result['status'] == 'failed'
    assert 'original request' in result['error']
    assert result['original_request'] == proof
    assert requests(tmp_path, 'asks') == []


def test_unverified_carried_writer_is_not_executed(tmp_path, monkeypatch):
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    source = dict(item('Unverified source'), text='Choose?', choices=['yes', 'no'])
    untrusted = store(tmp_path, name='untrusted')
    proof = {'binding': untrusted,
             'request': record_write.lookup_request('asks', record_write.identity(source), source, {})}
    result = record_write.execute({'command': ['trusted-writer']}, 'asks', source,
                                 {'original_request': proof})
    assert result['status'] == 'failed'
    assert 'original request' in result['error']
    assert result['original_request'] == proof
    assert requests(tmp_path, 'untrusted') == []
