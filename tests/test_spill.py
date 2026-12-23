"""Spilled items remain available to pickup, filing and the abandoned-session sweep."""
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

import pytest

from test_retained_session_items import (command, checkpoint, checkpoint_output, handoff, lesson, pickup_report,
                                         settle_identity, receipt, store, ROOT, TOOLS)
from test_sweep import act_profile, report, sandbox
from test_sweep import command as sweep_command


def configure(tmp_path, mode='spill'):
    (tmp_path / 'config.json').write_text(json.dumps({'carry_limit': 4, 'carry_limit_mode': mode}))


def items(session='A', count=7):
    return [lesson(session, context=f'Fixture item {i}', produced_at=f'2026-11-05T12:00:0{i}Z')
            for i in range(count)]


def listing(tmp_path, session):
    result = command(tmp_path, session, 'scripts/lib/handoff.py', 'carried-items',
                     '--path', tmp_path / f'{session}.json', '--session-id', session)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize('tool', ['claude', 'codex'])
def test_checkpoint_spills_and_lists_all_identities(tmp_path, tool):
    configure(tmp_path)
    output = checkpoint_output(tmp_path, 'A', tool, items())
    data = handoff(tmp_path, 'A')
    assert data['resume']['open_loops'] == items()[-4:][::-1]  # Newest first.
    assert data['spilled_count'] == 3
    assert 'Spilled 3' in output and 'limit 4' in output and 'checkpoint --durable' in output
    rows = listing(tmp_path, 'A')
    assert len(rows) == len({tuple(row['identity']) for row in rows}) == 7
    assert sum(row['spilled'] for row in rows) == 3


@pytest.mark.parametrize('writer', ['pre-compact', 'guard-decide', 'wrap'])
def test_each_writer_spills(tmp_path, writer):
    configure(tmp_path)
    checkpoint(tmp_path, 'A', 'codex', items=items())
    (tmp_path / 'A.json').unlink()
    if writer == 'wrap':
        data = checkpoint(tmp_path, 'A', 'codex', trigger='wrap')
    else:
        result = command(tmp_path, 'A', 'scripts/lib/handoff.py', writer,
                         payload={'session_id': 'A', 'cwd': str(tmp_path), 'trigger': 'auto',
                                  'transcript_path': str(tmp_path / 'codex/sessions/A.jsonl')})
        assert result.returncode == 0, result.stderr
        data = handoff(tmp_path, 'A')
    assert len(data['resume']['open_loops']) == 4
    assert data['spilled_count'] == 3


@pytest.mark.parametrize('provider', ['claude', 'codex'])
@pytest.mark.parametrize('writer', ['wrap', 'durable'])
def test_wrap_validation_accepts_ledger_retained_spilled_items(tmp_path, monkeypatch, provider, writer):
    from test_durable_checkpoint import invoke
    configure(tmp_path)
    monkeypatch.setenv('HIPPOCAMPUS_CONFIG', str(tmp_path / 'config.json'))
    source = items('fixture')
    rows = [dict(index=i, rule='R4', status='declined', reason='Keep for later') for i in range(7)]
    if writer == 'durable':
        result = invoke(tmp_path, provider, items=source, rows=rows,
                        profile=lambda _: {'name': 'fixture'})
        assert result.returncode == 1, result.stderr  # Durable filing still reports the unfiled items.
        carry, unsuccessful = json.loads((tmp_path / 'report.json').read_text())['errors']
        assert 'carry size 7' in carry  # Spilled items count toward the carry.
        assert unsuccessful.startswith('unsuccessful filing rows: 7')
        path = tmp_path / 'handoff.json'
    else:
        configure(tmp_path, 'report')
        checkpoint(tmp_path, 'fixture', provider, items=source)
        filing = tmp_path / 'filing.json'
        filing.write_text(json.dumps(rows))
        result = command(tmp_path, 'fixture', 'scripts/lib/checklist.py', 'file',
                         '--handoff', tmp_path / 'fixture.json', '--filing', filing, tool=provider)
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        configure(tmp_path)
        result = command(tmp_path, 'fixture', 'scripts/lib/handoff.py', 'checkpoint',
                         '--cwd', tmp_path, '--session-id', 'fixture', '--trigger', 'wrap',
                         payload=payload, tool=provider)
        assert result.returncode == 0, result.stderr
        path = tmp_path / 'fixture.json'
    data = json.loads(path.read_text())
    assert len(data['resume']['open_loops']) == 4 and data['spilled_count'] == 3
    checked = command(tmp_path, 'fixture', 'scripts/lib/checklist.py', 'wrap-check',
                      '--written-handoff', path, tool=provider)
    assert checked.returncode == 0, checked.stderr
    # The count alone must not excuse a lost copy or a different copy of an identity.
    written = data['resume']['open_loops']
    spilled = next(loop for loop in source if loop not in written)
    row = next(row for row in data['filing']['items'] if row['item'] == spilled)
    row['item'] = dict(spilled, disposition='Different disposition')
    path.write_text(json.dumps(data))
    checked = command(tmp_path, 'fixture', 'scripts/lib/checklist.py', 'wrap-check',
                      '--written-handoff', path, tool=provider)
    assert checked.returncode == 1 and 'retained item missing from handoff' in checked.stderr
    row['item'] = spilled
    path.write_text(json.dumps(data))
    (tmp_path / 'ledger/session-touched-paths.fixture.jsonl').unlink()
    checked = command(tmp_path, 'fixture', 'scripts/lib/checklist.py', 'wrap-check',
                      '--written-handoff', path, tool=provider)
    assert checked.returncode == 1 and 'retained item missing from handoff' in checked.stderr


