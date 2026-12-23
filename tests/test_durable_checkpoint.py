"""Durable checkpoints file fixture items without wrapping either provider."""
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from test_record_writes import store, item

ROOT = Path(__file__).resolve().parents[1]


NONE_FOUND = {'found': 0, 'reason': 'No user decision in this fixture'}
# A keep row's due date, inside the seven days.
DUE = (datetime.now(timezone.utc) + timedelta(days=3)).date().isoformat()


def bare(items):
    """The items without the keep record and delivered ask a durable pass adds."""
    return [{key: value for key, value in item.items() if key not in ('keep_record', 'delivered_ask')}
            for item in items]


def invoke(tmp_path, provider, mode='ok', durable=True, items=None, rows=None, profile=None, extra=(), loops=(),
           capture=NONE_FOUND):
    binding = store(tmp_path, mode)
    script = tmp_path / 'store.py'
    script.write_text(script.read_text().replace("data.append(receipt);", "receipt['owner_agent'] = r['item'].get('owner_agent'); data.append(receipt);"))
    profile = profile(binding) if profile else {'name': 'fixture', 'record_writes': {'tickets': binding}}
    (tmp_path / 'profile.json').write_text(json.dumps(profile))
    (tmp_path / 'rows.json').write_text(json.dumps(rows if rows is not None else [{'index': 0, 'rule': 'R2',
        'status': 'pending', 'read_status': 'ok'}]))
    payload = {'resume': {'headline': 'Continue fixture work', 'next_action': 'Continue fixture work',
        'why': 'Fixture continuation', 'session_summary': 'Investigated fixture work and retained the result.', 'open_loops': list(loops)},
        'session_items': items if items is not None else [{**item(), 'session_id': 'fixture', 'disposition': 'File in fixture record'}], 'spawned_processes': [], 'suggested_skills': []}
    if capture is not None:
        payload['decision_capture'] = capture
    command = [sys.executable, str(ROOT / 'scripts/lib/handoff.py'), 'checkpoint',
        '--cwd', str(tmp_path), '--session-id', 'fixture']
    if durable:
        command += ['--durable', '--user-profile', str(tmp_path / 'profile.json'),
            '--filing', str(tmp_path / 'rows.json'), '--report', str(tmp_path / 'report.json')]
    command += list(extra)
    return subprocess.run(command, input=json.dumps(payload), text=True, capture_output=True,
        env={**os.environ, 'HOME': str(tmp_path / 'home'), 'XDG_CONFIG_HOME': str(tmp_path / 'config'),
            'CLAUDE_CODE_ENTRYPOINT': 'cli', 'HANDOFF_ENTRYPOINT': 'cli',
            'HANDOFF_PATH': str(tmp_path / 'handoff.json'), 'HANDOFF_LEDGER_DIR': str(tmp_path / 'ledger'),
            'HANDOFF_STATE_DIR': str(tmp_path / 'state'), 'HIPPOCAMPUS_HARNESS': provider, 'CODEX_THREAD_ID': 'fixture' if provider == 'codex' else ''})


@pytest.mark.parametrize('provider', ['claude', 'codex'])
@pytest.mark.parametrize('destination', [None, 'tickets:chosen'])
def test_durable_files_receipt_and_keeps_continuation(tmp_path, provider, destination):
    source = {**item(anchor={'ticket': 'example/project#7'}), 'session_id': 'fixture',
              'disposition': 'File in fixture record'}
    row = dict(index=0, rule='R2', status='pending', read_status='ok')
    if destination:
        row['destination'] = destination
    result = invoke(tmp_path, provider, items=[source], rows=[row])
    assert result.returncode == 0, result.stderr
    data = json.loads((tmp_path / 'handoff.json').read_text())
    assert data['resume']['open_loops'] == []
    assert data['resume']['next_action'] == 'Continue fixture work'
    assert data['trigger'] == 'checkpoint'
    report = json.loads((tmp_path / 'report.json').read_text())
    assert report['filed'][0]['receipt']['destination'] == 'tickets:0'
    assert report['unfiled'] == []
    assert report['filed'][0]['receipt']['identity'] == {
        'session_id': source['session_id'], 'produced_at': source['produced_at'], 'text': source['context']}
    assert invoke(tmp_path, provider, items=[source], rows=[row]).returncode == 0
    assert len(json.loads((tmp_path / 'store.json').read_text())) == 1


def test_failed_filing_stays_carried_and_reported(tmp_path):
    result = invoke(tmp_path, 'codex', 'failed')
    assert result.returncode == 1
    assert json.loads((tmp_path / 'handoff.json').read_text())['resume']['open_loops']
    assert json.loads((tmp_path / 'report.json').read_text())['unfiled']


@pytest.mark.parametrize('provider', ['claude', 'codex'])
@pytest.mark.parametrize('anchor', ['example/project#7', [], 7, False])
@pytest.mark.parametrize('destination', [None, 'tickets:chosen'])
def test_malformed_ticket_anchor_is_carried_without_binding_calls(tmp_path, provider, anchor, destination):
    from test_record_writes import requests
    source = {**item(anchor=anchor), 'session_id': 'fixture', 'disposition': 'File later'}
    row = dict(index=0, rule='R2', status='pending', read_status='ok', reason='Retain for later')
    if destination:
        row['destination'] = destination
    result = invoke(tmp_path, provider, items=[source], rows=[row])
    assert result.returncode == 1, result.stdout + result.stderr
    report = json.loads((tmp_path / 'report.json').read_text())
    assert report['items'][0]['status'] == 'failed'
    assert 'anchor must be an object' in report['items'][0]['error']
    assert 'Traceback' not in result.stdout + result.stderr + json.dumps(report)
    assert requests(tmp_path) == []
    assert report['unfiled'] == [source]
    assert json.loads((tmp_path / 'handoff.json').read_text())['resume']['open_loops'] == [source]


@pytest.mark.parametrize('provider', ['claude', 'codex'])
def test_keep_rows_retain_untyped_inherited_items_without_identity_or_valid_anchor(tmp_path, provider):
    from test_record_writes import requests
    sources = [{'context': 'Inherited without identity', 'disposition': 'File later'},
               {'context': 'Inherited with string anchor', 'anchor': 'example/project#7',
                'disposition': 'File later'}]
    rows = [dict(index=n, status='pending', reason='Retain unchanged', due=DUE) for n in range(len(sources))]
    result = invoke(tmp_path, provider, items=[], loops=sources, rows=rows)
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads((tmp_path / 'report.json').read_text())
    assert requests(tmp_path) == []
    assert report['filed'] == []
    assert all('receipt' not in row for row in report['items'])
    assert bare(report['unfiled']) == sources
    assert bare(json.loads((tmp_path / 'handoff.json').read_text())['resume']['open_loops']) == sources


