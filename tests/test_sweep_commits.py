"""Sweep completion commits its journal around external effects, and once as the call ends."""
import json
import os
from pathlib import Path
import time

import pytest

from test_auto_apply_lessons import clone_pair, git
from test_owed_asks import filed_row, owed_item, sweep_run
from test_sweep import (ENGINE, archive_test_repository, bound_profile, command, decisions, read_run,  # noqa: F401
                        sandbox, source, write_receipt)
from test_sweep_apply import (CHOICES, PRODUCER, agent, assessment, configure, in_process, knowledge, knowledge_root,
                              lesson, start)
from test_sweep_journal import journal_path, operation
from test_sweep_results import act, complete, new_work

RECORDED_022 = Path(__file__).parent / 'fixtures/sweep-journals-0.22.0.json'


class Interrupted(BaseException):
    """A process that stops: no handler in the engine catches it."""


def written(work):
    return dict(write_id=work['write_id'], status='written', destination='record:created',
                receipt=write_receipt(work, 'record:created'))


def test_results_with_no_external_effect_commit_once(sandbox, monkeypatch):
    for name in ('one', 'two', 'three'):
        source(sandbox, name, loops=[{'context': name + ' filed', 'disposition': 'consider'},
                                     {'context': name + ' unread', 'disposition': 'consider'}])
    run = act(sandbox, [new_work(), dict(new_work(), read_status='failed', error='read unavailable')])
    assert len(run['work']) == 3
    engine = in_process(sandbox, monkeypatch)
    atomic, commits = engine.atomic_write, []

    def counted(path, text, mtime_ns=None):
        if path.name.endswith('.journal.json'):
            commits.append(path)
        return atomic(path, text, mtime_ns)

    monkeypatch.setattr(engine, 'atomic_write', counted)
    results = sandbox[0] / 'results.json'
    results.write_text(json.dumps([written(work) for work in run['work']]))
    assert engine.main(['complete', '--run-id', run['run_id'], '--results', str(results)]) == 0
    assert len(commits) == 1
    done = json.loads(commits[0].read_text())['payload']
    assert done['phase'] == 'completed'
    assert [row['receipt'] for row in done['work']] == [written(work)['receipt'] for work in run['work']]
    assert len(list(sandbox[1].glob('*.json'))) == 3


def interrupt(engine, monkeypatch, owner, name, moment, is_effect):
    """Stop completion at one effect, once: right before it, or at the first journal write after it."""
    original, atomic = getattr(owner, name), engine.atomic_write
    done, armed = [], [True]

    def effect(*args, **kwargs):
        if not is_effect(*args, **kwargs):
            return original(*args, **kwargs)
        if moment == 'before' and armed:
            armed.clear()
            raise Interrupted
        result = original(*args, **kwargs)
        done.append(args)
        return result

    def write(path, text, mtime_ns=None):
        if moment == 'after' and armed and done and path.name.endswith('.journal.json'):
            armed.clear()
            raise OSError('lost save after the effect')
        return atomic(path, text, mtime_ns)

    monkeypatch.setattr(owner, name, effect)
    monkeypatch.setattr(engine, 'atomic_write', write)
    return done, armed


def drive(engine, sandbox, payload, answer, *extra, verb='complete'):
    """Answer each round; a call that stops is repeated with the same results file."""
    path = Path(payload['report'])
    results = sandbox[0] / 'rounds.json'
    for _ in range(5):
        run = read_run(path)
        if run['phase'] == 'completed':
            assert not engine.pending_path().exists()
            return run
        rows = [answer(work) for work in run['work'] if verb == 'complete-undo' or work['outcome'] == 'intent']
        results.write_text(json.dumps(rows))
        args = [verb, '--run-id', run['run_id'], '--results', str(results), *extra]
        try:
            status = engine.main(args)
        except Interrupted:
            status = None
        if status != 0:
            assert engine.pending_path().exists()
            assert engine.main(args) == 0
    raise AssertionError('the run never completed')


