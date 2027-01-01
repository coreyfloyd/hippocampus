"""A sweep judges a bounded batch per run, re-plans what it judged, and applies a limited number of lessons."""
import json
from pathlib import Path

import pytest

from test_auto_apply_lessons import clone_pair
from test_sweep import assert_readable_report, bound_profile, command, read_run, sandbox, source  # noqa: F401
from test_sweep_results import complete
from test_sweep_apply import PRODUCER, agent, assessment, configure, fail_with, finish, in_process, knowledge, knowledge_root, lesson, profile, section, tool  # noqa: F401


def configure_sweep(sandbox, **values):
    config = json.loads(sandbox[2].read_text())
    config['sweep'].update(values)
    sandbox[2].write_text(json.dumps(config))


def item(text, produced_at):
    return {'context': text, 'disposition': 'consider', 'session_id': 'producer', 'produced_at': produced_at}


def inspect(sandbox):
    return json.loads(command(sandbox, 'inspect', '--scope', 'all').stdout)


def offered(inspected):
    return [(candidate['path'], item) for candidate in inspected['candidates']
            for item in candidate['items'] if item['offered']]


def judge(sandbox, rows, entry):
    path = sandbox[0] / 'decisions.json'
    path.write_text(json.dumps([dict(handoff=handoff, identity=item['identity'], **entry) for handoff, item in rows]))
    return ['--decisions', str(path)]


def run_act(sandbox, args):
    result = command(sandbox, 'run', '--scope', 'all', *args, '--user-profile', str(bound_profile(sandbox)))
    payload = json.loads(result.stdout)
    return payload, read_run(payload['report'])


def complete_empty(sandbox, payload):
    results = sandbox[0] / 'results.json'
    results.write_text('[]')
    command(sandbox, 'complete', '--run-id', payload['run_id'], '--results', str(results))
    path = Path(payload['report'])
    done = read_run(path)
    assert_readable_report(path.read_text(), done)
    return done


DROP = dict(rule='R6', reason='No stated outcome')


def test_a_store_larger_than_the_batch_is_judged_one_batch_per_run_oldest_first(sandbox):
    # File names sort opposite to age, so the batch follows the items' production time.
    source(sandbox, 'a', directory=sandbox[0] / 'a', loops=[item('newest', '2026-11-03T00:00:00Z')])
    source(sandbox, 'b', directory=sandbox[0] / 'b', loops=[item('middle', '2026-11-02T00:00:00Z')])
    source(sandbox, 'c', directory=sandbox[0] / 'c', loops=[item('oldest', '2026-11-01T00:00:00Z')])
    configure_sweep(sandbox, mode='act', batch_size=2)

    first = inspect(sandbox)
    batch = offered(first)
    assert {row['identity']['text'] for _, row in batch} == {'oldest', 'middle'}
    payload, run = run_act(sandbox, judge(sandbox, batch, DROP))
    assert run['batch']['batch_size'] == 2 and run['batch']['items_left'] == 1
    left, = [row for s in run['directories'].values() for row in s['filing_outcomes'] if row['outcome'] == 'not offered']
    assert left['identity']['text'] == 'newest'
    done = complete_empty(sandbox, payload)
    assert done['batch']['items_left'] == 1
    assert sorted(p.name for p in sandbox[1].glob('*.json')) == ['a.json']

    second = inspect(sandbox)
    assert [row['identity']['text'] for _, row in offered(second)] == ['newest']
    payload, run = run_act(sandbox, judge(sandbox, offered(second), DROP))
    assert run['batch']['items_left'] == 0
    complete_empty(sandbox, payload)

    payload, run = run_act(sandbox, judge(sandbox, offered(inspect(sandbox)), DROP))
    assert run['batch']['items_left'] == 0 and not offered(inspect(sandbox))