def test_an_unknown_producer_is_reported_as_the_caller(tmp_path):
    stray = {**item(), 'session_id': 'some-dir', 'disposition': 'File in fixture record'}
    result = invoke(tmp_path, 'codex', 'failed', items=[stray])
    assert result.returncode == 1
    assert "'some-dir' names no session" in result.stdout
    report = json.loads((tmp_path / 'report.json').read_text())
    assert [row['session_id'] for row in report['unfiled']] == ['fixture']


def test_ordinary_checkpoint_does_not_file(tmp_path):
    assert invoke(tmp_path, 'claude', durable=False).returncode == 0
    assert not (tmp_path / 'store.json').exists()
    assert json.loads((tmp_path / 'handoff.json').read_text())['resume']['open_loops']


def test_schedule_request_needs_no_catchup_report(tmp_path):
    import durable_checkpoint
    request = durable_checkpoint.schedule_request('fixture', str(tmp_path))
    assert request['operation'] == 'ensure_job' and request['job_key'] == 'FILE-4H:fixture'
    assert request['interval_seconds'] == 14400
    assert request['target_session'] == 'fixture'
    assert request['checkpoint_option'] == 'durable'
    assert 'catchup_reports' not in request


@pytest.mark.parametrize('session', [None, '', ' ', 12])
def test_schedule_refuses_a_missing_session(session):
    import durable_checkpoint
    with pytest.raises(ValueError):
        durable_checkpoint.schedule_request(session, '/fixture')


@pytest.mark.parametrize('provider', ['claude', 'codex'])
def test_all_carried_types_use_approval_routes_and_actual_receipts(tmp_path, provider):
    items = [{**item(kind), 'type': kind, 'session_id': 'fixture',
              'disposition': 'File through fixture approval route', 'choices': ['approve', 'defer']}
             for kind in ('decision', 'commitment', 'lesson', 'knowledge')]
    items[0].update(entry='record', author='Fixture user', author_role='user', location='fixture conversation',
                    decision_record={'title': 'Fixture decision', 'scope': {'area': 'fixture'},
                                     'text': 'Full proposal', 'options': [], 'why': 'Fixture reason'})
    def profile(binding):
        import shlex
        return {'name': 'fixture', 'ask': {'command': shlex.join(binding['command']), 'owner_agent': 'fixture-owner'}}
    rows = [{'index': i, 'rule': 'R3', 'status': 'pending', 'ask_delivery': 'requested',
             'choices': ['approve', 'defer']} for i in range(4)]
    result = invoke(tmp_path, provider, items=items, rows=rows, profile=profile)
    # Approval asks are saved, but knowledge and lessons remain until their
    # normal native steps acknowledge actual capture/application.
    assert result.returncode == 0, result.stderr
    report = json.loads((tmp_path / 'report.json').read_text())
    assert report['errors'] == []
    assert len(report['filed']) == 2
    assert [i['type'] for i in report['unfiled']] == ['lesson', 'knowledge']
    assert all(r['receipt']['owner_agent'] == 'fixture-owner' for r in report['items'])
    assert len(json.loads((tmp_path / 'store.json').read_text())) == 4
    assert invoke(tmp_path, provider, items=items, rows=rows, profile=profile).returncode == 0
    assert len(json.loads((tmp_path / 'store.json').read_text())) == 4


def test_scheduled_adapter_records_report_and_failure_is_explicit(tmp_path):
    script = tmp_path / 'scheduled.py'
    script.write_text("import json,sys; from pathlib import Path; r=json.load(sys.stdin); "
                      "Path(__file__).with_suffix('.json').write_text(json.dumps(r)); "
                      "print(json.dumps({'status':'saved','receipt':{'destination':'Scheduled:fixture'}}))")
    result = invoke(tmp_path, 'codex', extra=['--scheduled-report', f'{sys.executable} {script}'])
    assert result.returncode == 0, result.stderr
    saved = json.loads(script.with_suffix('.json').read_text())
    assert len(saved['report']['filed']) == 1
    assert saved['report']['unfiled'] == []
    assert json.loads((tmp_path / 'report.json').read_text())['scheduled_receipt']['destination'] == 'Scheduled:fixture'
    script.write_text("print('{}')")
    assert invoke(tmp_path, 'codex', extra=['--scheduled-report', f'{sys.executable} {script}']).returncode == 1
    assert 'Scheduled report' in str(json.loads((tmp_path / 'report.json').read_text())['errors'])


@pytest.mark.parametrize('provider', ['claude', 'codex'])
def test_unsuccessful_row_is_reported_to_stderr_and_published(tmp_path, provider):
    script = tmp_path / 'scheduled.py'
    script.write_text("import json,sys; from pathlib import Path; r=json.load(sys.stdin); "
                      "Path(__file__).with_suffix('.json').write_text(json.dumps(r)); "
                      "print(json.dumps({'status':'saved','receipt':{'destination':'Scheduled:fixture'}}))")
    source = {**item('Deferred fixture item'), 'session_id': 'fixture', 'disposition': 'Wait'}
    row = dict(index=0, rule='R5', status='failed', read_status='ok', reason='Deferred',
               priority='p2', priority_reason='Fixture priority')
    result = invoke(tmp_path, provider, items=[source], rows=[row],
                    extra=['--scheduled-report', f'{sys.executable} {script}'])
    assert result.returncode == 1
    report = json.loads((tmp_path / 'report.json').read_text())
    published = json.loads(script.with_suffix('.json').read_text())['report']
    error = next(e for e in report['errors'] if e.startswith('unsuccessful filing rows:'))
    assert error == 'unsuccessful filing rows: 1\n- Deferred fixture item: failed'
    assert error in result.stderr and error in published['errors']


def test_invalid_checkpoint_still_has_a_failed_pass_report(tmp_path):
    invalid = {**item(), 'type': 'decision', 'disposition': 'Await approval'}
    result = invoke(tmp_path, 'codex', items=[invalid])
    assert result.returncode != 0
    report = json.loads((tmp_path / 'report.json').read_text())
    assert report['errors']
    assert report['unfiled']


def test_approved_user_decision_files_through_the_decisions_kind(tmp_path):
    decision = {**item('Approved fixture proposal'), 'type': 'decision', 'session_id': 'fixture',
        'disposition': 'File approved decision record', 'entry': 'record', 'author': 'Fixture user', 'author_role': 'user',
        'location': 'fixture conversation',
        'decision_record': {'title': 'Fixture decision', 'scope': {'area': 'fixture'}, 'text': 'Full proposal',
                            'options': [], 'why': 'Fixture reason'}}
    def profile(binding):
        return {'name': 'fixture', 'record_writes': {'decisions': binding}}
    rows = [{'index': 0, 'rule': 'R7', 'status': 'pending', 'answer': 'approve',
             'approval_source': 'Fixture user response'}]
    result = invoke(tmp_path, 'codex', items=[decision], rows=rows, profile=profile)
    assert result.returncode == 0, result.stderr
    receipt = json.loads((tmp_path / 'report.json').read_text())['filed'][0]['receipt']
    assert receipt['destination'].startswith('decisions:')
    assert receipt['identity']['text'] == decision['context']
    assert json.loads((tmp_path / 'handoff.json').read_text())['resume']['open_loops'] == []