@pytest.mark.parametrize('status', ['pending', 'failed', 'read failed', 'uncertain'])
def test_spill_preserves_real_filing_failures(tmp_path, monkeypatch, status):
    from test_durable_checkpoint import invoke, owned_ask_profile
    configure(tmp_path)
    monkeypatch.setenv('HIPPOCAMPUS_CONFIG', str(tmp_path / 'config.json'))
    source = [dict(loop, type='commitment', choices=['approve', 'defer']) for loop in items('fixture')]
    rows = [dict(index=i, rule='R3', status=status, error='Not ready') for i in range(7)]
    result = invoke(tmp_path, 'codex', items=source, rows=rows, profile=owned_ask_profile)
    assert result.returncode == 1, result.stderr
    checked = command(tmp_path, 'fixture', 'scripts/lib/checklist.py', 'wrap-check',
                      '--written-handoff', tmp_path / 'handoff.json',
                      '--user-profile', tmp_path / 'profile.json')
    assert checked.returncode == 1
    assert 'retained item missing from handoff' not in checked.stderr
    assert ('read failed: Not ready' if status == 'read failed' else 'still carried with bound ask') in checked.stderr


def test_pickup_preserves_every_identity_and_own_items_take_priority(tmp_path):
    configure(tmp_path)
    checkpoint(tmp_path, 'A', 'codex', items=items(count=5))
    result = command(tmp_path, 'B', 'skills/pickup/scripts/pickup.py', '--handoff', tmp_path / 'A.json')
    assert result.returncode == 0, result.stderr
    assert any('Spilled 1' in row['line'] and 'checkpoint --durable' in row['line']
               for row in json.loads(result.stdout)['briefing'])
    own = items('B', 2)
    data = checkpoint(tmp_path, 'B', 'codex', items=own)
    assert data['resume']['open_loops'] == own[::-1] + items(count=5)[-2:][::-1]
    assert len(listing(tmp_path, 'B')) == 7


def test_pickup_copies_all_seven_identities_from_a_handoff_with_three_spilled(tmp_path):
    configure(tmp_path)
    checkpoint(tmp_path, 'A', 'codex', items=items())
    before = {tuple(row['identity']) for row in listing(tmp_path, 'A')}
    result = command(tmp_path, 'B', 'skills/pickup/scripts/pickup.py', '--handoff', tmp_path / 'A.json')
    assert result.returncode == 0, result.stderr
    assert any('Spilled 3' in row['line'] for row in json.loads(result.stdout)['briefing'])
    checkpoint(tmp_path, 'B', 'codex')
    copied = listing(tmp_path, 'B')
    assert len(copied) == 7
    assert {tuple(row['identity']) for row in copied} == before


def test_settlements_restore_spilled_items_once(tmp_path):
    configure(tmp_path)
    first = checkpoint(tmp_path, 'A', 'codex', items=items())
    settled = [dict(loop, recorded=True) for loop in first['resume']['open_loops'][:2]]
    second = checkpoint(tmp_path, 'A', 'codex', items=settled)
    written = second['resume']['open_loops']
    assert len(written) == 4
    assert len([loop for loop in written if loop not in first['resume']['open_loops']]) == 2
    assert len(listing(tmp_path, 'A')) == 5


TWINS = [lesson(context='Same identity', disposition=disposition)
         for disposition in ('File the proposal', 'Discuss the proposal')]


def limit(tmp_path, value, mode='spill'):
    (tmp_path / 'config.json').write_text(json.dumps({'carry_limit': value, 'carry_limit_mode': mode}))


def latest_ledger_copies(tmp_path, session):
    rows = [json.loads(line) for line in (tmp_path / 'ledger' / f'session-touched-paths.{session}.jsonl')
            .read_text().splitlines() if line.strip()]
    return [row for row in rows if row.get('kind') == 'session_item'][-1]['items']


def test_spill_never_splits_an_identity(tmp_path):
    configure(tmp_path)
    fixed = [{'context': f'Unretained {i}', 'disposition': 'Keep'} for i in range(3)]
    checkpoint(tmp_path, 'A', 'codex', resume={'open_loops': fixed}, items=TWINS)
    data = handoff(tmp_path, 'A')
    # Three fixed loops leave one slot, too few for both copies, so neither is written.
    assert data['resume']['open_loops'] == fixed
    assert data['spilled_count'] == 2
    rows = [row for row in listing(tmp_path, 'A') if row['item'].get('type')]
    assert [row['item'] for row in rows] == TWINS
    assert all(row['spilled'] for row in rows)
    result = command(tmp_path, 'B', 'skills/pickup/scripts/pickup.py', '--handoff', tmp_path / 'A.json')
    assert result.returncode == 0, result.stderr
    checkpoint(tmp_path, 'B', 'codex')
    assert [row['item'] for row in listing(tmp_path, 'B')] == TWINS


def test_spill_keeps_whole_groups_in_priority_order(tmp_path):
    limit(tmp_path, 3)
    newest = [lesson(context='Newest', produced_at='2026-11-05T12:00:09Z', disposition=d)
              for d in ('First', 'Second')]
    older = lesson(context='Older', produced_at='2026-11-05T12:00:05Z')
    oldest = lesson(context='Oldest', produced_at='2026-11-05T12:00:01Z')
    data = checkpoint(tmp_path, 'A', 'codex', items=[oldest, older, *newest])
    assert data['resume']['open_loops'] == [*newest, older]
    assert data['spilled_count'] == 1
    assert [row['item'] for row in listing(tmp_path, 'A') if row['spilled']] == [oldest]


