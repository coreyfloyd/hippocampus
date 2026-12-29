"""Pickup filing settles inherited items through the durable checkpoint; the carry limit reports the rest."""
from decision_fixture import complete_user_decision
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest
from test_record_writes import store

ROOT = Path(__file__).resolve().parents[1]
STAMP = '2026-11-0{}T12:00:00Z'


def env(tmp_path, session, tool):
    """Each command runs with test-owned state and configuration only."""
    sessions = tmp_path / 'codex/sessions'
    sessions.mkdir(parents=True, exist_ok=True)
    (sessions / f'{session}.jsonl').write_text(json.dumps({'type': 'session_meta',
        'payload': {'id': session, 'source': 'cli'}}) + '\n')
    base = {k: v for k, v in os.environ.items() if k not in (
        'HIPPOCAMPUS_CONFIG', 'CHECKLIST_USER_PROFILE', 'CLAUDE_SESSION_ID', 'CLAUDE_CODE_SESSION_ID',
        'CODEX_THREAD_ID', 'HANDOFF_PATH')}
    identity = {'CODEX_THREAD_ID': session} if tool == 'codex' else {'CLAUDE_SESSION_ID': session}
    return base | identity | {'HOME': str(tmp_path / 'home'), 'XDG_CONFIG_HOME': str(tmp_path / 'config'),
        'HANDOFF_STATE_DIR': str(tmp_path / 'state'), 'HANDOFF_LEDGER_DIR': str(tmp_path / 'ledger'),
        'HANDOFF_PATH': str(tmp_path / f'{session}.json'), 'CODEX_HOME': str(tmp_path / 'codex'),
        'CLAUDE_CODE_ENTRYPOINT': 'cli', 'HANDOFF_ENTRYPOINT': 'cli', 'HIPPOCAMPUS_HARNESS': tool}


def run(tmp_path, session, script, *args, payload=None, tool='codex'):
    return subprocess.run([sys.executable, str(ROOT / script), *map(str, args)],
        input=json.dumps(payload) if payload is not None else None,
        text=True, capture_output=True, env=env(tmp_path, session, tool), cwd=tmp_path)


def configure(tmp_path, config=None, profile=None):
    folder = tmp_path / 'config/hippocampus'
    folder.mkdir(parents=True, exist_ok=True)
    if config is not None:
        (folder / 'config.json').write_text(json.dumps(config))
    if profile is not None:
        (folder / 'checklist-profile.md').write_text('```checklist-profile\n' + json.dumps(profile) + '\n```\n')


def item(session, number, **extra):
    return {'type': 'progress', 'context': f'{session} item {number}', 'session_id': session,
            'produced_at': STAMP.format(number), 'disposition': 'File in the fixture record', **extra}


def identity(loop):
    return (loop['session_id'], loop['produced_at'], loop['type'], loop['context'])


def checkpoint(tmp_path, session, items=(), loops=(), tool='codex', extra=()):
    payload = {'resume': {'headline': 'Work', 'next_action': 'Continue', 'open_loops': list(loops),
        'session_summary': f'Implemented {session}.'}, 'session_items': list(items)}
    if '--durable' in extra:
        payload['decision_capture'] = {'found': 0, 'reason': 'No user decision in this fixture'}
    return run(tmp_path, session, 'scripts/lib/handoff.py', 'checkpoint', '--cwd', tmp_path,
               '--session-id', session, *extra, payload=payload, tool=tool)


def handoff(tmp_path, session):
    return json.loads((tmp_path / f'{session}.json').read_text())


def pickup(tmp_path, session, source, tool='codex'):
    result = run(tmp_path, session, 'skills/pickup/scripts/pickup.py', '--handoff', tmp_path / f'{source}.json',
                 tool=tool)
    assert result.returncode == 0, result.stderr + result.stdout
    report = json.loads(result.stdout)
    assert 'error' not in report, report
    return report


def ledger(tmp_path, session):
    path = tmp_path / f'ledger/session-touched-paths.{session}.jsonl'
    return [json.loads(line) for line in path.read_text().splitlines()]


