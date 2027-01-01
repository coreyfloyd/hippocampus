"""Checkpoint recovery trusts exact per-item evidence and retains unconfirmed asks."""
import json
import sys
from datetime import date, timedelta

import pytest

from test_owed_asks import (ROOT, TICKET, comment, durable, filing, finish, handoff, owed_item,
                           owned_profile, pickup, receipts, settlement, user_profile, writes)
from test_pickup_filing import checkpoint, configure

PROVIDERS = pytest.mark.parametrize('tool', ['claude', 'codex'])


@PROVIDERS
@pytest.mark.parametrize('enabled', [True, False])
@pytest.mark.parametrize('keep_first', [True, False])
@pytest.mark.parametrize('evidence', [True, False])
def test_publication_keeps_every_copy_when_any_filing_row_keeps_identity(
        tmp_path, tool, enabled, keep_first, evidence):
    adapter = tmp_path / 'report-keep.py'
    adapter.write_text('''import json, sys
r = json.load(sys.stdin)
i = r['report']['unfiled'][0]
identity = {k: i[k] for k in ('session_id', 'produced_at', 'type')}
identity['text'] = i['context']
response = {'status': 'saved', 'receipt': {'destination': 'reports:fixture'}}
if EVIDENCE:
    response['settlements'] = [{'identity': identity, 'disposition': 'dropped',
                                'destination': 'No longer needed'}]
print(json.dumps(response))
'''.replace('EVIDENCE', repr(evidence)))
    owned_profile(tmp_path, owed=enabled,
                  scheduled_report={'command': [sys.executable, str(adapter)]})
    items = [owed_item('Shared item', location='https://example.org/first'),
             owed_item('Shared item', location='https://example.org/second')]
    keep_index = 0 if keep_first else 1
    rows = [{'index': keep_index, 'status': 'pending', 'reason': 'Keep this copy',
             'due': (date.today() + timedelta(days=1)).isoformat()},
            comment(1 - keep_index, status='failed', owed=False, error='fixture failure')]
    rows_path = tmp_path / 'rows.json'
    rows_path.write_text(json.dumps(rows))
    # Repeat publication itself, without pickup, to exercise durable ledger retention.
    for _ in range(2):
        result = checkpoint(tmp_path, 'S', items, tool=tool, extra=[
            '--durable', '--user-profile', tmp_path / 'config/hippocampus/checklist-profile.md',
            '--filing', rows_path, '--report', tmp_path / 'report.json'])
        assert result.returncode == 1, result.stderr
        report = json.loads((tmp_path / 'report.json').read_text())
        reopened = handoff(tmp_path, 'S')
        assert len(report['kept']) == 1
        assert {i['location'] for i in report['unfiled']} == {i['location'] for i in items}
        assert reopened['resume']['open_loops'] == report['unfiled']
        assert reopened['filing']['items'] == report['items']
        assert sorted(row['status'] for row in report['items']) == ['failed', 'pending']
        assert receipts(tmp_path) == []
        ledger = [json.loads(line) for line in
                  (tmp_path / 'ledger/session-touched-paths.S.jsonl').read_text().splitlines()]
        assert not any(row['kind'] == 'session_item_settled' for row in ledger)
        assert {i['location'] for row in ledger if row['kind'] == 'session_item'
                for i in row['items']} == {
            i['location'] for i in items}


@PROVIDERS
@pytest.mark.parametrize('unrelated', [True, False])
@pytest.mark.parametrize('legacy', [True, False])
@pytest.mark.parametrize('enabled', [True, False])
@pytest.mark.parametrize('route', ['R1', 'recorded', 'ticket'])
def test_same_text_saved_ask_never_confirms_another_producers_debt(
        tmp_path, tool, unrelated, legacy, enabled, route):
    user_profile(tmp_path, record_read={'command': '/read-work'})
    configure(tmp_path, {'pickup': {'filing': True}})
    if unrelated:
        assert filing(tmp_path, [owed_item('Repeat work', session='other')],
                      [comment(owed=True)], tool=tool).returncode == 0
        saved = json.loads((tmp_path / 'asks.json').read_text())
        assert len(saved) == 1 and saved[0]['identity']['session_id'] == 'other'
    item = owed_item('Repeat work')
    if legacy:
        item.pop('session_id')
        item.pop('produced_at')
        name = {'text': item['context']}
    else:
        name = {'identity': {**{k: item[k] for k in ('session_id', 'produced_at')},
                             'text': item['context']}}
    ledger = tmp_path / 'ledger/owed-asks.jsonl'
    ledger.parent.mkdir(exist_ok=True)
    with ledger.open('a') as handle:
        handle.write(json.dumps({**name, 'tickets': [TICKET]}) + '\n')
    user_profile(tmp_path, owed=enabled, record_read={'command': '/read-work'})
    before_receipts = len(receipts(tmp_path))
    if route == 'R1':
        result = filing(tmp_path, [item], [{'index': 0, 'rule': 'R1', 'status': 'dropped',
                          'read_status': 'ok', 'reason': 'already recorded'}], tool=tool)
        output = json.loads(result.stdout)
        assert result.returncode == 0, result.stderr
        assert output['filing']['items'][0]['status'] == ('failed' if enabled else 'dropped')
    else:
        assert checkpoint(tmp_path, 'S', [item], tool=tool).returncode == 0
        carried = handoff(tmp_path, 'S')['resume']['open_loops'][0]
        if route == 'recorded':
            assert checkpoint(tmp_path, 'S', [{**carried, 'recorded': True}], tool=tool).returncode == 0
            output = handoff(tmp_path, 'S')
        else:
            output = finish(tmp_path, 'B', pickup(tmp_path, 'B', 'S', tool), {
                'kind': 'commitments', 'rows': [], 'settlements': [settlement(
                    carried, 'filed', 'https://github.com/example/project/issues/7')]}, tool)
        if enabled:
            assert len(receipts(tmp_path)) == before_receipts
    assert bool(output['resume']['open_loops']) is enabled
    if unrelated:
        assert len(json.loads((tmp_path / 'asks.json').read_text())) == 1
    else:
        assert not (tmp_path / 'asks.json').exists()


