"""Sweep keeps locally proven ask authority across planning and reopened journals."""
import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

from test_owed_asks import OWNER, TICKET, comment, filing, owned_profile, owed_item, writes
from test_record_writes import requests
from test_sweep import command, decisions, read_run, sandbox, source
from test_sweep_results import complete
import checklist
import record_write


@pytest.fixture
def lost_reply(tmp_path, monkeypatch):
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))

    def start(tool, optional=None, binding='changed'):
        owned_profile(tmp_path, ask='lost')
        item = owed_item('Original retry', session='source', anchor={'ticket': TICKET},
                         recommendation='Keep this suggestion separate', extra={'nested': [None, 'value']},
                         **(optional or {}))
        first = filing(tmp_path, [item], [comment(owed=True)], operation='record', tool=tool)
        assert first.returncode == 1, first.stderr
        [kept] = json.loads(first.stdout)['resume']['open_loops']
        assert len(writes(tmp_path, 'asks')) == 1
        successor = tmp_path / 'sweep'
        successor.mkdir()
        box = sandbox.__wrapped__(successor)
        box[3].update(HANDOFF_LEDGER_DIR=str(tmp_path / 'ledger'), HIPPOCAMPUS_HARNESS=tool)
        config = json.loads(box[2].read_text())
        config['sweep']['mode'] = 'act'
        box[2].write_text(json.dumps(config))
        profile = successor / 'profile.json'
        profile.write_text(json.dumps({
            'name': 'fixture', 'owed_asks': True,
            'record_writes': {'tickets': {'command': 'false'}},
            **({'ask': {'command': 'replacement-writer', 'owner_agent': 'replacement-owner'}}
               if binding == 'changed' else {}),
        }))
        return box, profile, kept

    return start


def plan(box, profile, kept):
    src = source(box, loops=[kept])
    args = decisions(box, [dict(rule='R2', destination=TICKET, read_status='ok', owed=True)])
    output = command(box, 'run', '--scope', 'all', *args, '--user-profile', str(profile))
    return src, read_run(json.loads(output.stdout)['report'])


def finish(box, advanced, result, code=0):
    followup = advanced['work'][-1]
    path = box[0] / 'ask-result.json'
    path.write_text(json.dumps([dict(write_id=followup['write_id'], **result)]))
    output = command(box, 'complete', '--run-id', advanced['run_id'], '--results', str(path), code=code)
    return read_run(json.loads(output.stdout)['report']) if code == 0 else output


def original_lookup(box, followup):
    # The driving agent uses the shared executable ask protocol, outside the sweep engine.
    script = """import json, sys
sys.path.insert(0, sys.argv[1])
import record_write
row = json.load(sys.stdin)
result = record_write.execute({'command': 'must-not-run'}, 'asks', row['ask'], row)
print(json.dumps(result))
"""
    result = subprocess.run([sys.executable, '-B', '-c', script,
                             str(Path(__file__).resolve().parents[1] / 'scripts/lib')],
                            input=json.dumps(followup), text=True, capture_output=True,
                            cwd=box[0], env=box[3])
    assert result.returncode == 0, result.stderr
    saved = json.loads(result.stdout)
    assert saved['status'] == 'filed', saved
    return dict(status='already_written', receipt=saved['receipt'], destination=saved['destination'])