def assert_recorded(run):
    assert all(row['outcome'] not in ('intent', 'uncertain', 'assessed', 'failed') for row in run['work'])
    undo = [(row['kind'], row.get('write_id'), row['path'] if row['kind'] == 'handoff' else None)
            for row in run['undo_items']]
    assert len(undo) == len(set(undo))


MOMENTS = pytest.mark.parametrize('moment', ['before', 'after'])


def ledger_write(status):
    """The write that is an apply's effect: its outcome reaching the ledger, before any delivery."""
    return lambda session, record: (record.get('outcome', {}).get('status') == status
                                    and record['outcome'].get('delivery') != 'pushed')


@MOMENTS
def test_interrupted_lesson_apply_and_push_happen_once(sandbox, monkeypatch, moment):
    for effect in ('apply', 'push'):
        base = sandbox[0] / effect
        base.mkdir()
        checkout, remote, _ = clone_pair(base)
        pushed = git(remote, 'rev-parse', 'main')
        source(sandbox, PRODUCER, loops=[lesson('Lesson for ' + effect)])
        configure(sandbox)
        payload = start(sandbox)
        with monkeypatch.context() as patch:
            engine = in_process(sandbox, patch)
            if effect == 'apply':
                done, armed = interrupt(engine, patch, engine.handoff, 'append_ledger', moment, ledger_write('applied'))
            else:
                done, armed = interrupt(engine, patch, engine.checklist.lessons, '_push', moment, lambda *a: True)
            run = drive(engine, sandbox, payload, agent(assessment(checkout / 'rules.md')))
        assert not armed and len(done) == 1
        assert_recorded(run)
        assert git(remote, 'log', '--format=%s', f'{pushed}..main').splitlines() == ['lesson: Add the suite rule']
        row, = run['directories'][str(sandbox[0])]['lessons_applied']
        assert row['delivery'] == 'pushed'


@MOMENTS
def test_interrupted_knowledge_apply_happens_once(sandbox, monkeypatch, moment):
    source(sandbox, PRODUCER, loops=[knowledge()])
    configure(sandbox)
    payload = start(sandbox, destination='knowledge')
    root, extra = knowledge_root(sandbox)
    note = root / 'wiki/pickup.md'

    def answer(work):
        note.write_text('# Pickup\n\nReads sibling worktrees first.\n')
        return agent(knowledge_row={'capture': 'wiki', 'created': [str(note)], 'updated': []})(work)

    engine = in_process(sandbox, monkeypatch)
    done, armed = interrupt(engine, monkeypatch, engine.handoff, 'append_ledger', moment, ledger_write('captured'))
    run = drive(engine, sandbox, payload, answer, *extra)
    assert not armed and len(done) == 1
    assert_recorded(run)
    row, = run['directories'][str(sandbox[0])]['knowledge_captured']
    assert row['outcome'] == 'written' and row['receipt'] and 'applying' not in row


@MOMENTS
def test_interrupted_delivered_ask_is_written_to_its_ledger_once(sandbox, monkeypatch, moment):
    source(sandbox, PRODUCER, loops=[lesson('New skill release-check: four ordered steps done by hand.')])
    configure(sandbox)
    engine = in_process(sandbox, monkeypatch)
    done, armed = interrupt(engine, monkeypatch, engine.handoff, 'append_ledger', moment,
                            lambda session, record: bool(record.get('outcome', {}).get('ask_delivered')))
    run = drive(engine, sandbox, start(sandbox),
                agent({'recommend': 'apply', 'new_skill': True, 'choices': CHOICES}))
    assert not armed and len(done) == 1
    assert_recorded(run)
    ask, = run['directories'][str(sandbox[0])]['asks_raised']
    assert ask['outcome'] == 'written' and ask['receipt'] and 'applying' not in ask