def carried(tmp_path, session):
    return [tuple(row['identity']) for row in ledger(tmp_path, session) if row['kind'] == 'session_item']


def chain(tmp_path, a=3, b=2, tool='codex'):
    """A writes `a` items; B resumes A and adds `b`; returns every item."""
    a_items = [item('A', n) for n in range(1, a + 1)]
    b_items = [item('B', n) for n in range(1, b + 1)]
    assert checkpoint(tmp_path, 'A', a_items, tool=tool).returncode == 0
    pickup(tmp_path, 'B', 'A', tool)
    assert checkpoint(tmp_path, 'B', b_items, tool=tool).returncode == 0
    return a_items + b_items


def settle(tmp_path, items):
    """Receipts recorded by another session, after B's handoff was written."""
    path = tmp_path / 'receipts.jsonl'
    path.write_text(''.join(json.dumps({'identity': {'session_id': i['session_id'], 'produced_at': i['produced_at'],
        'type': i['type'], 'text': i['context']}, 'disposition': 'filed', 'reason': 'Filed elsewhere',
        'destination': 'tickets:elsewhere', 'settled_at': '2026-11-20T12:00:00Z', 'settled_by': 'X'}) + '\n'
        for i in items))
    result = run(tmp_path, 'X', 'scripts/lib/handoff.py', 'settle-identity', '--receipts', path)
    assert result.returncode == 0, result.stderr


def profile(tmp_path, **writes):
    modes = writes or {'tickets': 'ok'}
    return {'name': 'user', 'record_writes': {kind: store(tmp_path, mode, kind) for kind, mode in modes.items()}}


def filing_lines(report):
    return [row['line'] for row in report['briefing'] if row.get('source') == 'pickup_filing']


def receipts(tmp_path, kind='tickets'):
    path = tmp_path / f'{kind}.json'
    return json.loads(path.read_text()) if path.exists() else []


def durable(tmp_path, session, loops, rows, tool='codex'):
    (tmp_path / 'rows.json').write_text(json.dumps(rows))
    return checkpoint(tmp_path, session, loops=loops, tool=tool, extra=(
        '--durable', '--user-profile', tmp_path / 'config/hippocampus/checklist-profile.md',
        '--filing', tmp_path / 'rows.json', '--report', tmp_path / 'report.json'))


def row(index):
    return {'index': index, 'rule': 'R2', 'status': 'pending', 'read_status': 'ok'}


# S1: a resumed session files what it inherited.

def test_pickup_leaves_out_settled_and_recorded_inherited_items(tmp_path):
    configure(tmp_path, {'pickup': {'filing': True}}, profile(tmp_path))
    items = chain(tmp_path, 3, 3)
    settle(tmp_path, items[:2])
    data = handoff(tmp_path, 'B')
    recorded = next(l for l in data['resume']['open_loops'] if identity(l) == identity(items[2]))
    recorded['recorded'] = True
    (tmp_path / 'B.json').write_text(json.dumps(data))
    report = pickup(tmp_path, 'C', 'B')
    assert sorted(carried(tmp_path, 'C')) == sorted(identity(i) for i in items[3:])
    assert report['inherited_to_file']['count'] == 3


@pytest.mark.parametrize('tool', ['claude', 'codex'])
def test_pickup_names_inherited_items_to_file_only_when_filing_is_on(tmp_path, tool):
    configure(tmp_path, {'pickup': {'filing': True}}, profile(tmp_path))
    items = chain(tmp_path, 2, 1, tool)
    report = pickup(tmp_path, 'C', 'B', tool)
    assert report['inherited_to_file']['count'] == 3
    assert sorted(identity(i) for i in report['inherited_to_file']['items']) == sorted(identity(i) for i in items)
    configure(tmp_path, {'pickup': {'filing': False}})
    assert 'inherited_to_file' not in pickup(tmp_path, 'D', 'B', tool)