@PROVIDERS
@pytest.mark.parametrize('legacy', [False, True])
def test_recorded_mark_cannot_erase_missing_ask(tmp_path, tool, legacy):
    user_profile(tmp_path, ask='failed')
    item = owed_item('Finish owed work')
    assert filing(tmp_path, [item], [comment(owed=True)], tool=tool).returncode == 1
    if legacy:
        path = tmp_path / 'ledger/owed-asks.jsonl'
        path.write_text(json.dumps({'text': item['context'], 'tickets': [TICKET]}) + '\n')
    assert checkpoint(tmp_path, 'S', [item], tool=tool).returncode == 0
    assert checkpoint(tmp_path, 'S', [{**item, 'recorded': True}], tool=tool).returncode == 0
    assert [i['context'] for i in handoff(tmp_path, 'S')['resume']['open_loops']] == [item['context']]
    assert receipts(tmp_path) == []


@PROVIDERS
@pytest.mark.parametrize('enabled', [True, False])
@pytest.mark.parametrize('destination', [TICKET, 'https://github.com/example/project/issues/7',
    'https://github.com/example/project/issues/7#issuecomment-123',
    'https://github.com/example/project/issues/7/?source=fixture#issuecomment-123',
    'http://github.com/example/project/issues/7'])
def test_ticket_equivalents_respect_current_owed_setting(tmp_path, tool, enabled, destination):
    user_profile(tmp_path, ask='failed', record_read={'command': '/read-work'})
    configure(tmp_path, {'pickup': {'filing': True}})
    item = owed_item('Finish owed work', session='A', anchor={'ticket': TICKET})
    assert filing(tmp_path, [item], [comment(owed=True)], tool=tool).returncode == 1
    assert checkpoint(tmp_path, 'A', [item], tool=tool).returncode == 0
    if not enabled:
        user_profile(tmp_path, owed=False, ask='failed', record_read={'command': '/read-work'})
    done = finish(tmp_path, 'B', pickup(tmp_path, 'B', 'A', tool), {
        'kind': 'commitments', 'rows': [], 'settlements': [settlement(item, 'filed', destination)]}, tool)
    assert bool(done['resume']['open_loops']) is enabled
    assert len(receipts(tmp_path)) == (0 if enabled else 1)


def report_adapter(tmp_path, mode, target=None):
    adapter = tmp_path / 'report-adapter.py'
    adapter.write_text('''import json, sys
from pathlib import Path
sys.path.insert(0, LIB)
import record_write
r = json.load(sys.stdin)
p = Path(__file__).with_suffix('.requests.jsonl')
with p.open('a') as log: log.write(json.dumps(r) + '\\n')
response = {'status': 'saved', 'receipt': {'destination': 'scheduled:fixture', 'counts': {'filed': 1}}}
candidates = [i for i in r['report']['unfiled'] if TARGET is None or i['context'] == TARGET]
if candidates:
    item = candidates[0]
    identity = {k: item[k] for k in ('session_id', 'produced_at', 'type')}
    identity['text'] = item['context']
    evidence = {'identity': identity, 'disposition': 'filed', 'destination': 'asks:0'}
    if MODE == 'recover':
        proof = item['original_request']
        assert r['report']['items'][0]['original_request'] == proof
        script = Path(proof['binding']['command'][-1])
        script.write_text(script.read_text().replace("if 'failed' == 'failed':", "if False:"))
        outcome = record_write.execute(proof['binding'], 'asks',
            {**proof['request']['item'], 'original_request': proof}, {'original_request': proof})
        assert outcome['status'] == 'filed', outcome
        evidence['destination'] = outcome['receipt']['destination']
    if MODE == 'stale': evidence['identity']['produced_at'] = '2026-10-01T12:00:00Z'
    if MODE == 'mismatch': evidence['identity']['text'] = 'Another item'
    if MODE == 'ticket': evidence['destination'] = 'https://github.com/example/project/issues/7'
    if MODE == 'alternate': evidence['destination'] = 'asks:unrelated'
    if MODE == 'malformed': evidence['extra'] = True
    if MODE == 'drop': evidence.update(disposition='dropped', destination='No longer needed')
    if MODE not in ('missing', 'legacy'):
        response['settlements'] = [evidence]
    if MODE == 'refused': response = {'status': 'refused', 'error': 'extra root field'}
print(json.dumps(response))
'''.replace('LIB', repr(str(ROOT / 'scripts/lib'))).replace('MODE', repr(mode)).replace('TARGET', repr(target)))
    return {'command': [sys.executable, str(adapter)]}