@pytest.mark.parametrize('tool', ['claude', 'codex'])
@pytest.mark.parametrize('binding', ['changed', 'removed'])
@pytest.mark.parametrize('optional', [{}, {'default': None, 'deadline': None}])
def test_lost_reply_sweep_reopens_original_request_once(tmp_path, lost_reply, tool, binding, optional):
    box, profile, kept = lost_reply(tool, optional, binding)
    proof = copy.deepcopy(kept['original_request'])
    src, planned = plan(box, profile, kept)
    assert planned['work'][0]['item']['original_request'] == proof
    advanced = complete(box, planned, ['already_written'])
    followup = advanced['work'][-1]
    assert followup['operation'] == 'ask' and followup['outcome'] == 'intent'
    assert followup['ask']['original_request'] == proof
    assert followup['ask']['owner_agent'] == OWNER
    assert followup['ask']['directory'] == proof['request']['item']['directory']
    assert proof['binding']['cwd'] == str(tmp_path)
    control = checklist.owed_ask_payload(kept, {'working_directory': str(box[0])},
                                         advanced['ask_binding'], TICKET)
    assert control['original_request'] == proof and control['owner_agent'] == OWNER
    assert ('default' in followup['ask']) == ('default' in optional)
    assert ('deadline' in followup['ask']) == ('deadline' in optional)
    assert 'recommendation' not in json.dumps(proof['request'])
    assert followup['ask']['extra'] == {'nested': [None, 'value']}

    # A replacement-owner acknowledgement must neither settle nor archive the source.
    rejected = finish(box, advanced, dict(status='already_written', destination='asks:replacement',
        receipt={'identity': followup['identity'], 'destination': 'asks:replacement',
                 'owner_agent': 'replacement-owner'}), code=1)
    assert 'owner_agent' in rejected.stderr and src.exists()
    assert len(writes(tmp_path, 'asks')) == 1
    done = finish(box, advanced, original_lookup(box, followup))
    assert done['work'][0]['ask_status'] == 'filed' and not src.exists()
    assert (box[1] / 'archive' / src.name).exists()
    assert done['work'][0]['item']['original_request'] == proof
    assert requests(tmp_path, 'asks')[-1] == proof['request']
    assert [call['operation'] for call in requests(tmp_path, 'asks')] == ['lookup', 'write', 'lookup']
    assert len(writes(tmp_path, 'asks')) == 1
    finish(box, done, original_lookup_result(done), code=1)
    report, = (box[0] / 'reports').glob(done['run_id'] + '.md')
    assert read_run(report) == done
    assert len(writes(tmp_path, 'asks')) == 1


def original_lookup_result(done):
    row = done['work'][-1]
    return dict(status='already_written', receipt=row['receipt'], destination=row['destination'])


@pytest.mark.parametrize('damage', ['unverified', 'changed-command', 'changed-cwd', 'null', 'missing'])
def test_sweep_does_not_deliver_unproven_original_requests(tmp_path, lost_reply, damage):
    box, profile, kept = lost_reply('codex')
    ledger = tmp_path / 'ledger/owed-asks.jsonl'
    if damage in ('unverified', 'missing'):
        lines = [json.loads(line) for line in ledger.read_text().splitlines()]
        lines = [line for line in lines if 'request_identity' not in line]
        if damage == 'missing':
            kept.pop('original_request')
            for line in lines:
                line.pop('request_pending', None)
        ledger.write_text(''.join(json.dumps(line) + '\n' for line in lines))
    elif damage == 'null':
        kept['original_request'] = None
    else:
        kept['original_request']['binding']['command' if damage == 'changed-command' else 'cwd'] = 'untrusted'
    src, planned = plan(box, profile, kept)
    done = complete(box, planned, ['already_written'])
    assert not any(row['operation'] == 'ask' and row['outcome'] == 'intent' for row in done['work'])
    assert src.exists() and done['phase'] == 'completed'
    assert 'original request' in done['work'][0]['error']
    assert len(writes(tmp_path, 'asks')) == 1


@pytest.mark.parametrize('damage', ['identity', 'destination'])
def test_sweep_original_receipt_must_match_saved_request(tmp_path, lost_reply, damage):
    box, profile, kept = lost_reply('codex')
    src, planned = plan(box, profile, kept)
    advanced = complete(box, planned, ['already_written'])
    followup = advanced['work'][-1]
    receipt = dict(identity=followup['identity'], destination='asks:0', owner_agent=OWNER)
    receipt[damage] = dict(receipt['identity'], session_id='other') if damage == 'identity' else 'asks:other'
    finish(box, advanced, dict(status='already_written', destination='asks:0', receipt=receipt), code=1)
    assert src.exists() and len(writes(tmp_path, 'asks')) == 1


def test_sweep_recovers_local_original_when_carried_copy_omits_it(tmp_path, lost_reply):
    box, profile, kept = lost_reply('codex')
    proof = kept.pop('original_request')
    src, planned = plan(box, profile, kept)
    advanced = complete(box, planned, ['already_written'])
    followup = advanced['work'][-1]
    assert followup['ask'].get('original_request') == proof
    assert followup['ask']['owner_agent'] == OWNER
    done = finish(box, advanced, original_lookup(box, followup))
    assert not src.exists() and done['work'][0]['ask_status'] == 'filed'
    assert len(writes(tmp_path, 'asks')) == 1