def test_the_batch_holds_distinct_identities_and_one_judgment_settles_every_copy(sandbox):
    # A resumed chain copies one item into every successor's handoff.
    shared = item('shared decision text', '2026-11-01T00:00:00Z')
    for name in ('a', 'b', 'c'):
        source(sandbox, name, directory=sandbox[0] / name, loops=[dict(shared)])
    source(sandbox, 'd', directory=sandbox[0] / 'd', loops=[item('distinct', '2026-11-02T00:00:00Z')])
    configure_sweep(sandbox, mode='act', batch_size=2)

    inspected = inspect(sandbox)
    batch = offered(inspected)
    assert sorted(row['identity']['text'] for _, row in batch) == ['distinct', 'shared decision text']
    assert inspected['batch']['items_offered'] == 2 and inspected['batch']['copies_offered'] == 2
    copies = [i for c in inspected['candidates'] for i in c['items'] if i.get('copy_of')]
    assert len(copies) == 2 and {i['copy_of'] for i in copies} == {p for p, r in batch if r['identity']['text'] == 'shared decision text'}

    payload, run = run_act(sandbox, judge(sandbox, batch, DROP))
    rows = [row for s in run['directories'].values() for row in s['filing_outcomes']]
    assert [(row.get('rule'), row['outcome']) for row in rows] == [('R6', 'dropped')] * 4
    assert run['batch']['items_left'] == 0
    complete_empty(sandbox, payload)
    assert not offered(inspect(sandbox))


def test_items_left_counts_distinct_identities_and_names_decisions_left(sandbox):
    shared = dict(item('carried decision', '2026-11-02T00:00:00Z'), type='decision', author='Fixture user',
                  author_role='user', location='fixture conversation')
    for name in ('a', 'b'):
        source(sandbox, name, directory=sandbox[0] / name, loops=[dict(shared)])
    source(sandbox, 'c', directory=sandbox[0] / 'c', loops=[item('oldest', '2026-11-01T00:00:00Z')])
    configure_sweep(sandbox, batch_size=1)
    args = judge(sandbox, offered(inspect(sandbox)), DROP)
    run = read_run(Path(command(sandbox, 'run', '--scope', 'all', *args).stdout.strip()))
    assert run['batch']['items_left'] == 1 and run['batch']['decisions_left'] == 1


def test_judged_items_are_never_offered_again_and_their_decision_is_replanned(sandbox):
    source(sandbox, 'one', directory=sandbox[0] / 'one', loops=[item('first ticket', '2026-11-01T00:00:00Z')])
    source(sandbox, 'two', directory=sandbox[0] / 'two', loops=[item('second ticket', '2026-11-02T00:00:00Z')])
    configure_sweep(sandbox, mode='act', batch_size=5, new_ticket_limit=1)
    ticket = dict(rule='R5', destination='new ticket', read_status='ok', priority='p2', priority_reason='Stated outcome')
    payload, run = run_act(sandbox, judge(sandbox, offered(inspect(sandbox)), ticket))
    created = [w for w in run['work'] if w['operation'] == 'create_ticket']
    assert [w['identity']['text'] for w in created] == ['first ticket']

    complete(sandbox, run)
    assert not offered(inspect(sandbox))
    # Nothing is judged again: the second run re-plans the recorded decision for the kept item.
    payload, run = run_act(sandbox, judge(sandbox, [], ticket))
    assert {w['identity']['text'] for w in run['work'] if w['operation'] == 'create_ticket'} >= {'second ticket'}
    assert run['batch']['items_left'] == 0


def test_an_item_whose_read_failed_is_offered_again(sandbox):
    source(sandbox, loops=[item('needs a read', '2026-11-01T00:00:00Z')])
    configure_sweep(sandbox, mode='act', batch_size=1)
    failed = dict(rule='R5', destination='new ticket', read_status='failed', error='read unavailable')
    payload, run = run_act(sandbox, judge(sandbox, offered(inspect(sandbox)), failed))
    assert run['batch']['items_left'] == 1
    complete_empty(sandbox, payload)
    assert [row['identity']['text'] for _, row in offered(inspect(sandbox))] == ['needs a read']


