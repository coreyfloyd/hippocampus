"""Session items saved at one checkpoint survive later writes until the wrap settles them."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ['claude', 'codex']


def command(tmp_path, session, script, *args, payload=None, tool='codex'):
    sessions = tmp_path / 'codex/sessions'
    sessions.mkdir(parents=True, exist_ok=True)
    (sessions / f'{session}.jsonl').write_text(json.dumps({'type': 'session_meta',
        'payload': {'id': session, 'source': 'cli'}}) + '\n')
    env = os.environ | {'HANDOFF_LEDGER_DIR': str(tmp_path / 'ledger'),
        'HANDOFF_PATH': str(tmp_path / f'{session}.json'),
        'HANDOFF_COMPACT_STATE_DIR': str(tmp_path / 'compact'),
        'CODEX_HOME': str(tmp_path / 'codex'),
        'HIPPOCAMPUS_CONFIG': str(tmp_path / 'config.json'),
        'CHECKLIST_USER_PROFILE': str(tmp_path / 'profile.md'),
        'CLAUDE_CODE_ENTRYPOINT': 'cli', 'HIPPOCAMPUS_HARNESS': tool,
        'CODEX_THREAD_ID': session if tool == 'codex' else '',
        'CLAUDE_SESSION_ID': session, 'CLAUDE_CODE_SESSION_ID': session}
    (tmp_path / 'profile.md').write_text('```checklist-profile\n{"name":"user"}\n```')
    return subprocess.run([sys.executable, str(ROOT / script), *map(str, args)],
        input=json.dumps(payload) if payload is not None else None,
        text=True, capture_output=True, env=env, cwd=tmp_path)


def handoff(tmp_path, session):
    return json.loads((tmp_path / f'{session}.json').read_text())


def checkpoint(tmp_path, session, tool, resume=None, items=None, trigger='checkpoint'):
    payload = {'resume': {'headline': 'Work', 'next_action': 'Continue', 'open_loops': [],
                          'session_summary': f'Worked in {session}.', **(resume or {})},
               'spawned_processes': []}
    if items is not None:
        payload['session_items'] = items
    result = command(tmp_path, session, 'scripts/lib/handoff.py', 'checkpoint',
                     '--cwd', tmp_path, '--session-id', session, '--trigger', trigger,
                     payload=payload, tool=tool)
    assert result.returncode == 0, result.stderr
    return handoff(tmp_path, session)


def lesson(session='A', **changes):
    return {'type': 'lesson', 'session_id': session, 'produced_at': '2026-11-05T12:00:00Z',
            'disposition': 'route through improve-harness',
            'context': ('Target: AGENTS.md, Verify before handing off. Proposed text: run the full '
                        'suite before reporting ready. Evidence: a generator reported ready with '
                        'two failing tests.'), **changes}


def lessons(data):
    return [loop for loop in data['resume']['open_loops'] if loop.get('type') == 'lesson']


@pytest.mark.parametrize('tool', TOOLS)
def test_a_lesson_survives_a_checkpoint_that_does_not_resupply_it(tmp_path, tool):
    checkpoint(tmp_path, 'A', tool, items=[lesson()])
    second = checkpoint(tmp_path, 'A', tool)
    assert lessons(second) == [lesson()]


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('where', ['open_loops', 'session_items'])
def test_a_resupplied_lesson_is_held_once(tmp_path, tool, where):
    checkpoint(tmp_path, 'A', tool, items=[lesson()])
    if where == 'open_loops':
        second = checkpoint(tmp_path, 'A', tool, resume={'open_loops': [lesson()]})
    else:
        second = checkpoint(tmp_path, 'A', tool, items=[lesson()])
    assert lessons(second) == [lesson()]
    third = checkpoint(tmp_path, 'A', tool, resume={'open_loops': [lesson()]}, items=[lesson()])
    assert lessons(third) == [lesson()]


@pytest.mark.parametrize('tool', TOOLS)
def test_a_pre_compaction_write_keeps_the_lesson(tmp_path, tool):
    checkpoint(tmp_path, 'A', tool, items=[lesson()])
    # The compaction writer re-reads the file; the ledger keeps the lesson even without it.
    (tmp_path / 'A.json').unlink()
    result = command(tmp_path, 'A', 'scripts/lib/handoff.py', 'pre-compact', tool=tool,
                     payload={'session_id': 'A', 'cwd': str(tmp_path), 'trigger': 'auto',
                              'transcript_path': str(tmp_path / 'codex/sessions/A.jsonl')})
    assert result.returncode == 0, result.stderr
    assert 'COMPACTION IMMINENT' in result.stdout
    data = handoff(tmp_path, 'A')
    assert data['trigger'] == 'pre-compact'
    assert lessons(data) == [lesson()]


@pytest.mark.parametrize('tool', TOOLS)
def test_the_stop_skeleton_keeps_the_lesson_and_adds_no_history(tmp_path, tool):
    first = checkpoint(tmp_path, 'A', tool, items=[lesson()])
    (tmp_path / 'A.json').unlink()
    result = command(tmp_path, 'A', 'scripts/lib/handoff.py', 'guard-decide', tool=tool,
                     payload={'session_id': 'A', 'cwd': str(tmp_path),
                              'transcript_path': str(tmp_path / 'codex/sessions/A.jsonl')})
    assert result.returncode == 0 and result.stdout == '', result.stderr
    skeleton = handoff(tmp_path, 'A')
    assert skeleton['skeleton'] is True
    assert lessons(skeleton) == [lesson()]
    assert skeleton['resume']['session_history'] == first['resume']['session_history']


def wrap_filing(tmp_path, session, tool, *outcomes):
    filing = tmp_path / 'filing.json'
    filing.write_text(json.dumps(list(outcomes)))
    result = command(tmp_path, session, 'scripts/lib/checklist.py', 'file',
                     '--handoff', tmp_path / f'{session}.json', '--filing', filing, tool=tool)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('outcome', [
    {'index': 0, 'rule': 'R6', 'status': 'dropped', 'reason': 'Already in AGENTS.md.'},
    {'index': 0, 'rule': 'R4', 'status': 'filed', 'destination': 'AGENTS.md, Verify before handing off'},
])
def test_a_lesson_the_wrap_files_or_drops_is_not_restored(tmp_path, tool, outcome):
    checkpoint(tmp_path, 'A', tool, items=[lesson()])
    filed = wrap_filing(tmp_path, 'A', tool, outcome)
    assert filed['resume']['open_loops'] == []
    later = checkpoint(tmp_path, 'A', tool)
    assert lessons(later) == []


@pytest.mark.parametrize('tool', TOOLS)
def test_a_lesson_the_wrap_keeps_is_still_restored(tmp_path, tool):
    checkpoint(tmp_path, 'A', tool, items=[lesson()])
    kept = wrap_filing(tmp_path, 'A', tool, {'index': 0, 'rule': 'R4', 'status': 'declined',
                                             'reason': 'The user wants to discuss it first.'})
    assert lessons(kept) == [lesson()]
    assert lessons(checkpoint(tmp_path, 'A', tool)) == [lesson()]


@pytest.mark.parametrize('tool', TOOLS)
def test_a_recorded_lesson_is_neither_retained_nor_restored(tmp_path, tool):
    first = checkpoint(tmp_path, 'A', tool, items=[lesson(recorded=True)])
    assert lessons(first) == []
    assert lessons(checkpoint(tmp_path, 'A', tool)) == []
    # Reporting a retained lesson as recorded settles it.
    checkpoint(tmp_path, 'A', tool, items=[lesson(context='Second lesson.')])
    checkpoint(tmp_path, 'A', tool, items=[lesson(context='Second lesson.', recorded=True)])
    assert lessons(checkpoint(tmp_path, 'A', tool)) == []


@pytest.mark.parametrize('tool', TOOLS)
def test_pickup_shows_the_lesson_and_the_successor_carries_its_identity(tmp_path, tool):
    checkpoint(tmp_path, 'A', tool, items=[lesson()])
    checkpoint(tmp_path, 'A', tool)
    result = command(tmp_path, 'B', 'skills/pickup/scripts/pickup.py', '--handoff',
                     tmp_path / 'A.json', tool=tool)
    assert result.returncode == 0, result.stderr + result.stdout
    report = json.loads(result.stdout)
    assert 'error' not in report, report
    assert any(json.dumps(lesson(), ensure_ascii=False) in row['line'] for row in report['briefing'])
    (tmp_path / 'A.json').unlink()
    successor = checkpoint(tmp_path, 'B', tool)
    assert lessons(successor) == [lesson()]
    assert lessons(checkpoint(tmp_path, 'B', tool)) == [lesson()]
    # The successor's wrap settles the carried lesson in its own ledger.
    wrap_filing(tmp_path, 'B', tool, {'index': 0, 'rule': 'R6', 'status': 'dropped',
                                      'reason': 'Already in AGENTS.md.'})
    assert lessons(checkpoint(tmp_path, 'B', tool)) == []


def checkpoint_output(tmp_path, session, tool, items, open_loops=()):
    payload = {'resume': {'headline': 'Work', 'next_action': 'Continue', 'open_loops': list(open_loops),
                          'session_summary': f'Worked in {session}.'},
               'spawned_processes': [], 'session_items': items}
    result = command(tmp_path, session, 'scripts/lib/handoff.py', 'checkpoint', '--cwd', tmp_path,
                     '--session-id', session, '--trigger', 'checkpoint', payload=payload, tool=tool)
    assert result.returncode == 0, result.stderr + result.stdout
    return result.stdout


@pytest.mark.parametrize('tool', TOOLS)
def test_an_item_whose_producer_names_no_session_is_recorded_as_the_caller(tmp_path, tool):
    output = checkpoint_output(tmp_path, 'A', tool, [lesson(session='some-dir')])
    assert lessons(handoff(tmp_path, 'A')) == [lesson()]
    assert "'some-dir' names no session; recorded as A" in output
    # The corrected item is retained, so a write that supplies nothing restores it.
    assert lessons(checkpoint(tmp_path, 'A', tool)) == [lesson()]


@pytest.mark.parametrize('tool', TOOLS)
def test_an_item_without_a_producer_or_time_gets_the_callers(tmp_path, tool):
    item = {key: value for key, value in lesson().items() if key not in ('session_id', 'produced_at')}
    output = checkpoint_output(tmp_path, 'A', tool, [item])
    [written] = lessons(handoff(tmp_path, 'A'))
    assert written['session_id'] == 'A' and written['produced_at'].endswith('Z')
    assert 'names no session' not in output


@pytest.mark.parametrize('tool', TOOLS)
def test_a_chain_members_item_keeps_its_producer(tmp_path, tool):
    checkpoint(tmp_path, 'A', tool, items=[lesson()])
    pickup(tmp_path, 'B', 'A', tool)
    output = checkpoint_output(tmp_path, 'B', tool, [lesson()])
    assert lessons(handoff(tmp_path, 'B')) == [lesson()]
    assert 'names no session' not in output


@pytest.mark.parametrize('tool', TOOLS)
def test_an_untyped_copy_of_a_typed_item_is_written_once(tmp_path, tool):
    untyped = {'context': lesson()['context'], 'disposition': 'route through improve-harness',
               'anchor': 'AGENTS.md'}
    checkpoint_output(tmp_path, 'A', tool, [lesson()], open_loops=[untyped])
    loops = handoff(tmp_path, 'A')['resume']['open_loops']
    assert [loop['context'] for loop in loops].count(lesson()['context']) == 1
    result = command(tmp_path, 'B', 'skills/pickup/scripts/pickup.py', '--handoff', tmp_path / 'A.json', tool=tool)
    assert result.returncode == 0, result.stderr + result.stdout
    lines = [row['line'] for row in json.loads(result.stdout)['briefing']]
    assert sum(lesson()['context'] in line for line in lines) == 1


@pytest.mark.parametrize('tool', TOOLS)
def test_another_sessions_items_are_never_restored_without_pickup(tmp_path, tool):
    checkpoint(tmp_path, 'A', tool, items=[lesson()])
    other = checkpoint(tmp_path, 'B', tool, items=[lesson()])
    # B was handed A's lesson without a pickup: it is written once, never retained.
    assert lessons(other) == [lesson()]
    assert lessons(checkpoint(tmp_path, 'B', tool)) == []
    assert lessons(checkpoint(tmp_path, 'A', tool)) == [lesson()]


@pytest.mark.parametrize('tool', TOOLS)
def test_the_successors_wrap_plan_gives_the_lessons_step_every_unsettled_lesson(tmp_path, tool):
    checkpoint(tmp_path, 'A', tool, items=[lesson()])
    result = command(tmp_path, 'B', 'skills/pickup/scripts/pickup.py', '--handoff',
                     tmp_path / 'A.json', tool=tool)
    assert result.returncode == 0, result.stderr + result.stdout
    own = lesson('B', context='Target: README.md, Install. Proposed text: name the state '
                              'directory. Evidence: a user asked where handoffs live.')
    checkpoint(tmp_path, 'B', tool, items=[own])
    planned = command(tmp_path, 'B', 'scripts/lib/checklist.py', 'plan', '--session-id', 'B', tool=tool)
    assert planned.returncode == 0, planned.stderr
    plan = json.loads(planned.stdout)
    assert lessons(plan['handoff']) == [lesson(), own]
    step = next(step for step in plan['steps'] if step['id'] == 'lessons')
    assert [entry['item'] for entry in step.get('carried_items', [])] == [lesson(), own]


# The settled-identity store: a settled item is never carried again by any session on the machine.

TERMINAL = ['captured', 'dropped', 'filed', 'applied', 'recorded', 'done']


def pickup(tmp_path, successor, source, tool):
    result = command(tmp_path, successor, 'skills/pickup/scripts/pickup.py', '--handoff',
                     tmp_path / f'{source}.json', tool=tool)
    assert result.returncode == 0, result.stderr + result.stdout
    assert 'error' not in json.loads(result.stdout)


def receipt(item, disposition='dropped', reason='Already written in its destination.', **changes):
    return {'identity': {'session_id': item['session_id'], 'produced_at': item['produced_at'],
                         'type': item['type'], 'text': item['context']},
            'disposition': disposition, 'reason': reason, 'destination': None,
            'settled_at': '2026-11-22T12:00:00+00:00', 'settled_by': 'catch-up', **changes}


def settle_identity(tmp_path, rows, tool, name='receipts.jsonl'):
    path = tmp_path / name
    path.write_text(''.join(row if isinstance(row, str) else json.dumps(row) + '\n' for row in rows))
    result = command(tmp_path, 'catch-up', 'scripts/lib/handoff.py', 'settle-identity',
                     '--receipts', path, tool=tool)
    return result.returncode, json.loads(result.stdout)


def store(tmp_path):
    path = tmp_path / 'ledger/settled-identities.jsonl'
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def drop_at_wrap(tmp_path, session, item, tool):
    loops = handoff(tmp_path, session)['resume']['open_loops']
    # The wrap drops this item and keeps every other one.
    wrap_filing(tmp_path, session, tool, *(
        {'index': index, 'rule': 'R6', 'status': 'dropped', 'reason': 'Already in AGENTS.md.'} if loop == item
        else {'index': index, 'rule': 'R4', 'status': 'declined', 'reason': 'The user wants to discuss it first.'}
        for index, loop in enumerate(loops)))


@pytest.mark.parametrize('tool', TOOLS)
def test_a_predecessor_never_restores_an_item_its_successor_settled(tmp_path, tool):
    checkpoint(tmp_path, 'A', tool, items=[lesson()])
    pickup(tmp_path, 'B', 'A', tool)
    checkpoint(tmp_path, 'B', tool)
    drop_at_wrap(tmp_path, 'B', lesson(), tool)
    assert lessons(checkpoint(tmp_path, 'A', tool)) == []
    # Neither the predecessor's agent re-supplying it nor its ledger brings it back.
    assert lessons(checkpoint(tmp_path, 'A', tool, items=[lesson()])) == []
    assert lessons(checkpoint(tmp_path, 'A', tool, resume={'open_loops': [lesson()]})) == []
    assert lessons(checkpoint(tmp_path, 'B', tool)) == []
    assert [row['settled_by'] for row in store(tmp_path)] == ['B']


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('field', ['disposition', 'status'])
@pytest.mark.parametrize('value,written', [(word, word) for word in TERMINAL]
                         + [(word, f'{word}: committed abc123') for word in TERMINAL]
                         + [('applied', '  Applied: Committed ABC123  ')])
def test_an_item_with_a_terminal_disposition_is_never_carried_and_says_so(tmp_path, tool, field, value, written):
    settled = lesson(**{field: written})
    result = command(tmp_path, 'A', 'scripts/lib/handoff.py', 'checkpoint', '--cwd', tmp_path,
                     '--session-id', 'A', tool=tool, payload={
                         'resume': {'headline': 'Work', 'next_action': 'Continue', 'open_loops': [],
                                    'session_summary': 'Worked in A.'},
                         'spawned_processes': [], 'session_items': [settled]})
    assert result.returncode == 0, result.stderr
    assert 'Closed 1 carried item whose disposition or status was terminal' in result.stdout
    assert lessons(handoff(tmp_path, 'A')) == []
    row, = store(tmp_path)
    assert (row['disposition'], row['settled_by']) == (value, 'A')
    assert row['reason'] == f"carried with {field} '{written.strip()}'; no filing step in this session settled it"
    assert lessons(checkpoint(tmp_path, 'A', tool, resume={'open_loops': [settled]})) == []
    assert len(store(tmp_path)) == 1


@pytest.mark.parametrize('tool', TOOLS)
def test_pickup_closes_and_reports_a_carried_terminal_item(tmp_path, tool):
    checkpoint(tmp_path, 'A', tool)
    settled = lesson(disposition='done')
    data = handoff(tmp_path, 'A')
    data['resume']['open_loops'].append(settled)
    (tmp_path / 'A.json').write_text(json.dumps(data))
    result = command(tmp_path, 'B', 'skills/pickup/scripts/pickup.py', '--handoff', tmp_path / 'A.json', tool=tool)
    assert result.returncode == 0, result.stderr + result.stdout
    assert json.loads(result.stdout)['terminal_closed'] == 1
    assert lessons(checkpoint(tmp_path, 'B', tool)) == []
    row, = store(tmp_path)
    assert (row['disposition'], row['settled_by']) == ('done', 'B')
    assert row['reason'] == "carried with disposition 'done'; no filing step in this session settled it"


@pytest.mark.parametrize('tool', TOOLS)
def test_a_receipt_closes_only_the_item_of_its_type(tmp_path, tool):
    commitment = lesson(type='commitment')
    checkpoint(tmp_path, 'A', tool, items=[lesson(), commitment])
    assert settle_identity(tmp_path, [receipt(lesson())], tool)[0] == 0
    data = checkpoint(tmp_path, 'A', tool)
    assert lessons(data) == [] and commitment in data['resume']['open_loops']


@pytest.mark.parametrize('tool', TOOLS)
def test_an_unsettled_copy_in_the_same_write_keeps_the_item_open(tmp_path, tool):
    first = checkpoint(tmp_path, 'A', tool, items=[lesson(), lesson(recorded=True)])
    assert lessons(first) == [lesson()] and store(tmp_path) == []
    # A recorded copy alone settles it, and that write's handoff no longer carries it.
    assert lessons(checkpoint(tmp_path, 'A', tool, items=[lesson(recorded=True)])) == []
    assert [row['disposition'] for row in store(tmp_path)] == ['recorded']


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('terminal', [{'status': 'recorded'}, {'status': 'done'}])
def test_an_artifact_is_stopped_only_by_a_receipt_never_by_its_own_status(tmp_path, tool, terminal):
    artifact = {'type': 'artifact', 'context': 'Published artifact', 'location': 'https://example.com/a',
                'disposition': 'keep', 'session_id': 'A', 'produced_at': '2026-11-05T12:00:00Z', **terminal}
    written = checkpoint(tmp_path, 'A', tool, resume={'open_loops': [artifact]})
    assert artifact in written['resume']['open_loops']


@pytest.mark.parametrize('tool', TOOLS)
def test_an_artifact_gets_no_receipt(tmp_path, tool):
    artifact = {'type': 'artifact', 'context': 'Published artifact', 'location': 'https://example.com/a',
                'disposition': 'keep', 'session_id': 'A', 'produced_at': '2026-11-05T12:00:00Z'}
    checkpoint(tmp_path, 'A', tool, resume={'open_loops': [artifact]})
    wrap_filing(tmp_path, 'A', tool, {'index': 0, 'rule': 'R6', 'status': 'dropped', 'reason': 'Removed.'})
    assert store(tmp_path) == []


@pytest.mark.parametrize('tool', TOOLS)
def test_a_receipt_from_settle_identity_closes_the_item_for_every_session(tmp_path, tool):
    checkpoint(tmp_path, 'A', tool, items=[lesson()])
    assert settle_identity(tmp_path, [receipt(lesson())], tool) == (0, {'written': 1, 'skipped': 0, 'invalid': []})
    assert lessons(checkpoint(tmp_path, 'A', tool)) == []
    pickup(tmp_path, 'B', 'A', tool)
    assert lessons(checkpoint(tmp_path, 'B', tool)) == []


@pytest.mark.parametrize('tool', TOOLS)
def test_a_wrap_settlement_closes_the_item_for_a_later_pickup_in_another_session(tmp_path, tool):
    checkpoint(tmp_path, 'A', tool, items=[lesson()])
    stale = handoff(tmp_path, 'A')
    drop_at_wrap(tmp_path, 'A', lesson(), tool)
    (tmp_path / 'A.json').write_text(json.dumps(stale))  # A later reader finds the older handoff.
    pickup(tmp_path, 'C', 'A', tool)
    assert lessons(checkpoint(tmp_path, 'C', tool)) == []
    assert [(row['disposition'], row['settled_by'], row['identity']['type'])
            for row in store(tmp_path)] == [('dropped', 'A', 'lesson')]


@pytest.mark.parametrize('tool', TOOLS)
def test_a_chain_of_seven_handoffs_never_brings_a_settled_item_back(tmp_path, tool):
    sessions = [f'S{n}' for n in range(7)]
    items = [lesson('S0', context=f'Lesson {n}: run the affected tests before reporting.') for n in range(7)]
    checkpoint(tmp_path, 'S0', tool, items=items)
    settled = []
    for link, (previous, session) in enumerate(zip(sessions, sessions[1:]), 1):
        pickup(tmp_path, session, previous, tool)
        checkpoint(tmp_path, session, tool)
        item = items[link - 1]
        # Each link settles one item a different way.
        if link % 3 == 1:
            drop_at_wrap(tmp_path, session, item, tool)
        elif link % 3 == 2:
            assert settle_identity(tmp_path, [receipt(item)], tool)[0] == 0
        else:
            checkpoint(tmp_path, session, tool, items=[dict(item, disposition='filed')])
        settled.append(item)
        for earlier in sessions[:link + 1]:
            carried = lessons(checkpoint(tmp_path, earlier, tool))
            assert not [item for item in settled if item in carried], (link, earlier)
    assert lessons(handoff(tmp_path, 'S6')) == [items[6]]
    assert len(store(tmp_path)) == 6


@pytest.mark.parametrize('tool', TOOLS)
def test_settle_identity_retry_is_idempotent(tmp_path, tool):
    rows = [receipt(lesson(context=f'Lesson {n}.')) for n in range(3)]
    assert settle_identity(tmp_path, rows, tool) == (0, {'written': 3, 'skipped': 0, 'invalid': []})
    assert settle_identity(tmp_path, rows, tool) == (0, {'written': 0, 'skipped': 3, 'invalid': []})
    assert len(store(tmp_path)) == 3


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('bad', [
    'not json\n',
    receipt(lesson(), reason=' '),
    receipt(lesson(), reason='two\nlines'),
    receipt(lesson(), disposition='carry'),
    receipt(lesson(), settled_at='2026-11-22T12:00:00'),
    receipt(lesson(produced_at='2026-11-05T12:00:00')),
    receipt(lesson(type='not-a-type')),
    {**receipt(lesson()), 'identity': {k: v for k, v in receipt(lesson())['identity'].items() if k != 'type'}},
    receipt(lesson(), settled_by=''),
    receipt(lesson(), destination=3),
    {k: v for k, v in receipt(lesson()).items() if k != 'reason'},
])
def test_settle_identity_refuses_an_invalid_row_by_line_number(tmp_path, tool, bad):
    good = [receipt(lesson(context='First.')), receipt(lesson(context='Third.'))]
    code, summary = settle_identity(tmp_path, [good[0], bad, good[1]], tool)
    assert code == 1
    assert summary['written'] == 2 and [row['line'] for row in summary['invalid']] == [2]
    assert [row['identity']['text'] for row in store(tmp_path)] == ['First.', 'Third.']


def test_concurrent_settle_identity_appends_do_not_interleave(tmp_path):
    batches = [[receipt(lesson(context=f'Writer {w} lesson {n}. ' + 'x' * 400)) for n in range(40)]
               for w in range(8)]
    shared = receipt(lesson(context='Every writer settles this one.'))
    env = os.environ | {'HANDOFF_LEDGER_DIR': str(tmp_path / 'ledger'),
                        'HIPPOCAMPUS_CONFIG': str(tmp_path / 'config.json')}
    processes = []
    for w, batch in enumerate(batches):
        path = tmp_path / f'batch-{w}.jsonl'
        path.write_text(''.join(json.dumps(row) + '\n' for row in [shared, *batch]))
        processes.append(subprocess.Popen([sys.executable, str(ROOT / 'scripts/lib/handoff.py'),
                                           'settle-identity', '--receipts', str(path)],
                                          env=env, stdout=subprocess.PIPE, text=True))
    summaries = [json.loads(process.communicate()[0]) for process in processes]
    assert all(process.returncode == 0 for process in processes)
    assert sum(summary['written'] for summary in summaries) == 8 * 40 + 1
    texts = [row['identity']['text'] for row in store(tmp_path)]
    assert sorted(texts) == sorted([shared['identity']['text'], *(row['identity']['text']
                                                                   for batch in batches for row in batch)])


def test_a_torn_last_row_never_swallows_the_next_receipt(tmp_path):
    path = tmp_path / 'ledger/settled-identities.jsonl'
    path.parent.mkdir()
    path.write_text(json.dumps(receipt(lesson(context='First.'))) + '\n{"identity": {"sess')
    assert settle_identity(tmp_path, [receipt(lesson(context='Second.'))], 'codex') == (
        0, {'written': 1, 'skipped': 0, 'invalid': []})
    lines = path.read_text().splitlines()
    assert json.loads(lines[-1])['identity']['text'] == 'Second.'
    assert lessons(checkpoint(tmp_path, 'A', 'codex', items=[lesson(context='Second.')])) == []


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('slot, disposition', [('lessons', 'applied'), ('knowledge', 'captured')])
def test_settle_records_the_slots_disposition_once_the_handoff_is_saved(tmp_path, tool, slot, disposition):
    item = lesson() if slot == 'lessons' else lesson(type='knowledge')
    checkpoint(tmp_path, 'A', tool, items=[item])
    receipts = tmp_path / 'acks.json'
    receipts.write_text(json.dumps({slot: [0]}))
    settled = command(tmp_path, 'A', 'scripts/lib/checklist.py', 'settle', '--handoff', tmp_path / 'A.json',
                      '--receipts', receipts, tool=tool)
    assert settled.returncode == 0, settled.stderr
    assert store(tmp_path) == []  # Nothing is closed machine-wide before the handoff is saved.
    payload = json.loads(settled.stdout)
    saved = command(tmp_path, 'A', 'scripts/lib/handoff.py', 'checkpoint', '--cwd', tmp_path,
                    '--session-id', 'A', tool=tool, payload=dict(payload, spawned_processes=[]))
    assert saved.returncode == 0, saved.stderr
    assert [(row['disposition'], row['identity']['type']) for row in store(tmp_path)] == [(disposition, item['type'])]
    assert item not in handoff(tmp_path, 'A')['resume']['open_loops']


# Second review round.

def in_process(tmp_path, monkeypatch):
    import importlib.util
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    monkeypatch.setenv('HANDOFF_PATH', str(tmp_path / 'A.json'))
    monkeypatch.setenv('CLAUDE_CODE_ENTRYPOINT', 'cli')
    spec = importlib.util.spec_from_file_location('handoff_under_test', ROOT / 'scripts/lib/handoff.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def continuation(**changes):
    return {'resume': {'headline': 'Work', 'next_action': 'Continue', 'open_loops': [],
                       'session_summary': 'Worked in A.'}, 'spawned_processes': [], **changes}


@pytest.mark.parametrize('tool', TOOLS)
def test_a_terminal_copy_beside_an_unchanged_copy_never_settles_the_retained_item(tmp_path, tool):
    checkpoint(tmp_path, 'A', tool, items=[lesson()])
    assert lessons(checkpoint(tmp_path, 'A', tool, items=[lesson(status='done'), lesson()])) == [lesson()]
    assert lessons(checkpoint(tmp_path, 'A', tool)) == [lesson()]
    assert store(tmp_path) == []


@pytest.mark.parametrize('tool', TOOLS)
def test_a_checkpoint_that_fails_lint_still_records_the_receipts_of_what_it_dropped(tmp_path, tool):
    result = command(tmp_path, 'A', 'scripts/lib/handoff.py', 'checkpoint', '--cwd', tmp_path,
                     '--session-id', 'A', tool=tool,
                     payload=continuation(spawned_processes='not a list', session_items=[lesson(status='done')]))
    assert result.returncode != 0
    assert lessons(handoff(tmp_path, 'A')) == []
    assert [row['disposition'] for row in store(tmp_path)] == ['done']


@pytest.mark.parametrize('tool', TOOLS)
def test_an_item_already_settled_is_not_closed_or_reported_again(tmp_path, tool):
    def run():
        result = command(tmp_path, 'A', 'scripts/lib/handoff.py', 'checkpoint', '--cwd', tmp_path,
                         '--session-id', 'A', tool=tool,
                         payload=continuation(session_items=[lesson(status='done')]))
        assert result.returncode == 0, result.stderr
        return result.stdout
    assert 'Closed 1 carried item' in run()
    assert 'Closed' not in run()
    assert len(store(tmp_path)) == 1


@pytest.mark.parametrize('tool', TOOLS)
def test_pickup_retried_after_a_failed_store_write_records_its_receipts(tmp_path, tool):
    checkpoint(tmp_path, 'A', tool)
    data = handoff(tmp_path, 'A')
    data['resume']['open_loops'].append(lesson(disposition='filed'))
    (tmp_path / 'A.json').write_text(json.dumps(data))
    blocker = tmp_path / 'ledger/settled-identities.jsonl'
    blocker.mkdir(parents=True)  # The store cannot be written.
    failed = command(tmp_path, 'B', 'skills/pickup/scripts/pickup.py', '--handoff', tmp_path / 'A.json', tool=tool)
    assert json.loads(failed.stdout).get('error') == 'chain_copy_failed'
    blocker.rmdir()
    retried = command(tmp_path, 'B', 'skills/pickup/scripts/pickup.py', '--handoff', tmp_path / 'A.json', tool=tool)
    assert retried.returncode == 0, retried.stderr + retried.stdout
    assert json.loads(retried.stdout)['terminal_closed'] == 1
    assert [(row['disposition'], row['settled_by']) for row in store(tmp_path)] == [('filed', 'B')]
    assert lessons(checkpoint(tmp_path, 'B', tool)) == []


def test_settle_session_items_settles_only_the_ledger_by_default(tmp_path, monkeypatch):
    module = in_process(tmp_path, monkeypatch)
    module.retain_session_items([lesson()], 'A')
    module.settle_session_items([lesson()], 'A')
    assert module.retained_session_items('A') == [] and store(tmp_path) == []
    module.settle_session_items([lesson(context='Other.')], 'A', settlement=('dropped', 'Not needed.'))
    assert [row['identity']['text'] for row in store(tmp_path)] == ['Other.']


def test_a_checkpoint_parses_the_store_once(tmp_path, monkeypatch):
    module = in_process(tmp_path, monkeypatch)
    module.write_settlement_receipts([receipt(lesson(context='Earlier.'))])
    module._STORE_CACHE.clear()
    reads = []
    original = module._ledger_records
    monkeypatch.setattr(module, '_ledger_records', lambda path: (
        reads.append(path) if path == module.settled_store_path() else None) or original(path))
    payload = continuation(session_items=[lesson(), lesson(context='Second.', status='done')])
    assert module.checkpoint(payload, str(tmp_path), 'A', 'checkpoint').exit_code == 0
    assert len(reads) == 1
    assert len(store(tmp_path)) == 2


@pytest.mark.parametrize('tool', TOOLS)
def test_an_item_the_wrap_keeps_is_written_even_after_an_earlier_receipt(tmp_path, tool):
    checkpoint(tmp_path, 'A', tool, items=[lesson()])
    assert settle_identity(tmp_path, [receipt(lesson())], tool)[0] == 0
    data = handoff(tmp_path, 'A')
    data['resume']['open_loops'] = [lesson()]
    (tmp_path / 'A.json').write_text(json.dumps(data))
    kept = wrap_filing(tmp_path, 'A', tool, {'index': 0, 'rule': 'R4', 'status': 'declined',
                                              'reason': 'The user wants to discuss it first.'})
    result = command(tmp_path, 'A', 'scripts/lib/handoff.py', 'checkpoint', '--cwd', tmp_path,
                     '--session-id', 'A', '--trigger', 'wrap', tool=tool, payload=kept)
    assert result.returncode == 0, result.stderr
    assert lessons(handoff(tmp_path, 'A')) == [lesson()]


STILL_OPEN = [
    'applied: 2 of 3 nodes; third pending', 'filed: not yet confirmed', 'done: awaiting review',
    "applied: doesn't work on Linux", 'not applied', 'applied-ish: abc', 'undone: abc', 'completed: abc',
    'recorded on ticket', 'done when CI passes', 'applied:', 'applied : abc',
    *(f'applied: {detail}' for detail in (
        'no tests', 'never ran', 'none of it', 'nothing landed', 'neither node', 'cannot push', 'can\u2019t push',
        'waiting on CI', 'one remains', 'TODO docs', 'docs to do', 'held until Friday', 'unless CI fails',
        'partially', 'incomplete', 'unfinished', 'all except the docs', 'still open', 'yet to merge', 'needs review',
        'blocked on access', 'push failed', 'not_verified', 'pending_review', 'ci_failed', 'to_do')),
]


@pytest.mark.parametrize('tool', TOOLS)
def test_unfinished_negated_and_partial_word_values_stay_carried(tmp_path, tool):
    items = [lesson(context=f'Lesson {n}.', disposition=value) for n, value in enumerate(STILL_OPEN)]
    for data in (checkpoint(tmp_path, 'A', tool, items=items), checkpoint(tmp_path, 'A', tool)):
        assert [loop['disposition'] for loop in lessons(data)] == STILL_OPEN
    assert store(tmp_path) == []


def retain_row(tmp_path, session, *copies):
    """A ledger row an earlier write left: these copies of one identity, with no receipt."""
    ledger = tmp_path / 'ledger'
    ledger.mkdir(exist_ok=True)
    identity = [copies[0][field] for field in ('session_id', 'produced_at', 'type', 'context')]
    with (ledger / f'session-touched-paths.{session}.jsonl').open('a') as handle:
        handle.write(json.dumps({'kind': 'session_item', 'identity': identity, 'items': list(copies)}) + '\n')


def checkpoint_report(tmp_path, session, tool, **payload):
    result = command(tmp_path, session, 'scripts/lib/handoff.py', 'checkpoint', '--cwd', tmp_path,
                     '--session-id', session, tool=tool, payload=continuation(**payload))
    assert result.returncode == 0, result.stderr
    return result.stdout


DETAILED = 'applied: committed abc123'


@pytest.mark.parametrize('tool', TOOLS)
def test_a_terminal_copy_already_in_the_ledger_closes_with_one_receipt(tmp_path, tool):
    retain_row(tmp_path, 'A', lesson(disposition=DETAILED))
    assert 'Closed 1 carried item' in checkpoint_report(tmp_path, 'A', tool)
    assert lessons(handoff(tmp_path, 'A')) == []
    assert 'Closed' not in checkpoint_report(tmp_path, 'A', tool)
    row, = store(tmp_path)
    assert (row['disposition'], row['settled_by']) == ('applied', 'A')
    assert row['reason'] == f"carried with disposition '{DETAILED}'; no filing step in this session settled it"


@pytest.mark.parametrize('tool', TOOLS)
def test_a_settle_step_receipt_wins_over_a_terminal_ledger_copy(tmp_path, tool):
    retain_row(tmp_path, 'A', lesson(disposition=DETAILED))
    settled = [{'item': lesson(), 'disposition': 'filed', 'reason': 'The lessons step filed it.'}]
    assert 'Closed' not in checkpoint_report(tmp_path, 'A', tool, settled_items=settled)
    row, = store(tmp_path)
    assert (row['disposition'], row['reason']) == ('filed', 'The lessons step filed it.')


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('written,spilled', [(True, 0), (False, 1), (True, 1)],
                         ids=['written', 'spilled', 'written-beside-spilled'])
def test_pickup_closes_written_and_spilled_copies_with_a_receipt(tmp_path, tool, written, spilled):
    checkpoint(tmp_path, 'A', tool)
    settled = lesson(disposition=DETAILED)
    retain_row(tmp_path, 'A', settled)
    data = handoff(tmp_path, 'A')
    if written:
        data['resume']['open_loops'].append(settled)
    if spilled:
        data['spilled_count'] = spilled
    (tmp_path / 'A.json').write_text(json.dumps(data))
    result = command(tmp_path, 'B', 'skills/pickup/scripts/pickup.py', '--handoff', tmp_path / 'A.json', tool=tool)
    assert result.returncode == 0, result.stderr + result.stdout
    assert json.loads(result.stdout)['terminal_closed'] == 1
    assert lessons(checkpoint(tmp_path, 'B', tool)) == []
    row, = store(tmp_path)
    assert (row['disposition'], row['settled_by']) == ('applied', 'B')
    assert DETAILED in row['reason']


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('where', ['supplied', 'ledger'])
def test_an_open_copy_keeps_a_detailed_terminal_identity_open(tmp_path, tool, where):
    open_copy = lesson(disposition='route through improve-harness')
    copies = [lesson(disposition=DETAILED), open_copy]
    if where == 'supplied':
        data = checkpoint(tmp_path, 'A', tool, items=copies)
    else:
        retain_row(tmp_path, 'A', *copies)
        data = checkpoint(tmp_path, 'A', tool)
    assert lessons(data) == [open_copy]
    assert store(tmp_path) == []


@pytest.mark.parametrize('tool', TOOLS)
def test_receipt_validation_and_artifact_rules_take_no_detail(tmp_path, tool):
    code, summary = settle_identity(tmp_path, [dict(receipt(lesson()), disposition=DETAILED)], tool)
    assert code == 1 and summary['written'] == 0
    assert 'disposition must be one of' in summary['invalid'][0]['error']
    artifact = {'type': 'artifact', 'context': 'Published page.', 'location': 'https://example.com/page',
                'disposition': 'keep', 'status': 'done: published', 'session_id': 'A',
                'produced_at': '2026-11-01T00:00:00Z'}
    data = checkpoint(tmp_path, 'A', tool, resume={'open_loops': [artifact]})
    assert data['resume']['open_loops'] == [artifact]
    assert store(tmp_path) == []


# An open status wins over a terminal disposition.

WRITTEN_WORDS = [value for word in TERMINAL for value in (word, f'{word}: ask 42')]


def checkpoint_text(tmp_path, session, tool, items=(), trigger='checkpoint', **extra):
    result = command(tmp_path, session, 'scripts/lib/handoff.py', 'checkpoint', '--cwd', tmp_path,
                     '--session-id', session, '--trigger', trigger, tool=tool,
                     payload=continuation(session_items=list(items), **extra))
    assert result.returncode == 0, result.stderr + result.stdout
    return result.stdout


def pickup_report(tmp_path, successor, source, tool):
    result = command(tmp_path, successor, 'skills/pickup/scripts/pickup.py', '--handoff',
                     tmp_path / f'{source}.json', tool=tool)
    assert result.returncode == 0, result.stderr + result.stdout
    report = json.loads(result.stdout)
    assert 'error' not in report, report
    return report


def open_loops(tmp_path, session):
    return handoff(tmp_path, session)['resume']['open_loops']


def assert_stays_carried(tmp_path, tool, items, triggers=('checkpoint',)):
    """Supplied once, then carried unchanged by later writes and a pickup, with nothing closed."""
    assert 'Closed' not in checkpoint_text(tmp_path, 'A', tool, items)
    assert open_loops(tmp_path, 'A') == items
    for trigger in triggers:
        assert 'Closed' not in checkpoint_text(tmp_path, 'A', tool, trigger=trigger)
        assert open_loops(tmp_path, 'A') == items
    assert not pickup_report(tmp_path, 'B', 'A', tool).get('terminal_closed')
    assert 'Closed' not in checkpoint_text(tmp_path, 'B', tool)
    assert open_loops(tmp_path, 'B') == items
    assert store(tmp_path) == []


def wait_item(anchor, disposition):
    return lesson(type='open_loop', context='Waiting for approval.', status='waiting',
                  disposition=disposition, anchor={anchor: f'{anchor}:42'})


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('anchor', ['ask', 'thread'])
@pytest.mark.parametrize('disposition', ['filed', 'filed: ask 42'])
def test_a_wait_with_a_terminal_disposition_stays_until_it_is_answered(tmp_path, tool, anchor, disposition):
    wait = wait_item(anchor, disposition)
    assert_stays_carried(tmp_path, tool, [wait])
    answer = {'kind': 'waiting_status', 'rows': [{'reference': f'{anchor}:42', 'title': 'Approval',
              'state': 'answered', 'link': 'https://example.org/asks/42'}]}
    assert 'Closed' not in checkpoint_text(tmp_path, 'A', tool, waiting_status=answer)
    assert open_loops(tmp_path, 'A') == []
    checkpoint_text(tmp_path, 'A', tool, waiting_status=answer)
    row, = store(tmp_path)
    assert (row['identity']['text'], row['disposition']) == (wait['context'], 'dropped')


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('status', ['open', 'pending', 'in progress'])
def test_an_open_status_keeps_an_item_with_a_terminal_disposition(tmp_path, tool, status):
    items = [lesson(context=f'Lesson {n}.', status=status, disposition=value)
             for n, value in enumerate(WRITTEN_WORDS)]
    assert_stays_carried(tmp_path, tool, items, triggers=('checkpoint', 'wrap'))


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('status', [{'status': 'done'}, {}], ids=['done', 'removed'])
def test_a_carried_item_closes_once_its_status_is_terminal_or_removed(tmp_path, tool, status):
    carried = lesson(disposition='filed: ask 42', status='open')
    checkpoint_text(tmp_path, 'A', tool, [carried])
    checkpoint_text(tmp_path, 'A', tool)
    assert open_loops(tmp_path, 'A') == [carried]
    assert 'Closed 1 carried item' in checkpoint_text(tmp_path, 'A', tool,
                                                      [lesson(disposition='filed: ask 42', **status)])
    assert 'Closed' not in checkpoint_text(tmp_path, 'A', tool)
    assert open_loops(tmp_path, 'A') == []
    pickup_report(tmp_path, 'B', 'A', tool)
    checkpoint_text(tmp_path, 'B', tool)
    assert open_loops(tmp_path, 'B') == []
    row, = store(tmp_path)
    assert row['disposition'] == 'filed'


@pytest.mark.parametrize('tool', TOOLS)
def test_a_ledger_only_copy_with_an_open_status_stays_carried(tmp_path, tool):
    held = lesson(disposition='applied: committed abc123', status='open')
    retain_row(tmp_path, 'A', held)
    assert 'Closed' not in checkpoint_text(tmp_path, 'A', tool)
    assert open_loops(tmp_path, 'A') == [held]
    listed = command(tmp_path, 'A', 'scripts/lib/handoff.py', 'carried-items', '--path',
                     tmp_path / 'A.json', '--session-id', 'A', tool=tool)
    assert [row['item'] for row in json.loads(listed.stdout)] == [held]
    assert not pickup_report(tmp_path, 'B', 'A', tool).get('terminal_closed')
    checkpoint_text(tmp_path, 'B', tool)
    assert open_loops(tmp_path, 'B') == [held]
    assert store(tmp_path) == []


@pytest.mark.parametrize('tool', TOOLS)
def test_a_spilled_copy_with_an_open_status_stays_listed(tmp_path, tool):
    (tmp_path / 'config.json').write_text(json.dumps({'carry_limit': 1, 'carry_limit_mode': 'spill'}))
    items = [lesson(context=f'Lesson {n}.', produced_at=f'2026-11-05T12:00:0{n}Z',
                    disposition='applied: committed abc123', status='open') for n in range(3)]
    checkpoint_text(tmp_path, 'A', tool, items)
    listed = command(tmp_path, 'A', 'scripts/lib/handoff.py', 'carried-items', '--path',
                     tmp_path / 'A.json', '--session-id', 'A', tool=tool)
    rows = json.loads(listed.stdout)
    assert sorted(row['item']['context'] for row in rows) == [item['context'] for item in items]
    assert sum(row['spilled'] for row in rows) == 2
    assert store(tmp_path) == []


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('status', [{}, {'status': None}, {'status': '  '}], ids=['missing', 'null', 'blank'])
def test_an_absent_status_leaves_a_terminal_disposition_settling(tmp_path, tool, status):
    assert 'Closed 1 carried item' in checkpoint_text(tmp_path, 'A', tool,
                                                      [lesson(disposition='filed', **status)])
    assert open_loops(tmp_path, 'A') == []
    row, = store(tmp_path)
    assert row['disposition'] == 'filed'


@pytest.mark.parametrize('tool', TOOLS)
def test_a_status_that_is_not_text_is_open(tmp_path, tool):
    assert_stays_carried(tmp_path, tool, [lesson(disposition='filed', status=1)])


def assert_settles(tmp_path, tool, where, item):
    """The item closes with one receipt at a checkpoint or a pickup and never comes back."""
    if where == 'checkpoint':
        assert 'Closed 1 carried item' in checkpoint_text(tmp_path, 'A', tool, [item])
        assert open_loops(tmp_path, 'A') == []
        source = 'A'
    else:
        checkpoint_text(tmp_path, 'A', tool)
        data = handoff(tmp_path, 'A')
        data['resume']['open_loops'].append(item)
        (tmp_path / 'A.json').write_text(json.dumps(data))
        assert pickup_report(tmp_path, 'B', 'A', tool)['terminal_closed'] == 1
        source = 'B'
    checkpoint_text(tmp_path, source, tool)
    assert open_loops(tmp_path, source) == []
    pickup_report(tmp_path, 'C', source, tool)
    checkpoint_text(tmp_path, 'C', tool)
    assert open_loops(tmp_path, 'C') == []
    row, = store(tmp_path)
    return row


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('where', ['checkpoint', 'pickup'])
@pytest.mark.parametrize('disposition,status', [('filed', 'done'), ('filed: ask 42', 'done'),
                                                ('applied', 'done: all nodes')])
def test_two_terminal_fields_record_the_disposition(tmp_path, tool, where, disposition, status):
    row = assert_settles(tmp_path, tool, where, lesson(disposition=disposition, status=status))
    assert row['disposition'] == disposition.partition(':')[0]
    assert row['reason'] == f"carried with disposition '{disposition}'; no filing step in this session settled it"


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('where', ['checkpoint', 'pickup'])
@pytest.mark.parametrize('disposition,status', [
    ('route through improve-harness', 'completed'), ('route through improve-harness', 'completed: all nodes'),
    ('route through improve-harness', 'closed'), ('route through improve-harness', 'closed: ask 42'),
    ('applied: 2 of 3; third pending', 'done')])
def test_a_terminal_status_settles_and_records_done(tmp_path, tool, where, disposition, status):
    row = assert_settles(tmp_path, tool, where, lesson(disposition=disposition, status=status))
    assert row['disposition'] == 'done'
    assert row['reason'] == f"carried with status '{status}'; no filing step in this session settled it"


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('word', ['completed', 'closed'])
def test_completed_and_closed_are_status_words_only(tmp_path, tool, word):
    items = [lesson(context='Disposition only.', disposition=word),
             lesson(context='Open detail.', status=f'{word}: not yet on mini')]
    assert_stays_carried(tmp_path, tool, items)
    code, summary = settle_identity(tmp_path, [receipt(lesson(), disposition=word)], tool)
    assert code == 1 and summary['written'] == 0
    assert 'disposition must be one of' in summary['invalid'][0]['error']


# A wrap whose filing report kept an item that the item's own values settle.

PLAN_COPY = 'route through improve-harness'
SETTLING = [({'disposition': 'applied'}, 'applied'),
            ({'disposition': 'applied: edited rules.md'}, 'applied'),
            ({'status': 'done'}, 'done')]
KEPT_ROWS = {'pending': {'status': 'pending', 'reason': 'Keep it for now.'},
             'declined': {'status': 'declined', 'rule': 'R4', 'binding': 'lessons', 'reason': 'Not now.'},
             'failed': {'status': 'failed', 'rule': 'R4', 'binding': 'lessons', 'error': 'Not ready.'},
             'uncertain': {'status': 'uncertain', 'rule': 'R4', 'binding': 'lessons', 'error': 'No answer.'},
             'native-pending': {'status': 'pending', 'rule': 'R4', 'binding': 'lessons', 'reason': 'Unanswered.'},
             'unbound': {'status': 'unbound', 'rule': 'R3', 'binding': 'ask'}}


def kept_rows(*pairs):
    return {'items': [dict(KEPT_ROWS[status], index=index, item=item)
                      for index, (item, status) in enumerate(pairs)]}


def wrap_write(tmp_path, tool, loops, rows, next_action='Continue', **payload):
    resume = {'headline': 'Work', 'next_action': next_action, 'open_loops': loops, 'session_summary': 'Worked in A.'}
    result = command(tmp_path, 'A', 'scripts/lib/handoff.py', 'checkpoint', '--cwd', tmp_path, '--session-id', 'A',
                     '--trigger', 'wrap', tool=tool,
                     payload=continuation(resume=resume, filing=kept_rows(*rows), **payload))
    assert result.returncode == 0, result.stderr + result.stdout
    return result.stdout


def listed(tmp_path, tool):
    result = command(tmp_path, 'A', 'scripts/lib/handoff.py', 'carried-items', '--path', tmp_path / 'A.json',
                     '--session-id', 'A', tool=tool)
    assert result.returncode == 0, result.stderr
    return [row['item'] for row in json.loads(result.stdout)]


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('status', ['pending', 'declined', 'failed'])
@pytest.mark.parametrize('values,word', SETTLING, ids=['applied', 'detailed', 'status-done'])
@pytest.mark.parametrize('prior', [True, False], ids=['prior-copy', 'no-prior'])
def test_a_kept_row_never_keeps_an_item_its_own_values_settle(tmp_path, tool, status, values, word, prior):
    if prior:
        checkpoint(tmp_path, 'A', tool, items=[lesson()])
    item = lesson(**values)
    assert 'Closed 1 carried item' in wrap_write(tmp_path, tool, [item], [(item, status)])
    assert lessons(handoff(tmp_path, 'A')) == [] and listed(tmp_path, tool) == []
    row, = store(tmp_path)
    assert row['disposition'] == word
    assert f"'{values.get('status') or values['disposition']}'" in row['reason']
    # Later writes and a successor treat it as any settled identity.
    assert lessons(checkpoint(tmp_path, 'A', tool)) == []
    result = command(tmp_path, 'B', 'skills/pickup/scripts/pickup.py', '--handoff', tmp_path / 'A.json', tool=tool)
    assert result.returncode == 0, result.stderr + result.stdout
    report = json.loads(result.stdout)
    assert 'error' not in report and not report.get('terminal_closed'), report
    assert lessons(checkpoint(tmp_path, 'B', tool)) == []
    assert len(store(tmp_path)) == 1


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('prior', [True, False], ids=['prior-copy', 'no-prior'])
@pytest.mark.parametrize('supplied,row,settles', [(DETAILED, PLAN_COPY, True), (PLAN_COPY, DETAILED, False)],
                         ids=['terminal-loop', 'terminal-row'])
def test_the_supplied_copy_decides_not_the_filing_rows_copy(tmp_path, tool, prior, supplied, row, settles):
    if prior:
        checkpoint(tmp_path, 'A', tool, items=[lesson()])
    output = wrap_write(tmp_path, tool, [lesson(disposition=supplied)], [(lesson(disposition=row), 'declined')])
    assert output.count('Closed 1 carried item') == settles
    assert lessons(handoff(tmp_path, 'A')) == ([] if settles else [lesson()])
    assert len(store(tmp_path)) == settles


@pytest.mark.parametrize('tool', TOOLS)
def test_a_terminal_copy_of_an_already_settled_item_writes_nothing_despite_a_kept_row(tmp_path, tool):
    checkpoint(tmp_path, 'A', tool, items=[lesson()])
    assert settle_identity(tmp_path, [receipt(lesson())], tool)[0] == 0
    item = lesson(disposition=DETAILED)
    assert 'Closed' not in wrap_write(tmp_path, tool, [item], [(item, 'declined')])
    assert lessons(handoff(tmp_path, 'A')) == [] and listed(tmp_path, tool) == []
    assert len(store(tmp_path)) == 1


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('settled', [True, False], ids=['earlier-receipt', 'no-receipt'])
def test_an_open_copy_in_the_same_wrap_keeps_a_kept_item_open(tmp_path, tool, settled):
    checkpoint(tmp_path, 'A', tool, items=[lesson()])
    if settled:
        assert settle_identity(tmp_path, [receipt(lesson())], tool)[0] == 0
    output = wrap_write(tmp_path, tool, [lesson()], [(lesson(), 'declined')],
                        session_items=[lesson(disposition=DETAILED)])
    assert 'Closed' not in output
    assert lessons(handoff(tmp_path, 'A')) == [lesson()]
    assert len(store(tmp_path)) == settled


@pytest.mark.parametrize('tool', TOOLS)
def test_settling_one_copy_never_drops_an_open_copy_the_filing_kept(tmp_path, tool):
    first, second = lesson(choices=['approve']), lesson(choices=['approve', 'defer'])
    checkpoint(tmp_path, 'A', tool, items=[first, second])
    receipts = tmp_path / 'saved.json'
    receipts.write_text(json.dumps({'lessons': [0]}))
    result = command(tmp_path, 'A', 'scripts/lib/checklist.py', 'settle', '--handoff', tmp_path / 'A.json',
                     '--receipts', receipts, tool=tool)
    assert result.returncode == 0, result.stderr
    settled = json.loads(result.stdout)
    [open_copy] = settled['resume']['open_loops']
    wrap_write(tmp_path, tool, [open_copy], [(open_copy, 'declined')], settled_items=settled['settled_items'])
    assert lessons(handoff(tmp_path, 'A')) == [open_copy]


def wrap_check(tmp_path, tool):
    profile = tmp_path / 'profile.json'
    profile.write_text(json.dumps({'name': 'fixture', 'ask': {'command': 'fixture'}}))
    return command(tmp_path, 'A', 'scripts/lib/checklist.py', 'wrap-check', '--written-handoff',
                   tmp_path / 'A.json', '--user-profile', profile, tool=tool)


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('status', list(KEPT_ROWS))
def test_the_wrap_check_names_a_settled_kept_item_and_still_fails_a_write_error(tmp_path, tool, status):
    item, other = lesson(disposition=DETAILED), lesson(context='Another lesson.')
    wrap_write(tmp_path, tool, [item, other], [(item, status), (other, 'pending')],
               next_action='Unfiled items: Another lesson.')
    result = wrap_check(tmp_path, tool)
    assert 'retained item missing' not in result.stderr
    assert f"{item['context']}: settled as applied" in result.stderr
    error = KEPT_ROWS[status].get('error')
    assert result.returncode == bool(error), result.stderr
    if error:
        assert f'{status}: {error}' in result.stderr


@pytest.mark.parametrize('tool', TOOLS)
@pytest.mark.parametrize('status', ['pending', 'declined', 'native-pending'])
def test_the_report_names_a_settled_kept_item_and_does_not_list_it_as_kept(tmp_path, tool, status):
    item, other = lesson(disposition=DETAILED), lesson(context='Another lesson.')
    wrap_write(tmp_path, tool, [item, other], [(item, status), (other, 'pending')])
    results = tmp_path / 'results.json'
    results.write_text('[]')
    result = command(tmp_path, 'A', 'scripts/lib/checklist.py', 'report', '--handoff', tmp_path / 'A.json',
                     '--results', results, tool=tool)
    report = json.loads(result.stdout)
    assert f"{item['context']}: settled as applied; not carried" in report['warnings']
    kept = report['saved_line'].split('Kept: ')[1].split(' | ')[0]
    assert other['context'] in kept and item['context'] not in kept


@pytest.mark.parametrize('tool', TOOLS)
def test_a_settled_only_item_still_needs_the_session_finished_next_action(tmp_path, tool):
    item = lesson(disposition=DETAILED)
    wrap_write(tmp_path, tool, [item], [(item, 'pending')], next_action=f"Unfiled items: {item['context']}")
    result = wrap_check(tmp_path, tool)
    assert result.returncode == 1 and 'retained item missing' not in result.stderr
    failure, = [line for line in result.stderr.splitlines() if 'wrap failed' in line]
    assert 'Session finished.' in failure
    wrap_write(tmp_path, tool, [item], [(item, 'pending')], next_action='Session finished.')
    result = wrap_check(tmp_path, tool)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize('tool', TOOLS)
def test_a_kept_item_missing_without_a_receipt_still_fails_the_wrap_check(tmp_path, tool):
    wrap_write(tmp_path, tool, [], [(lesson(), 'declined')], next_action='Session finished.')
    result = wrap_check(tmp_path, tool)
    assert result.returncode == 1 and 'retained item missing from handoff' in result.stderr


@pytest.mark.parametrize('tool', TOOLS)
def test_a_durable_pass_settles_a_terminal_item_despite_its_keep_row(tmp_path, tool):
    from test_durable_checkpoint import invoke
    due = datetime.now(timezone.utc).date().isoformat()
    result = invoke(tmp_path, tool, items=[lesson('fixture', disposition=DETAILED)],
                    rows=[{'index': 0, 'status': 'pending', 'reason': 'Keep.', 'due': due}],
                    profile=lambda _: {'name': 'fixture'})
    assert result.returncode == 0, result.stderr
    assert len(json.loads((tmp_path / 'report.json').read_text())['already_settled']) == 1
    assert json.loads((tmp_path / 'handoff.json').read_text())['resume']['open_loops'] == []
    assert len(store(tmp_path)) == 1


@pytest.mark.parametrize('tool', TOOLS)
def test_a_terminal_value_settles_an_item_that_carries_a_keep_record(tmp_path, tool):
    from test_durable_checkpoint import invoke
    due = datetime.now(timezone.utc).date().isoformat()
    result = invoke(tmp_path, tool, items=[lesson('fixture')],
                    rows=[{'index': 0, 'status': 'pending', 'reason': 'Keep.', 'due': due}],
                    profile=lambda _: {'name': 'fixture'})
    assert result.returncode == 0, result.stderr
    [kept] = json.loads((tmp_path / 'handoff.json').read_text())['resume']['open_loops']
    assert 'keep_record' in kept
    result = command(tmp_path, 'fixture', 'scripts/lib/handoff.py', 'checkpoint', '--cwd', tmp_path,
                     '--session-id', 'fixture', tool=tool,
                     payload=continuation(session_items=[lesson('fixture', disposition=DETAILED)]))
    assert result.returncode == 0, result.stderr
    assert 'Closed 1 carried item' in result.stdout
    assert lessons(handoff(tmp_path, 'fixture')) == []
    assert len(store(tmp_path)) == 1