def test_unplaceable_scope_asks_the_user_through_the_ask_writer(tmp_path):
    import shlex
    from test_record_writes import requests
    decision = {**item('Approved fixture proposal'), 'type': 'decision', 'session_id': 'fixture',
        'disposition': 'File approved decision record', 'entry': 'record', 'author': 'Fixture user',
        'author_role': 'user', 'location': 'fixture conversation',
        'decision_record': {'title': 'Fixture decision', 'scope': {'area': 'unplaced'}, 'text': 'Full proposal',
                            'options': [], 'why': 'Fixture reason'}}
    def profile(binding):
        asks = store(tmp_path, 'ok', 'asks')
        script = tmp_path / 'asks.py'
        script.write_text(script.read_text().replace(
            "data.append(receipt);", "receipt['owner_agent'] = r['item'].get('owner_agent'); data.append(receipt);"))
        return {'name': 'fixture', 'record_writes': {'decisions': binding},
                'ask': {'command': shlex.join(asks['command']), 'owner_agent': 'fixture-owner'}}
    rows = [{'index': 0, 'rule': 'R7', 'status': 'pending', 'answer': 'approve',
             'approval_source': 'Fixture user response'}]
    result = invoke(tmp_path, 'codex', mode='ask', items=[decision], rows=rows, profile=profile)
    assert result.returncode == 1
    report = json.loads((tmp_path / 'report.json').read_text())
    [entry] = report['items']
    assert entry['status'] == 'pending' and entry['ask_status'] == 'filed'
    assert entry['ask_receipt']['owner_agent'] == 'fixture-owner'
    assert 'unsuccessful filing rows: 1' in report['errors'][0]
    assert [r['operation'] for r in requests(tmp_path, 'asks')] == ['lookup', 'write']


def test_explicit_schedule_uses_only_configured_fixture_adapter(tmp_path):
    adapter = tmp_path / 'scheduler.py'
    adapter.write_text("import json,sys; from pathlib import Path; r=json.load(sys.stdin); "
        "Path(__file__).with_suffix('.json').write_text(json.dumps(r)); "
        "print(json.dumps({'status':'saved','receipt':{'job_key':r['job_key'],'destination':'Scheduled:fixture'}}))")
    command = [sys.executable, str(ROOT / 'scripts/lib/durable_checkpoint.py'),
        '--session-id', 'fixture', '--cwd', str(tmp_path), '--adapter', f'{sys.executable} {adapter}']
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    request = json.loads(adapter.with_suffix('.json').read_text())
    assert request['target_session'] == 'fixture'
    assert request['interval_seconds'] == 14400
    assert json.loads(result.stdout)['receipt']['job_key'] == 'FILE-4H:fixture'


@pytest.mark.parametrize('removed', ['--required-node', '--catchup-report'])
def test_removed_readiness_options_are_refused_before_scheduler(tmp_path, removed):
    adapter = tmp_path / 'scheduler.py'
    adapter.write_text("from pathlib import Path; Path(__file__).with_suffix('.called').touch()")
    result = subprocess.run([sys.executable, str(ROOT / 'scripts/lib/durable_checkpoint.py'),
        '--session-id', 'fixture', '--cwd', str(tmp_path), removed, 'fixture',
        '--adapter', f'{sys.executable} {adapter}'], capture_output=True, text=True)
    assert result.returncode != 0
    assert not adapter.with_suffix('.called').exists()


def owned_ask_profile(binding):
    import shlex
    return {'name': 'fixture', 'ask': {'command': shlex.join(binding['command']),
                                     'owner_agent': 'fixture-owner'}}


@pytest.mark.parametrize('provider', ['claude', 'codex'])
@pytest.mark.parametrize('status', ['pending', 'dropped', 'failed', 'uncertain', 'read failed'])
@pytest.mark.parametrize('requested', [False, True])
def test_deferred_ask_judgment_is_not_delivery_authority(tmp_path, provider, status, requested):
    source = {**item('Deferred promise'), 'type': 'commitment', 'session_id': 'fixture',
              'disposition': 'Await a later decision', 'choices': ['approve', 'defer']}
    row = {'index': 0, 'rule': 'R3', 'status': status, 'reason': 'Deferred', 'error': 'Not ready'}
    if requested:
        row['ask_delivery'] = 'requested'
    result = invoke(tmp_path, provider, items=[source], rows=[row], profile=owned_ask_profile)
    if status == 'pending' and requested:
        assert result.returncode == 0, result.stderr
        assert json.loads((tmp_path / 'report.json').read_text())['filed'][0]['receipt']
        assert json.loads((tmp_path / 'handoff.json').read_text())['resume']['open_loops'] == []
    else:
        assert result.returncode == 1, result.stderr
        assert not (tmp_path / 'store.json').exists()
        report = json.loads((tmp_path / 'report.json').read_text())
        assert report['filed'] == [] and report['unfiled'] == [source]
        assert report['items'][0]['status'] == status
        assert invoke(tmp_path, provider, durable=False, items=[]).returncode == 0
        assert json.loads((tmp_path / 'handoff.json').read_text())['resume']['open_loops'] == [source]