def test_watch_only_reports_the_batch_and_records_nothing(sandbox):
    source(sandbox, 'a', directory=sandbox[0] / 'a', loops=[item('newer', '2026-11-02T00:00:00Z')])
    source(sandbox, 'b', directory=sandbox[0] / 'b', loops=[item('older', '2026-11-01T00:00:00Z')])
    configure_sweep(sandbox, batch_size=1)
    args = judge(sandbox, offered(inspect(sandbox)), DROP)
    path = Path(command(sandbox, 'run', '--scope', 'all', *args).stdout.strip())
    run = read_run(path)
    assert run['batch']['items_left'] == 1
    assert 'batch' in path.read_text()
    assert [row['identity']['text'] for _, row in offered(inspect(sandbox))] == ['older']


@pytest.mark.parametrize('values', [{'batch_size': 0}, {'batch_size': 1.5}, {'batch_size': True},
                                    {'apply_limit': -1}, {'apply_limit': 2.5}, {'apply_limit': 'ten'}])
def test_mistyped_batch_settings_are_refused(sandbox, values):
    source(sandbox)
    configure_sweep(sandbox, **values)
    command(sandbox, 'inspect', '--scope', 'all', code=1)


def test_lessons_beyond_the_apply_limit_stay_carried_and_a_later_run_applies_them(sandbox, tool):
    checkout, _, _ = clone_pair(sandbox[0])
    # The older lesson's handoff sorts last by name, so the limit follows production time.
    source(sandbox, 'second-handoff', directory=sandbox[0],
           loops=[lesson('Run the suite before reporting ready.', produced_at='2026-11-01T12:00:00Z')])
    source(sandbox, 'first-handoff', directory=sandbox[0],
           loops=[lesson('Read the brief before building.', produced_at='2026-11-02T12:00:00Z')])
    configure(sandbox)
    configure_sweep(sandbox, apply_limit=1)

    args = judge(sandbox, offered(inspect(sandbox)), dict(rule='R4', destination='lessons'))
    payload = json.loads(command(sandbox, 'run', '--scope', 'all', *args,
                                 '--user-profile', str(profile(sandbox))).stdout)
    planned = read_run(Path(payload['report']))
    assert [w['identity']['text'] for w in planned['work']] == ['Run the suite before reporting ready.']
    assert planned['batch']['apply_limit'] == 1 and planned['batch']['apply_limit_reached']
    over, = [row for row in section(sandbox, planned)['filing_outcomes'] if row.get('apply_limited')]
    assert over['outcome'] == 'carried' and over['identity']['text'] == 'Read the brief before building.'
    run, _ = finish(sandbox, payload, agent(assessment(checkout / 'rules.md', new='Run the suite first.\n')))
    assert len(section(sandbox, run)['lessons_applied']) == 1
    assert sorted(p.name for p in sandbox[1].glob('*.json')) == ['first-handoff.json']

    payload = json.loads(command(sandbox, 'run', '--scope', 'all', *judge(sandbox, [], {}),
                                 '--user-profile', str(profile(sandbox))).stdout)
    run, _ = finish(sandbox, payload, agent(assessment(checkout / 'rules.md', new='Read the brief first.\n')))
    assert [row['identity']['text'] for row in section(sandbox, run)['lessons_applied']] == ['Read the brief before building.']
    assert not run['batch']['apply_limit_reached']
    assert not list(sandbox[1].glob('*.json'))