@pytest.mark.parametrize('tool', ['claude', 'codex'])
@pytest.mark.parametrize('moment', ['before', 'after'])
def test_original_ask_completion_interruption_keeps_proof_once(tmp_path, monkeypatch, lost_reply, tool, moment):
    from test_sweep_apply import in_process
    from test_sweep_commits import drive, interrupt, assert_recorded
    box, profile, kept = lost_reply(tool, {'default': None})
    proof = copy.deepcopy(kept['original_request'])
    src, planned = plan(box, profile, kept)
    advanced = complete(box, planned, ['already_written'])
    result = original_lookup(box, advanced['work'][-1])
    engine = in_process(box, monkeypatch)
    effected, armed = interrupt(engine, monkeypatch, engine.checklist, '_add_owed_asks_line', moment,
                                lambda item, **facts: facts.get('asked') is True)
    report, = (box[0] / 'reports').glob(advanced['run_id'] + '.md')
    done = drive(engine, box, {'report': str(report)},
                 lambda work: dict(write_id=work['write_id'], **result))
    assert effected and not armed
    assert_recorded(done)
    assert done['work'][0]['item']['original_request'] == proof
    assert done['work'][-1]['ask']['original_request'] == proof
    assert not src.exists() and done['work'][0]['ask_status'] == 'filed'
    lines = engine.checklist._owed_asks_lines(kept)[2]
    assert sum(line.get('asked') is True for line in lines) == 1
    assert len(writes(tmp_path, 'asks')) == 1
    assert requests(tmp_path, 'asks')[-1] == proof['request']


@pytest.mark.parametrize('operation', ['comment', 'ask', 'native_step'])
def test_sibling_intent_constructors_keep_recovery_proof(tmp_path, monkeypatch, lost_reply, operation):
    from test_sweep_apply import in_process
    box, profile, kept = lost_reply('codex')
    engine = in_process(box, monkeypatch)
    proof = kept['original_request']
    ask = checklist.owed_ask_payload(kept, {}, None, TICKET)
    report = dict(run_id='fixture', work=[], ask_binding=checklist.ask_binding(json.loads(profile.read_text())))
    row = dict(identity=proof['request']['identity'], item=kept, ask=ask,
               binding='lessons' if operation == 'native_step' else 'tickets')
    engine.add_intent(report, row, str(box[0]), operation)
    assert row['outcome'] == 'intent'
    assert row['item']['original_request'] == proof and row['ask']['original_request'] == proof
    assert row['ask']['owner_agent'] == OWNER
    payload = record_write.lookup_request('asks', row['identity'], row['ask'], row)
    assert 'original_request' not in json.dumps(payload)
    assert len(writes(tmp_path, 'asks')) == 1


@pytest.mark.parametrize('tool', ['claude', 'codex'])
def test_copies_share_the_ask_of_the_copy_that_carries_its_proof(tmp_path, monkeypatch, tool):
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    successor = tmp_path / 'sweep'
    successor.mkdir()
    box = sandbox.__wrapped__(successor)
    box[3].update(HANDOFF_LEDGER_DIR=str(tmp_path / 'ledger'), HIPPOCAMPUS_HARNESS=tool)
    config = json.loads(box[2].read_text())
    config['sweep']['mode'] = 'act'
    box[2].write_text(json.dumps(config))
    profile = successor / 'profile.json'
    profile.write_text(json.dumps({'name': 'fixture', 'ask': {'command': 'replacement-writer',
                                                              'owner_agent': 'replacement-owner'}}))
    item = owed_item('Original retry', session='source')
    proof = record_write.prepare_ask_request({'command': 'original-writer', 'owner_agent': OWNER},
                                             {**item, 'text': item['context'], 'choices': ['keep', 'drop'],
                                              'owner_agent': OWNER}, {})
    paths = [source(box, 'source', loops=[item]),
             source(box, 'successor', loops=[{**item, 'original_request': proof}])]
    args = decisions(box, [dict(rule='R3', destination='ask', choices=['keep', 'drop'], reason='Needs a choice')])
    output = command(box, 'run', '--scope', 'all', *args, '--user-profile', str(profile))
    planned = read_run(json.loads(output.stdout)['report'])
    [work] = planned['work']
    assert work['ask']['original_request'] == proof
    rejected = finish(box, planned, dict(status='written', destination='asks:replacement',
        receipt={'identity': work['identity'], 'destination': 'asks:replacement',
                 'owner_agent': 'replacement-owner'}), code=1)
    assert 'owner_agent' in rejected.stderr and all(path.exists() for path in paths)
    finish(box, planned, dict(status='written', destination='asks:1',
        receipt={'identity': work['identity'], 'destination': 'asks:1', 'owner_agent': OWNER}))
    assert not any(path.exists() for path in paths)