@pytest.mark.parametrize('failure', ['exception', 'no-file', 'keep-warm', 'lint-no-resume', 'lint-no-loops', 'profile-error', 'filing-error'])
@pytest.mark.parametrize('adapter_failure', [False, True])
def test_checkpoint_failures_publish_report_without_using_stale_handoff(tmp_path, monkeypatch, failure, adapter_failure):
    import handoff
    import durable_checkpoint
    from types import SimpleNamespace
    profile = tmp_path / 'profile.json'
    profile.write_text(json.dumps({'name': 'fixture'}))
    rows = tmp_path / 'rows.json'
    rows.write_text('[]')
    if failure == 'profile-error':
        profile.write_text('{')
    if failure == 'filing-error':
        rows.write_text('{')
    path = tmp_path / 'handoff.json'
    source = {**item('Still pending'), 'disposition': 'File later'}
    retained = {**item('Earlier pending'), 'disposition': 'File later'}
    supplied = {'resume': {'next_action': 'Continue fixture work'}, 'session_items': [source],
                'decision_capture': NONE_FOUND}
    monkeypatch.setattr(handoff, 'retained_session_items', lambda *_: [retained])
    monkeypatch.setattr(handoff, 'resolve_path', lambda *_: str(path))
    original = b'{"resume":{"open_loops":[],"next_action":"stale continuation"}}'
    if failure == 'keep-warm':
        path.write_bytes(original)
    def checkpoint(*_, **__):
        if failure == 'exception':
            raise OSError('fixture checkpoint refused')
        if failure.startswith('lint'):
            path.write_text(json.dumps({} if failure == 'lint-no-resume' else {'resume': {}}))
            return handoff.CheckpointResult(str(path), 1, '', ['fixture lint failure'])
        return handoff.CheckpointResult('' if failure == 'keep-warm' else str(path), 0,
                                        'No handoff written' if failure == 'keep-warm' else '', [])
    monkeypatch.setattr(handoff, 'checkpoint', checkpoint)
    script = tmp_path / 'reporter.py'
    script.write_text("import json,sys; from pathlib import Path; r=json.load(sys.stdin); "
        "Path(__file__).with_suffix('.json').write_text(json.dumps(r)); print(" +
        ("'{}'" if adapter_failure else "json.dumps({'status':'saved','receipt':{'destination':'Scheduled:fixture'}})") + ")")
    args = SimpleNamespace(user_profile=str(profile), repository_profile=[], filing=str(rows),
        report=str(tmp_path / 'report.json'), session_id='fixture', cwd=str(tmp_path),
        trigger='checkpoint', scheduled_report=f'{sys.executable} {script}')
    result = durable_checkpoint.run(handoff, supplied, args)
    assert result.exit_code == 1
    report = json.loads(Path(args.report).read_text())
    assert report['filed'] == [] and report['unfiled'] == [source, retained]
    assert report['next_action'] == 'Continue fixture work'
    assert report['errors'] and report['already_settled'] == []
    published = json.loads(script.with_suffix('.json').read_text())['report']
    assert published['unfiled'] == [source, retained] and published['errors']
    if adapter_failure:
        assert 'Scheduled report' in str(report['errors'])
    if failure == 'keep-warm':
        assert path.read_bytes() == original
    assert handoff.retained_session_items('fixture') == [retained]


@pytest.mark.parametrize('problem', ['no-owner', 'wrong-owner', 'no-choices', 'uncertain'])
def test_requested_ask_guards_retain_source_and_actual_outcome(tmp_path, problem):
    source = {**item('Guarded promise'), 'type': 'commitment', 'session_id': 'fixture',
              'disposition': 'Await receipt', 'choices': ['approve', 'defer']}
    row = {'index': 0, 'rule': 'R3', 'status': 'pending', 'ask_delivery': 'requested'}
    def profile(binding):
        result = owned_ask_profile(binding)
        if problem == 'no-owner':
            result['ask'].pop('owner_agent')
        if problem == 'wrong-owner':
            script = tmp_path / 'store.py'
            script.write_text(script.read_text().replace("r['item'].get('owner_agent')", "'different-owner'"))
        return result
    if problem == 'no-choices':
        source.pop('choices')
    result = invoke(tmp_path, 'codex', mode='lost' if problem == 'uncertain' else 'ok',
                    items=[source], rows=[row], profile=profile)
    assert result.returncode == 1
    report = json.loads((tmp_path / 'report.json').read_text())
    assert report['filed'] == [] and report['unfiled'] == [source]
    assert json.loads((tmp_path / 'handoff.json').read_text())['resume']['open_loops'] == [source]
    if problem in ('no-owner', 'no-choices'):
        assert not (tmp_path / 'store.json').exists()
    if problem == 'uncertain':
        assert report['items'][0]['status'] == 'uncertain'
        assert invoke(tmp_path, 'codex', items=[source], rows=[row], profile=profile).returncode == 0
        assert len(json.loads((tmp_path / 'store.json').read_text())) == 1


def test_claimed_filed_ask_requires_matching_identity_receipt(tmp_path):
    source = {**item('Unacknowledged promise'), 'type': 'commitment', 'session_id': 'fixture',
              'disposition': 'Await receipt', 'choices': ['approve', 'defer']}
    row = {'index': 0, 'rule': 'R3', 'status': 'filed', 'destination': 'asks:wrong',
           'receipt': {'owner_agent': 'fixture-owner', 'destination': 'asks:wrong',
                       'identity': {'session_id': 'another', 'produced_at': source['produced_at'],
                                    'text': source['context']}}}
    result = invoke(tmp_path, 'codex', items=[source], rows=[row], profile=owned_ask_profile)
    assert result.returncode == 1
    assert json.loads((tmp_path / 'report.json').read_text())['unfiled'] == [source]
    assert not (tmp_path / 'store.json').exists()


@pytest.mark.parametrize('provider', ['claude', 'codex'])
@pytest.mark.parametrize('kind', ['tickets', 'projects', 'documents', 'scheduled_jobs'])
@pytest.mark.parametrize('status', ['dropped', 'failed', 'uncertain', 'read failed', 'pending', 'filed'])
@pytest.mark.parametrize('read_status', ['ok', 'failed'])
def test_record_judgment_controls_effects_and_retention(tmp_path, provider, kind, status, read_status):
    source = {**item('Record judgment', record_kind=kind), 'session_id': 'fixture',
              'disposition': 'Retain until filing is authorized'}
    row = dict(index=0, rule='R2', status=status, read_status=read_status,
               reason='Deferred judgment', destination='planned')
    profile = lambda binding: {'name': 'fixture', 'record_writes': {kind: binding}}
    result = invoke(tmp_path, provider, items=[source], rows=[row], profile=profile)
    permitted = status in ('pending', 'filed') and read_status == 'ok'
    assert result.returncode == (0 if permitted else 1), result.stderr
    report = json.loads((tmp_path / 'report.json').read_text())
    assert report['next_action'] == 'Continue fixture work'
    if permitted:
        assert report['filed'][0]['receipt']['identity']['text'] == source['context']
        assert report['unfiled'] == []
        assert invoke(tmp_path, provider, items=[source], rows=[row], profile=profile).returncode == 0
        assert len(json.loads((tmp_path / 'store.json').read_text())) == 1
    else:
        assert not (tmp_path / 'store.json').exists()
        assert report['filed'] == [] and report['unfiled'] == [source]
        assert invoke(tmp_path, provider, durable=False, items=[]).returncode == 0
        assert json.loads((tmp_path / 'handoff.json').read_text())['resume']['open_loops'] == [source]