@MOMENTS
@pytest.mark.parametrize('fact', ['tickets', 'asked'])
def test_interrupted_owed_ask_is_recorded_and_raised_once(sandbox, monkeypatch, fact, moment):
    path = source(sandbox, loops=[owed_item('Finish the report', session='source')])
    planned = sweep_run(sandbox, owed=True)
    engine = in_process(sandbox, monkeypatch)
    done, armed = interrupt(engine, monkeypatch, engine.checklist, '_add_owed_asks_line', moment,
                            lambda item, **facts: fact in facts)
    report, = (sandbox[0] / 'reports').rglob('*' + planned['run_id'] + '.md')
    run = drive(engine, sandbox, {'report': str(report)}, written)
    assert done and not armed
    assert_recorded(run)
    assert [work['operation'] for work in run['work']] == ['comment', 'ask']
    row = filed_row(sandbox, run)
    assert row['outcome'] == 'written' and row['ask_status'] == 'filed' and not path.exists()
    lines = engine.checklist._owed_asks_lines(row['item'])[2]
    name = {'identity': row['identity']}
    assert lines == [dict(name, tickets=['example/project#7', 'record:created'], request_pending=True),
                     dict(name, ticket_receipt=row['receipt']), dict(name, asked=True)]
    assert row['receipt'] == {'identity': row['identity'], 'destination': 'record:created'}


@MOMENTS
def test_interrupted_ask_history_write_happens_once(sandbox, monkeypatch, moment):
    source(sandbox, loops=[])
    evidence = sandbox[0] / 'open.json'
    evidence.write_text(json.dumps({'session_ids': ['source'], 'method': 'inspection'}))
    cfg = json.loads(sandbox[2].read_text())
    cfg['sweep']['mode'] = 'act'
    sandbox[2].write_text(json.dumps(cfg))
    empty = sandbox[0] / 'empty-decisions.json'
    empty.write_text('[]')
    payload = json.loads(command(sandbox, 'run', '--scope', 'all', '--decisions', str(empty), '--open-sessions',
                                 str(evidence), '--user-profile', str(bound_profile(sandbox))).stdout)
    engine = in_process(sandbox, monkeypatch)
    done, armed = interrupt(engine, monkeypatch, engine, 'save_ask_history', moment, lambda *a: True)
    run = drive(engine, sandbox, payload, written)
    assert not armed and len(done) == 1
    assert_recorded(run)
    ask, = [row for row in run['work'] if row['operation'] == 'ask']
    assert ask['outcome'] == 'written'
    assert list(json.loads((sandbox[0] / 'reports/open-session-asks.json').read_text())) == ['source']


@MOMENTS
def test_interrupted_worktree_removal_and_archive_happen_once(sandbox, monkeypatch, moment):
    for effect in ('removal', 'archive'):
        base = sandbox[0] / effect
        base.mkdir()
        inner = (base, *sandbox[1:])
        root, directory = archive_test_repository(inner, 'linked')
        path = source(sandbox, effect, directory=directory, loops=[])
        run = act(sandbox)
        with monkeypatch.context() as patch:
            engine = in_process(sandbox, patch)
            if effect == 'removal':
                done, armed = interrupt(engine, patch, engine, 'git_read', moment,
                                        lambda _, *args: args[:2] == ('worktree', 'remove'))
            else:
                done, armed = interrupt(engine, patch, engine.Path, 'rename', moment,
                                        lambda self, target: self == path)
            report = sandbox[0] / 'reports' / (run['run_id'] + '.md')
            finished = drive(engine, sandbox, {'report': str(report)}, written)
        assert not armed and len(done) == 1
        assert_recorded(finished)
        assert not root.exists() and not path.exists() and (sandbox[1] / 'archive' / path.name).exists()
        section = finished['directories'][str(directory)]
        assert [row['outcome'] for row in section['worktrees_removed']] == ['removed']
        assert [row['outcome'] for row in section['handoffs_archived']] == ['archived']


