"""A retained row error is not proof that filing emitted a failure."""
import json
import sys

import pytest

from test_owed_asks import (TICKET, comment, handoff, owed_item, pickup, receipts,
                           owned_profile, user_profile, writes)
from test_pickup_filing import checkpoint, configure


@pytest.mark.parametrize('tool', ['claude', 'codex'])
@pytest.mark.parametrize('evidence', [False, True])
@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('copies', [1, 2])
@pytest.mark.parametrize('branch', ['unbound-record', 'unbound-ask', 'unbound-record-no-error',
                                   'unbound-ask-no-error', 'r1-pending', 'r1-failed', 'r1-uncertain'])
def test_nonemitting_rows_never_remove_an_unrelated_diagnostic(
        tmp_path, tool, evidence, reverse, copies, branch):
    adapter = tmp_path / 'report-nonemitting.py'
    adapter.write_text('''import json, sys
from pathlib import Path
r = json.load(sys.stdin)
with Path(__file__).with_suffix('.requests.jsonl').open('a') as log:
    log.write(json.dumps(r) + '\\n')
response = {'status': 'saved', 'receipt': {'destination': 'reports:fixture'}}
i = next((i for i in r['report']['unfiled'] if i['produced_at'] == '2026-11-01T12:00:00Z'), None)
if EVIDENCE and i:
    identity = {k: i[k] for k in ('session_id', 'produced_at', 'type')}
    identity['text'] = i['context']
    response['settlements'] = [{'identity': identity, 'disposition': 'filed',
                                'destination': 'example/project#7'}]
print(json.dumps(response))
'''.replace('EVIDENCE', repr(evidence)))
    user_profile(tmp_path, owed=False, ask=None, record_writes={},
                 record_read={'command': '/read-work'},
                 scheduled_report={'command': [sys.executable, str(adapter)]})
    configure(tmp_path, {'pickup': {'filing': True}})
    r1 = branch.startswith('r1-')
    asking = branch.startswith('unbound-ask')
    kind = 'lesson' if r1 else 'progress'
    items = [owed_item('Same label', type=kind, anchor={'ticket': TICKET},
                       choices=['retry', 'skip'], location=f'https://example.org/copy/{n}')
             for n in range(copies)]
    other_label = ('Same label' if r1 else
                   'Same label: ask write failed' if asking else
                   'Same label: tickets write unbound')
    other = owed_item(other_label, number=2, type=kind)
    items.append(other)
    if reverse:
        items.reverse()
    rows = []
    for n, item in enumerate(items):
        if item['produced_at'] != '2026-11-01T12:00:00Z':
            rows.append({'index': n, 'rule': 'R1', 'status': 'filed', 'read_status': 'ok'} if r1 else
                        {'index': n, 'rule': 'R1', 'status': 'read failed', 'error': 'fixture error'})
        elif r1:
            # Pending is the producer's deferred R1 branch; failed/uncertain are silent too.
            rows.append({'index': n, 'rule': 'R1', 'status': branch.removeprefix('r1-'),
                         'read_status': 'ok', 'error': 'R1 requires destination naming the evidence'})
        else:
            row = comment(n, rule='R3' if asking else 'R2')
            if not branch.endswith('no-error'):
                row['error'] = 'read failed: fixture error'
            rows.append(row)
    path = tmp_path / 'rows.json'
    path.write_text(json.dumps(rows))
    extra = ['--durable', '--user-profile', tmp_path / 'config/hippocampus/checklist-profile.md',
             '--filing', path, '--report', tmp_path / 'report.json']
    expected = [other] if evidence else items
    diagnostic = (f'{other_label}: missing R1 destination evidence' if r1 else
                  f'{other_label}: read failed: fixture error')
    for attempt in range(2):
        result = checkpoint(tmp_path, 'S', items, tool=tool, extra=extra)
        report = json.loads((tmp_path / 'report.json').read_text())
        sent = json.loads(adapter.with_suffix('.requests.jsonl').read_text().splitlines()[-1])['report']
        reopened = handoff(tmp_path, 'S')
        # The producer emitted only the other item's failure, regardless of raw row errors.
        assert [e for e in sent['errors'] if not e.startswith('unsuccessful filing rows:')] == [diagnostic]
        covered = [r for r in sent['items'] if r['item']['produced_at'] == '2026-11-01T12:00:00Z']
        if attempt == 0 or not evidence:
            assert len(covered) == copies
            assert all(r['status'] == (branch.removeprefix('r1-') if r1 else 'unbound') for r in covered)
            assert len(reopened['filing']['warnings']) == (0 if r1 else copies)
        assert result.returncode == 1, result.stderr
        assert reopened['filing']['failures'] == [diagnostic]
        assert [e for e in report['errors'] if not e.startswith('unsuccessful filing rows:')] == [diagnostic]
        assert sum(e.startswith('unsuccessful filing rows:') for e in report['errors']) == 1
        assert report['unfiled'] == reopened['resume']['open_loops'] == expected
        assert report['items'] == reopened['filing']['items']
        for row in report['items']:
            settled = evidence and row['item']['produced_at'] == '2026-11-01T12:00:00Z'
            assert row['status'] == ('filed' if settled else 'failed' if r1 and row['item'] == other else
                                     'read failed' if row['item'] == other else
                                     branch.removeprefix('r1-') if r1 else 'unbound')
            if settled:
                assert 'error' not in row
        saved = receipts(tmp_path)
        assert len(saved) == int(evidence)
        if evidence:
            assert saved[0]['disposition'] == 'filed' and saved[0]['destination'] == TICKET
        ledger = [json.loads(line) for line in
                  (tmp_path / 'ledger/session-touched-paths.S.jsonl').read_text().splitlines()]
        assert any(r['kind'] == 'session_item_settled' for r in ledger) is evidence
        assert pickup(tmp_path, 'B', 'S', tool)['resume']['open_loops'] == expected
        assert writes(tmp_path, 'asks') == writes(tmp_path, 'tickets') == []