@pytest.mark.parametrize('provider', ['claude', 'codex'])
@pytest.mark.parametrize('authority', ['configured', 'carried', 'absent'])
@pytest.mark.parametrize('receipt_owner', ['fixture-owner', 'unrelated', None])
def test_existing_ask_receipt_requires_authoritative_owner(tmp_path, provider, authority, receipt_owner):
    import record_write
    source = {**item('Saved promise'), 'type': 'commitment', 'session_id': 'fixture',
              'disposition': 'Await receipt', 'choices': ['approve', 'defer']}
    if authority == 'carried':
        source['owner_agent'] = 'fixture-owner'
    # Obtain the receipt from the actual fixture store, including ownerless saves.
    binding = store(tmp_path)
    script = tmp_path / 'store.py'
    script.write_text(script.read_text().replace('data.append(receipt);',
        f"receipt['owner_agent'] = {receipt_owner!r}; data.append(receipt);"))
    saved = record_write.execute(binding, 'asks', source, {'status': 'pending'})
    receipt = saved['receipt']
    row = dict(index=0, rule='R3', status='filed', receipt=receipt, destination=receipt['destination'])
    def profile(binding):
        result = owned_ask_profile(binding)
        if authority != 'configured':
            result['ask'].pop('owner_agent')
        return result
    result = invoke(tmp_path, provider, items=[source], rows=[row], profile=profile)
    permitted = authority != 'absent' and receipt_owner == 'fixture-owner'
    assert result.returncode == (0 if permitted else 1), result.stderr
    report = json.loads((tmp_path / 'report.json').read_text())
    assert report['unfiled'] == ([] if permitted else [source])
    assert len(json.loads((tmp_path / 'store.json').read_text())) == 1
    assert invoke(tmp_path, provider, durable=False, items=[]).returncode == 0
    assert json.loads((tmp_path / 'handoff.json').read_text())['resume']['open_loops'] == ([] if permitted else [source])


@pytest.mark.parametrize('provider', ['claude', 'codex'])
def test_requested_ask_uses_carried_owner(tmp_path, provider):
    source = {**item('Owned promise'), 'type': 'commitment', 'session_id': 'fixture',
              'owner_agent': 'fixture-owner', 'disposition': 'Deliver promise', 'choices': ['approve', 'defer']}
    def profile(binding):
        result = owned_ask_profile(binding)
        result['ask'].pop('owner_agent')
        return result
    row = dict(index=0, rule='R3', status='pending', ask_delivery='requested')
    result = invoke(tmp_path, provider, items=[source], rows=[row], profile=profile)
    assert result.returncode == 0, result.stderr
    report = json.loads((tmp_path / 'report.json').read_text())
    assert report['filed'][0]['receipt']['owner_agent'] == 'fixture-owner'
    assert report['unfiled'] == []


@pytest.mark.parametrize('provider', ['claude', 'codex'])
def test_an_empty_filing_set_with_carried_items_is_refused(tmp_path, provider):
    sources = [{**item(f'Restored item {n}'), 'session_id': 'fixture', 'disposition': 'File later'} for n in range(3)]
    result = invoke(tmp_path, provider, items=sources, rows=[])
    assert result.returncode == 1
    assert not (tmp_path / 'store.json').exists()
    report = json.loads((tmp_path / 'report.json').read_text())
    assert report['filed'] == [] and report['unfiled'] == sources
    assert any('no filing rows for 3 carried items' in error for error in report['errors'])
    assert invoke(tmp_path, provider, durable=False, items=[]).returncode == 0
    assert json.loads((tmp_path / 'handoff.json').read_text())['resume']['open_loops'] == sources


@pytest.mark.parametrize('provider', ['claude', 'codex'])
def test_an_empty_filing_set_with_nothing_carried_succeeds(tmp_path, provider):
    result = invoke(tmp_path, provider, items=[], rows=[])
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads((tmp_path / 'report.json').read_text())['errors'] == []


@pytest.mark.parametrize('provider', ['claude', 'codex'])
def test_keep_rows_for_every_item_succeed_and_stay_carried(tmp_path, provider):
    sources = [{**item(f'Kept item {n}'), 'session_id': 'fixture', 'disposition': 'File later'} for n in range(3)]
    rows = [{'index': n, 'status': 'pending', 'reason': 'Waiting on the user', 'due': DUE} for n in range(3)]
    result = invoke(tmp_path, provider, items=sources, rows=rows)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (tmp_path / 'store.json').exists()
    report = json.loads((tmp_path / 'report.json').read_text())
    assert report['errors'] == [] and bare(report['unfiled']) == sources
    assert [k['text'] for k in report['kept']] == [s['context'] for s in sources]
    assert 'carried_without_row' not in report
    assert bare(json.loads((tmp_path / 'handoff.json').read_text())['resume']['open_loops']) == sources


@pytest.mark.parametrize('rows', [
    pytest.param([{'index': 0, 'status': 'pending', 'due': DUE}], id='no-reason'),
    pytest.param([{'index': 5, 'status': 'pending', 'reason': 'Later', 'due': DUE}], id='out-of-range'),
    pytest.param([{'index': 0, 'status': 'pending', 'reason': 'Later', 'due': DUE},
                  {'index': 0, 'rule': 'R2', 'status': 'pending', 'read_status': 'ok'}], id='shares-an-index')])
def test_an_invalid_keep_row_refuses_the_set(tmp_path, rows):
    source = {**item('Kept item'), 'session_id': 'fixture', 'disposition': 'File later'}
    assert invoke(tmp_path, 'codex', items=[source], rows=rows).returncode == 1
    assert not (tmp_path / 'store.json').exists()
    assert 'filing set refused' in str(json.loads((tmp_path / 'report.json').read_text())['errors'])


@pytest.mark.parametrize('provider', ['claude', 'codex'])
@pytest.mark.parametrize('rule', ['R5', 'R7'])
@pytest.mark.parametrize('status', ['dropped', 'failed', 'uncertain'])
def test_deferred_new_ticket_and_approved_decision_do_not_write(tmp_path, provider, rule, status):
    source = {**item('Deferred approved work'), 'session_id': 'fixture', 'disposition': 'Wait'}
    row = dict(index=0, rule=rule, status=status, read_status='ok', reason='Deferred',
               priority='p2', priority_reason='Fixture priority', answer='approve', approval_source='User reply')
    if rule == 'R7':
        source.update(type='decision', entry='record', author='Fixture user', author_role='user', location='Fixture chat',
                      decision_record=dict(title='Approved', scope={'area': 'fixture'}, text='Approved text',
                                           options=[], why='Fixture reason'))
    def profile(binding):
        return dict(name='fixture', record_writes={k: binding for k in ('tickets', 'decisions')})
    assert invoke(tmp_path, provider, items=[source], rows=[row], profile=profile).returncode == 1
    assert not (tmp_path / 'store.json').exists()
    report = json.loads((tmp_path / 'report.json').read_text())
    assert report['unfiled'] == [source] and report['items'][0]['status'] == status


