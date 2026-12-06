"""A sweep judges a bounded batch per run, re-plans what it judged, and applies a limited number of lessons."""
import json
from pathlib import Path

import pytest

from test_auto_apply_lessons import clone_pair
from test_sweep import assert_readable_report, bound_profile, command, read_run, sandbox, source  # noqa: F401
from test_sweep_results import complete
from test_sweep_apply import PRODUCER, agent, assessment, configure, finish, lesson, profile, section, tool  # noqa: F401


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
    assert 'batch' in path.read_text().split('```json')[0]
    assert [row['identity']['text'] for _, row in offered(inspect(sandbox))] == ['older']


@pytest.mark.parametrize('values', [{'batch_size': 0}, {'batch_size': 1.5}, {'batch_size': True},
                                    {'apply_limit': -1}, {'apply_limit': 2.5}, {'apply_limit': 'ten'}])
def test_mistyped_batch_settings_are_refused(sandbox, values):
    source(sandbox)
    configure_sweep(sandbox, **values)
    command(sandbox, 'inspect', '--scope', 'all', code=1)


def test_lessons_beyond_the_apply_limit_stay_carried_and_a_later_run_applies_them(sandbox, tool):
    checkout, _, _ = clone_pair(sandbox[0])
    source(sandbox, 'first-handoff', directory=sandbox[0],
           loops=[lesson('Run the suite before reporting ready.', produced_at='2026-11-01T12:00:00Z')])
    source(sandbox, 'second-handoff', directory=sandbox[0],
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
    assert sorted(p.name for p in sandbox[1].glob('*.json')) == ['second-handoff.json']

    payload = json.loads(command(sandbox, 'run', '--scope', 'all', *judge(sandbox, [], {}),
                                 '--user-profile', str(profile(sandbox))).stdout)
    run, _ = finish(sandbox, payload, agent(assessment(checkout / 'rules.md', new='Read the brief first.\n')))
    assert [row['identity']['text'] for row in section(sandbox, run)['lessons_applied']] == ['Read the brief before building.']
    assert not run['batch']['apply_limit_reached']
    assert not list(sandbox[1].glob('*.json'))