@PROVIDERS
@pytest.mark.parametrize('evidence', [False, True])
@pytest.mark.parametrize('unrelated', [False, True])
@pytest.mark.parametrize('copies', [1, 2])
@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('r1_judgment', ['filed', 'dropped'])
def test_publication_reconciles_r1_destination_diagnostic_once_per_covered_row(
        tmp_path, tool, evidence, unrelated, copies, reverse, r1_judgment):
    adapter = tmp_path / 'report-r1.py'
    adapter.write_text('''import json, sys
r = json.load(sys.stdin)
response = {'status': 'saved', 'receipt': {'destination': 'reports:fixture'}}
if EVIDENCE and r['report']['unfiled']:
    i = next((i for i in r['report']['unfiled'] if i['produced_at'] == '2026-11-01T12:00:00Z'), None)
    if i:
        identity = {k: i[k] for k in ('session_id', 'produced_at', 'type')}
        identity['text'] = i['context']
        response['settlements'] = [{'identity': identity, 'disposition': 'filed',
                                    'destination': 'example/project#7'}]
print(json.dumps(response))
'''.replace('EVIDENCE', repr(evidence)))
    owned_profile(tmp_path, owed=False, record_read={'command': '/read-work'},
                  scheduled_report={'command': [sys.executable, str(adapter)]})
    configure(tmp_path, {'pickup': {'filing': True}})
    items = [owed_item('Recovered lesson evidence', type='lesson',
                      anchor={'ticket': TICKET}, location=f'https://example.org/copy/{n}')
             for n in range(copies)]
    if unrelated:
        # Different identity, identical complete emitted diagnostic.
        items.append(owed_item('Recovered lesson evidence', number=2, type='lesson',
                               anchor={'ticket': TICKET}))
    if reverse:
        items.reverse()
    rows = [{'index': n, 'rule': 'R1', 'status': r1_judgment, 'read_status': 'ok'}
            for n in range(len(items))]
    path = tmp_path / 'rows.json'
    path.write_text(json.dumps(rows))
    extra = ['--durable', '--user-profile', tmp_path / 'config/hippocampus/checklist-profile.md',
             '--filing', path, '--report', tmp_path / 'report.json']
    expected = [i for i in items if not evidence or i['produced_at'] != '2026-11-01T12:00:00Z']
    errors = ['Recovered lesson evidence: missing R1 destination evidence'] * len(expected)
    for attempt in range(2):
        result = checkpoint(tmp_path, 'S', items, tool=tool, extra=extra)
        report = json.loads((tmp_path / 'report.json').read_text())
        reopened = handoff(tmp_path, 'S')
        assert report['unfiled'] == reopened['resume']['open_loops'] == expected
        assert report['items'] == reopened['filing']['items']
        for row in report['items']:
            covered = evidence and row['item']['produced_at'] == '2026-11-01T12:00:00Z'
            assert row['status'] == ('filed' if covered else 'failed')
            assert ('error' not in row) is covered
        assert reopened['filing']['failures'] == errors
        assert [e for e in report['errors'] if not e.startswith('unsuccessful filing rows:')] == errors
        assert sum(e.startswith('unsuccessful filing rows:') for e in report['errors']) == int(bool(expected))
        assert result.returncode == int(bool(expected)), result.stderr
        assert len(report['filed']) == (copies if evidence and attempt == 0 else 0)
        saved = receipts(tmp_path)
        assert len(saved) == int(evidence)
        if evidence:
            assert saved[0]['disposition'] == 'filed'
            assert saved[0]['destination'] == TICKET
        ledger = [json.loads(line) for line in
                  (tmp_path / 'ledger/session-touched-paths.S.jsonl').read_text().splitlines()]
        assert any(r['kind'] == 'session_item_settled' for r in ledger) is evidence
        assert pickup(tmp_path, 'B', 'S', tool)['resume']['open_loops'] == expected
        assert writes(tmp_path, 'asks') == writes(tmp_path, 'tickets') == []


@PROVIDERS
@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('covered_write', [False, True])
def test_publication_removes_only_actual_emitted_error_form(tmp_path, tool, reverse, covered_write):
    from test_record_writes import store
    adapter = tmp_path / 'report-error-form.py'
    adapter.write_text('''import json, sys
r = json.load(sys.stdin)
response = {'status': 'saved', 'receipt': {'destination': 'reports:fixture'}}
i = next((i for i in r['report']['unfiled'] if i['produced_at'] == '2026-11-01T12:00:00Z'), None)
if i:
    identity = {k: i[k] for k in ('session_id', 'produced_at', 'type')}
    identity['text'] = i['context']
    response['settlements'] = [{'identity': identity, 'disposition': 'dropped', 'destination': 'Finished'}]
print(json.dumps(response))
''')
    owned_profile(tmp_path, owed=False,
                  scheduled_report={'command': [sys.executable, str(adapter)]})
    store(tmp_path, 'failed', 'tickets')
    items = [owed_item('Same label'), owed_item('Same label', number=2)]
    if reverse:
        items.reverse()
    rows = [comment(n) if (i['produced_at'] == '2026-11-01T12:00:00Z') == covered_write
            else comment(n, status='failed', error='write: store refused')
            for n, i in enumerate(items)]
    path = tmp_path / 'rows.json'
    path.write_text(json.dumps(rows))
    result = checkpoint(tmp_path, 'S', items, tool=tool, extra=[
        '--durable', '--user-profile', tmp_path / 'config/hippocampus/checklist-profile.md',
        '--filing', path, '--report', tmp_path / 'report.json'])
    report = json.loads((tmp_path / 'report.json').read_text())
    assert result.returncode == 1
    assert len(report['unfiled']) == 1
    assert report['unfiled'][0]['produced_at'] == '2026-11-02T12:00:00Z'
    remaining_error = f"Same label: tickets {'' if covered_write else 'write '}failed: write: store refused"
    assert handoff(tmp_path, 'S')['filing']['failures'] == [remaining_error]
    assert [e for e in report['errors'] if not e.startswith('unsuccessful filing rows:')] == [
        remaining_error]