def test_the_apply_limit_counts_knowledge_items_as_well_as_lessons(sandbox, tool):
    _, extra = knowledge_root(sandbox)
    source(sandbox, PRODUCER, directory=sandbox[0], loops=[
        lesson('Run the suite before reporting ready.', produced_at='2026-11-01T12:00:00Z'),
        knowledge('Pickup reads sibling worktrees first.', produced_at='2026-11-02T12:00:00Z'),
        knowledge('Reports name their run identity.', produced_at='2026-11-03T12:00:00Z')])
    configure(sandbox)
    configure_sweep(sandbox, apply_limit=1)

    rows = offered(inspect(sandbox))
    path = sandbox[0] / 'decisions.json'
    path.write_text(json.dumps([dict(handoff=handoff, identity=row['identity'], rule='R4',
                                     destination='lessons' if row['identity']['text'].startswith('Run') else 'knowledge')
                                for handoff, row in rows]))
    payload = json.loads(command(sandbox, 'run', '--scope', 'all', '--decisions', str(path),
                                 '--user-profile', str(profile(sandbox)), *extra).stdout)
    planned = read_run(Path(payload['report']))
    applying = [w for w in planned['work'] if w['operation'] in ('apply_lesson', 'apply_knowledge')]
    assert [w['identity']['text'] for w in applying] == ['Run the suite before reporting ready.']
    over = [row for row in section(sandbox, planned)['filing_outcomes'] if row.get('apply_limited')]
    assert sorted(row['identity']['text'] for row in over) == ['Pickup reads sibling worktrees first.',
                                                               'Reports name their run identity.']
    assert all(row['outcome'] == 'carried' for row in over)
    assert planned['batch']['apply_limit_reached'] and planned['batch']['items_over_limit'] == 2
    assert planned['batch']['lessons_over_limit'] == 0


def test_copies_of_one_lesson_in_several_handoffs_take_one_apply_slot(sandbox, tool):
    copied = lesson('Run the suite before reporting ready.', produced_at='2026-11-01T12:00:00Z')
    for number in range(5):
        source(sandbox, f'copy-{number}', directory=sandbox[0], loops=[copied])
    source(sandbox, 'second', directory=sandbox[0],
           loops=[lesson('Read the brief before building.', produced_at='2026-11-02T12:00:00Z')])
    source(sandbox, 'third', directory=sandbox[0],
           loops=[lesson('Name the run in every report.', produced_at='2026-11-03T12:00:00Z')])
    configure(sandbox)
    configure_sweep(sandbox, apply_limit=2)

    args = judge(sandbox, offered(inspect(sandbox)), dict(rule='R4', destination='lessons'))
    payload = json.loads(command(sandbox, 'run', '--scope', 'all', *args,
                                 '--user-profile', str(profile(sandbox))).stdout)
    planned = read_run(Path(payload['report']))
    applying = [w['identity']['text'] for w in planned['work'] if w['operation'] == 'apply_lesson']
    assert sorted(applying) == ['Read the brief before building.', 'Run the suite before reporting ready.']
    assert sum('shares_ask' in row for row in section(sandbox, planned)['filing_outcomes']) == 4
    over = [row for row in section(sandbox, planned)['filing_outcomes'] if row.get('apply_limited')]
    assert [row['identity']['text'] for row in over] == ['Name the run in every report.']
    assert planned['batch']['items_over_limit'] == 1 and planned['batch']['lessons_over_limit'] == 1


def record_path(sandbox):
    return sandbox[0] / 'reports' / 'judged-items.json'


FAILED_READ = dict(rule='R5', destination='new ticket', read_status='failed', error='read unavailable')


def test_an_item_that_keeps_failing_goes_behind_items_never_offered(sandbox):
    source(sandbox, 'a', directory=sandbox[0] / 'a', loops=[item('always fails', '2026-11-01T00:00:00Z')])
    source(sandbox, 'b', directory=sandbox[0] / 'b', loops=[item('fresh', '2026-11-02T00:00:00Z')])
    configure_sweep(sandbox, mode='act', batch_size=1)
    batch = offered(inspect(sandbox))
    assert [row['identity']['text'] for _, row in batch] == ['always fails']
    payload, _ = run_act(sandbox, judge(sandbox, batch, FAILED_READ))
    complete_empty(sandbox, payload)
    retry, = offered(inspect(sandbox))
    assert retry[1]['identity']['text'] == 'fresh'