@MOMENTS
def test_interrupted_undo_restoration_happens_once(sandbox, monkeypatch, moment):
    path = source(sandbox)
    original = path.read_bytes()
    run = complete(sandbox, act(sandbox))
    payload = json.loads(command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started').stdout)
    engine = in_process(sandbox, monkeypatch)
    done, armed = interrupt(engine, monkeypatch, engine.os, 'link', moment, lambda *a, **k: True)
    undone = drive(engine, sandbox, payload, lambda work: dict(write_id=work['write_id'], status='reversed'),
                   verb='complete-undo')
    assert not armed and len(done) == 1
    assert [row['outcome'] for row in undone['items']] == ['reversed', 'reversed']
    assert path.read_bytes() == original


def test_save_takes_its_revision_without_reading_and_refuses_a_changed_journal(sandbox, monkeypatch):
    engine = in_process(sandbox, monkeypatch)
    path = sandbox[0] / 'abc.undo.md'
    journal = journal_path(path)
    engine.save_operation(path, operation())
    with monkeypatch.context() as patch:
        patch.setattr(engine, 'read_journal', lambda path: pytest.fail('a save parsed the journal it wrote'))
        engine.save_operation(path, operation())
    envelope = json.loads(journal.read_text())
    assert envelope['revision'] == 2
    journal.write_text(json.dumps(dict(envelope, revision=40)))
    outside = journal.read_bytes()
    with pytest.raises(engine.DurableSaveError, match='changed or replaced'):
        engine.save_operation(path, operation())
    assert journal.read_bytes() == outside


def test_journal_replaced_between_read_and_first_save_is_refused(sandbox, monkeypatch):
    path = sandbox[0] / 'abc.undo.md'
    journal = journal_path(path)
    in_process(sandbox, monkeypatch).save_operation(path, operation())
    engine = in_process(sandbox, monkeypatch)  # A process that has only read the journal.
    engine.read_journal(journal)
    replacement = sandbox[0] / 'replacement'
    replacement.write_bytes(journal.read_bytes())
    os.replace(replacement, journal)
    outside = journal.read_bytes()
    with pytest.raises(engine.DurableSaveError, match='changed or replaced'):
        engine.save_operation(path, operation())
    assert journal.read_bytes() == outside


@pytest.mark.parametrize('kind', ['unfinished', 'completed'])
def test_journals_recorded_by_0_22_0_complete_and_undo(sandbox, monkeypatch, kind):
    base, store, config, _ = sandbox
    recorded = json.loads(RECORDED_022.read_text().replace('{SANDBOX}', str(base)))[kind]
    engine = in_process(sandbox, monkeypatch)
    envelope = recorded['journal']
    run = envelope['payload']
    assert any('unfiled_items' in section for section in run['directories'].values())
    assert any(candidate.get('items') for candidate in run['discovery']['candidates'])
    config.write_text(json.dumps({'sweep': {'report_location': str(base / 'reports'), 'mode': 'act'}}))
    # File identity cannot be recorded, so each handoff is written here and its snapshot taken again.
    home = store if kind == 'unfinished' else store / 'archive'
    home.mkdir(exist_ok=True)
    snapshots = {}
    for name, text in recorded['handoffs'].items():
        (home / name).write_text(text)
        old = time.time() - 5 * 86400
        os.utime(home / name, (old, old))
        snapshots[str(store / name)] = engine.read_handoff_source(home / name)[1]
    for candidate in run['discovery']['candidates']:
        candidate['source_snapshot'] = snapshots[candidate['path']]
    for entry in run['undo_items']:
        if entry['kind'] == 'handoff':
            entry['snapshot'] = snapshots[entry['path']]
    report = Path(envelope['report'])
    report.parent.mkdir()
    journal = journal_path(report)
    journal.write_text(json.dumps(envelope, indent=2))
    if kind == 'unfinished':
        expected_marks = {
            candidate['path']: [{key: item[key] for key in ('identity', 'offered', 'judged')}
                                for item in candidate['items']]
            for candidate in run['discovery']['candidates']}
        engine.pending_path().write_text(json.dumps(dict(run_id=run['run_id'], mode='act', journal=str(journal))))
        run = drive(engine, sandbox, {'report': str(report)}, written)
        assert not any('unfiled_items' in section for section in run['directories'].values())
        assert {candidate['path']: candidate['items']
                for candidate in run['discovery']['candidates']} == expected_marks
    assert not list(store.glob('*.json'))
    undo = json.loads(command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started').stdout)
    undone = drive(engine, sandbox, undo, lambda work: dict(write_id=work['write_id'], status='reversed'),
                   verb='complete-undo')
    assert [row['outcome'] for row in undone['items']] == ['reversed'] * 3
    assert sorted(path.name for path in store.glob('*.json')) == sorted(recorded['handoffs'])