@pytest.mark.parametrize('provider', ['claude', 'codex'])
def test_rows_for_two_equal_loops_each_reach_their_own_loop(tmp_path, provider):
    loop = {'context': 'Untyped legacy loop', 'disposition': 'Drop at the next filing pass'}
    rows = [{'index': index, 'rule': 'R6', 'status': 'dropped', 'reason': 'Already recorded.'} for index in (0, 1)]
    result = invoke(tmp_path, provider, items=[], rows=rows, loops=[loop, dict(loop)])
    assert result.returncode == 0, result.stderr
    report = json.loads((tmp_path / 'report.json').read_text())
    assert report['errors'] == [] and report['unfiled'] == [] and report['already_settled'] == []
    assert [entry['index'] for entry in report['items']] == [0, 1]


def settle(tmp_path, entry):
    receipts = tmp_path / 'receipts.jsonl'
    receipts.write_text(json.dumps({
        'identity': {'session_id': entry['session_id'], 'produced_at': entry['produced_at'],
                     'type': entry['type'], 'text': entry['context']},
        'disposition': 'dropped', 'reason': 'Settled elsewhere.', 'destination': None,
        'settled_at': '2026-11-22T12:00:00+00:00', 'settled_by': 'other'}) + '\n')
    result = subprocess.run([sys.executable, str(ROOT / 'scripts/lib/handoff.py'), 'settle-identity',
                             '--receipts', str(receipts)], text=True, capture_output=True,
                            env={**os.environ, 'HANDOFF_LEDGER_DIR': str(tmp_path / 'ledger')})
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize('provider', ['claude', 'codex'])
def test_a_row_for_a_settled_item_is_skipped_and_later_rows_follow_their_item(tmp_path, provider):
    settled = {**item('Settled elsewhere'), 'session_id': 'fixture', 'disposition': 'File in fixture record'}
    other = {**item('Still to file'), 'session_id': 'fixture', 'disposition': 'File in fixture record'}
    settle(tmp_path, settled)
    rows = [{'index': 0, 'rule': 'R2', 'status': 'pending', 'read_status': 'ok'},
            {'index': 1, 'rule': 'R2', 'status': 'pending', 'read_status': 'ok'}]
    result = invoke(tmp_path, provider, items=[settled, other], rows=rows)
    assert result.returncode == 0, result.stderr
    report = json.loads((tmp_path / 'report.json').read_text())
    assert report['already_settled'] == [settled]
    assert [row['receipt']['identity']['text'] for row in report['filed']] == ['Still to file']
    assert [row['identity']['text'] for row in json.loads((tmp_path / 'store.json').read_text())] == ['Still to file']


@pytest.mark.parametrize('mapped', [True, False])
def test_an_item_settled_by_another_session_mid_pass_is_still_filed_from_the_written_handoff(tmp_path, monkeypatch, mapped):
    import handoff
    import durable_checkpoint
    from types import SimpleNamespace
    for key, value in {'HANDOFF_LEDGER_DIR': 'ledger', 'HANDOFF_STATE_DIR': 'state',
                       'HANDOFF_PATH': 'handoff.json'}.items():
        monkeypatch.setenv(key, str(tmp_path / value))
    monkeypatch.setenv('CLAUDE_CODE_ENTRYPOINT', 'cli')
    monkeypatch.setenv('CODEX_THREAD_ID', '')
    binding = store(tmp_path)
    (tmp_path / 'profile.json').write_text(json.dumps({'name': 'fixture', 'record_writes': {'tickets': binding}}))
    first = {**item('First to file'), 'session_id': 'fixture', 'disposition': 'File in fixture record'}
    second = {**item('Settled elsewhere mid-pass'), 'session_id': 'fixture', 'disposition': 'File in fixture record'}
    rows = tmp_path / 'rows.json'
    rows.write_text(json.dumps([{'index': i, 'rule': 'R2', 'status': 'pending', 'read_status': 'ok'} for i in (0, 1)]))
    real = handoff.checkpoint

    def checkpoint(*args, **kwargs):
        result = real(*args, **kwargs)
        if not mapped:
            result.positions = None
        # Another session settles the second item after this pass wrote its handoff.
        handoff.write_settlement_receipts([handoff.settlement_receipt(second, 'other', 'dropped', 'Not needed.')])
        return result
    monkeypatch.setattr(handoff, 'checkpoint', checkpoint)
    supplied = {'resume': {'headline': 'Continue fixture work', 'next_action': 'Continue fixture work',
                           'session_summary': 'Investigated fixture work and retained the result.', 'open_loops': []},
                'session_items': [first, second], 'spawned_processes': [], 'decision_capture': NONE_FOUND}
    args = SimpleNamespace(user_profile=str(tmp_path / 'profile.json'), repository_profile=[], filing=str(rows),
                           report=str(tmp_path / 'report.json'), session_id='fixture', cwd=str(tmp_path),
                           trigger='checkpoint', scheduled_report=None)
    result = durable_checkpoint.run(handoff, supplied, args)
    report = json.loads((tmp_path / 'report.json').read_text())
    if not mapped:
        assert result.exit_code == 1
        assert len(report['skipped_rows']) == 2
        assert report['unfiled'] == [first, second]
        assert not (tmp_path / 'store.json').exists()
        return
    assert report['errors'] == [] and report['already_settled'] == [] and 'skipped_rows' not in report
    assert [row['receipt']['identity']['text'] for row in report['filed']] == ['First to file', 'Settled elsewhere mid-pass']
    assert result.exit_code == 0