@pytest.mark.parametrize('tool', ['claude', 'codex'])
def test_durable_checkpoint_after_pickup_settles_every_filed_item(tmp_path, tool):
    configure(tmp_path, {'pickup': {'filing': True}}, profile(tmp_path))
    chain(tmp_path, 2, 1, tool)
    report = pickup(tmp_path, 'C', 'B', tool)
    loops = report['inherited_to_file']['items']
    result = durable(tmp_path, 'C', loops, [row(i) for i in range(3)], tool)
    assert result.returncode == 0, result.stderr + result.stdout
    assert len(receipts(tmp_path)) == 3
    assert [l for l in handoff(tmp_path, 'C')['resume']['open_loops'] if l.get('session_id') != 'C'] == []
    assert pickup(tmp_path, 'D', 'C', tool)['inherited_to_file'] == {'count': 0, 'items': []}
    # A later checkpoint by the same session does not restore or refile them.
    assert checkpoint(tmp_path, 'C', tool=tool).returncode == 0
    assert handoff(tmp_path, 'C')['resume']['open_loops'] == []
    assert len(receipts(tmp_path)) == 3


@pytest.mark.parametrize('case', ['no profile', 'no record writes', 'no ask owner'])
def test_missing_filing_prerequisite_files_nothing_and_carries_everything(tmp_path, case):
    if case == 'no profile':
        configure(tmp_path, {'pickup': {'filing': True}})
    elif case == 'no record writes':
        configure(tmp_path, {'pickup': {'filing': True}}, {'name': 'user'})
    else:
        configure(tmp_path, {'pickup': {'filing': True}},
                  {**profile(tmp_path, decisions='ok'), 'ask': {'command': '/ask'}})
    items = [item('A', 1), item('A', 2)]
    if case == 'no ask owner':
        items.append(item('A', 3, choices=['approve', 'decline']))
    assert checkpoint(tmp_path, 'A', items).returncode == 0
    report = pickup(tmp_path, 'B', 'A')
    [line] = filing_lines(report)
    assert {'no profile': 'user profile', 'no record writes': 'record write',
            'no ask owner': 'ask owner'}[case] in line
    assert not report.get('inherited_to_file')
    assert sorted(carried(tmp_path, 'B')) == sorted(identity(i) for i in items)


# S2: nothing lost.

def test_unfiled_inherited_items_stay_carried_once(tmp_path):
    configure(tmp_path, {'pickup': {'filing': True}}, profile(tmp_path, tickets='ok', documents='failed'))
    items = [item('A', 1), item('A', 2, record_kind='documents'), item('A', 3)]
    assert checkpoint(tmp_path, 'A', items).returncode == 0
    loops = pickup(tmp_path, 'B', 'A')['inherited_to_file']['items']
    result = durable(tmp_path, 'B', loops, [row(0), row(1)])
    assert result.returncode == 1
    assert len(receipts(tmp_path)) == 1
    written = [identity(l) for l in handoff(tmp_path, 'B')['resume']['open_loops']]
    assert sorted(written) == sorted(identity(i) for i in items[1:])
    report = json.loads((tmp_path / 'report.json').read_text())
    assert 'store refused' in json.dumps(report)
    assert report['carried_without_row'] == [{'session_id': 'A', 'produced_at': items[2]['produced_at'],
                                              'type': 'progress', 'text': 'A item 3'}]


def test_every_copy_of_an_inherited_identity_stays_carried(tmp_path):
    configure(tmp_path, {'pickup': {'filing': True}}, profile(tmp_path))
    first = item('A', 1)
    second = dict(first, disposition='Keep for the second ask')  # same identity, another copy
    other = item('A', 2)
    assert checkpoint(tmp_path, 'A', [first, second, other]).returncode == 0
    to_file = pickup(tmp_path, 'B', 'A')['inherited_to_file']
    assert to_file['count'] == 2
    loops = to_file['items']
    result = durable(tmp_path, 'B', loops, [row(loops.index(other))])
    assert result.returncode == 0, result.stderr
    assert json.loads((tmp_path / 'report.json').read_text())['errors'] == []
    assert len(receipts(tmp_path)) == 1
    written = handoff(tmp_path, 'B')['resume']['open_loops']
    assert written.count(first) == 1 and written.count(second) == 1 and len(written) == 2
    later = pickup(tmp_path, 'C', 'B')['inherited_to_file']['items']
    assert later.count(first) == 1 and later.count(second) == 1