@PROVIDERS
@pytest.mark.parametrize('evidence', [False, True])
def test_publication_does_not_guess_an_error_for_a_delivered_writer_ask(tmp_path, tool, evidence):
    from test_record_writes import store
    label = 'Same label: tickets failed'
    owned_profile(tmp_path, owed=False,
                  scheduled_report=report_adapter(tmp_path, 'drop' if evidence else 'missing', target=label))
    store(tmp_path, 'ask', 'tickets')
    items = [owed_item(label), owed_item('Same label', number=2)]
    path = tmp_path / 'rows.json'
    path.write_text(json.dumps([comment(), comment(1, status='failed', error='write: no scope row matches')]))
    result = checkpoint(tmp_path, 'S', items, tool=tool, extra=[
        '--durable', '--user-profile', tmp_path / 'config/hippocampus/checklist-profile.md',
        '--filing', path, '--report', tmp_path / 'report.json'])
    report = json.loads((tmp_path / 'report.json').read_text())
    sent = json.loads((tmp_path / 'report-adapter.requests.jsonl').read_text().splitlines()[0])['report']
    assert sent['items'][0]['ask_status'] == 'filed'
    assert sent['items'][0]['error'] == 'write: no scope row matches'
    expected = ['Same label: tickets failed: write: no scope row matches']
    assert [e for e in sent['errors'] if not e.startswith('unsuccessful filing rows:')] == expected
    assert result.returncode == 1
    assert report['unfiled'] == ([items[1]] if evidence else sent['unfiled'])
    assert handoff(tmp_path, 'S')['filing']['failures'] == expected
    assert [e for e in report['errors'] if not e.startswith('unsuccessful filing rows:')] == expected


@PROVIDERS
@pytest.mark.parametrize('evidence', [False, True])
@pytest.mark.parametrize('failure', ['deferred', 'write-failed', 'write-uncertain', 'ask-failed',
                                   'writer-ask-failed', 'writer-ask-unusable'])
def test_publication_covers_each_operational_error_producer(tmp_path, tool, evidence, failure):
    from test_record_writes import store
    owned_profile(tmp_path, owed=False, ask='failed', record_read={'command': '/read-work'},
                  scheduled_report=report_adapter(tmp_path, 'drop' if evidence else 'missing'))
    configure(tmp_path, {'pickup': {'filing': True}})
    item = owed_item('Covered operational failure', anchor={'ticket': TICKET})
    row = comment()
    if failure == 'deferred':
        row.update(status='failed', error='fixture failure')
    elif failure == 'ask-failed':
        item['choices'] = ['retry', 'skip']
        row.update(rule='R3', status='failed', error='fixture failure')
    else:
        store(tmp_path, {'write-failed': 'failed', 'write-uncertain': 'lost',
                        'writer-ask-failed': 'ask', 'writer-ask-unusable': 'badask'}[failure], 'tickets')
    result = durable(tmp_path, tool, item, row)
    report = json.loads((tmp_path / 'report.json').read_text())
    sent = json.loads((tmp_path / 'report-adapter.requests.jsonl').read_text().splitlines()[0])['report']
    original_errors = [e for e in sent['errors'] if not e.startswith('unsuccessful filing rows:')]
    assert original_errors  # Exercise an actual producer, not a manually constructed consumer input.
    assert result.returncode == int(not evidence), report['errors']
    assert report['unfiled'] == handoff(tmp_path, 'S')['resume']['open_loops'] == (
        [] if evidence else sent['unfiled'])
    assert report['items'] == handoff(tmp_path, 'S')['filing']['items']
    assert report['items'][0]['status'] == ('dropped' if evidence else sent['items'][0]['status'])
    assert ('error' not in report['items'][0]) is evidence
    assert [e for e in report['errors'] if not e.startswith('unsuccessful filing rows:')] == (
        [] if evidence else original_errors)
    assert handoff(tmp_path, 'S')['filing']['failures'] == (
        [] if evidence else [e for e in original_errors if failure != 'writer-ask-failed'])
    assert len(receipts(tmp_path)) == int(evidence)
    assert pickup(tmp_path, 'B', 'S', tool)['resume']['open_loops'] == report['unfiled']
    if evidence:
        attempts = (writes(tmp_path, 'asks'), writes(tmp_path, 'tickets'))
        assert durable(tmp_path, tool, item, row).returncode == 0
        assert (writes(tmp_path, 'asks'), writes(tmp_path, 'tickets')) == attempts
        assert len(receipts(tmp_path)) == 1