@pytest.mark.parametrize('provider', ['claude', 'codex'])
@pytest.mark.parametrize('delivery', ['ok', 'failed', 'lost', 'no-owner', 'unusable', 'routed', 'routed-unowned'])
def test_unattended_decision_ask_reaches_the_ask_writer(tmp_path, monkeypatch, provider, delivery):
    import shlex
    from test_record_writes import requests
    # A pending unattended wrap makes the session unattended without a state module.
    state = tmp_path / 'checklist-state'
    state.mkdir()
    (state / 'fixture.unattended-wrap').write_text('')
    monkeypatch.setenv('CHECKLIST_STATE_DIR', str(state))
    decision = {**item('Approved fixture proposal'), 'type': 'decision', 'session_id': 'fixture',
        'disposition': 'File approved decision record', 'entry': 'record', 'author': 'Fixture user',
        'author_role': 'user', 'location': 'fixture conversation',
        'decision_record': {'title': 'Fixture decision', 'scope': {'area': 'fixture'}, 'text': 'Full proposal',
                            'options': [], 'why': 'Fixture reason'}}
    if delivery == 'unusable':
        decision['user_fact'] = True
    def profile(binding):
        asks = store(tmp_path, delivery if delivery in ('failed', 'lost') else 'ok', 'asks')
        script = tmp_path / 'asks.py'
        # A routing writer chooses the owner itself and returns it in the receipt.
        owner = {'routed': "'routed-owner'", 'routed-unowned': 'None'}.get(delivery, "r['item'].get('owner_agent')")
        script.write_text(script.read_text().replace(
            "data.append(receipt);", f"receipt['owner_agent'] = {owner}; data.append(receipt);"))
        ownership = ({'routed_owner': True} if delivery.startswith('routed') else
                     {} if delivery == 'no-owner' else {'owner_agent': 'fixture-owner'})
        return {'name': 'fixture', 'record_writes': {'decisions': binding},
                'ask': {'command': shlex.join(asks['command']), **ownership}}
    rows = [{'index': 0, 'rule': 'R7', 'status': 'pending', 'answer': 'approve',
             'approval_source': 'Fixture user response'}]
    result = invoke(tmp_path, provider, items=[decision], rows=rows, profile=profile)
    delivered = delivery in ('ok', 'routed')
    assert result.returncode == (0 if delivered else 1), result.stderr
    report = json.loads((tmp_path / 'report.json').read_text())
    if not delivered:
        assert report['errors']
        assert report['unfiled'] == [decision]
        assert requests(tmp_path) == []
        return
    assert report['errors'] == []
    assert report['next_action'] == 'Continue fixture work'
    [entry] = report['items']
    assert entry['status'] == 'pending' and entry['ask_status'] == 'filed'
    assert entry['ask_receipt']['owner_agent'] == ('routed-owner' if delivery == 'routed' else 'fixture-owner')
    [write] = [r for r in requests(tmp_path, 'asks') if r['operation'] == 'write']
    if delivery == 'routed':
        assert 'owner_agent' not in write['item']
    assert write['item']['choices'] == ['approve', 'decline']
    assert write['item']['decision_record'] == decision['decision_record']
    assert requests(tmp_path) == []
    assert bare(report['unfiled']) == [decision]


@pytest.mark.parametrize('provider', ['claude', 'codex'])
def test_subset_success_reports_omitted_items_on_scheduled(tmp_path, provider):
    sources = [{**item(text), 'session_id': 'fixture', 'disposition': 'File later'}
               for text in ('File now', 'Not in this pass')]
    adapter = tmp_path / 'scheduled.py'
    adapter.write_text("import json,sys; from pathlib import Path; r=json.load(sys.stdin); "
                       "Path(__file__).with_suffix('.json').write_text(json.dumps(r)); "
                       "print(json.dumps({'status':'saved','receipt':{'destination':'Scheduled:fixture'}}))")
    rows = [dict(index=0, rule='R2', status='pending', read_status='ok')]
    result = invoke(tmp_path, provider, items=sources, rows=rows,
                    extra=['--scheduled-report', f'{sys.executable} {adapter}'])
    assert result.returncode == 0, result.stderr
    report = json.loads((tmp_path / 'report.json').read_text())
    assert report['errors'] == [] and report['unfiled'] == sources[1:]
    assert report['carried_without_row'][0]['text'] == sources[1]['context']
    assert report['filed'][0]['receipt']['identity']['text'] == sources[0]['context']
    published = json.loads(adapter.with_suffix('.json').read_text())['report']
    assert published['unfiled'] == sources[1:]
    assert published['next_action'] == 'Continue fixture work'
    adapter.write_text("print('{}')")
    assert invoke(tmp_path, provider, items=sources, rows=rows,
                  extra=['--scheduled-report', f'{sys.executable} {adapter}']).returncode == 1


@pytest.mark.parametrize('provider', ['claude', 'codex'])
@pytest.mark.parametrize('kind', ['knowledge', 'lesson'])
@pytest.mark.parametrize('rule', ['R3', 'R4'])
def test_native_ask_success_keeps_capture_pending_and_reuses_receipt(tmp_path, provider, kind, rule):
    source = {**item('Pending native capture'), 'type': kind, 'session_id': 'fixture',
              'disposition': 'Await native capture', 'choices': ['approve', 'defer']}
    row = dict(index=0, rule=rule, status='pending', ask_delivery='requested')
    if rule == 'R4':
        row['destination'] = 'ask'
    for attempt in range(2):
        result = invoke(tmp_path, provider, items=[source], rows=[row], profile=owned_ask_profile)
        assert result.returncode == 0, result.stderr
        report = json.loads((tmp_path / 'report.json').read_text())
        assert report['errors'] == [] and bare(report['unfiled']) == [source]
        [entry] = report['items']
        assert entry['status'] == 'pending' and entry['ask_status'] == 'filed'
        assert entry['receipt']['identity']['text'] == source['context']
        assert entry['receipt']['owner_agent'] == 'fixture-owner'
        assert len(json.loads((tmp_path / 'store.json').read_text())) == 1
        [carried] = report['unfiled']
        assert carried['delivered_ask'] == entry['receipt']['destination']


@pytest.mark.parametrize('provider', ['claude', 'codex'])
@pytest.mark.parametrize('status', ['dropped', 'failed', 'uncertain', 'read failed', 'pending', 'unbound'])
def test_unsuccessful_native_rows_fail_even_alongside_delivered_asks(tmp_path, provider, status):
    sources = [{**item(text), 'type': 'knowledge', 'session_id': 'fixture',
                'disposition': 'Await native capture', 'choices': ['approve', 'defer']}
               for text in ('Deliver approval', 'Unresolved capture')]
    rows = [dict(index=0, rule='R3', status='pending', ask_delivery='requested'),
            dict(index=1, rule='R4', status='pending' if status == 'unbound' else status,
                 reason='Not completed')]
    def profile(binding):
        result = owned_ask_profile(binding)
        if status == 'unbound':
            result['record_writes'] = {}
            rows[1].update(rule='R2', read_status='ok')
        return result
    result = invoke(tmp_path, provider, items=sources, rows=rows, profile=profile)
    assert result.returncode == 1
    report = json.loads((tmp_path / 'report.json').read_text())
    assert bare(report['unfiled']) == sources
    assert report['items'][0]['ask_status'] == 'filed'
    assert report['items'][1]['status'] == status


@pytest.mark.parametrize('provider', ['claude', 'codex'])
@pytest.mark.parametrize('kind', ['knowledge', 'lesson'])
@pytest.mark.parametrize('problem', ['no-receipt', 'wrong-identity', 'wrong-owner', 'no-owner', 'failed', 'plain-pending'])
def test_native_pending_ask_requires_real_owned_receipt(tmp_path, provider, kind, problem):
    source = {**item('Unacknowledged native ask'), 'type': kind, 'session_id': 'fixture',
              'disposition': 'Await capture', 'choices': ['approve', 'defer']}
    row = dict(index=0, rule='R3', status='pending', ask_delivery='requested')
    if problem in ('no-receipt', 'wrong-identity'):
        row.update(status='filed', destination='asks:claimed')
        if problem == 'wrong-identity':
            row['receipt'] = dict(destination='asks:claimed', owner_agent='fixture-owner',
                                  identity=dict(session_id='other', produced_at=source['produced_at'],
                                                text=source['context']))
    if problem == 'plain-pending':
        row.pop('ask_delivery')
        row.update(ask_status='filed', reason='Waiting')
    def profile(binding):
        result = owned_ask_profile(binding)
        if problem == 'no-owner':
            result['ask'].pop('owner_agent')
        if problem == 'wrong-owner':
            script = tmp_path / 'store.py'
            script.write_text(script.read_text().replace("r['item'].get('owner_agent')", "'unrelated'"))
        return result
    result = invoke(tmp_path, provider, mode='failed' if problem == 'failed' else 'ok',
                    items=[source], rows=[row], profile=profile)
    assert result.returncode == 1
    assert json.loads((tmp_path / 'report.json').read_text())['unfiled'] == [source]