@pytest.mark.parametrize('tool', ['claude', 'codex'])
@pytest.mark.parametrize('evidence', [False, True])
@pytest.mark.parametrize('native', ['pending', 'failed', 'uncertain', 'declined', 'nothing', 'not configured', 'delivered'])
def test_native_nonemitting_rows_preserve_other_failures(tmp_path, tool, evidence, native):
    from test_checkpoint_settlements import report_adapter
    mode = 'ticket' if evidence else 'missing'
    owned_profile(tmp_path, owed=False,
                  scheduled_report=report_adapter(tmp_path, mode, target='Same label'))
    adapter = tmp_path / 'report-adapter.py'
    adapter.write_text(adapter.read_text().replace('https://github.com/example/project/issues/7', TICKET))
    item = owed_item('Same label', type='knowledge', anchor={'ticket': TICKET}, choices=['capture', 'defer'])
    row = {'index': 0, 'rule': 'R4', 'status': native, 'error': 'read failed: fixture error'}
    if native == 'delivered':
        row.update(status='pending', destination='ask', ask_delivery='requested')
    other = owed_item('Same label: ask write failed' if native == 'delivered' else 'Same label', number=2)
    path = tmp_path / 'rows.json'
    path.write_text(json.dumps([row, {'index': 1, 'rule': 'R1', 'status': 'read failed', 'error': 'fixture error'}]))
    result = checkpoint(tmp_path, 'S', [item, other], tool=tool, extra=[
        '--durable', '--user-profile', tmp_path / 'config/hippocampus/checklist-profile.md',
        '--filing', path, '--report', tmp_path / 'report.json'])
    report = json.loads((tmp_path / 'report.json').read_text())
    sent = json.loads((tmp_path / 'report-adapter.requests.jsonl').read_text().splitlines()[0])['report']
    assert sent['items'][0]['status'] == ('pending' if native == 'delivered' else native)
    assert sent['items'][0]['error'] == row['error']
    if native == 'delivered':
        assert sent['items'][0]['ask_status'] == 'filed'
    expected = [f"{other['context']}: read failed: fixture error"]
    assert [e for e in sent['errors'] if not e.startswith('unsuccessful filing rows:')] == expected
    assert result.returncode == 1
    assert handoff(tmp_path, 'S')['filing']['failures'] == expected
    assert [e for e in report['errors'] if not e.startswith('unsuccessful filing rows:')] == expected
    assert report['unfiled'] == ([other] if evidence else sent['unfiled'])
    assert len(receipts(tmp_path)) == int(evidence)
    assert len(writes(tmp_path, 'asks')) == int(native == 'delivered')
    assert writes(tmp_path, 'tickets') == []