@PROVIDERS
@pytest.mark.parametrize('policy', ['applied-rule', 'change-log-route', 'user-answer', 'owed-field'])
def test_publication_evidence_does_not_override_filing_policy(tmp_path, tool, policy):
    adapter = tmp_path / 'report-policy.py'
    adapter.write_text('''import json, sys
r = json.load(sys.stdin)
i = r['report']['unfiled'][0]
identity = {k: i[k] for k in ('session_id', 'produced_at', 'type')}
identity['text'] = i['context']
print(json.dumps({'status': 'saved', 'receipt': {'destination': 'reports:fixture'},
                  'settlements': [{'identity': identity, 'disposition': 'filed',
                                   'destination': 'example/project#7'}]}))
''')
    owned_profile(tmp_path, owed=policy == 'owed-field', record_read={'command': '/read-work'},
                  scheduled_report={'command': [sys.executable, str(adapter)]})
    item = owed_item('Policy refuses this filing', anchor={'ticket': TICKET})
    row = comment(owed=False)
    if policy == 'applied-rule':
        item.update(type='lesson', applied=True)
    elif policy == 'change-log-route':
        item['change_log'] = {'scope': {'repository': 'example/project'},
                              'subject': 'Fixture', 'text': 'Fixture change'}
    elif policy == 'user-answer':
        item.update(type='knowledge', user_fact=True, choices=['save', 'skip'], approve='save')
        row.update(status='filed', answer='skip')
    else:
        row.pop('owed')
    result = durable(tmp_path, tool, item, row)
    report = json.loads((tmp_path / 'report.json').read_text())
    assert result.returncode == 1, report
    assert report['publication_status'] == 'saved'
    assert report['unfiled'] == handoff(tmp_path, 'S')['resume']['open_loops'] == [item]
    assert report['items'][0]['status'] == 'failed'
    assert report['items'][0]['error']
    assert handoff(tmp_path, 'S')['filing']['failures']
    assert receipts(tmp_path) == []
    assert writes(tmp_path, 'asks') == writes(tmp_path, 'tickets') == []


@PROVIDERS
@pytest.mark.parametrize('mode', ['recover', 'missing'])
@pytest.mark.parametrize('unrelated', [False, True])
def test_publication_reconciles_covered_read_failure_only(tmp_path, tool, mode, unrelated):
    owned_profile(tmp_path, ask='failed', record_read={'command': '/read-work'})
    configure(tmp_path, {'pickup': {'filing': True}})
    assert durable(tmp_path, tool, owed_item('Recover after failed read'),
                   comment(owed=True)).returncode == 1
    carried = handoff(tmp_path, 'S')['resume']['open_loops'][0]
    import checklist
    profile = checklist.load_profile(tmp_path / 'config/hippocampus/checklist-profile.md')
    profile['scheduled_report'] = report_adapter(tmp_path, mode, target=carried['context'])
    configure(tmp_path, profile=profile)
    items = [carried]
    rows = [comment(owed=True, read_status='error', error='fixture read unavailable',
                    original_request=carried['original_request'])]
    if unrelated:
        items.append(owed_item('Unrelated read failure'))
        rows.append(comment(1, owed=False, read_status='error', error='fixture read unavailable'))
    path = tmp_path / 'rows.json'
    path.write_text(json.dumps(rows))
    extra = ['--durable', '--user-profile', tmp_path / 'config/hippocampus/checklist-profile.md',
             '--filing', path, '--report', tmp_path / 'report.json']
    result = checkpoint(tmp_path, 'S', items, tool=tool, extra=extra)
    report = json.loads((tmp_path / 'report.json').read_text())
    reopened = handoff(tmp_path, 'S')
    recovered = mode == 'recover'
    expected = items[1:] if recovered else items
    expected_errors = [f"{item['context']}: read failed: fixture read unavailable" for item in expected]
    # Inspect publication before pickup; the later read must only observe its settlement.
    assert report['unfiled'] == reopened['resume']['open_loops'] == expected
    assert reopened['filing']['items'] == report['items']
    assert report['items'][0]['status'] == ('filed' if recovered else 'read failed')
    assert ('error' not in report['items'][0]) is recovered
    if unrelated:
        assert report['items'][1]['status'] == 'read failed'
        assert report['items'][1]['error'] == 'fixture read unavailable'
    assert reopened['filing']['failures'] == expected_errors
    assert [error for error in report['errors']
            if not error.startswith('unsuccessful filing rows:')] == expected_errors
    assert sum(error.startswith('unsuccessful filing rows:')
               for error in report['errors']) == int(bool(expected))
    assert result.returncode == int(bool(expected)), result.stderr
    assert len(report['filed']) == int(recovered)
    assert len(receipts(tmp_path)) == int(recovered)
    ledger = [json.loads(line) for line in
              (tmp_path / 'ledger/session-touched-paths.S.jsonl').read_text().splitlines()]
    assert any(row['kind'] == 'session_item_settled' for row in ledger) is recovered
    assert pickup(tmp_path, 'B', 'S', tool)['resume']['open_loops'] == expected
    assert checkpoint(tmp_path, 'S', items, tool=tool, extra=extra).returncode == int(bool(expected))
    retried = json.loads((tmp_path / 'report.json').read_text())
    assert retried['unfiled'] == handoff(tmp_path, 'S')['resume']['open_loops'] == expected
    assert [error for error in retried['errors']
            if not error.startswith('unsuccessful filing rows:')] == expected_errors
    assert handoff(tmp_path, 'S')['filing']['failures'] == expected_errors
    assert len(receipts(tmp_path)) == int(recovered)
    if recovered:
        assert report['items'][0]['ask_receipt']['destination'] == 'asks:0'
        assert len(json.loads((tmp_path / 'asks.json').read_text())) == 1
        assert len(writes(tmp_path, 'asks')) == 2  # The failed original and its exact recovery.
    else:
        assert not (tmp_path / 'asks.json').exists()
        assert len(writes(tmp_path, 'asks')) == 1