def test_a_recorded_decision_that_stops_validating_is_judged_again(sandbox):
    source(sandbox, loops=[item('held ticket', '2026-11-01T00:00:00Z')])
    configure_sweep(sandbox, mode='act', new_ticket_limit=0)
    ticket = dict(rule='R5', destination='new ticket', read_status='ok', priority='p2', priority_reason='Stated outcome')
    payload, _ = run_act(sandbox, judge(sandbox, offered(inspect(sandbox)), ticket))
    complete_empty(sandbox, payload)
    record = json.loads(record_path(sandbox).read_text())
    key, = record['judged']
    record['judged'][key]['rule'] = 'R99'
    record_path(sandbox).write_text(json.dumps(record))
    assert not offered(inspect(sandbox))
    payload, run = run_act(sandbox, judge(sandbox, [], {}))
    assert run['directories'][str(sandbox[0])]['filing_outcomes'][0]['outcome'] == 'failed'
    complete_empty(sandbox, payload)
    assert [row['identity']['text'] for _, row in offered(inspect(sandbox))] == ['held ticket']


@pytest.mark.parametrize('content', ['{not json', '[]', '{"judged": {}, "offers": {"k": 0}}'])
def test_a_malformed_record_stops_the_sweep_and_names_the_file(sandbox, content):
    source(sandbox)
    record_path(sandbox).parent.mkdir(parents=True, exist_ok=True)
    record_path(sandbox).write_text(content)
    error = command(sandbox, 'inspect', '--scope', 'all', code=1).stderr
    assert str(record_path(sandbox)) in error


def test_a_record_that_cannot_be_written_leaves_no_pending_run(sandbox, monkeypatch):
    source(sandbox)
    configure_sweep(sandbox, mode='act')
    args = judge(sandbox, offered(inspect(sandbox)), DROP)
    module = in_process(sandbox, monkeypatch)
    monkeypatch.setattr(module, 'save_judged', fail_with(OSError('disk full')))
    assert module.main(['run', '--scope', 'all', *args, '--user-profile', str(bound_profile(sandbox))]) == 1
    run_act(sandbox, args)


def test_undo_has_restored_items_judged_again_and_a_conflict_keeps_its_record(sandbox):
    restored = source(sandbox, 'restored', directory=sandbox[0] / 'r', loops=[item('restored item', '2026-11-01T00:00:00Z')])
    occupied = source(sandbox, 'occupied', directory=sandbox[0] / 'o', loops=[item('occupied item', '2026-11-02T00:00:00Z')])
    configure_sweep(sandbox, mode='act')
    payload, _ = run_act(sandbox, judge(sandbox, offered(inspect(sandbox)), DROP))
    done = complete_empty(sandbox, payload)
    assert not restored.exists() and not occupied.exists()
    plan = json.loads(command(sandbox, 'undo', '--run-id', done['run_id'], '--user-started').stdout)
    source(sandbox, 'occupied', directory=sandbox[0] / 'o', loops=[item('newer write', '2026-11-03T00:00:00Z')])
    results = sandbox[0] / 'reversals.json'
    results.write_text('[]')
    command(sandbox, 'complete-undo', '--run-id', plan['run_id'], '--results', str(results))
    assert restored.exists()
    texts = {row['identity']['text'] for _, row in offered(inspect(sandbox))}
    assert 'restored item' in texts and 'occupied item' not in texts
    assert len(json.loads(record_path(sandbox).read_text())['judged']) == 1


def accounting_marks(run):
    return {(candidate['path'], json.dumps(row['identity'], sort_keys=True)): row
            for candidate in run['discovery']['candidates']
            for row in candidate.get('items', [])}


