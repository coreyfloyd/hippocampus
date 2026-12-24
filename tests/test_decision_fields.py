"""Decision field validation follows the record route, without approval."""
import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location('writer', Path(__file__).parents[1] / 'scripts/lib/record_write.py')
writer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(writer)


def test_unknown_route_names_all_missing_fields():
    assert writer.decision_fields({'type': 'decision', 'author': 'A', 'location': 'chat'}) == [
        'entry', 'author_role', 'user_statement', 'decision_record']


@pytest.mark.parametrize('field', ['scope', 'text', 'why', 'title', 'options'])
def test_user_route_names_each_missing_proposal_field(field):
    item = {'type': 'decision', 'entry': 'record', 'author_role': 'user', 'author': 'A', 'location': 'chat', 'user_statement': 'Do it',
            'decision_record': {'scope': {'area': 'example'}, 'text': 'Do it', 'why': 'Needed',
                                'title': 'Choice', 'options': ['Do it']}}
    assert writer.decision_fields(item) == []
    del item['decision_record'][field]
    assert writer.decision_fields(item) == ['decision_record.' + field]


def test_anchored_agent_needs_only_route():
    assert writer.decision_fields({'type': 'decision', 'entry': 'agent_log', 'author_role': 'agent',
                                   'ticket': 'https://example.test/1'}) == []


def handoff_module():
    spec = importlib.util.spec_from_file_location('handoff', Path(__file__).parents[1] / 'scripts/lib/handoff.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('harness', ['claude', 'codex'])
@pytest.mark.parametrize('trigger', ['manual', 'wrap'])
def test_checkpoint_keeps_invalid_decision_and_hooks_skip_check(tmp_path, monkeypatch, harness, trigger):
    monkeypatch.setenv('HIPPOCAMPUS_HARNESS', harness)
    monkeypatch.setenv('HANDOFF_STATE_DIR', str(tmp_path / 'state'))
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    monkeypatch.setenv('HIPPOCAMPUS_CONFIG', str(tmp_path / 'config.json'))
    module = handoff_module()
    item = {'type': 'decision', 'context': 'Pick a route', 'author': 'A', 'location': 'chat',
            'session_id': 'test', 'produced_at': '2026-12-20T10:00:00Z', 'disposition': 'file'}
    result = module.checkpoint({'resume': {'headline': 'Continue', 'session_summary': 'Working', 'next_action': 'File'}, 'session_items': [item]}, str(tmp_path), 'test', trigger)
    assert result.exit_code == 1
    assert json.loads(Path(result.path).read_text())['resume']['open_loops'] == [item]
    assert any('entry, author_role, user_statement, decision_record' in error for error in result.errors)
    assert module.retained_session_items('test') == [item]
    result = module.checkpoint({'resume': {'headline': 'Continue', 'session_summary': 'Working', 'next_action': 'File'}}, str(tmp_path), 'test', trigger)
    assert result.exit_code == 0
    assert '1 carried decisions cannot be filed' in result.output
    result = module.checkpoint({'resume': {'headline': 'Continue', 'session_summary': 'Working', 'next_action': 'File'}}, str(tmp_path), 'test', 'pre-compact')
    assert result.exit_code == 0
    assert 'cannot be filed' not in result.output
    result = module.checkpoint({'resume': {'headline': 'Continue', 'session_summary': 'Working', 'next_action': 'File'},
                                'session_items': [item]}, str(tmp_path), 'test', 'stop')
    assert result.exit_code == 0
    assert module.retained_session_items('test') == [item]


@pytest.mark.parametrize('kind,disposition', [('lesson', 'applied'), ('knowledge', 'captured'), ('decision', 'recorded')])
def test_evidence_settlement_and_missing_destination(tmp_path, monkeypatch, kind, disposition):
    import sys
    sys.path.insert(0, str(Path(__file__).parents[1] / 'scripts/lib'))
    import checklist
    module = handoff_module()
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    item = {'type': kind, 'context': 'Already in place', 'session_id': 'test',
            'produced_at': '2026-12-20T10:00:00Z', 'disposition': 'file'}
    payload = {'subject': {'session_id': 'test'}, 'resume': {'open_loops': [item]}}
    plan = checklist.compose([{'name': 'fixture'}])
    row = {'index': 0, 'rule': 'R1', 'status': 'filed', 'read_status': 'ok', 'destination': 'commit:abc'}
    checked = checklist.file_items(plan, payload, [row], {}, execute_writes=False)
    entry = checked['filing']['items'][0]
    assert entry['status'] == 'filed'
    assert entry['disposition'] == disposition
    del row['destination']
    checked = checklist.file_items(plan, payload, [row], {}, execute_writes=False)
    assert checked['filing']['items'][0]['status'] == 'failed'
    assert checked['resume']['open_loops'] == [item]


@pytest.mark.parametrize('kind,disposition', [('lesson', 'applied'), ('knowledge', 'captured'), ('decision', 'recorded')])
def test_catchup_r1_receipt_recounts_as_settled(tmp_path, kind, disposition):
    import json
    from test_filing_catchup import setup, run, report, carrier_identity
    from test_record_writes import item
    source = {**item(), 'type': kind}
    setup(tmp_path, [source])
    row = {'identity': carrier_identity(source), 'rule': 'R1', 'read_status': 'ok', 'destination': 'commit:abc'}
    (tmp_path / 'decisions.json').write_text(json.dumps([row]))
    result = run(tmp_path)
    assert result.returncode == 0, result.stderr
    assert report(tmp_path)['items'][0]['receipt']['disposition'] == disposition
    assert run(tmp_path).returncode == 0
    assert report(tmp_path)['already_settled']


@pytest.mark.parametrize('kind', ['lesson', 'knowledge', 'decision'])
@pytest.mark.parametrize('status', ['failed', 'uncertain', 'pending', 'read failed'])
def test_catchup_r1_preserves_unresolved_status(tmp_path, kind, status):
    import json
    from test_filing_catchup import setup, run, report, carrier_identity
    from test_record_writes import item
    source = {**item(), 'type': kind}
    setup(tmp_path, [source])
    row = {'identity': carrier_identity(source), 'rule': 'R1', 'status': status,
           'read_status': 'ok', 'destination': 'commit:abc', 'reason': 'Not yet confirmed'}
    (tmp_path / 'decisions.json').write_text(json.dumps([row]))
    for _ in range(2):
        result = run(tmp_path)
        assert result.returncode == 1, result.stderr
        out = report(tmp_path)
        assert out['items'][0]['status'] == status
        assert out['unfiled_before_cutoff'] == 1
        assert not out['ready_for_durable_filing']
        assert not out['already_settled']
        assert not out['items'][0].get('receipt')


@pytest.mark.parametrize('anchor', [None, 'wrong'])
def test_catchup_bare_ticket_and_bad_anchor(tmp_path, anchor):
    from test_filing_catchup import setup, run, report, commitment
    source = commitment(ticket='example/repo#1', **({'anchor': anchor} if anchor else {}))
    setup(tmp_path, [source])
    result = run(tmp_path)
    if anchor:
        assert result.returncode == 1
        assert 'anchor must be an object' in report(tmp_path)['items'][0]['error']
    else:
        assert result.returncode == 0, result.stderr
        assert report(tmp_path)['items'][0]['destination'].startswith('tickets:')