@pytest.mark.parametrize('tool', ['claude', 'codex'])
@pytest.mark.parametrize('where', ['open_loops', 'session_items'])
def test_resupplying_written_loops_keeps_every_copy(tmp_path, tool, where):
    limit(tmp_path, 1)
    first = checkpoint(tmp_path, 'A', tool, items=TWINS)
    written = first['resume']['open_loops']
    # A two-copy group cannot fit one slot, so both copies spill and the slot stays empty.
    assert written == [] and first['spilled_count'] == 2
    assert [row['item'] for row in listing(tmp_path, 'A')] == TWINS
    if where == 'open_loops':
        checkpoint(tmp_path, 'A', tool, resume={'open_loops': written})
    else:
        checkpoint(tmp_path, 'A', tool, items=written)
    assert [row['item'] for row in listing(tmp_path, 'A')] == TWINS
    assert latest_ledger_copies(tmp_path, 'A') == TWINS


@pytest.mark.parametrize('tool', ['claude', 'codex'])
def test_every_writer_keeps_spilled_copies_of_one_identity(tmp_path, tool):
    limit(tmp_path, 1)
    checkpoint(tmp_path, 'A', tool, items=TWINS)
    script = 'scripts/codex-hook.py' if tool == 'codex' else 'scripts/lib/handoff.py'
    payload = {'session_id': 'A', 'cwd': str(tmp_path), 'trigger': 'auto',
               'transcript_path': str(tmp_path / 'codex/sessions/A.jsonl')}

    def check():
        data = handoff(tmp_path, 'A')
        assert len(data['resume']['open_loops']) <= 1
        assert [row['item'] for row in listing(tmp_path, 'A')] == TWINS
        return data['resume']['open_loops']

    checkpoint(tmp_path, 'A', tool, resume={'open_loops': check()}, trigger='wrap')
    check()
    (tmp_path / 'A.json').unlink()
    result = command(tmp_path, 'A', script, 'guard-decide', payload=payload, tool=tool)
    assert result.returncode == 0, result.stderr
    check()
    for _ in range(2):
        result = command(tmp_path, 'A', script, 'pre-compact', payload=payload, tool=tool)
        assert result.returncode == 0, result.stderr
        check()
    checkpoint(tmp_path, 'A', tool, resume={'open_loops': check()})
    check()


def test_report_mode_writes_and_keeps_every_copy(tmp_path):
    limit(tmp_path, 1, 'report')
    written = checkpoint(tmp_path, 'A', 'codex', items=TWINS)['resume']['open_loops']
    assert written == TWINS
    data = checkpoint(tmp_path, 'A', 'codex', resume={'open_loops': written})
    assert data['resume']['open_loops'] == TWINS
    assert 'spilled_count' not in data


@pytest.mark.parametrize('mode', ['report', 'invalid'])
def test_report_and_invalid_mode_keep_every_item(tmp_path, mode):
    configure(tmp_path, mode)
    output = checkpoint_output(tmp_path, 'A', 'codex', items())
    assert len(handoff(tmp_path, 'A')['resume']['open_loops']) == 7
    assert ('Carry limit not checked:' if mode == 'invalid' else 'Carry size 7') in output


def test_unretained_loops_are_never_spilled(tmp_path):
    configure(tmp_path)
    loops = [{'context': f'Untyped {i}', 'disposition': 'Keep for review'} for i in range(5)]
    output = checkpoint_output(tmp_path, 'A', 'codex', items(), loops)
    assert handoff(tmp_path, 'A')['resume']['open_loops'] == loops
    assert 'Carry size 12' in output  # Five written and seven spilled.
    assert handoff(tmp_path, 'A')['spilled_count'] == 7


def test_sweep_offers_spilled_items(tmp_path, monkeypatch):
    configure(tmp_path)
    checkpoint(tmp_path, 'A', 'codex', items=items())
    assert handoff(tmp_path, 'A')['spilled_count'] == 3
    monkeypatch.setenv('HANDOFF_STATE_DIR', str(tmp_path))
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    monkeypatch.setenv('HIPPOCAMPUS_CONFIG', str(tmp_path / 'config.json'))
    sys.path.insert(0, str(ROOT / 'scripts/lib'))
    import sweep
    found = sweep.discover('all', sweep.settings(), datetime(2030, 1, 1, tzinfo=timezone.utc))
    candidate = next(row for row in found['candidates'] if row['session_id'] == 'A')
    assert candidate['abandoned']
    assert len(candidate['items']) == 7


def test_sweep_keeps_source_until_spilled_items_settle(sandbox):
    from test_sweep import report
    base, state, config, env = sandbox
    config.write_text(json.dumps({'carry_limit': 4, 'carry_limit_mode': 'spill',
        'sweep': {'report_location': str(base / 'reports')}}))
    env['HANDOFF_LEDGER_DIR'] = str(base / 'ledger')
    data = checkpoint(base, 'A', 'codex', items=items())
    data['written_at'] = '2020-01-01T00:00:00Z'
    data['resume']['session_history'][-1]['produced_at'] = data['written_at']
    path = state / 'A.json'
    path.write_text(json.dumps(data))
    os.utime(path, (1577836800, 1577836800))
    # Settle the written copies without changing the abandoned handoff snapshot.
    def settle(loops):
        receipts = base / 'receipts.jsonl'
        receipts.write_text(''.join(json.dumps({'identity': {
            'session_id': loop['session_id'], 'produced_at': loop['produced_at'],
            'type': loop['type'], 'text': loop['context']}, 'disposition': 'dropped',
            'reason': 'Fixture judgment complete', 'destination': None,
            'settled_at': '2026-12-01T00:00:00Z', 'settled_by': 'A'}) + '\n' for loop in loops))
        result = command(base, 'A', 'scripts/lib/handoff.py', 'settle-identity', '--receipts', receipts)
        assert result.returncode == 0, result.stderr
    settle(data['resume']['open_loops'])
    evidence = base / 'open.json'
    evidence.write_text(json.dumps({'session_ids': [], 'method': 'fixture inspection'}))
    _, result = report(sandbox, '--interactive', '--open-sessions', str(evidence))
    section = result['directories'][str(base)]
    assert len(section['filing_outcomes']) == 3
    assert section['handoffs_kept'] and not section['handoffs_archived']
    settle(items())
    _, result = report(sandbox, '--interactive', '--open-sessions', str(evidence))
    section = result['directories'][str(base)]
    assert section['handoffs_archived']