@PROVIDERS
@pytest.mark.parametrize('mode', ['recover', 'drop'])
@pytest.mark.parametrize('copies', [1, 2])
@pytest.mark.parametrize('unrelated', [False, True])
def test_publication_reconciles_all_covered_rows_only(tmp_path, tool, mode, copies, unrelated):
    adapter = report_adapter(tmp_path, mode, target='Shared item')
    owned_profile(tmp_path, ask='failed', owed=mode == 'recover', scheduled_report=adapter,
                  record_read={'command': '/read-work'})
    configure(tmp_path, {'pickup': {'filing': True}})
    items = [owed_item('Shared item', location=f'https://example.org/copy/{n}') for n in range(copies)]
    rows = [comment(n, owed=True) if mode == 'recover' else
            comment(n, status='failed', error='fixture failure') for n in range(copies)]
    if unrelated:
        items.append(owed_item('Unrelated failure'))
        rows.append(comment(copies, status='failed', error='unrelated failure'))
    decisions = tmp_path / 'rows.json'
    decisions.write_text(json.dumps(rows))
    result = checkpoint(tmp_path, 'S', items, tool=tool, extra=[
        '--durable', '--user-profile', tmp_path / 'config/hippocampus/checklist-profile.md',
        '--filing', decisions, '--report', tmp_path / 'report.json'])
    report = json.loads((tmp_path / 'report.json').read_text())
    reopened = handoff(tmp_path, 'S')
    expected = items[copies:]
    assert report['unfiled'] == reopened['resume']['open_loops'] == expected
    assert result.returncode == int(unrelated), report['errors']
    assert [row['status'] for row in report['items'][:copies]] == [
        'filed' if mode == 'recover' else 'dropped'] * copies
    assert all('error' not in row for row in report['items'][:copies])
    assert reopened['filing']['items'] == report['items']
    assert reopened['filing']['failures'] == ([
        'Unrelated failure: tickets failed: unrelated failure'] if unrelated else [])
    assert not any('Shared item' in error for error in report['errors'])
    assert bool(report['errors']) is unrelated
    if unrelated:
        assert 'unrelated failure' in '\n'.join(report['errors'])
        assert report['items'][-1]['status'] == 'failed'
    assert len(report['filed']) == (copies if mode == 'recover' else 0)
    [receipt] = receipts(tmp_path)
    assert receipt['disposition'] == ('filed' if mode == 'recover' else 'dropped')
    ledger = [json.loads(line) for line in
              (tmp_path / 'ledger/session-touched-paths.S.jsonl').read_text().splitlines()]
    assert any(row['kind'] == 'session_item_settled' for row in ledger)
    assert pickup(tmp_path, 'B', 'S', tool)['resume']['open_loops'] == expected
    # A retry resubmits the original copies; accepted work must not be published again.
    decisions.write_text(json.dumps(rows))
    retry = checkpoint(tmp_path, 'S', items, tool=tool, extra=[
        '--durable', '--user-profile', tmp_path / 'config/hippocampus/checklist-profile.md',
        '--filing', decisions, '--report', tmp_path / 'report.json'])
    assert retry.returncode == int(unrelated), retry.stderr
    assert json.loads((tmp_path / 'report.json').read_text())['publication_status'] == 'saved'
    assert handoff(tmp_path, 'S')['resume']['open_loops'] == expected
    if mode == 'recover':
        assert len(json.loads((tmp_path / 'asks.json').read_text())) == 1
    else:
        assert writes(tmp_path, 'asks') == []


@PROVIDERS
@pytest.mark.parametrize('mode', ['recover', 'legacy', 'missing', 'stale', 'mismatch', 'ticket',
                                  'alternate', 'malformed', 'refused'])