@pytest.mark.parametrize('branch', ['r1', 'record', 'ask'])
def test_missing_original_judgments_never_authorize_diagnostic_guessing(tmp_path, monkeypatch, branch):
    import durable_checkpoint as checkpoint_module
    import handoff as handoff_module
    from test_owed_asks import settlement
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    monkeypatch.setenv('HANDOFF_PATH', str(tmp_path / 'handoff.json'))
    item = owed_item('Same label', type='lesson' if branch == 'r1' else 'progress', anchor={'ticket': TICKET})
    raw = 'R1 requires destination naming the evidence' if branch == 'r1' else 'fixture error'
    diagnostic = ('Same label: missing R1 destination evidence' if branch == 'r1' else
                  f"Same label: {'tickets' if branch == 'record' else 'ask'} write failed: fixture error")
    entry = {'item': item, 'index': 0, 'rule': 'R1' if branch == 'r1' else 'R2' if branch == 'record' else 'R3',
             'status': 'failed', 'binding': None if branch == 'r1' else 'tickets' if branch == 'record' else 'ask',
             'error': raw}
    report = {'unfiled': [item], 'items': [entry], 'errors': [diagnostic], 'next_action': 'Continue'}
    data = {'subject': {'working_directory': str(tmp_path), 'session_id': 'S'},
            'resume': {'open_loops': [item]}, 'filing': {'failures': [diagnostic]}}
    assert checkpoint_module.publication_settlements(handoff_module,
        dict(operation='report', kind='durable_checkpoint', package_version='0.23.0'),
        {'settlements': [settlement(item, 'filed', TICKET)]}, report, data, 'S', owed_asks=False)
    assert report['errors'] == data['filing']['failures'] == [diagnostic]
    assert report['unfiled'] == [] and len(receipts(tmp_path)) == 1


@pytest.mark.parametrize('tool', ['claude', 'codex'])
@pytest.mark.parametrize('evidence', [False, True])
def test_writer_delivery_cleanup_cannot_remove_an_identical_handoff_failure(tmp_path, tool, evidence):
    from test_checkpoint_settlements import report_adapter
    from test_record_writes import store
    label = 'Same label: read failed'
    owned_profile(tmp_path, owed=False, ask='failed',
                  scheduled_report=report_adapter(tmp_path, 'drop' if evidence else 'missing', target=label))
    store(tmp_path, 'ask', 'tickets')
    items = [owed_item(label), owed_item('Same label', number=2)]
    path = tmp_path / 'rows.json'
    path.write_text(json.dumps([comment(), {'index': 1, 'rule': 'R1', 'status': 'read failed',
                                           'error': 'write: store refused'}]))
    result = checkpoint(tmp_path, 'S', items, tool=tool, extra=[
        '--durable', '--user-profile', tmp_path / 'config/hippocampus/checklist-profile.md',
        '--filing', path, '--report', tmp_path / 'report.json'])
    report = json.loads((tmp_path / 'report.json').read_text())
    sent = json.loads((tmp_path / 'report-adapter.requests.jsonl').read_text().splitlines()[0])['report']
    diagnostic = 'Same label: read failed: write: store refused'
    assert sent['items'][0]['ask_source'] == 'writer'
    assert sent['items'][0].get('ask_status') != 'filed'
    assert [e for e in sent['errors'] if not e.startswith('unsuccessful filing rows:')] == [diagnostic] * 2
    assert result.returncode == 1
    assert handoff(tmp_path, 'S')['filing']['failures'] == [diagnostic]
    assert [e for e in report['errors'] if not e.startswith('unsuccessful filing rows:')] == [diagnostic] * (1 if evidence else 2)
    assert report['unfiled'] == ([items[1]] if evidence else sent['unfiled'])
    assert len(receipts(tmp_path)) == int(evidence)