def test_codex_adapter_pre_compaction_writes_and_reports_spill(tmp_path):
    configure(tmp_path)
    checkpoint(tmp_path, 'A', 'codex', items=items())
    result = command(tmp_path, 'A', 'scripts/codex-hook.py', 'pre-compact',
                     payload={'session_id': 'A', 'cwd': str(tmp_path), 'trigger': 'auto',
                              'transcript_path': str(tmp_path / 'codex/sessions/A.jsonl')})
    assert result.returncode == 0, result.stderr
    assert len(handoff(tmp_path, 'A')['resume']['open_loops']) == 4
    assert 'Spilled 3' in json.loads(result.stdout)['systemMessage']


def test_codex_adapter_stop_prints_spill_without_a_stop_decision(tmp_path):
    configure(tmp_path)
    checkpoint(tmp_path, 'A', 'codex', items=items())
    (tmp_path / 'A.json').unlink()
    result = command(tmp_path, 'A', 'scripts/codex-hook.py', 'guard-decide',
                     payload={'session_id': 'A', 'cwd': str(tmp_path),
                              'transcript_path': str(tmp_path / 'codex/sessions/A.jsonl')})
    assert result.returncode == 0, result.stderr
    assert result.stdout == ''
    assert len(handoff(tmp_path, 'A')['resume']['open_loops']) == 4
    assert 'Spilled 3' in result.stderr


def test_report_mode_matches_absent_mode_for_checkpoint_and_lint(tmp_path):
    configure(tmp_path, 'report')
    explicit = checkpoint_output(tmp_path, 'A', 'codex', items())
    first_pickup = command(tmp_path, 'B', 'skills/pickup/scripts/pickup.py', '--handoff', tmp_path / 'A.json')
    first_lint = command(tmp_path, 'A', 'scripts/lib/handoff.py', 'lint', tmp_path / 'A.json')
    (tmp_path / 'config.json').write_text(json.dumps({'carry_limit': 4}))
    absent = checkpoint_output(tmp_path, 'A', 'codex', items())
    second_pickup = command(tmp_path, 'C', 'skills/pickup/scripts/pickup.py', '--handoff', tmp_path / 'A.json')
    second_lint = command(tmp_path, 'A', 'scripts/lib/handoff.py', 'lint', tmp_path / 'A.json')
    assert explicit == absent
    assert (first_lint.returncode, first_lint.stdout, first_lint.stderr) == (
        second_lint.returncode, second_lint.stdout, second_lint.stderr)
    assert 'spilled_count' not in handoff(tmp_path, 'A')
    assert first_pickup.returncode == second_pickup.returncode == 0
    assert ([row for row in json.loads(first_pickup.stdout)['briefing'] if row.get('source') == 'carry_limit']
            == [row for row in json.loads(second_pickup.stdout)['briefing'] if row.get('source') == 'carry_limit'])


def test_durable_files_spilled_rows_and_limits_final_handoff(tmp_path, monkeypatch):
    from test_durable_checkpoint import invoke
    configure(tmp_path)
    monkeypatch.setenv('HIPPOCAMPUS_CONFIG', str(tmp_path / 'config.json'))
    own = [dict(loop, type='open_loop', anchor={'ticket': 'example/project#1'})
           for loop in items('fixture')]
    first = invoke(tmp_path, 'codex', durable=False, items=own)
    assert first.returncode == 0, first.stderr
    assert json.loads((tmp_path / 'handoff.json').read_text())['spilled_count'] == 3
    rows = [{'index': i, 'rule': 'R2', 'status': 'pending', 'read_status': 'ok'} for i in (0, 1, 6)]
    result = invoke(tmp_path, 'codex', items=own, rows=rows)
    assert result.returncode == 0, result.stderr
    report = json.loads((tmp_path / 'report.json').read_text())
    assert len(report['filed']) == 3
    assert len(json.loads((tmp_path / 'store.json').read_text())) == 3
    assert all(row['receipt']['destination'] for row in report['filed'])
    data = json.loads((tmp_path / 'handoff.json').read_text())
    assert len(data['resume']['open_loops']) == 4
    assert all(loop not in data['resume']['open_loops'] for loop in (own[0], own[1], own[6]))


def test_spilled_ask_is_listed_by_the_report(tmp_path):
    limit(tmp_path, 1)
    owed = lesson(context='Owed choice', choices=['Apply', 'Decline'])
    data = checkpoint(tmp_path, 'A', 'codex', items=[owed, lesson(produced_at='2026-11-05T12:00:09Z')])
    assert owed not in data['resume']['open_loops'] and data['spilled_count'] == 1
    results = tmp_path / 'results.json'
    results.write_text(json.dumps([dict(id=step, status='carried' if step in ('record', 'persist') else 'run',
                                        writes=[]) for step in ['record', 'knowledge', 'lessons', 'persist', 'handoff']]))
    result = command(tmp_path, 'A', 'scripts/lib/checklist.py', 'report', '--handoff', tmp_path / 'A.json',
                     '--results', results)
    report = json.loads(result.stdout)
    assert [ask['text'] for ask in report['asks'] if ask.get('choices')] == ['Owed choice']