@pytest.mark.parametrize('kind', ['owed', 'direct', 'knowledge'])
def test_publication_recovery_agrees_across_four_surfaces(tmp_path, tool, mode, kind):
    adapter = report_adapter(tmp_path, mode)
    owned_profile(tmp_path, ask='failed', scheduled_report=adapter, record_read={'command': '/read-work'})
    configure(tmp_path, {'pickup': {'filing': True}})
    item = owed_item('Finish owed work', anchor={'ticket': TICKET}, default=None)
    row = comment(owed=True)
    if kind != 'owed':
        item['choices'] = ['continue', 'stop']
        row = {'index': 0, 'rule': 'R3', 'status': 'pending', 'ask_delivery': 'requested'}
        if kind == 'knowledge':
            item['type'] = 'knowledge'
    result = durable(tmp_path, tool, item, row)
    report = json.loads((tmp_path / 'report.json').read_text())
    sent = json.loads((tmp_path / 'report-adapter.requests.jsonl').read_text().splitlines()[0])
    assert sent['package_version'] == (ROOT / 'VERSION').read_text().strip()
    recovered = mode == 'recover' and kind != 'knowledge'
    if mode == 'recover' and kind == 'knowledge':
        assert report['unfiled'][0]['delivered_ask'] == 'asks:0'
        assert report['items'][0]['ask_status'] == 'filed'
        assert len(json.loads((tmp_path / 'asks.json').read_text())) == 1
    assert bool(report['unfiled']) is not recovered, json.dumps(report, indent=2)
    assert bool(handoff(tmp_path, 'S')['resume']['open_loops']) is not recovered
    assert len(receipts(tmp_path)) == int(recovered)
    # The next pickup sees the checkpoint result; it is not what recovers the item.
    resumed = pickup(tmp_path, 'B', 'S', tool)
    assert bool(resumed['resume']['open_loops']) is not recovered
    if recovered:
        assert result.returncode == 0, result.stderr
        assert report['errors'] == []
        assert report['items'][0]['ask_receipt']['destination'] == 'asks:0'
        assert report['filed'][0] == report['items'][0]
        assert handoff(tmp_path, 'S')['filing']['items'][0] == report['items'][0]
        ledger = [json.loads(line) for line in (tmp_path / 'ledger/session-touched-paths.S.jsonl').read_text().splitlines()]
        assert any(row['kind'] == 'session_item_settled' for row in ledger)
        assert durable(tmp_path, tool, item, row).returncode == 0
        assert len(json.loads((tmp_path / 'asks.json').read_text())) == 1
        assert len([r for r in writes(tmp_path, 'asks') if r['operation'] == 'write']) == 2  # failed then saved
    else:
        assert result.returncode == (0 if mode == 'recover' else 1)
        if mode == 'recover':
            assert resumed['resume']['open_loops'][0]['delivered_ask'] == 'asks:0'
            assert report['items'][0]['status'] == 'pending'
            assert handoff(tmp_path, 'S')['filing']['items'] == report['items']
        if mode != 'recover':
            assert not (tmp_path / 'asks.json').exists()


@pytest.mark.parametrize('version,supported', [('0.23.0', True), ('0.24.1', True), ('1.0.0', True),
    ('0.22.0', False), (None, False), ('', False), ('unknown', False), ('0.23', False),
    ('0.23.0rc1', False), ('0.23.0+dev', False)])
def test_only_executing_package_version_establishes_publication_context(tmp_path, monkeypatch, version, supported):
    import durable_checkpoint as checkpoint_module
    import handoff as handoff_module
    package = tmp_path / 'executing'
    script = package / 'scripts/lib/durable_checkpoint.py'
    script.parent.mkdir(parents=True)
    monkeypatch.setattr(checkpoint_module, '__file__', str(script))
    if version is not None:
        (package / 'VERSION').write_text(version)
    # A different installed package's version is not authority for this execution.
    unrelated = tmp_path / 'installed'
    unrelated.mkdir()
    (unrelated / 'VERSION').write_text('99.0.0')
    monkeypatch.chdir(unrelated)
    report = {'unfiled': [], 'items': []}
    request = checkpoint_module.publication_request(report)
    assert ('package_version' in request) is (version is not None and version.count('.') == 2
                                              and all(part.isdecimal() for part in version.split('.')))
    response = {'settlements': 'invalid array'}
    if supported:
        with pytest.raises(ValueError, match='settlements must be an array'):
            checkpoint_module.publication_settlements(handoff_module, request, response, report, {}, 'S')
    else:
        assert checkpoint_module.publication_settlements(handoff_module, request, response, report, {}, 'S') == []
    for field, value in [('operation', 'lookup'), ('kind', 'commitments')]:
        assert checkpoint_module.publication_settlements(handoff_module, {**request, field: value},
                                                         response, report, {}, 'S') == []


@PROVIDERS
@pytest.mark.parametrize('proof_problem', ['missing', 'altered', 'untrusted', 'owner'])
@pytest.mark.parametrize('direct', [False, True])
def test_recovery_proof_cannot_authorize_carried_command(tmp_path, monkeypatch, tool, proof_problem, direct):
    import durable_checkpoint as checkpoint_module
    import handoff as handoff_module
    from test_record_writes import requests
    owned_profile(tmp_path, ask='lost')
    item = owed_item('Finish owed work', anchor={'ticket': TICKET})
    row = comment(owed=True)
    if direct:
        item['choices'] = ['continue', 'stop']
        row = {'index': 0, 'rule': 'R3', 'status': 'pending', 'ask_delivery': 'requested'}
    assert durable(tmp_path, tool, item, row).returncode == 1
    report = json.loads((tmp_path / 'report.json').read_text())
    carried = report['unfiled'][0]
    if proof_problem == 'missing':
        carried.pop('original_request')
    elif proof_problem == 'altered':
        carried['original_request']['binding']['command'] = ['/must-not-execute']
    elif proof_problem == 'owner':
        saved = tmp_path / 'asks.json'
        rows = json.loads(saved.read_text())
        rows[0]['owner_agent'] = 'another-owner'
        saved.write_text(json.dumps(rows))
    else:
        (tmp_path / 'ledger/owed-asks.jsonl').write_text('')
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'config'))
    before = requests(tmp_path, 'asks')
    request = dict(operation='report', kind='durable_checkpoint', package_version='0.23.0')
    assert checkpoint_module.publication_settlements(handoff_module, request,
        {'settlements': [settlement(item, 'filed', 'asks:0')]}, report, handoff(tmp_path, 'S'), 'S') == []
    assert report['unfiled'] and receipts(tmp_path) == []
    if proof_problem == 'owner':
        assert len(requests(tmp_path, 'asks')) == len(before) + 1  # Only the trusted lookup runs.
    else:
        assert requests(tmp_path, 'asks') == before  # Refusal precedes even lookup through a carried command.
    assert len(json.loads((tmp_path / 'asks.json').read_text())) == 1