@pytest.mark.parametrize('distribution', [
    {'failed': 7, 'carried': 6, 'dropped': 4, 'written': 1, 'read failed': 2},
    {'dropped': 12, 'carried': 3, 'read failed': 5},
])
def test_original_twenty_item_batch_reconciles_after_completion(sandbox, distribution):
    pending = distribution['read failed']
    outcomes = [status for status, count in distribution.items() for _ in range(count)]
    ticket = dict(rule='R5', destination='new ticket', read_status='ok',
                  priority='p2', priority_reason='Stated outcome')
    source(sandbox, loops=[dict(item(f'item {n}', '2026-11-01T00:00:00Z'),
                               detail='large payload ' * 1000) for n in range(20)])
    configure_sweep(sandbox, mode='act', batch_size=20, new_ticket_limit=20)
    batch = offered(inspect(sandbox))
    # Failed reads remain pending judgment; the rest have a settled decision.
    path = sandbox[0] / 'decisions.json'
    path.write_text(json.dumps([dict(handoff=handoff, identity=row['identity'],
                                     **(FAILED_READ if outcomes[n] == 'read failed' else
                                        DROP if outcomes[n] == 'dropped' else
                                        dict(rule='R4', destination='lessons') if outcomes[n] == 'carried' else ticket))
                                for n, (handoff, row) in enumerate(batch)]))
    payload, run = run_act(sandbox, ['--decisions', str(path)])
    original = accounting_marks(run)
    assert len(original) == 20
    assert all(set(mark) == {'identity', 'offered', 'judged'} for mark in original.values())
    assert all(mark['offered'] and not mark['judged'] for mark in original.values())
    source(sandbox, 'later', loops=[item('later discovery', '2026-11-02T00:00:00Z')])
    expected = {row['identity']['text']: outcomes[n] for n, (_, row) in enumerate(batch)}
    done = complete(sandbox, run, [expected[w['identity']['text']] for w in run['work']])
    assert done['phase'] == 'completed'
    actual = {}
    for section in done['directories'].values():
        for row in section['filing_outcomes']:
            actual[row['outcome']] = actual.get(row['outcome'], 0) + 1
    assert actual == distribution
    assert accounting_marks(done) == original
    assert any(c['session_id'] == 'later' for c in done['discovery']['candidates'])
    counts = {'judged': 0, 'pending': 0}
    for section in done['directories'].values():
        for row in section['filing_outcomes']:
            mark = original.get((row['source_handoff'], json.dumps(row['identity'], sort_keys=True)))
            if mark and mark['offered']:
                counts['pending' if row['outcome'] in ('pending judgment', 'read failed') else 'judged'] += 1
    assert counts == {'judged': 20 - pending, 'pending': pending}
    assert sum(counts.values()) == done['batch']['items_offered']


def test_plan_keeps_previously_judged_and_unoffered_marks_without_bodies(sandbox):
    source(sandbox, 'earlier', loops=[item('held ticket', '2026-11-01T00:00:00Z')])
    configure_sweep(sandbox, mode='act', batch_size=1, new_ticket_limit=0)
    ticket = dict(rule='R5', destination='new ticket', read_status='ok',
                  priority='p2', priority_reason='Stated outcome')
    payload, _ = run_act(sandbox, judge(sandbox, offered(inspect(sandbox)), ticket))
    complete_empty(sandbox, payload)
    for n in range(2):
        source(sandbox, f'fresh-{n}', loops=[
            dict(item(f'fresh {n}', '2026-11-02T00:00:00Z'), detail='body' * 10000)])
    inspected = inspect(sandbox)
    expected = {(c['path'], json.dumps(i['identity'], sort_keys=True)):
                {k: i[k] for k in ('identity', 'offered', 'judged')}
                for c in inspected['candidates'] for i in c['items']}
    _, run = run_act(sandbox, judge(sandbox, offered(inspected), DROP))
    assert accounting_marks(run) == expected
    assert {(i['offered'], i['judged']) for i in expected.values()} == {
        (True, False), (False, True), (False, False)}