@pytest.mark.parametrize('tool', ['claude', 'codex'])
def test_an_item_the_wrap_keeps_is_never_spilled(tmp_path, tool):
    from test_retained_session_items import receipt, settle_identity, wrap_filing
    limit(tmp_path, 1)
    newer = lesson(context='Newer', produced_at='2026-11-05T12:00:09Z')
    checkpoint(tmp_path, 'A', tool, items=[lesson()])
    assert settle_identity(tmp_path, [receipt(lesson())], tool)[0] == 0
    data = handoff(tmp_path, 'A')
    data['resume']['open_loops'] = [lesson(), newer]
    (tmp_path / 'A.json').write_text(json.dumps(data))
    kept = wrap_filing(tmp_path, 'A', tool, *({'index': i, 'rule': 'R4', 'status': 'declined',
                                               'reason': 'The user wants to discuss it first.'} for i in (0, 1)))
    result = command(tmp_path, 'A', 'scripts/lib/handoff.py', 'checkpoint', '--cwd', tmp_path,
                     '--session-id', 'A', '--trigger', 'wrap', tool=tool, payload=kept)
    assert result.returncode == 0, result.stderr
    assert lesson() in handoff(tmp_path, 'A')['resume']['open_loops']


def pickup_with_record_read(tmp_path, session, handoff_path):
    profile = tmp_path / 'read-profile.md'
    profile.write_text('```checklist-profile\n' + json.dumps({
        'name': 'user', 'record_read': {'command': '/read-work'}}) + '\n```\n')
    env = os.environ | {'HANDOFF_LEDGER_DIR': str(tmp_path / 'ledger'), 'HIPPOCAMPUS_CONFIG': str(tmp_path / 'config.json'),
                        'CHECKLIST_USER_PROFILE': str(profile), 'HOME': str(tmp_path),
                        'HANDOFF_PATH': str(tmp_path / f'{session}.json'), 'CLAUDE_SESSION_ID': session,
                        'CLAUDE_CODE_SESSION_ID': session, 'CLAUDE_CODE_ENTRYPOINT': 'cli'}
    result = subprocess.run([sys.executable, str(ROOT / 'skills/pickup/scripts/pickup.py'), '--handoff', str(handoff_path)],
                            text=True, capture_output=True, env=env, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_pickup_requests_ticket_status_for_spilled_and_written_loops(tmp_path):
    configure(tmp_path)
    anchored = [dict(loop, type='open_loop', anchor={'ticket': f'work:{i}'}) for i, loop in enumerate(items())]
    data = checkpoint(tmp_path, 'A', 'codex', items=anchored)
    assert data['spilled_count'] == 3
    spilled = [loop['anchor']['ticket'] for loop in anchored if loop not in data['resume']['open_loops']]
    report = pickup_with_record_read(tmp_path, 'B', tmp_path / 'A.json')
    references = report['record_read']['requests']['ticket_status']['references']
    assert set(spilled) <= set(references)
    assert sorted(references) == sorted(f'work:{i}' for i in range(7))


def test_carried_items_numbers_match_the_listing_after_filtering(tmp_path):
    from test_retained_session_items import receipt, settle_identity
    configure(tmp_path)
    settled = lesson(context='Settled first')
    data = checkpoint(tmp_path, 'A', 'codex', items=[settled, *items(count=5)])
    assert settle_identity(tmp_path, [receipt(settled)], 'codex')[0] == 0
    empty = {'context': '', 'disposition': 'Keep for review'}
    data['resume']['open_loops'] = [settled, empty, *data['resume']['open_loops'][1:]]
    (tmp_path / 'A.json').write_text(json.dumps(data))
    rows = listing(tmp_path, 'A')
    assert settled not in [row['item'] for row in rows]
    # The listing position is the filing index, so an empty loop is named by that position.
    assert rows[0]['item'] == empty and rows[0]['identity'][-1] == 'open_loops[0]'
    assert len(rows) == 6 and len({tuple(row['identity']) for row in rows}) == 6


@pytest.mark.parametrize('provider', ['claude', 'codex'])
def test_durable_final_write_keeps_every_copy_of_a_spilled_identity(tmp_path, monkeypatch, provider):
    from test_durable_checkpoint import DUE, bare, invoke
    limit(tmp_path, 1)
    monkeypatch.setenv('HIPPOCAMPUS_CONFIG', str(tmp_path / 'config.json'))
    twins = [dict(twin, session_id='fixture') for twin in TWINS]
    assert invoke(tmp_path, provider, durable=False, items=twins).returncode == 0
    data = json.loads((tmp_path / 'handoff.json').read_text())
    assert data['resume']['open_loops'] == [] and data['spilled_count'] == 2
    rows = [{'index': i, 'status': 'pending', 'reason': 'Discuss with the user first', 'due': DUE} for i in (0, 1)]
    result = invoke(tmp_path, provider, items=[], loops=twins, rows=rows)
    assert result.returncode == 1 and 'carry size 2' in result.stderr, result.stderr  # Over the limit of 1.
    final = json.loads((tmp_path / 'handoff.json').read_text())
    assert len(final['resume']['open_loops']) <= 1
    listed = command(tmp_path, 'fixture', 'scripts/lib/handoff.py', 'carried-items',
                     '--path', tmp_path / 'handoff.json', '--session-id', 'fixture')
    assert listed.returncode == 0, listed.stderr
    assert bare([row['item'] for row in json.loads(listed.stdout)]) == twins
    assert bare(latest_ledger_copies(tmp_path, 'fixture')) == twins


# hippocampus#621: a spilled handoff's hidden copies that their own values settle.

PLAN = 'route through improve-harness'
TERMINAL_COPIES = [
    ({'disposition': 'applied'}, 'disposition', 'applied', 'applied'),
    ({'disposition': 'applied: committed abc123'}, 'disposition', 'applied', 'applied: committed abc123'),
    ({'status': 'done'}, 'status', 'done', 'done'),
    ({'status': 'completed: all nodes'}, 'status', 'done', 'completed: all nodes'),
]


def hidden_lesson(session='A', **changes):
    return lesson(session, **{'context': 'Fixture terminal copy', 'produced_at': '2026-11-05T13:00:00Z', **changes})


def test_a_close_words_the_receipt_by_value_and_counts_one_already_settled(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'scripts/lib'))
    import sweep
    rows = [{'item': hidden_lesson(disposition='applied', recorded=True)}]
    path = str(tmp_path / 'settled.jsonl')
    [first] = sweep.close_copies(rows, 'sweep', path).values()
    assert first['disposition'] == 'applied' and first['settled_by'] == 'sweep'
    [again] = sweep.close_copies(rows, 'filing-catchup:fixture', path).values()
    assert again == first