def test_every_write_failing_keeps_the_handoff_and_every_item(tmp_path):
    configure(tmp_path, {'pickup': {'filing': True}}, profile(tmp_path, tickets='failed'))
    items = [item('A', n) for n in (1, 2, 3)]
    assert checkpoint(tmp_path, 'A', items).returncode == 0
    loops = pickup(tmp_path, 'B', 'A')['inherited_to_file']['items']  # pickup exited 0
    result = durable(tmp_path, 'B', loops, [row(i) for i in range(3)])
    assert result.returncode == 1
    written = [identity(l) for l in handoff(tmp_path, 'B')['resume']['open_loops']]
    assert sorted(written) == sorted(identity(i) for i in items)
    assert receipts(tmp_path) == []


def test_one_invalid_row_files_nothing(tmp_path):
    configure(tmp_path, {'pickup': {'filing': True}}, profile(tmp_path))
    items = [item('A', n) for n in (1, 2, 3)]
    assert checkpoint(tmp_path, 'A', items).returncode == 0
    loops = pickup(tmp_path, 'B', 'A')['inherited_to_file']['items']
    result = durable(tmp_path, 'B', loops, [row(0), row(1), {**row(2), 'rule': 'R9'}])
    assert result.returncode == 1
    assert receipts(tmp_path) == []
    assert 'R9' in json.dumps(json.loads((tmp_path / 'report.json').read_text())['errors'])
    written = [identity(l) for l in handoff(tmp_path, 'B')['resume']['open_loops']]
    assert sorted(written) == sorted(identity(i) for i in items)


# S3: opt-in, unchanged when off.

# Recorded from the code before pickup filing existed (65ea128), same chain; see the provenance file.
FIXTURE = ROOT / 'tests/fixtures/pickup-filing-off-chain.json'


def normalized(value, root):
    text = json.dumps(value, sort_keys=True)
    for path in {str(root.resolve()), str(root)}:
        text = text.replace(path, 'ROOT')
    return json.loads(re.sub(r'\d{4}-\d\d-\d\dT[\d:.]+Z', 'TIME', text))


def chain_outcome(root, config):
    """Pickup's report keys, the successor's ledger and its next handoff for the standard chain."""
    configure(root, config, profile(root))
    chain(root)
    report = pickup(root, 'C', 'B')
    assert checkpoint(root, 'C').returncode == 0
    return normalized({'report_keys': sorted(report), 'ledger': ledger(root, 'C'),
                       'handoff': handoff(root, 'C')}, root)


def test_filing_off_keeps_todays_pickup_ledger_and_handoff(tmp_path):
    recorded = json.loads(FIXTURE.read_text())
    for name, config in (('default', None), ('off', {'pickup': {'filing': False}})):
        (tmp_path / name).mkdir()
        assert chain_outcome(tmp_path / name, config) == recorded
    (tmp_path / 'on').mkdir()
    on = chain_outcome(tmp_path / 'on', {'pickup': {'filing': True}})
    assert on['report_keys'] == sorted([*recorded['report_keys'], 'inherited_to_file'])
    assert (on['ledger'], on['handoff']) == (recorded['ledger'], recorded['handoff'])


def test_pickup_filing_ignores_sweep_mode_and_reports_a_bad_value(tmp_path):
    configure(tmp_path, {'sweep': {'mode': 'act'}}, profile(tmp_path))
    chain(tmp_path)
    assert 'inherited_to_file' not in pickup(tmp_path, 'C', 'B')
    configure(tmp_path, {'pickup': {'filing': 'yes'}})
    report = pickup(tmp_path, 'D', 'B')
    assert 'inherited_to_file' not in report
    [line] = filing_lines(report)
    assert 'pickup.filing' in line
    assert len(carried(tmp_path, 'D')) == 5