@pytest.mark.parametrize('kind', ['lesson', 'knowledge'])
def test_delivered_ask_without_a_saved_request_still_awaits_capture(tmp_path, monkeypatch, kind):
    import durable_checkpoint as checkpoint_module
    import handoff as handoff_module
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    item = owed_item('Delivered ask', type=kind, delivered_ask='asks:0')
    report = {'unfiled': [item], 'items': [{'item': item, 'index': 0, 'rule': 'R3', 'binding': 'ask',
                                            'status': 'pending'}], 'errors': [], 'next_action': 'Continue'}
    request = dict(operation='report', kind='durable_checkpoint', package_version='0.23.0')
    assert checkpoint_module.publication_settlements(handoff_module, request,
        {'settlements': [settlement(item, 'filed', 'asks:0')]}, report, {}, 'S') == []
    assert report['unfiled'] == [item] and report['items'][0]['status'] == 'pending'
    assert receipts(tmp_path) == []


@PROVIDERS
def test_explicit_durable_profile_controls_recorded_guard(tmp_path, tool):
    profile = user_profile(tmp_path, ask='failed')
    item = owed_item('Finish owed work')
    assert filing(tmp_path, [item], [comment(owed=True)], tool=tool).returncode == 1
    assert checkpoint(tmp_path, 'S', [item], tool=tool).returncode == 0
    explicit = tmp_path / 'explicit-profile.md'
    profile.rename(explicit)
    rows = tmp_path / 'rows.json'
    rows.write_text(json.dumps([comment(owed=True)]))
    result = checkpoint(tmp_path, 'S', [{**item, 'recorded': True}], tool=tool,
        extra=['--durable', '--user-profile', explicit, '--filing', rows, '--report', tmp_path / 'report.json'])
    assert result.returncode == 1
    assert [i['context'] for i in handoff(tmp_path, 'S')['resume']['open_loops']] == [item['context']]
    assert receipts(tmp_path) == []


@PROVIDERS
@pytest.mark.parametrize('version', [None, '0.22.0', 'unknown', '0.23'])
def test_unsupported_publication_evidence_keeps_existing_work(tmp_path, monkeypatch, tool, version):
    import durable_checkpoint as checkpoint_module
    import handoff as handoff_module
    owned_profile(tmp_path, ask='failed')
    item = owed_item('Finish owed work', anchor={'ticket': TICKET})
    assert durable(tmp_path, tool, item, comment(owed=True)).returncode == 1
    report = json.loads((tmp_path / 'report.json').read_text())
    before = json.loads(json.dumps(report))
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'config'))
    request = dict(operation='report', kind='durable_checkpoint')
    if version is not None:
        request['package_version'] = version
    assert checkpoint_module.publication_settlements(handoff_module, request,
        {'settlements': [settlement(item, 'filed', 'asks:0')]}, report, handoff(tmp_path, 'S'), 'S') == []
    assert report == before and report['unfiled'] and receipts(tmp_path) == []
    assert handoff(tmp_path, 'S')['resume']['open_loops']


@pytest.mark.parametrize('kind', ['progress', 'artifact'])
def test_publication_drop_uses_existing_carry_identity(tmp_path, monkeypatch, kind):
    import durable_checkpoint as checkpoint_module
    import handoff as handoff_module
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    monkeypatch.setenv('HANDOFF_PATH', str(tmp_path / 'handoff.json'))
    item = owed_item('No longer needed', type=kind, location='https://example.org/page')
    entry = {'item': item, 'rule': 'R6', 'status': 'failed', 'binding': None}
    report = {'unfiled': [item], 'items': [entry], 'errors': [], 'next_action': 'Continue'}
    data = {'subject': {'working_directory': str(tmp_path), 'session_id': 'S'},
            'resume': {'open_loops': [item], 'next_action': 'Continue'}}
    result = checkpoint_module.publication_settlements(handoff_module,
        dict(operation='report', kind='durable_checkpoint', package_version='0.23.0'),
        {'settlements': [settlement(item, 'dropped', 'No longer needed')]}, report, data, 'S', owed_asks=False)
    assert len(result) == 1
    assert report['unfiled'] == [] and data['resume']['open_loops'] == []
    assert receipts(tmp_path)[0]['disposition'] == 'dropped'