def age(path, data, written_at='2020-01-01T00:00:00Z'):
    data['written_at'] = written_at
    data['resume']['session_history'][-1].update(session_id=data['subject']['session_id'], produced_at=written_at)
    path.write_text(json.dumps(data))
    when = datetime.fromisoformat(written_at.replace('Z', '+00:00')).timestamp()
    os.utime(path, (when, when))


def ledger_row(base, session, *copies):
    identity = [copies[0][key] for key in ('session_id', 'produced_at', 'type', 'context')]
    with (base / 'ledger' / f'session-touched-paths.{session}.jsonl').open('a') as stream:
        stream.write(json.dumps({'kind': 'session_item', 'identity': identity, 'items': list(copies)}) + '\n')


def spilled(sandbox, tool, session='A', loops=None, **checkpoint_args):
    base, state, config, env = sandbox
    config.write_text(json.dumps({'carry_limit': 4, 'carry_limit_mode': 'spill',
                                  'sweep': {'report_location': str(base / 'reports'), 'idle_days': 1}}))
    env['HANDOFF_LEDGER_DIR'] = str(base / 'ledger')
    data = checkpoint(base, session, tool, items=items(session) if loops is None else loops, **checkpoint_args)
    age(state / f'{session}.json', data)
    return state / f'{session}.json'


def inspect(sandbox, *args):
    return {row['session_id']: row for row in
            json.loads(sweep_command(sandbox, 'inspect', '--scope', 'all', *args).stdout)['candidates']}


def open_evidence(base, *sessions):
    path = base / 'open.json'
    path.write_text(json.dumps({'session_ids': list(sessions), 'method': 'fixture inspection'}))
    return ['--open-sessions', str(path)]


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('fields,field,word,value', TERMINAL_COPIES)
def test_sweep_inspect_lists_a_hidden_terminal_copy_apart_from_items(sandbox, tool, fields, field, word, value):
    base = sandbox[0]
    path = spilled(sandbox, tool)
    before = inspect(sandbox)['A']
    assert before['terminal_closed'] == []
    copy = hidden_lesson(**fields)
    ledger_row(base, 'A', copy)
    candidate = inspect(sandbox)['A']
    [row] = candidate['terminal_closed']
    assert (row['item'], row['field'], row['word'], row['value']) == (copy, field, word, value)
    assert row['identity']['text'] == copy['context']
    assert candidate['items'] == before['items']
    decisions = base / 'decisions.json'
    decisions.write_text(json.dumps([{'handoff': str(path), 'identity': row['identity'], 'rule': 'R6'}]))
    refused = sweep_command(sandbox, 'run', '--scope', 'all', '--decisions', str(decisions), code=1)
    assert 'unknown decision identity' in refused.stderr
    assert inspect(sandbox, *open_evidence(base, 'A'))['A']['terminal_closed'] == []
    age(path, json.loads(path.read_text()), datetime.now(timezone.utc).isoformat())
    young = inspect(sandbox)['A']
    assert not young['abandoned'] and young['terminal_closed'] == []


@pytest.mark.parametrize('tool', TOOLS)
def test_watch_only_lists_and_counts_without_a_receipt(sandbox, tool):
    base = sandbox[0]
    path = spilled(sandbox, tool)
    ledger_row(base, 'A', hidden_lesson(disposition='applied: committed abc123'))
    _, result = report(sandbox)
    section = result['directories'][str(base)]
    [row] = section['terminal_closed']
    assert (row['source_handoff'], row['outcome'], row['word'], row['value']) == (
        str(path), 'dry run', 'applied', 'applied: committed abc123')
    assert section['handoffs_kept'][0]['terminal_closed'] == 1
    assert store(base) == []


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('fields,field,word,value', TERMINAL_COPIES)
def test_act_closes_with_one_receipt_and_keeps_an_unfinished_handoff(sandbox, tool, fields, field, word, value):
    base = sandbox[0]
    path = spilled(sandbox, tool)
    ledger_row(base, 'A', hidden_lesson(**fields))
    profile = act_profile(sandbox)
    _, result = report(sandbox, '--user-profile', str(profile))
    section = result['directories'][str(base)]
    [row] = section['terminal_closed']
    [written] = store(base)
    assert row['outcome'] == 'closed' and row['receipt'] == written
    assert (written['disposition'], written['destination'], written['settled_by']) == (word, None, 'sweep')
    assert written['reason'] == f"carried with {field} '{value}'; no filing step in this session settled it"
    assert section['handoffs_kept'][0]['terminal_closed'] == 1 and path.exists()
    candidate = inspect(sandbox)['A']
    assert candidate['terminal_closed'] == []
    assert 'Fixture terminal copy' not in [item['identity']['text'] for item in candidate['items']]
    report(sandbox, '--user-profile', str(profile))
    assert store(base) == [written]