# S4: the carry limit as backstop.

def carry_lines(text):
    return [line for line in text.splitlines() if 'carry limit' in line.lower()]


@pytest.mark.parametrize('tool', ['claude', 'codex'])
def test_checkpoint_reports_carry_size_over_the_limit(tmp_path, tool):
    configure(tmp_path, {'carry_limit': 4})
    chain(tmp_path, tool=tool)
    pickup(tmp_path, 'C', 'B', tool)
    result = checkpoint(tmp_path, 'C', tool=tool)
    assert result.returncode == 0, result.stderr
    [line] = carry_lines(result.stdout)
    assert re.search(r'\b5\b.*\b0 own\b.*\b5 inherited\b', line)
    assert 'durable' in line
    assert len(handoff(tmp_path, 'C')['resume']['open_loops']) == 5
    for config in ({'carry_limit': 10}, {'carry_limit': False}, {}):
        configure(tmp_path, config)
        result = checkpoint(tmp_path, 'C', tool=tool)
        assert result.returncode == 0 and carry_lines(result.stdout) == []


@pytest.mark.parametrize('tool', ['claude', 'codex'])
def test_pickup_reports_inherited_carry_size_and_sessions(tmp_path, tool):
    configure(tmp_path, {'carry_limit': 4})
    chain(tmp_path, tool=tool)
    report = pickup(tmp_path, 'C', 'B', tool)
    [line] = [r['line'] for r in report['briefing'] if r.get('source') == 'carry_limit']
    assert re.search(r'\b5\b.*\b2 earlier sessions\b', line)
    assert 'inherited_to_file' not in report


def test_lint_warns_over_the_limit_without_failing(tmp_path):
    configure(tmp_path, {'carry_limit': 4})
    assert checkpoint(tmp_path, 'A', [item('A', n) for n in range(1, 7)]).returncode == 0
    result = run(tmp_path, 'A', 'scripts/lib/handoff.py', 'lint', tmp_path / 'A.json')
    assert result.returncode == 0, result.stdout
    assert 'FAIL' not in result.stdout
    [warning] = [line for line in result.stdout.splitlines() if line.startswith('WARN') and 'carry limit' in line]
    assert re.search(r'\b6\b.*\b4\b', warning)


def test_lint_with_an_invalid_limit_still_lints(tmp_path):
    configure(tmp_path, {'carry_limit': 'many'})
    assert checkpoint(tmp_path, 'A', [item('A', 1)]).returncode == 0
    result = run(tmp_path, 'A', 'scripts/lib/handoff.py', 'lint', tmp_path / 'A.json')
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'FAIL' not in result.stdout and 'lint-handoff: clean' in result.stdout
    [warning] = [line for line in result.stdout.splitlines() if line.startswith('WARN') and 'Carry limit not checked' in line]
    assert 'carry_limit' in warning


def test_settled_items_do_not_count_toward_the_limit(tmp_path):
    configure(tmp_path, {'carry_limit': 4})
    items = chain(tmp_path)
    settle(tmp_path, items[:2])
    report = pickup(tmp_path, 'C', 'B')
    assert not [r for r in report['briefing'] if r.get('source') == 'carry_limit']
    result = checkpoint(tmp_path, 'C')
    assert result.returncode == 0 and carry_lines(result.stdout) == []
    assert len(handoff(tmp_path, 'C')['resume']['open_loops']) == 3


def test_pickup_offers_a_sourced_user_decision_without_an_ask_owner(tmp_path):
    configure(tmp_path, {'pickup': {'filing': True}}, profile(tmp_path, decisions='ok'))
    source = complete_user_decision(item('A', 1, type='decision', author='Fixture user',
                                    location='fixture conversation', user_statement='Use this approach.'))
    assert checkpoint(tmp_path, 'A', [source]).returncode == 0
    result = pickup(tmp_path, 'B', 'A')
    assert result['inherited_to_file']['count'] == 1
    assert identity(result['inherited_to_file']['items'][0]) == identity(source)