@pytest.mark.parametrize('provider', ['claude', 'codex'])
@pytest.mark.parametrize('capture', [None, {'found': 0}, {'found': 0, 'reason': ' '}, {'found': 2, 'reason': 'x'}, 'none'])
def test_a_pass_without_a_decision_capture_result_is_refused(tmp_path, provider, capture):
    result = invoke(tmp_path, provider, capture=capture)
    assert result.returncode == 1
    report = json.loads((tmp_path / 'report.json').read_text())
    assert any('decision capture missing' in error for error in report['errors'])
    assert report['filed'] == [] and report['unfiled']
    assert not (tmp_path / 'store.json').exists()


def test_a_pass_with_none_found_and_a_reason_files_and_reports_it(tmp_path):
    result = invoke(tmp_path, 'codex')
    assert result.returncode == 0, result.stderr
    report = json.loads((tmp_path / 'report.json').read_text())
    assert report['decision_capture'] == NONE_FOUND
    assert 'decision_capture' not in json.loads((tmp_path / 'handoff.json').read_text())


@pytest.mark.parametrize('provider', ['claude', 'codex'])
def test_an_unapproved_user_decision_found_while_unattended_reaches_the_ask_writer(tmp_path, provider):
    import shlex
    decision = {**item('Drop the search directory'), 'type': 'decision', 'session_id': 'fixture',
        'disposition': 'Ask the user to approve the record', 'entry': 'record', 'author': 'Fixture user',
        'author_role': 'user', 'location': 'fixture thread',
        'decision_record': {'title': 'Drop the search directory', 'scope': {'area': 'fixture'},
                            'text': 'Full proposal', 'options': [], 'why': 'Fixture reason'}}
    def profile(binding):
        return {'name': 'fixture', 'ask': {'command': shlex.join(binding['command']), 'owner_agent': 'fixture-owner'}}
    rows = [{'index': 0, 'rule': 'R3', 'status': 'pending', 'ask_delivery': 'requested',
             'choices': ['approve', 'drop']}]
    result = invoke(tmp_path, provider, items=[decision], rows=rows, profile=profile, capture=None)
    assert result.returncode == 0, result.stderr
    report = json.loads((tmp_path / 'report.json').read_text())
    assert report['decision_capture'] == {'found': 1}
    asks = [json.loads(line) for line in (tmp_path / 'store.requests.jsonl').read_text().splitlines()
            if json.loads(line)['operation'] == 'write']
    assert len(asks) == 1
    assert asks[0]['identity'] == {'session_id': 'fixture', 'produced_at': decision['produced_at'],
                                   'text': decision['context']}


@pytest.mark.parametrize('provider', ['claude', 'codex'])
@pytest.mark.parametrize('mode', ['saved', 'refused', 'invalid', 'exit', 'missing'])
def test_profile_publication_and_cli_override(tmp_path, provider, mode):
    adapter = tmp_path / 'publish.py'
    adapter.write_text('''import json, sys
from pathlib import Path
request = json.load(sys.stdin)
assert set(request) == {'operation', 'kind', 'report'}
assert request['operation'] == 'report'
assert request['report']['next_action'] == 'Continue fixture work'
Path(__file__).with_suffix('.called').write_text('yes')
''' + {
        'saved': "print(json.dumps({'status': 'saved', 'receipt': {'destination': 'fixture:report'}}))",
        'refused': "print(json.dumps({'status': 'refused', 'error': 'unenrolled'}))",
        'invalid': "print('invalid json')",
        'exit': "sys.exit(2)",
        'missing': "print(json.dumps({'status': 'saved'}))",
    }[mode])
    binding = {'command': [sys.executable, str(adapter)]}
    result = invoke(tmp_path, provider, profile=lambda writes: {
        'name': 'fixture', 'record_writes': {'tickets': writes}, 'scheduled_report': binding})
    assert result.returncode == (0 if mode == 'saved' else 1), result.stderr
    report = json.loads((tmp_path / 'report.json').read_text())
    assert report['filed'][0]['receipt']['destination']
    assert report['publication_status'] == ('saved' if mode == 'saved' else 'failed')
    assert adapter.with_suffix('.called').exists()
    if mode == 'saved':
        adapter.with_suffix('.called').unlink()
        result = invoke(tmp_path, provider, profile=lambda writes: {
            'name': 'fixture', 'record_writes': {'tickets': writes}, 'scheduled_report': binding},
            extra=['--scheduled-report', f'{sys.executable} -c "import sys; sys.exit(3)"'])
        assert result.returncode == 1
        assert not adapter.with_suffix('.called').exists()


@pytest.mark.parametrize('provider', ['claude', 'codex'])
@pytest.mark.parametrize('binding', [None, {}, {'command': ''}, {'command': '"'}, {'command': []}, {'command': 7}])
def test_bad_profile_publication_is_named(tmp_path, provider, binding):
    result = invoke(tmp_path, provider, profile=lambda writes: {
        'name': 'fixture', 'record_writes': {'tickets': writes}, 'scheduled_report': binding})
    assert result.returncode == 1
    report = json.loads((tmp_path / 'report.json').read_text())
    assert any('scheduled_report' in error for error in report['errors'])
    assert report['publication_status'] == 'failed'
    assert report['next_action'] == 'Continue fixture work'
    assert 'scheduled_receipt' not in report


@pytest.mark.parametrize('provider', ['claude', 'codex'])
def test_absent_publication_and_repository_refusal(tmp_path, provider):
    assert invoke(tmp_path, provider).returncode == 0
    report = json.loads((tmp_path / 'report.json').read_text())
    assert report['publication_status'] == 'not_configured'
    assert 'scheduled_receipt' not in report
    repository = tmp_path / 'repository.json'
    repository.write_text(json.dumps({'name': 'repository', 'scheduled_report': {'command': 'unused'}}))
    result = invoke(tmp_path, provider, extra=['--repository-profile', str(repository)])
    assert result.returncode == 1
    assert 'repository profiles cannot bind scheduled_report' in (tmp_path / 'report.json').read_text()