@pytest.mark.parametrize('tool', TOOLS)
def test_act_with_nothing_to_judge_closes_archives_and_stays_closed_for_pickup(sandbox, tool):
    base, state, _, _ = sandbox
    path = spilled(sandbox, tool)
    code, _ = settle_identity(base, [receipt(item) for item in items()], tool)
    assert code == 0
    copy = hidden_lesson(disposition='applied')
    ledger_row(base, 'A', copy)
    profile = act_profile(sandbox)
    _, result = report(sandbox, '--user-profile', str(profile))
    section = result['directories'][str(base)]
    [archived] = section['handoffs_archived']
    assert archived['terminal_closed'] == 1 and not path.exists()
    closed = [row for row in store(base) if row['settled_by'] == 'sweep']
    assert [row['identity']['text'] for row in closed] == [copy['context']]
    (base / 'A.json').write_text((state / 'archive/A.json').read_text())
    assert not pickup_report(base, 'B', 'A', tool).get('terminal_closed')
    successor = checkpoint(base, 'B', tool)
    assert copy['context'] not in [loop['context'] for loop in successor['resume']['open_loops']]
    assert len(store(base)) == 8
    listed = command(base, 'A', 'scripts/lib/handoff.py', 'carried-items', '--path', base / 'A.json',
                     '--session-id', 'A', tool=tool)
    assert copy['context'] not in [row['item']['context'] for row in json.loads(listed.stdout)]

    # Undo restores the archive and leaves the receipts, listing none of them.
    output = json.loads(sweep_command(sandbox, 'undo', '--run-id', result['run_id'], '--user-started').stdout)
    assert output['work'] == [] and len(output['archive_restorations']) == 1
    results = base / 'reversals.json'
    results.write_text('[]')
    sweep_command(sandbox, 'complete-undo', '--run-id', result['run_id'], '--results', str(results))
    assert path.exists() and len(store(base)) == 8


@pytest.mark.parametrize('tool', TOOLS)
def test_a_failed_receipt_write_keeps_the_handoff_and_reports_the_store(sandbox, tool):
    base = sandbox[0]
    path = spilled(sandbox, tool)
    ledger_row(base, 'A', hidden_lesson(disposition='applied'))
    (base / 'ledger/settled-identities.jsonl').mkdir()
    profile = act_profile(sandbox)
    _, result = report(sandbox, '--user-profile', str(profile))
    [error] = result['errors']
    assert 'settled-identities.jsonl' in error['path']
    section = result['directories'][str(base)]
    assert section['terminal_closed'][0]['outcome'] == 'dry run'
    assert section['handoffs_kept'][0]['terminal_closed'] == 1 and path.exists()
    assert {row['outcome'] for row in section['filing_outcomes']} == {'pending judgment'}


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('fields', [
    {}, {'disposition': 'applied: not yet on mini'}, {'disposition': 'applied', 'status': 'open'},
    {'disposition': 'applied', 'status': 'waiting', 'anchor': {'ask': 'fixture-1'}},
    {'disposition': 'recorded on ticket'}])
def test_an_unsettled_hidden_value_is_offered_as_an_item(sandbox, tool, fields):
    base = sandbox[0]
    spilled(sandbox, tool)
    copy = hidden_lesson(**fields)
    ledger_row(base, 'A', copy)
    candidate = inspect(sandbox)['A']
    assert copy in [row['item'] for row in candidate['items']] and candidate['terminal_closed'] == []
    report(sandbox, '--user-profile', str(act_profile(sandbox)))
    assert store(base) == []


@pytest.mark.parametrize('tool', TOOLS)
def test_an_open_copy_in_the_same_ledger_keeps_the_identity_open(sandbox, tool):
    base = sandbox[0]
    spilled(sandbox, tool)
    ledger_row(base, 'A', hidden_lesson(disposition='applied: committed abc123'), hidden_lesson())
    candidate = inspect(sandbox)['A']
    texts = [row['identity']['text'] for row in candidate['items']]
    assert texts.count('Fixture terminal copy') == 1 and candidate['terminal_closed'] == []
    report(sandbox, '--user-profile', str(act_profile(sandbox)))
    assert store(base) == []


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('other_is_open', [False, True])
def test_an_open_copy_in_another_handoff_keeps_the_identity_open(sandbox, tool, other_is_open):
    base, state, _, _ = sandbox
    spilled(sandbox, tool)
    ledger_row(base, 'A', hidden_lesson(disposition='applied'))
    other = json.loads((state / 'A.json').read_text())
    other.pop('spilled_count')
    other['subject']['session_id'] = 'B'
    other['resume']['open_loops'] = [hidden_lesson()]
    age(state / 'B.json', other)
    evidence = open_evidence(base, *(['B'] if other_is_open else []))
    candidates = inspect(sandbox, *evidence)
    assert candidates['A']['terminal_closed'] == []
    assert [row['item'] for row in candidates['B']['items']] == [hidden_lesson()]
    report(sandbox, '--user-profile', str(act_profile(sandbox)), *evidence)
    assert store(base) == []


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('where', ['open_loops', 'ledger'])
def test_an_open_copy_in_an_unreadable_handoff_keeps_the_identity_open(sandbox, tool, where):
    base, state, _, _ = sandbox
    spilled(sandbox, tool)
    ledger_row(base, 'A', hidden_lesson(disposition='applied'))
    other = json.loads((state / 'A.json').read_text())
    other.pop('spilled_count')
    other['subject']['session_id'] = 'B'
    other['resume']['open_loops'] = ['not an object']
    if where == 'ledger':
        ledger_row(base, 'B', hidden_lesson())
    else:
        other['resume']['open_loops'].append(hidden_lesson())
    age(state / 'B.json', other)
    assert inspect(sandbox)['A']['terminal_closed'] == []
    report(sandbox, '--user-profile', str(act_profile(sandbox)))
    assert store(base) == []


@pytest.mark.parametrize('tool', TOOLS)
def test_a_judged_copy_elsewhere_keeps_its_evidence_receipt(sandbox, tool):
    base, state, _, _ = sandbox
    spilled(sandbox, tool)
    copy = hidden_lesson(disposition='applied')
    ledger_row(base, 'A', copy)
    other = json.loads((state / 'A.json').read_text())
    other.pop('spilled_count')
    other['subject']['session_id'] = 'B'
    other['resume']['open_loops'] = [copy]
    age(state / 'B.json', other)
    [offered] = inspect(sandbox)['B']['items']
    judged = base / 'judged.json'
    judged.write_text(json.dumps([{'handoff': str(state / 'B.json'), 'identity': offered['identity'],
                                   'rule': 'R1', 'read_status': 'ok', 'destination': 'AGENTS.md'}]))
    profile = act_profile(sandbox)
    _, result = report(sandbox, '--decisions', str(judged), '--user-profile', str(profile))
    assert 'terminal_closed' not in result['directories'][str(base)]
    [written] = store(base)
    assert (written['destination'], written['reason']) == ('AGENTS.md', 'already in place under R1')


@pytest.mark.parametrize('tool', TOOLS)
def test_artifacts_untyped_and_receipted_copies_are_never_closed(sandbox, tool):
    base = sandbox[0]
    path = spilled(sandbox, tool)
    artifact = {'type': 'artifact', 'context': 'Fixture artifact', 'session_id': 'A',
                'produced_at': '2026-11-05T13:00:00Z', 'location': 'notes.md', 'disposition': 'keep',
                'status': 'done'}
    untyped = {'context': 'Fixture untyped loop', 'disposition': 'done'}
    receipted = hidden_lesson(context='Fixture receipted', disposition='applied')
    data = json.loads(path.read_text())
    data['resume']['open_loops'] += [artifact, untyped, receipted]
    age(path, data)
    assert settle_identity(base, [receipt(receipted)], tool)[0] == 0
    candidate = inspect(sandbox)['A']
    offered = [row['item'] for row in candidate['items']]
    assert artifact in offered and untyped in offered and receipted not in offered
    assert candidate['terminal_closed'] == []


@pytest.mark.parametrize('tool', TOOLS)
def test_an_unspilled_handoff_offers_its_terminal_copies_as_before(sandbox, tool):
    from test_record_writes import store as writer
    base, state, config, env = sandbox
    env['HANDOFF_LEDGER_DIR'] = str(base / 'ledger')
    config.write_text(json.dumps({'carry_limit_mode': 'report', 'sweep': {'report_location': str(base / 'reports')}}))
    data = checkpoint(base, 'A', tool)
    loops = [hidden_lesson(disposition='applied: committed abc123'),
             {'type': 'decision', 'context': 'Fixture decision', 'session_id': 'A',
              'produced_at': '2026-11-05T13:00:00Z', 'disposition': 'filed', 'entry': 'record',
              'author': 'Fixture user', 'author_role': 'user', 'location': 'fixture thread',
              'decision_record': {'title': 'Fixture', 'scope': {'area': 'fixture'}, 'text': 'Do it', 'options': [],
                                  'why': 'Fixture reason'}}]
    assert not data.get('spilled_count')
    data['resume']['open_loops'] = loops
    age(state / 'A.json', data)
    candidate = inspect(sandbox)['A']
    assert [row['item'] for row in candidate['items']] == loops and candidate['terminal_closed'] == []
    profile = base / 'decisions-profile.json'
    profile.write_text(json.dumps({'name': 'fixture', 'record_writes': {'decisions': writer(base, name='decided')}}))
    filed = base / 'filed.json'
    filed.write_text(json.dumps([{'handoff': str(state / 'A.json'), 'identity': candidate['items'][1]['identity'],
                                  'rule': 'R1', 'read_status': 'ok', 'reason': 'Claimed filed'}]))
    _, result = report(sandbox, '--decisions', str(filed), '--user-profile', str(profile))
    assert 'terminal_closed' not in result['directories'][str(base)]
    requests = (base / 'decided.requests.jsonl').read_text().splitlines()
    assert [json.loads(line)['operation'] for line in requests] == ['lookup']


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('broken', ['json', 'symlink'])
def test_unreadable_handoff_holds_terminal_copy(sandbox, tool, broken):
    base, state, _, _ = sandbox
    path = spilled(sandbox, tool)
    ledger_row(base, 'A', hidden_lesson(disposition='applied'))
    bad = state / 'B.json'
    if broken == 'json':
        bad.write_text('{')
    else:
        bad.symlink_to(path)
    [row] = inspect(sandbox)['A']['terminal_closed']
    assert str(bad) in row['reason']
    _, result = report(sandbox, '--user-profile', str(act_profile(sandbox)))
    section = result['directories'][str(base)]
    assert section['terminal_closed'][0]['outcome'] == 'dry run'
    assert str(bad) in section['terminal_closed'][0]['reason']
    assert section['handoffs_kept'] and path.exists() and store(base) == []


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('where', ['open_loops', 'ledger'])
def test_scoped_sweep_checks_open_copy_in_other_directory(sandbox, tool, where):
    base, state, _, _ = sandbox
    spilled(sandbox, tool)
    ledger_row(base, 'A', hidden_lesson(disposition='applied'))
    other = json.loads((state / 'A.json').read_text())
    other.pop('spilled_count')
    other['subject']['session_id'] = 'B'
    other['subject']['working_directory'] = str(base / 'other')
    other['resume']['open_loops'] = [hidden_lesson()] if where == 'open_loops' else []
    if where == 'ledger':
        ledger_row(base, 'B', hidden_lesson())
    age(state / 'B.json', other)
    output = json.loads(sweep_command(sandbox, 'inspect', '--scope', str(base)).stdout)
    assert [row['session_id'] for row in output['candidates']] == ['A']
    assert output['candidates'][0]['terminal_closed'] == []
    assert str(state / 'B.json') not in json.dumps(output)
