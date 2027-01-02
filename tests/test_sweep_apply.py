"""A sweep with the auto-apply setting on, driven through its command line with stub bindings."""
import importlib.util
import hashlib
import json
import os
from pathlib import Path

import pytest

from test_auto_apply_lessons import (assert_checkout_untouched, clone_pair, git, move_remote, pull_request_command,
                                     refuse_main, write_policy)
from test_sweep import (ENGINE, assert_readable_report, bound_profile, command, decisions, new_work, read_run,  # noqa: F401
                        sandbox, source, unfiled, write_receipt)

PRODUCER = 'abandoned-session'


@pytest.fixture(params=['claude', 'codex'])
def tool(request, sandbox):
    """The same run under each tool; only the tool's own environment differs."""
    base = sandbox[0]
    sandbox[3].update(CLAUDE_CONFIG_DIR=str(base / 'claude'),
                      HIPPOCAMPUS_HARNESS=request.param, CODEX_THREAD_ID='driver' if request.param == 'codex' else '')
    return request.param


def configure(sandbox, mode='act', setting=True):
    config = json.loads(sandbox[2].read_text())
    config['sweep']['mode'] = mode
    sandbox[2].write_text(json.dumps(config))
    write_policy(True if setting else None)


def profile(sandbox, persist=True, ask=True):
    data = {'name': 'test'}
    if ask:
        data['ask'] = {'command': '/ask'}
    if persist:
        data['bindings'] = {'persist': {'command': '/persist', 'consumes': []}}
    path = sandbox[0] / 'profile.json'
    path.write_text(json.dumps(data))
    return path


def lesson(text='Run the suite before reporting ready.', **changes):
    return {'type': 'lesson', 'session_id': PRODUCER, 'produced_at': '2026-11-01T12:00:00Z',
            'disposition': 'route through improve-harness', 'context': text, **changes}


def knowledge(text='Pickup reads sibling worktrees first.', **changes):
    return {'type': 'knowledge', 'session_id': PRODUCER, 'produced_at': '2026-11-01T12:00:00Z',
            'disposition': 'route through knowledge-capture', 'context': text, **changes}


def assessment(target, new='Run the suite first.\n', **changes):
    return {'recommend': 'apply', 'target': str(target), 'change': 'Add the suite rule',
            'evidence': 'A generator reported ready with failing tests.', 'edits': [{'new': new}], **changes}


def start(sandbox, destination='lessons', persist=True, ask=True):
    args = decisions(sandbox, [dict(rule='R4', destination=destination)])
    result = command(sandbox, 'run', '--scope', 'all', *args, '--user-profile', str(profile(sandbox, persist, ask)))
    return json.loads(result.stdout)


def finish(sandbox, payload, answer, *extra):
    """Stand in for the agent: answer each round's new intents until the run completes."""
    path = Path(payload['report'])
    rounds = []
    for _ in range(5):
        run = read_run(path)
        rows = [answer(work) for work in run['work'] if work['outcome'] == 'intent']
        rounds.append([row for row in run['work'] if row['outcome'] == 'intent'])
        results = sandbox[0] / 'results.json'
        results.write_text(json.dumps([row for row in rows if row]))
        command(sandbox, 'complete', '--run-id', run['run_id'], '--results', str(results), *extra)
        run = read_run(path)
        if run['phase'] == 'completed':
            assert_readable_report(path.read_text(), run)
            return run, rounds
    raise AssertionError('the run never completed')


def agent(lesson_row=None, knowledge_row=None):
    def answer(work):
        result = {'write_id': work['write_id']}
        if work['operation'] in ('apply_lesson', 'read_ask') and work.get('item_kind') != 'knowledge':
            return {**result, 'status': 'assessed', 'lesson': lesson_row}
        if work['operation'] == 'apply_knowledge' or work['operation'] == 'read_ask' and work.get('item_kind') == 'knowledge':
            return {**result, 'status': 'assessed', 'knowledge': knowledge_row}
        return {**result, 'status': 'written', 'receipt': write_receipt(work, work['operation']),
                'destination': work['operation']}
    return answer


def section(sandbox, run):
    return run['directories'][str(sandbox[0])]


def archived(sandbox, name='source'):
    return (sandbox[1] / 'archive' / (name + '.json')).exists() and not (sandbox[1] / (name + '.json')).exists()


def commits(checkout):
    return int(git(checkout, 'rev-list', '--count', 'HEAD'))


def test_carried_lesson_is_applied_pushed_and_its_handoff_archived(sandbox, tool):
    checkout, remote, _ = clone_pair(sandbox[0])
    source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    payload = start(sandbox)
    work, = payload['work']
    assert work['operation'] == 'apply_lesson' and work['native_step'] == 'lessons'
    assert work['command'].endswith('improve-harness')
    assert 'Run the suite first.' not in (checkout / 'rules.md').read_text()
    run, rounds = finish(sandbox, payload, agent(assessment(checkout / 'rules.md')))
    assert [[row['operation'] for row in group] for group in rounds] == [['apply_lesson'], ['persist']]
    assert rounds[1][0]['command'] == '/persist' and rounds[1][0]['checkouts'] == [str(checkout.resolve())]
    row, = section(sandbox, run)['lessons_applied']
    head = git(checkout, 'rev-parse', 'HEAD')
    assert row['outcome'] == 'written' and row['delivery'] == 'pushed'
    assert row['receipt'] == row['commit'] == head == git(remote, 'rev-parse', 'main')
    assert row['destination'] == str((checkout / 'rules.md').resolve())
    assert git(checkout, 'log', '-1', '--format=%s') == 'lesson: Add the suite rule'
    assert archived(sandbox, PRODUCER)
    assert head in Path(payload['report']).read_text()


def test_skipped_lesson_is_dropped_and_the_handoff_archived(sandbox, tool):
    source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    run, rounds = finish(sandbox, start(sandbox), agent({'recommend': 'skip', 'reason': 'Future impact is noise'}))
    assert len(rounds) == 1
    row, = section(sandbox, run)['items_dropped']
    assert row['outcome'] == 'dropped' and row['reason'] == 'Future impact is noise'
    assert archived(sandbox, PRODUCER)


def test_target_outside_git_has_its_path_as_receipt_and_needs_no_persist(sandbox, tool):
    target = sandbox[0] / 'notes.md'
    target.write_text('# Notes\n')
    source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    run, rounds = finish(sandbox, start(sandbox, persist=False), agent(assessment(target)))
    row, = section(sandbox, run)['lessons_applied']
    assert row['receipt'] == str(target.resolve()) and 'commit' not in row
    assert 'Run the suite first.' in target.read_text() and len(rounds) == 1
    assert archived(sandbox, PRODUCER)


def test_watch_only_applies_nothing_and_reports_what_it_would_apply(sandbox, tool):
    checkout, _, _ = clone_pair(sandbox[0])
    path = source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox, mode='watch-only')
    before, head = (checkout / 'rules.md').read_text(), git(checkout, 'rev-parse', 'HEAD')
    args = decisions(sandbox, [dict(rule='R4', destination='lessons')])
    report = Path(command(sandbox, 'run', '--scope', 'all', *args, '--user-profile', str(profile(sandbox))).stdout.strip())
    run = read_run(report)
    row, = section(sandbox, run)['would_apply']
    assert row['outcome'] == 'would apply' and row['identity']['text'] == lesson()['context']
    assert '### Would apply' in report.read_text() and 'Watch-only' in report.read_text()
    assert (checkout / 'rules.md').read_text() == before and git(checkout, 'rev-parse', 'HEAD') == head
    assert path.exists() and not (sandbox[0] / 'handoff-ledger').exists()


@pytest.mark.parametrize('item,destination', [(lesson(), 'lessons'), (knowledge(), 'knowledge')])
def test_setting_off_carries_as_today(sandbox, tool, item, destination):
    path = source(sandbox, PRODUCER, loops=[item])
    configure(sandbox, setting=False)
    payload = start(sandbox, destination)
    work, = payload['work']
    assert work['operation'] == 'native_step' and work['unattended'] is True
    run, _ = finish(sandbox, payload, lambda work: {'write_id': work['write_id'], 'status': 'carried'})
    text = Path(payload['report']).read_text()
    assert section(sandbox, run)['filing_outcomes'][0]['outcome'] == 'carried'
    assert path.exists() and 'auto_apply' not in run and 'persist_binding' not in run
    assert 'lessons_applied' not in section(sandbox, run)
    assert '### Would apply' not in text and '### Lessons applied' not in text


def test_lesson_routing_that_requires_proposals_carries_lessons_and_says_why(sandbox, tool):
    path = source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    write_policy(True, 'lesson-policy: propose\n')
    payload = start(sandbox)
    work, = payload['work']
    assert work['operation'] == 'native_step' and 'sets lesson-policy: propose' in work['reason']
    run, _ = finish(sandbox, payload, lambda work: {'write_id': work['write_id'], 'status': 'carried'})
    assert run['auto_apply']['lessons'] == 'propose' and path.exists()


def reject_pushes(remote):
    hook = remote / 'hooks/pre-receive'
    hook.write_text('#!/bin/sh\necho "remote: refused by test" >&2\nexit 1\n')
    hook.chmod(0o755)
    return hook


def test_a_push_that_still_fails_keeps_the_handoff_and_a_rerun_never_applies_twice(sandbox, tool):
    checkout, remote, _ = clone_pair(sandbox[0])
    hook = reject_pushes(remote)
    path = source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    count = commits(checkout)
    run, _ = finish(sandbox, start(sandbox), agent(assessment(checkout / 'rules.md')))
    row, = section(sandbox, run)['lessons_not_pushed']
    commit = git(checkout, 'rev-parse', 'HEAD')
    assert row['commit'] == commit and row['outcome'] == 'not pushed'
    assert row['delivery'] == 'committed, not pushed' and 'refused by test' in row['error']
    assert path.exists() and not section(sandbox, run)['lessons_applied']
    kept, = section(sandbox, run)['handoffs_kept']
    assert commit in kept['reason'] and 'refused by test' in kept['reason']
    hook.unlink()
    # The rerun finds the receipt in the ledger: no assessment, one push, no second commit.
    payload = start(sandbox)
    assert payload['work'] == []
    run, rounds = finish(sandbox, payload, agent())
    assert [[row['operation'] for row in group] for group in rounds] == [[], ['persist']]
    assert commits(checkout) == count + 1 and git(remote, 'rev-parse', 'main') == commit
    assert section(sandbox, run)['already_settled'][0]['delivery'] == 'pushed'
    assert not section(sandbox, run)['lessons_applied']
    assert archived(sandbox, PRODUCER)


def test_remote_that_moved_is_brought_in_and_pushed_once(sandbox, tool):
    checkout, remote, other = clone_pair(sandbox[0])
    source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    payload = start(sandbox)
    move_remote(other)
    run, _ = finish(sandbox, payload, agent(assessment(checkout / 'rules.md')))
    row, = section(sandbox, run)['lessons_applied']
    assert (row['delivery'], row['attempts']) == ('pushed', 2)
    assert git(remote, 'merge-base', '--is-ancestor', row['commit'], 'main') == ''
    assert archived(sandbox, PRODUCER)


def test_refused_direct_push_reaches_a_pull_request_and_leaves_the_checkout_untouched(sandbox, tool):
    checkout, remote, _ = clone_pair(sandbox[0])
    refuse_main(remote)
    log, routing = pull_request_command(sandbox[0])
    source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    write_policy(True, routing)
    payload = start(sandbox)
    run, _ = finish(sandbox, payload, agent(assessment(checkout / 'rules.md')))
    row, = section(sandbox, run)['lessons_applied']
    assert (row['delivery'], row['pull_request']) == ('pull request', 'https://example.invalid/pull/7')
    assert git(remote, 'rev-parse', row['lesson_branch']) == row['commit'] and 'local_commit' not in row
    assert json.loads(log.read_text().splitlines()[0])['branch'] == row['lesson_branch']
    assert_checkout_untouched(checkout)
    assert 'https://example.invalid/pull/7' in Path(payload['report']).read_text()
    assert archived(sandbox, PRODUCER)


def test_persist_unbound_reports_the_commit_and_keeps_the_handoff(sandbox, tool):
    checkout, remote, _ = clone_pair(sandbox[0])
    pushed = git(remote, 'rev-parse', 'main')
    path = source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    run, rounds = finish(sandbox, start(sandbox, persist=False), agent(assessment(checkout / 'rules.md')))
    row, = section(sandbox, run)['lessons_not_pushed']
    assert row['commit'] == git(checkout, 'rev-parse', 'HEAD') and 'persist is unbound' in row['error']
    assert len(rounds) == 1 and path.exists() and git(remote, 'rev-parse', 'main') == pushed


@pytest.mark.parametrize('status,error,expected', [
    ('failed', 'persist stub failed', 'persist stub failed'), ('uncertain', 'persist stub failed', 'persist stub failed'),
    ('uncertain', None, 'no error given'), (None, None, 'missing result')])
def test_delivery_waits_for_a_confirmed_persist(sandbox, tool, status, error, expected):
    checkout, remote, _ = clone_pair(sandbox[0])
    pushed = git(remote, 'rev-parse', 'main')
    path = source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    base = agent(assessment(checkout / 'rules.md'))

    def answer(work):
        if work['operation'] != 'persist':
            return base(work)
        return {'write_id': work['write_id'], 'status': status, 'error': error} if status else None

    payload = start(sandbox)
    run, _ = finish(sandbox, payload, answer)
    row, = section(sandbox, run)['lessons_not_pushed']
    # Delivery never ran, so nothing is committed yet.
    assert 'commit' not in row and row['delivery'] == 'carried, not pushed' and expected in row['error']
    assert git(checkout, 'rev-parse', 'HEAD') == git(remote, 'rev-parse', 'main') == pushed and path.exists()
    assert expected in Path(payload['report']).read_text()
    # The lesson is not lost: the next run confirms persist and delivers it once.
    run, _ = finish(sandbox, start(sandbox), agent())
    assert git(remote, 'log', '--format=%s', f'{pushed}..main').splitlines() == ['lesson: Add the suite rule']
    assert git(checkout, 'rev-parse', 'HEAD') == git(remote, 'rev-parse', 'main') and archived(sandbox, PRODUCER)


def test_undo_lists_lesson_commits_and_reverts_none(sandbox, tool):
    checkout, remote, _ = clone_pair(sandbox[0])
    path = source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    run, _ = finish(sandbox, start(sandbox), agent(assessment(checkout / 'rules.md')))
    commit = git(checkout, 'rev-parse', 'HEAD')
    assert all(row['kind'] == 'handoff' for row in run['undo_items'])
    undo = json.loads(command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started').stdout)
    assert undo['work'] == []
    listed, = undo['applied_left_in_place']
    assert listed['commit'] == commit and listed['applied_kind'] == 'lesson'
    results = sandbox[0] / 'undo-results.json'
    results.write_text('[]')
    done = json.loads(command(sandbox, 'complete-undo', '--run-id', run['run_id'], '--results', str(results)).stdout)
    assert commit in Path(done['report']).read_text()
    assert path.exists() and 'Run the suite first.' in (checkout / 'rules.md').read_text()
    assert git(checkout, 'rev-parse', 'HEAD') == commit == git(remote, 'rev-parse', 'main')
    # The restored handoff never applies its lesson again.
    payload = start(sandbox)
    assert payload['work'] == []
    finish(sandbox, payload, agent())
    assert git(checkout, 'rev-parse', 'HEAD') == commit and archived(sandbox, PRODUCER)


def always_loaded(sandbox, ask=True):
    checkout, _, _ = clone_pair(sandbox[0])
    source(sandbox, PRODUCER, loops=[lesson(choices=['approve', 'decline'])])
    configure(sandbox)
    return finish(sandbox, start(sandbox, ask=ask), agent(assessment(checkout / 'rules.md', always_loaded=True))), checkout


def test_always_loaded_lesson_raises_a_text_ask_naming_the_pushed_commit(sandbox, tool):
    (run, rounds), checkout = always_loaded(sandbox)
    ask, = rounds[2]
    assert ask['operation'] == 'ask' and ask['choices'] == []
    assert git(checkout, 'rev-parse', 'HEAD') in ask['ask']['text'] and 'already applied' in ask['ask']['text']
    assert archived(sandbox, PRODUCER)


def test_always_loaded_lesson_without_an_ask_binding_keeps_its_handoff(sandbox, tool):
    (run, _), _ = always_loaded(sandbox, ask=False)
    assert section(sandbox, run)['asks_raised'][0]['outcome'] == 'unbound'
    assert (sandbox[1] / (PRODUCER + '.json')).exists()


def test_two_handoffs_carrying_one_lesson_apply_it_once(sandbox, tool):
    checkout, _, _ = clone_pair(sandbox[0])
    source(sandbox, PRODUCER, loops=[lesson()])
    source(sandbox, 'successor', loops=[lesson()])
    configure(sandbox)
    count = commits(checkout)
    payload = start(sandbox)
    assert len(payload['work']) == 1
    first = agent(assessment(checkout / 'rules.md'))
    run, _ = finish(sandbox, payload, first)
    assert commits(checkout) == count + 1
    assert (checkout / 'rules.md').read_text().count('Run the suite first.') == 1
    assert archived(sandbox, PRODUCER) and archived(sandbox, 'successor')
    # The second handoff only found the first one's outcome, so this run applied one lesson.
    assert len(section(sandbox, run)['lessons_applied']) == 1
    assert len(section(sandbox, run)['already_settled']) == 1
    undo = json.loads(command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started').stdout)
    assert len(undo['applied_left_in_place']) == 1


def seed_ledger(sandbox, session, *rows):
    ledger = sandbox[0] / 'handoff-ledger'
    ledger.mkdir(exist_ok=True)
    with (ledger / f'session-touched-paths.{session}.jsonl').open('a') as handle:
        for row in rows:
            handle.write(json.dumps(row) + '\n')


def wrap_outcome(checkout):
    return {'kind': 'lesson_outcome', 'outcome': {
        'identity': [PRODUCER, lesson()['produced_at'], 'lesson', lesson()['context']], 'status': 'applied',
        'target': str(checkout / 'rules.md'), 'commit': git(checkout, 'rev-parse', 'HEAD'), 'delivery': 'pushed'}}


@pytest.mark.parametrize('ledger', ['successor', 'a-third-session'])
def test_lesson_a_wrap_applied_is_found_in_any_ledger_and_reported_as_settled(sandbox, tool, ledger):
    checkout, _, _ = clone_pair(sandbox[0])
    source(sandbox, 'successor', loops=[lesson()])
    configure(sandbox)
    row = wrap_outcome(checkout)
    # One malformed row fails only itself: the settled lesson after it is still found.
    seed_ledger(sandbox, ledger, {'kind': 'lesson_outcome', 'outcome': {'status': 'applied'}}, row)
    payload = start(sandbox)
    assert payload['work'] == []
    run, _ = finish(sandbox, payload, agent())
    settled, = section(sandbox, run)['already_settled']
    assert settled['receipt'] == row['outcome']['commit'] and settled['outcome'] == 'already_written'
    damaged, = run['errors']
    assert damaged['path'].endswith(f'session-touched-paths.{ledger}.jsonl') and 'row 1' in damaged['reason']
    assert 'session-touched-paths' in Path(payload['report']).read_text()
    assert not section(sandbox, run)['lessons_applied']
    assert '### Already settled' in Path(payload['report']).read_text()
    assert archived(sandbox, 'successor')
    undo = json.loads(command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started').stdout)
    assert 'applied_left_in_place' not in undo


def test_capture_a_wrap_recorded_is_reported_as_settled_and_undo_never_lists_it(sandbox, tool):
    source(sandbox, PRODUCER, loops=[knowledge()])
    configure(sandbox)
    seed_ledger(sandbox, PRODUCER, {'kind': 'knowledge_outcome', 'outcome': {
        'identity': [PRODUCER, knowledge()['produced_at'], 'knowledge', knowledge()['context']],
        'status': 'captured', 'capture': 'wiki', 'context': knowledge()['context'],
        'created': ['wiki/topic.md'], 'updated': []}})
    payload = start(sandbox, 'knowledge')
    assert payload['work'] == []
    run, _ = finish(sandbox, payload, agent())
    assert section(sandbox, run)['already_settled'][0]['receipt'] == 'wiki/topic.md'
    assert not section(sandbox, run)['knowledge_captured'] and archived(sandbox, PRODUCER)
    assert 'applied_left_in_place' not in json.loads(
        command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started').stdout)


def test_open_session_evidence_survives_the_rounds_that_deliver_lessons(sandbox, tool):
    checkout, remote, _ = clone_pair(sandbox[0])
    path = source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    evidence = sandbox[0] / 'evidence.json'
    evidence.write_text(json.dumps({'session_ids': [PRODUCER], 'method': 'stub inspection'}))
    payload = start(sandbox)
    work, = payload['work']
    results = sandbox[0] / 'first.json'
    results.write_text(json.dumps([agent(assessment(checkout / 'rules.md'))(work)]))
    count, pushed = commits(checkout), git(remote, 'rev-parse', 'main')
    command(sandbox, 'complete', '--run-id', payload['run_id'], '--results', str(results),
            '--open-sessions', str(evidence))
    # The next call passes no evidence, as the skill's persist round may.
    run, rounds = finish(sandbox, payload, agent())
    assert path.exists()
    assert [row['operation'] for group in rounds for row in group] == ['ask']
    assert commits(checkout) == count and git(remote, 'rev-parse', 'main') == pushed
    assert not section(sandbox, run)['lessons_applied'] and not (sandbox[0] / 'handoff-ledger').exists()
    assert section(sandbox, run)['open_sessions'][0]['session_id'] == PRODUCER
    kept, = section(sandbox, run)['handoffs_kept']
    assert kept['path'] == str(path)


@pytest.mark.parametrize('item,destination', [(lesson(), 'lessons'), (knowledge(), 'knowledge')])
def test_session_named_open_on_the_completing_call_has_nothing_applied(sandbox, tool, item, destination):
    checkout, remote, _ = clone_pair(sandbox[0])
    _, extra = knowledge_root(sandbox)
    path = source(sandbox, PRODUCER, loops=[item])
    configure(sandbox)
    evidence = sandbox[0] / 'evidence.json'
    evidence.write_text(json.dumps({'session_ids': [PRODUCER], 'method': 'stub inspection'}))
    payload = start(sandbox, destination)
    work, = payload['work']
    count, pushed = commits(checkout), git(remote, 'rev-parse', 'main')
    results = sandbox[0] / 'first.json'
    results.write_text(json.dumps([agent(assessment(checkout / 'rules.md'),
                                         {'capture': 'wiki', 'created': ['wiki/pickup.md']})(work)]))
    command(sandbox, 'complete', '--run-id', payload['run_id'], '--results', str(results),
            '--open-sessions', str(evidence), *extra)
    run = read_run(Path(payload['report']))
    assert commits(checkout) == count and git(remote, 'rev-parse', 'main') == pushed
    # Only the open idle session's own ask is left; nothing is applied, committed or pushed.
    run, rounds = finish(sandbox, payload, agent(), *extra)
    assert [row['operation'] for group in rounds for row in group] == ['ask'] and path.exists()
    assert commits(checkout) == count and git(remote, 'rev-parse', 'main') == pushed
    assert 'Run the suite first.' not in (checkout / 'rules.md').read_text()
    assert not (sandbox[0] / 'handoff-ledger').exists()
    row, = section(sandbox, run)['filing_outcomes']
    assert row['outcome'] == 'carried' and 'open' in row['reason'] and 'receipt' not in row
    assert not section(sandbox, run)['lessons_applied'] and not section(sandbox, run)['knowledge_captured']
    assert section(sandbox, run)['open_sessions'][0]['session_id'] == PRODUCER
    kept, = section(sandbox, run)['handoffs_kept']
    assert kept['path'] == str(path)
    assert 'open' in Path(payload['report']).read_text()


def test_session_named_open_on_the_persist_round_has_its_commit_left_unpushed(sandbox, tool):
    checkout, remote, _ = clone_pair(sandbox[0])
    path = source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    payload = start(sandbox)
    work, = payload['work']
    pushed = git(remote, 'rev-parse', 'main')
    results = sandbox[0] / 'first.json'
    results.write_text(json.dumps([agent(assessment(checkout / 'rules.md'))(work)]))
    command(sandbox, 'complete', '--run-id', payload['run_id'], '--results', str(results))
    run = read_run(Path(payload['report']))
    persist, = [row for row in run['work'] if row['outcome'] == 'intent']
    assert persist['operation'] == 'persist'
    evidence = sandbox[0] / 'evidence.json'
    evidence.write_text(json.dumps({'session_ids': [PRODUCER], 'method': 'stub inspection'}))
    results.write_text(json.dumps([agent()(persist)]))
    command(sandbox, 'complete', '--run-id', payload['run_id'], '--results', str(results),
            '--open-sessions', str(evidence))
    assert git(remote, 'rev-parse', 'main') == pushed
    run, rounds = finish(sandbox, payload, agent())
    assert [row['operation'] for group in rounds for row in group] == ['ask'] and path.exists()
    assert git(remote, 'rev-parse', 'main') == pushed
    row, = section(sandbox, run)['lessons_not_pushed']
    assert row['outcome'] == 'not pushed' and 'open' in row['error']
    assert 'commit' not in row and not section(sandbox, run)['lessons_applied']
    assert git(checkout, 'rev-parse', 'HEAD') == pushed
    # Once the session is abandoned again, the next run delivers the lesson once.
    run, _ = finish(sandbox, start(sandbox), agent())
    assert git(remote, 'log', '--format=%s', f'{pushed}..main').splitlines() == ['lesson: Add the suite rule']
    assert archived(sandbox, PRODUCER)


def in_process(sandbox, monkeypatch):
    """The engine in this process, so a test can make one step of it fail."""
    for key, value in sandbox[3].items():
        monkeypatch.setenv(key, value)
    spec = importlib.util.spec_from_file_location('sweep_under_test', ENGINE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def complete_in_process(sandbox, module, payload, rows, *extra):
    results = sandbox[0] / 'in-process.json'
    results.write_text(json.dumps(rows))
    assert module.main(['complete', '--run-id', payload['run_id'], '--results', str(results), *extra]) == 0
    return read_run(Path(payload['report']))


def fail_with(error):
    def fail(*_args, **_kwargs):
        raise error
    return fail


@pytest.mark.parametrize('step', ['touched_checkouts', 'settle_session_items'])
def test_error_after_the_commit_does_not_report_a_failure_or_stop_delivery(sandbox, tool, monkeypatch, step):
    checkout, remote, _ = clone_pair(sandbox[0])
    source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    payload = start(sandbox)
    work, = payload['work']
    module = in_process(sandbox, monkeypatch)
    monkeypatch.setattr(module.handoff, step, fail_with(OSError('ledger step failed')))
    run = complete_in_process(sandbox, module, payload, [agent(assessment(checkout / 'rules.md'))(work)])
    row = section(sandbox, run)['filing_outcomes'][0]
    assert row['outcome'] == 'applied' and row['checkout'] == str(checkout.resolve())
    assert 'ledger step failed' in row['warning'] and 'error' not in row
    monkeypatch.undo()
    run, _ = finish(sandbox, payload, agent())
    delivered, = section(sandbox, run)['lessons_applied']
    assert delivered['delivery'] == 'pushed'
    assert git(remote, 'rev-parse', 'main') == delivered['commit'] and archived(sandbox, PRODUCER)


@pytest.mark.parametrize('error', [RuntimeError('boom'), StopIteration(), IndexError('boom')])
def test_any_assessment_error_fails_only_its_own_item(sandbox, tool, monkeypatch, error):
    _, extra = knowledge_root(sandbox)
    source(sandbox, PRODUCER, loops=[knowledge('First.'), knowledge('Second.')])
    configure(sandbox)
    payload = start(sandbox, 'knowledge')
    module = in_process(sandbox, monkeypatch)
    real = module.checklist.knowledge.apply
    calls = []

    def apply(*args, **kwargs):
        calls.append(args)
        if len(calls) == 1:
            raise error
        return real(*args, **kwargs)

    monkeypatch.setattr(module.checklist.knowledge, 'apply', apply)
    rows = [agent(knowledge_row=FACT)(work) for work in payload['work']]
    run = complete_in_process(sandbox, module, payload, rows, *extra)
    first, second = section(sandbox, run)['filing_outcomes']
    assert first['outcome'] == 'failed' and second['binding'] == 'ask' and len(calls) == 2


def test_outcome_missing_from_the_module_fails_its_item(sandbox, tool, monkeypatch):
    source(sandbox, PRODUCER, loops=[knowledge()])
    configure(sandbox)
    payload = start(sandbox, 'knowledge')
    module = in_process(sandbox, monkeypatch)
    monkeypatch.setattr(module.checklist.knowledge, 'apply', lambda *a, **k: {'knowledge_outcomes': []})
    rows = [agent(knowledge_row=FACT)(work) for work in payload['work']]
    run = complete_in_process(sandbox, module, payload, rows)
    assert 'recorded no outcome' in section(sandbox, run)['filing_outcomes'][0]['error']


@pytest.mark.parametrize('error', [OSError('ledger gone'), RuntimeError('boom')])
def test_delivery_error_reports_the_commit_and_finishes_the_run(sandbox, tool, monkeypatch, error):
    checkout, _, _ = clone_pair(sandbox[0])
    path = source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    payload = start(sandbox)
    work, = payload['work']
    module = in_process(sandbox, monkeypatch)
    run = complete_in_process(sandbox, module, payload, [agent(assessment(checkout / 'rules.md'))(work)])
    persist = next(row for row in run['work'] if row['operation'] == 'persist')
    monkeypatch.setattr(module.checklist.lessons, 'deliver', fail_with(error))
    run = complete_in_process(sandbox, module, payload, [agent()(persist)])
    assert run['phase'] == 'completed' and path.exists()
    row, = section(sandbox, run)['lessons_not_pushed']
    assert str(error) in row['error'] and 'commit' not in row
    assert git(checkout, 'status', '--porcelain') == ''


@pytest.mark.parametrize('routing,error', [
    ('lesson-policy: sometimes\n', 'lesson-policy'),
    ('lesson-policy: apply\n\n## Lesson routing (mine)\n', 'Lesson routing'),
    ('lesson-pull-request-command: "unterminated\n', 'invalid quoted string'),
])
def test_malformed_routing_fails_only_lessons_in_act_mode(sandbox, tool, routing, error):
    root, extra = knowledge_root(sandbox)
    lesson_path = source(sandbox, PRODUCER, loops=[lesson(), knowledge()])
    configure(sandbox)
    write_policy(True, routing)
    args = decisions(sandbox, [dict(rule='R4', destination='lessons'), dict(rule='R4', destination='knowledge')])
    payload = json.loads(command(sandbox, 'run', '--scope', 'all', *args, '--user-profile', str(profile(sandbox))).stdout)
    assert sorted(work['operation'] for work in payload['work']) == ['apply_knowledge', 'native_step']
    (root / 'raw/derived/a.md').write_text('# A\n')

    def answer(work):
        if work['operation'] == 'native_step':
            return {'write_id': work['write_id'], 'status': 'carried'}
        return agent(knowledge_row={'capture': 'source', 'created': ['raw/derived/a.md']})(work)

    run, _ = finish(sandbox, payload, answer, *extra)
    assert error in run['errors'][0]['reason'] and run['auto_apply']['lessons'] == 'failed'
    assert len(section(sandbox, run)['knowledge_captured']) == 1 and lesson_path.exists()
    native = next(row for row in section(sandbox, run)['filing_outcomes'] if row.get('native_step') == 'lessons')
    assert error in native['reason']


def test_a_retired_routing_file_refuses_knowledge_capture_as_the_wrap_does(sandbox, tool):
    root, extra = knowledge_root(sandbox)
    lesson_path = source(sandbox, PRODUCER, loops=[lesson(), knowledge()])
    configure(sandbox)
    retired = write_policy(True).parent / 'routing.md'
    retired.write_text('lesson-policy: apply\n')
    args = decisions(sandbox, [dict(rule='R4', destination='lessons'), dict(rule='R4', destination='knowledge')])
    payload = json.loads(command(sandbox, 'run', '--scope', 'all', *args, '--user-profile', str(profile(sandbox))).stdout)
    (root / 'raw/derived/a.md').write_text('# A\n')

    def answer(work):
        if work['operation'] == 'native_step':
            return {'write_id': work['write_id'], 'status': 'carried'}
        return agent(knowledge_row={'capture': 'source', 'created': ['raw/derived/a.md']})(work)

    run, _ = finish(sandbox, payload, answer, *extra)
    assert 'hippocampus-set-up' in run['errors'][0]['reason']
    assert run['auto_apply']['lessons'] == run['auto_apply']['knowledge'] == 'failed'
    assert not section(sandbox, run)['knowledge_captured'] and lesson_path.exists()
    assert retired.read_text() == 'lesson-policy: apply\n'  # No silent migration.


def test_a_duplicate_routing_section_fails_only_lessons_in_act_mode(sandbox, tool):
    root, extra = knowledge_root(sandbox)
    lesson_path = source(sandbox, PRODUCER, loops=[lesson(), knowledge()])
    configure(sandbox)
    write_policy(True, 'lesson-policy: apply\n\n## Lesson routing\n\nlesson-policy: propose\n')
    args = decisions(sandbox, [dict(rule='R4', destination='lessons'), dict(rule='R4', destination='knowledge')])
    payload = json.loads(command(sandbox, 'run', '--scope', 'all', *args, '--user-profile', str(profile(sandbox))).stdout)
    (root / 'raw/derived/a.md').write_text('# A\n')

    def answer(work):
        if work['operation'] == 'native_step':
            return {'write_id': work['write_id'], 'status': 'carried'}
        return agent(knowledge_row={'capture': 'source', 'created': ['raw/derived/a.md']})(work)

    run, _ = finish(sandbox, payload, answer, *extra)
    assert 'duplicate' in run['errors'][0]['reason'] and run['auto_apply']['lessons'] == 'failed'
    assert len(section(sandbox, run)['knowledge_captured']) == 1 and lesson_path.exists()


@pytest.mark.parametrize('break_it', ['routing', 'setting'])
def test_unreadable_auto_apply_input_still_writes_a_watch_report(sandbox, tool, break_it):
    source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox, mode='watch-only')
    if break_it == 'routing':
        write_policy(True, 'lesson-policy: sometimes\n')
    else:
        write_policy('yes')
    args = decisions(sandbox, [dict(rule='R4', destination='lessons')])
    report = Path(command(sandbox, 'run', '--scope', 'all', *args, '--user-profile', str(profile(sandbox))).stdout.strip())
    run = read_run(report)
    assert run['errors'][0]['path'] == 'auto-apply' and 'auto-apply' in report.read_text()
    assert not section(sandbox, run)['would_apply']


def test_delivered_ask_about_a_fact_is_settled_for_the_next_run(sandbox, tool):
    checkout, remote, _ = clone_pair(sandbox[0])
    hook = reject_pushes(remote)
    _, extra = knowledge_root(sandbox)
    source(sandbox, PRODUCER, loops=[lesson(), knowledge()])
    configure(sandbox)
    args = decisions(sandbox, [dict(rule='R4', destination='lessons'), dict(rule='R4', destination='knowledge')])
    command_args = ['run', '--scope', 'all', *args, '--user-profile', str(profile(sandbox))]
    payload = json.loads(command(sandbox, *command_args).stdout)
    run, rounds = finish(sandbox, payload, agent(assessment(checkout / 'rules.md'), FACT), *extra)
    assert sum(row['operation'] == 'ask' for group in rounds for row in group) == 1
    assert (sandbox[1] / (PRODUCER + '.json')).exists()
    hook.unlink()
    payload = json.loads(command(sandbox, *command_args).stdout)
    run, rounds = finish(sandbox, payload, agent(), *extra)
    assert not [row for group in rounds for row in group if row['operation'] in ('ask', 'apply_knowledge')]
    assert any(row['capture'] == 'user_fact' for row in section(sandbox, run)['already_settled'] if 'capture' in row)
    assert archived(sandbox, PRODUCER)


def test_malformed_assessment_fails_its_item_alone(sandbox, tool):
    checkout, _, _ = clone_pair(sandbox[0])
    good, bad = lesson('A good lesson.'), lesson('A bad lesson.')
    path = source(sandbox, PRODUCER, loops=[good, bad])
    configure(sandbox)

    def answer(work):
        row = assessment(checkout / 'rules.md') if work['text'] == 'A good lesson.' else {'recommend': 'apply'}
        return agent(row)(work)

    run, _ = finish(sandbox, start(sandbox), answer)
    outcomes = {row['identity']['text']: row for row in section(sandbox, run)['filing_outcomes']}
    assert outcomes['A good lesson.']['outcome'] == 'written'
    assert outcomes['A bad lesson.']['outcome'] == 'failed' and 'requires target' in outcomes['A bad lesson.']['error']
    assert path.exists()


@pytest.mark.parametrize('status', ['carried', 'declined', 'failed', None])
def test_an_item_the_agent_does_not_assess_keeps_its_handoff(sandbox, tool, status):
    path = source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)

    def answer(work):
        return {'write_id': work['write_id'], 'status': status, 'error': 'stub'} if status else None

    run, _ = finish(sandbox, start(sandbox), answer)
    assert section(sandbox, run)['filing_outcomes'][0]['outcome'] == ('uncertain' if status is None else 'failed')
    assert path.exists()


def test_applied_item_cannot_claim_its_own_write(sandbox, tool):
    source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    work, = start(sandbox)['work']
    results = sandbox[0] / 'results.json'
    results.write_text(json.dumps([{'write_id': work['write_id'], 'status': 'written', 'receipt': 'r', 'destination': 'd'}]))
    command(sandbox, 'complete', '--run-id', work['run_id'], '--results', str(results))
    assert not archived(sandbox, PRODUCER)


def knowledge_root(sandbox):
    root = sandbox[0] / 'knowledge'
    for name in ('raw/research/.keep', 'raw/derived/.keep', 'output/.keep', 'docs/log.md', 'docs/DECISIONS.md',
                 'wiki/hot.md', 'wiki/index.md', 'context/rules.md'):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text('# Start\n')
        os.utime(root / name, (1_000_000_000, 1_000_000_000))
    path = sandbox[0] / 'knowledge-profile.md'
    path.write_text('---\n' + '\n'.join(['profile_version: 4', f'knowledge_root: {root}', 'operation_log_file: docs/log.md',
        'decision_log_file: docs/DECISIONS.md', 'artifact_followup_destination: "Task list"',
        'hot_file: wiki/hot.md', 'wiki_followup_destination: "Wiki backlog"']) + '\n---\n')
    return root, ['--knowledge-profile', str(path)]


def test_carried_knowledge_is_captured_with_its_files_as_receipt(sandbox, tool):
    root, extra = knowledge_root(sandbox)
    source(sandbox, PRODUCER, loops=[knowledge()])
    configure(sandbox)
    payload = start(sandbox, 'knowledge')
    work, = payload['work']
    assert work['operation'] == 'apply_knowledge' and work['native_step'] == 'knowledge'
    (root / 'wiki/pickup.md').write_text('# Pickup\n')
    (root / 'wiki/index.md').write_text('# Index\n- pickup\n')
    run, _ = finish(sandbox, payload, agent(knowledge_row={'capture': 'wiki', 'created': ['wiki/pickup.md'],
                                                           'updated': ['wiki/index.md']}), *extra)
    row, = section(sandbox, run)['knowledge_captured']
    assert row['receipt'] == 'wiki/pickup.md, wiki/index.md' and row['destination'] == 'wiki/pickup.md'
    assert archived(sandbox, PRODUCER)
    undo = json.loads(command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started').stdout)
    assert undo['work'] == [] and undo['applied_left_in_place'][0]['created'] == ['wiki/pickup.md']
    assert (root / 'wiki/pickup.md').exists()


def test_capture_written_before_the_run_fails_and_keeps_the_handoff(sandbox, tool):
    _, extra = knowledge_root(sandbox)
    path = source(sandbox, PRODUCER, loops=[knowledge()])
    configure(sandbox)
    row = {'capture': 'wiki', 'updated': ['wiki/index.md']}
    run, _ = finish(sandbox, start(sandbox, 'knowledge'), agent(knowledge_row=row), *extra)
    outcome = section(sandbox, run)['filing_outcomes'][0]
    assert outcome['outcome'] == 'failed' and 'not written during this wrap' in outcome['error']
    assert path.exists()


def test_missing_knowledge_profile_fails_the_item_not_the_run(sandbox, tool):
    path = source(sandbox, PRODUCER, loops=[knowledge()])
    configure(sandbox)
    missing = ['--knowledge-profile', str(sandbox[0] / 'absent.md')]
    run, _ = finish(sandbox, start(sandbox, 'knowledge'),
                    agent(knowledge_row={'capture': 'source', 'created': ['raw/a.md']}), *missing)
    assert 'no knowledge profile' in section(sandbox, run)['filing_outcomes'][0]['error'] and path.exists()


FACT = {'capture': 'user_fact', 'text': 'Prefers short reports.', 'destination': 'context/about.md',
        'source': 'The session summary', 'choices': ['save', 'discard'], 'approve': 'save'}


def test_fact_about_the_user_is_an_ask_and_nothing_is_written(sandbox, tool):
    root, extra = knowledge_root(sandbox)
    source(sandbox, PRODUCER, loops=[knowledge()])
    configure(sandbox)
    run, rounds = finish(sandbox, start(sandbox, 'knowledge'), agent(knowledge_row=FACT), *extra)
    ask, = rounds[1]
    assert ask['operation'] == 'ask' and ask['choices'] == ['save', 'discard']
    assert 'Prefers short reports.' in ask['ask']['text'] and 'default' not in ask['ask']
    assert ask['ask']['approve'] == 'save'
    assert not (root / 'context/about.md').exists()
    assert not section(sandbox, run)['knowledge_captured']
    assert section(sandbox, run)['filing_outcomes'][0]['outcome'] == 'written'
    assert archived(sandbox, PRODUCER)


def test_fact_about_the_user_without_an_ask_binding_keeps_its_handoff(sandbox, tool):
    _, extra = knowledge_root(sandbox)
    path = source(sandbox, PRODUCER, loops=[knowledge()])
    configure(sandbox)
    run, _ = finish(sandbox, start(sandbox, 'knowledge', ask=False), agent(knowledge_row=FACT), *extra)
    assert section(sandbox, run)['asks_raised'][0]['outcome'] == 'unbound' and path.exists()


def test_untyped_legacy_item_is_applied_with_its_sources_identity(sandbox, tool):
    checkout, _, _ = clone_pair(sandbox[0])
    source(sandbox, PRODUCER, loops=[{'context': 'A legacy lesson.', 'disposition': 'consider'}])
    configure(sandbox)
    run, _ = finish(sandbox, start(sandbox), agent(assessment(checkout / 'rules.md')))
    assert section(sandbox, run)['lessons_applied'][0]['delivery'] == 'pushed'
    assert archived(sandbox, PRODUCER)


def test_two_handoffs_carrying_one_fact_raise_one_ask_and_both_archive_on_its_delivery(sandbox, tool):
    _, extra = knowledge_root(sandbox)
    source(sandbox, PRODUCER, loops=[knowledge()])
    source(sandbox, 'successor', loops=[knowledge()])
    configure(sandbox)
    payload = start(sandbox, 'knowledge')
    assert len(payload['work']) == 1
    run, rounds = finish(sandbox, payload, agent(knowledge_row=FACT), *extra)
    assert [[row['operation'] for row in group] for group in rounds] == [['apply_knowledge'], ['ask']]
    asks = [row for row in section(sandbox, run)['asks_raised']]
    assert len(asks) == 2 and all(row['outcome'] == 'written' for row in asks)
    assert archived(sandbox, PRODUCER) and archived(sandbox, 'successor')


def test_two_handoffs_carrying_one_always_loaded_lesson_raise_one_ask(sandbox, tool):
    checkout, _, _ = clone_pair(sandbox[0])
    source(sandbox, PRODUCER, loops=[lesson(choices=['approve', 'decline'])])
    source(sandbox, 'successor', loops=[lesson(choices=['approve', 'decline'])])
    configure(sandbox)
    count = commits(checkout)
    run, rounds = finish(sandbox, start(sandbox), agent(assessment(checkout / 'rules.md', always_loaded=True)))
    assert [[row['operation'] for row in group] for group in rounds] == [
        ['apply_lesson'], ['persist'], ['ask']]
    assert commits(checkout) == count + 1
    assert archived(sandbox, PRODUCER) and archived(sandbox, 'successor')


def test_shared_ask_that_fails_keeps_both_handoffs(sandbox, tool):
    _, extra = knowledge_root(sandbox)
    source(sandbox, PRODUCER, loops=[knowledge()])
    source(sandbox, 'successor', loops=[knowledge()])
    configure(sandbox)
    base = agent(knowledge_row=FACT)

    def answer(work):
        if work['operation'] == 'ask':
            return {'write_id': work['write_id'], 'status': 'failed', 'error': 'ask stub failed'}
        return base(work)

    run, rounds = finish(sandbox, start(sandbox, 'knowledge'), answer, *extra)
    assert sum(row['operation'] == 'ask' for group in rounds for row in group) == 1
    assert not archived(sandbox, PRODUCER) and not archived(sandbox, 'successor')
    assert len(section(sandbox, run)['handoffs_kept']) == 2


def test_watch_only_lists_settled_items_apart_from_what_it_would_apply(sandbox, tool):
    checkout, _, _ = clone_pair(sandbox[0])
    source(sandbox, PRODUCER, loops=[lesson(), lesson('A second lesson.')])
    configure(sandbox, mode='watch-only')
    row = wrap_outcome(checkout)
    seed_ledger(sandbox, 'a-third-session', row)
    args = decisions(sandbox, [dict(rule='R4', destination='lessons')])
    report = Path(command(sandbox, 'run', '--scope', 'all', *args, '--user-profile', str(profile(sandbox))).stdout.strip())
    run = read_run(report)
    settled, = section(sandbox, run)['already_settled']
    assert settled['outcome'] == 'already_written' and settled['receipt'] == row['outcome']['commit']
    would, = section(sandbox, run)['would_apply']
    assert would['identity']['text'] == 'A second lesson.'
    text = report.read_text()
    assert row['outcome']['commit'] in text.split('### Already settled')[1].split('###')[0]
    assert git(checkout, 'rev-parse', 'HEAD') == row['outcome']['commit']


def test_always_loaded_lesson_whose_push_fails_raises_no_ask_until_delivered(sandbox, tool):
    checkout, remote, _ = clone_pair(sandbox[0])
    hook = reject_pushes(remote)
    path = source(sandbox, PRODUCER, loops=[lesson(choices=['approve', 'decline'])])
    configure(sandbox)
    run, rounds = finish(sandbox, start(sandbox), agent(assessment(checkout / 'rules.md', always_loaded=True)))
    assert [[row['operation'] for row in group] for group in rounds] == [['apply_lesson'], ['persist']]
    assert not section(sandbox, run)['asks_raised'] and path.exists()
    row, = section(sandbox, run)['lessons_not_pushed']
    assert row['outcome'] == 'not pushed' and 'refused by test' in row['error']
    hook.unlink()
    # Delivered on the next run, the ask follows and names the pushed commit.
    run, rounds = finish(sandbox, start(sandbox), agent())
    assert [[row['operation'] for row in group] for group in rounds] == [[], ['persist'], ['ask']]
    assert row['commit'] in rounds[2][0]['ask']['text'] and 'already applied' in rounds[2][0]['ask']['text']
    assert git(remote, 'rev-parse', 'main') == row['commit'] and archived(sandbox, PRODUCER)


@pytest.mark.parametrize('item,destination,kind', [(lesson(), 'lessons', 'lesson_outcome'),
                                                   (knowledge(), 'knowledge', 'knowledge_outcome')])
def test_unknown_ledger_status_is_malformed_and_keeps_the_item_carried(sandbox, tool, item, destination, kind):
    checkout, remote, _ = clone_pair(sandbox[0])
    _, extra = knowledge_root(sandbox)
    path = source(sandbox, PRODUCER, loops=[item])
    configure(sandbox)
    identity = [PRODUCER, item['produced_at'], item['type'], item['context']]
    seed_ledger(sandbox, PRODUCER, {'kind': kind, 'outcome': {'identity': identity, 'status': 'pending'}})
    count, pushed = commits(checkout), git(remote, 'rev-parse', 'main')
    payload = start(sandbox, destination)
    assert payload['work'] == []
    run, rounds = finish(sandbox, payload, agent(), *extra)
    assert rounds == [[]]
    row, = section(sandbox, run)['filing_outcomes']
    assert row['outcome'] == 'carried' and 'malformed' in row['reason'] and 'receipt' not in row
    assert not section(sandbox, run)['already_settled'] and not section(sandbox, run)['lessons_applied']
    assert not section(sandbox, run)['knowledge_captured']
    damaged, = run['errors']
    assert 'row 1' in damaged['reason'] and 'pending' in damaged['reason']
    assert path.exists() and commits(checkout) == count and git(remote, 'rev-parse', 'main') == pushed


def test_open_producer_without_handoff_protects_successor_lesson(sandbox, tool):
    checkout, remote, _ = clone_pair(sandbox[0])
    path = source(sandbox, 'successor', loops=[lesson()])
    configure(sandbox)
    evidence = sandbox[0] / 'evidence.json'
    evidence.write_text(json.dumps({'session_ids': [PRODUCER], 'method': 'stub inspection'}))
    count, pushed = commits(checkout), git(remote, 'rev-parse', 'main')
    run, rounds = finish(sandbox, start(sandbox), agent(assessment(checkout / 'rules.md')),
                         '--open-sessions', str(evidence))
    assert commits(checkout) == count and git(remote, 'rev-parse', 'main') == pushed
    assert path.exists() and not archived(sandbox, 'successor')
    assert not section(sandbox, run)['lessons_applied']
    assert all(row['operation'] != 'persist' for group in rounds for row in group)
    row, = section(sandbox, run)['filing_outcomes']
    assert row['outcome'] == 'carried' and 'open' in row['reason']


@pytest.mark.parametrize('damaged', [
    {'status': 'applied'}, None,
    {'identity': [['bad']], 'status': 'applied'},
    {'identity': ['other', 'time', 'lesson', 'text'], 'status': 'unknown'},
])
def test_malformed_producer_outcome_does_not_block_new_lesson(sandbox, tool, damaged):
    checkout, remote, _ = clone_pair(sandbox[0])
    source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    seed_ledger(sandbox, PRODUCER, {'kind': 'lesson_outcome', 'outcome': damaged})
    run, _ = finish(sandbox, start(sandbox), agent(assessment(checkout / 'rules.md')))
    row, = section(sandbox, run)['lessons_applied']
    assert row['receipt'] == git(checkout, 'rev-parse', 'HEAD') == git(remote, 'rev-parse', 'main')
    assert archived(sandbox, PRODUCER)
    assert any('row 1' in error['reason'] for error in run['errors'])


def test_a_stale_routing_variable_names_the_step_that_clears_it(sandbox, tool):
    root, extra = knowledge_root(sandbox)
    lesson_path = source(sandbox, PRODUCER, loops=[lesson(), knowledge()])
    configure(sandbox)
    missing = sandbox[0] / 'deleted-routing.md'
    sandbox[3]['HIPPOCAMPUS_ROUTING'] = str(missing)
    args = decisions(sandbox, [dict(rule='R4', destination='lessons'), dict(rule='R4', destination='knowledge')])
    payload = json.loads(command(sandbox, 'run', '--scope', 'all', *args, '--user-profile', str(profile(sandbox))).stdout)
    (root / 'raw/derived/a.md').write_text('# A\n')

    def answer(work):
        if work['operation'] == 'native_step':
            return {'write_id': work['write_id'], 'status': 'carried'}
        return agent(knowledge_row={'capture': 'source', 'created': ['raw/derived/a.md']})(work)

    run, _ = finish(sandbox, payload, answer, *extra)
    reason = run['errors'][0]['reason']
    assert 'unset HIPPOCAMPUS_ROUTING' in reason and str(missing) in reason and 'does not exist' in reason
    assert run['auto_apply']['lessons'] == run['auto_apply']['knowledge'] == 'failed'
    assert lesson_path.exists() and not missing.exists()


def test_carried_new_skill_lesson_becomes_an_ask_and_no_applied_lesson(sandbox, tool):
    checkout, _, _ = clone_pair(sandbox[0])
    head = git(checkout, 'rev-parse', 'HEAD')
    proposal = 'New skill release-check: four ordered steps done by hand; nearest skill release-signing differs.'
    choices = ['create the skill', 'decline']
    source(sandbox, PRODUCER, loops=[lesson(proposal, new_skill=True, choices=choices)])
    configure(sandbox)
    row = {'recommend': 'apply', 'new_skill': True, 'evidence': 'The handoff carries the proposal.'}
    run, rounds = finish(sandbox, start(sandbox), agent(row))
    ask, = rounds[1]
    assert ask['operation'] == 'ask' and ask['choices'] == choices and ask['ask']['text'] == proposal
    assert not section(sandbox, run)['lessons_applied'] and not section(sandbox, run)['lessons_not_pushed']
    assert [raised['ask']['text'] for raised in section(sandbox, run)['asks_raised']] == [proposal]
    assert git(checkout, 'rev-parse', 'HEAD') == head and git(checkout, 'status', '--porcelain') == ''
    assert not archived(sandbox, PRODUCER)


def test_undelivered_new_skill_ask_is_raised_again_without_a_new_assessment(sandbox, tool):
    proposal = 'New skill release-check: four ordered steps done by hand; nearest skill release-signing differs.'
    choices = ['create the skill', 'decline']
    path = source(sandbox, PRODUCER, loops=[lesson(proposal)])
    configure(sandbox)
    row = {'recommend': 'apply', 'new_skill': True, 'choices': choices}
    run, _ = finish(sandbox, start(sandbox, ask=False), agent(row))
    assert section(sandbox, run)['asks_raised'][0]['outcome'] == 'unbound' and path.exists()
    run, rounds = finish(sandbox, start(sandbox), agent())
    assert [[work['operation'] for work in group] for group in rounds[:1]] == [['ask']]
    ask, = rounds[0]
    assert ask['choices'] == choices and ask['ask']['text'] == proposal
    assert not archived(sandbox, PRODUCER)


PROPOSAL = 'New skill release-check: four ordered steps done by hand; nearest skill release-signing differs.'
CHOICES = ['create the skill', 'decline']


def delivered_new_skill_ask(sandbox):
    """A sweep that delivered a new-skill lesson's ask; the lesson stays carried in its handoff."""
    path = source(sandbox, PRODUCER, loops=[lesson(PROPOSAL)])
    configure(sandbox)
    run, _ = finish(sandbox, start(sandbox), agent({'recommend': 'apply', 'new_skill': True, 'choices': CHOICES}))
    assert path.exists() and not archived(sandbox, PRODUCER)
    return run


def lesson_row(sandbox, run):
    [row] = [row for row in section(sandbox, run)['filing_outcomes'] if row.get('item_kind') == 'lesson']
    return row


def test_a_delivered_new_skill_ask_is_written_and_only_the_lesson_is_carried(sandbox, tool):
    run = delivered_new_skill_ask(sandbox)
    [ask] = section(sandbox, run)['asks_raised']
    assert ask['outcome'] == 'written'
    assert ask not in unfiled(section(sandbox, run))
    assert lesson_row(sandbox, run)['outcome'] == 'carried'


def test_delivered_new_skill_ask_answered_create_the_skill_reaches_the_skill_creator(sandbox, tool):
    delivered_new_skill_ask(sandbox)
    run, rounds = finish(sandbox, start(sandbox), agent({'recommend': 'apply', 'answer': 'create the skill'}))
    assert [work['operation'] for work in rounds[0]] == ['apply_lesson']
    row = lesson_row(sandbox, run)
    assert row['outcome'] == 'carried' and row['skill_creator']['context'] == PROPOSAL
    assert row['skill_creator']['approved'] is True and not section(sandbox, run)['asks_raised']


def test_a_handed_off_lesson_is_kept_reported_waiting_and_never_handed_again(sandbox, tool):
    delivered_new_skill_ask(sandbox)
    finish(sandbox, start(sandbox), agent({'recommend': 'apply', 'answer': 'create the skill'}))
    assert not archived(sandbox, PRODUCER)
    payload = start(sandbox)
    assert [work['operation'] for work in payload['work']] == ['apply_lesson']
    run, _ = finish(sandbox, payload, agent({'recommend': 'apply'}))
    row = lesson_row(sandbox, run)
    assert row['outcome'] == 'carried' and 'skill_creator' not in row and row['skill_creator_waiting'] is True
    assert row['source_handoff'] in row['reason']
    assert [kept['path'] for kept in section(sandbox, run)['handoffs_kept']] == [row['source_handoff']]
    assert not archived(sandbox, PRODUCER)


def test_the_same_create_the_skill_answer_in_two_runs_reaches_the_skill_creator_once(sandbox, tool):
    delivered_new_skill_ask(sandbox)
    answer = {'recommend': 'apply', 'answer': 'create the skill'}
    rows = [lesson_row(sandbox, finish(sandbox, start(sandbox), agent(answer))[0]) for _ in range(2)]
    assert [row['skill_creator']['context'] for row in rows if 'skill_creator' in row] == [PROPOSAL]
    assert rows[1]['outcome'] == 'carried' and rows[1]['skill_creator_waiting'] is True
    assert not archived(sandbox, PRODUCER)


@pytest.mark.parametrize('answer', [{}, {'answer': 'create the skill'}])
def test_a_hand_off_with_no_recorded_answer_is_waiting_not_handed_again(sandbox, tool, answer):
    source(sandbox, PRODUCER, loops=[lesson(PROPOSAL, new_skill=True, approved=True)])
    configure(sandbox)
    identity = [PRODUCER, lesson()['produced_at'], 'lesson', PROPOSAL]
    seed_ledger(sandbox, PRODUCER, {'kind': 'lesson_outcome', 'outcome': {
        'identity': identity, 'status': 'asked', 'new_skill': True, 'choices': CHOICES, 'approved': True,
        'creator_handed_off': True}})
    run, _ = finish(sandbox, start(sandbox), agent({'recommend': 'apply', **answer}))
    row = lesson_row(sandbox, run)
    assert row['outcome'] == 'carried' and 'skill_creator' not in row and row['skill_creator_waiting'] is True
    assert not archived(sandbox, PRODUCER)


def test_an_asked_lesson_no_longer_carried_is_never_reported_written(sandbox, tool, monkeypatch):
    delivered_new_skill_ask(sandbox)
    payload = start(sandbox)
    module = in_process(sandbox, monkeypatch)
    monkeypatch.setattr(module, 'new_skill_open', lambda *_args: False)
    run = complete_in_process(sandbox, module, payload, [agent({'recommend': 'apply'})(work) for work in payload['work']])
    row = lesson_row(sandbox, run)
    assert row['outcome'] == 'carried' and not archived(sandbox, PRODUCER)


def test_a_skip_reporting_the_skill_written_archives_the_approved_lesson(sandbox, tool):
    delivered_new_skill_ask(sandbox)
    finish(sandbox, start(sandbox), agent({'recommend': 'apply', 'answer': 'create the skill'}))
    run, _ = finish(sandbox, start(sandbox),
                    agent({'recommend': 'skip', 'reason': 'The skill creator wrote release-check'}))
    assert lesson_row(sandbox, run)['outcome'] == 'dropped' and archived(sandbox, PRODUCER)


def test_one_run_hands_an_approved_lesson_to_the_skill_creator_once(sandbox, tool):
    source(sandbox, PRODUCER, loops=[lesson(PROPOSAL, new_skill=True, approved=True)])
    source(sandbox, 'successor', loops=[lesson(PROPOSAL, new_skill=True, approved=True)])
    configure(sandbox)
    identity = [PRODUCER, lesson()['produced_at'], 'lesson', PROPOSAL]
    seed_ledger(sandbox, PRODUCER, {'kind': 'lesson_outcome', 'outcome': {
        'identity': identity, 'status': 'asked', 'new_skill': True, 'choices': CHOICES, 'approved': True}})
    run, _ = finish(sandbox, start(sandbox), agent({'recommend': 'apply'}))
    rows = [row for row in section(sandbox, run)['filing_outcomes'] if row.get('item_kind') == 'lesson']
    assert len(rows) == 2 and {row['outcome'] for row in rows} == {'carried'}
    assert len([row for row in rows if row.get('skill_creator')]) == 1


def test_one_run_hands_a_lesson_answered_in_two_handoffs_to_the_skill_creator_once(sandbox, tool):
    source(sandbox, PRODUCER, loops=[lesson(PROPOSAL, new_skill=True)])
    source(sandbox, 'successor', loops=[lesson(PROPOSAL, new_skill=True)])
    configure(sandbox)
    identity = [PRODUCER, lesson()['produced_at'], 'lesson', PROPOSAL]
    seed_ledger(sandbox, PRODUCER, {'kind': 'lesson_outcome', 'outcome': {
        'identity': identity, 'status': 'asked', 'new_skill': True, 'choices': CHOICES, 'ask_delivered': True}})
    run, _ = finish(sandbox, start(sandbox), agent({'recommend': 'apply', 'answer': 'create the skill'}))
    rows = [row for row in section(sandbox, run)['filing_outcomes'] if row.get('item_kind') == 'lesson']
    assert len(rows) == 2 and len([row for row in rows if row.get('skill_creator')]) == 1


def test_an_approved_lesson_recorded_in_another_ledger_reaches_the_skill_creator(sandbox, tool):
    source(sandbox, PRODUCER, loops=[lesson(PROPOSAL, new_skill=True, approved=True)])
    configure(sandbox)
    identity = [PRODUCER, lesson()['produced_at'], 'lesson', PROPOSAL]
    seed_ledger(sandbox, 'wrap-session', {'kind': 'lesson_outcome', 'outcome': {
        'identity': identity, 'status': 'asked', 'new_skill': True, 'choices': CHOICES, 'approved': True}})
    run, _ = finish(sandbox, start(sandbox), agent({'recommend': 'apply'}))
    row = lesson_row(sandbox, run)
    assert row['outcome'] == 'carried' and row['skill_creator']['context'] == PROPOSAL


def test_an_ask_delivered_in_any_ledger_is_never_raised_again(sandbox, tool):
    source(sandbox, PRODUCER, loops=[lesson(PROPOSAL, new_skill=True)])
    configure(sandbox)
    identity = [PRODUCER, lesson()['produced_at'], 'lesson', PROPOSAL]
    asked = {'identity': identity, 'status': 'asked', 'new_skill': True, 'choices': CHOICES}
    seed_ledger(sandbox, PRODUCER, {'kind': 'lesson_outcome', 'outcome': asked})
    seed_ledger(sandbox, 'zz-wrap-session', {'kind': 'lesson_outcome', 'outcome': {**asked, 'ask_delivered': True}})
    payload = start(sandbox)
    assert [work['operation'] for work in payload['work']] == ['apply_lesson']


def test_delivered_new_skill_ask_without_an_answer_is_not_raised_again(sandbox, tool):
    delivered_new_skill_ask(sandbox)
    run, rounds = finish(sandbox, start(sandbox), agent({'recommend': 'apply'}))
    assert [work['operation'] for work in rounds[0]] == ['apply_lesson'] and not section(sandbox, run)['asks_raised']
    assert lesson_row(sandbox, run)['outcome'] == 'carried' and not archived(sandbox, PRODUCER)


def test_delivered_new_skill_ask_answered_decline_drops_the_lesson(sandbox, tool):
    delivered_new_skill_ask(sandbox)
    run, _ = finish(sandbox, start(sandbox), agent({'recommend': 'skip', 'answer': 'decline'}))
    row = lesson_row(sandbox, run)
    assert row['outcome'] == 'dropped' and 'decline' in row['reason']
    assert archived(sandbox, PRODUCER)


def test_a_protected_target_becomes_one_ask_and_no_commit_and_a_delivered_ask_is_not_raised_again(sandbox, tool):
    checkout, _, _ = clone_pair(sandbox[0])
    head, before = git(checkout, 'rev-parse', 'HEAD'), (checkout / 'rules.md').read_text()
    path = source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    write_policy(True, f'lesson-protected-targets:\n  - {checkout}/*.md\n')
    run, rounds = finish(sandbox, start(sandbox), agent(assessment(checkout / 'rules.md')))
    ask, = rounds[1]
    assert ask['operation'] == 'ask' and ask['choices'] == ['applied', 'discard']
    assert 'Run the suite first.' in ask['ask']['text']
    row = lesson_row(sandbox, run)
    assert row['outcome'] == 'escalated' and 'protected proposal' in row['reason']
    assert not section(sandbox, run)['lessons_applied'] and path.exists() and not archived(sandbox, PRODUCER)
    assert git(checkout, 'rev-parse', 'HEAD') == head and (checkout / 'rules.md').read_text() == before
    run, rounds = finish(sandbox, start(sandbox), agent(assessment(checkout / 'rules.md')))
    assert len(rounds[0]) == 1 and not section(sandbox, run)['asks_raised']
    row = lesson_row(sandbox, run)
    assert row['outcome'] == 'escalated'
    assert git(checkout, 'rev-parse', 'HEAD') == head


PROTECTED_WAITING = 'Protected proposal awaiting its owner'
OLDER, NEWER = 'Run the suite before reporting ready.', 'Read the brief before building.'


def protected_then_newer(sandbox, ask=True):
    """An older lesson proposed for a protected target, then a newer lesson, with one apply slot."""
    checkout, _, _ = clone_pair(sandbox[0])
    source(sandbox, PRODUCER, loops=[lesson(OLDER)])
    configure(sandbox)
    write_policy(True, f'lesson-protected-targets:\n  - {checkout}/rules.md\n')
    finish(sandbox, start(sandbox, ask=ask), agent(assessment(checkout / 'rules.md')))
    # Seed the old protected ask shape to exercise compatibility for delivered asks without choices.
    for path in (sandbox[0] / 'handoff-ledger').glob('*.jsonl'):
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        for entry in rows:
            outcome = entry.get('outcome', {})
            if outcome.get('sweep_escalation'):
                proposal = outcome.pop('assessment')['proposal']
                outcome.pop('sweep_escalation')
                outcome.update(proposal, protected=True, target_sha256=hashlib.sha256((checkout / 'rules.md').read_bytes()).hexdigest())
        path.write_text(''.join(json.dumps(entry) + '\n' for entry in rows))
    source(sandbox, 'newer-session', loops=[lesson(NEWER, produced_at='2026-11-02T12:00:00Z')])
    config = json.loads(sandbox[2].read_text())
    config['sweep']['apply_limit'] = 1
    sandbox[2].write_text(json.dumps(config))
    return checkout


def planned_rows(sandbox, payload):
    planned = read_run(Path(payload['report']))
    rows = {row['identity']['text']: row for row in section(sandbox, planned)['filing_outcomes']}
    applying = [work['identity']['text'] for work in planned['work'] if work['operation'] == 'apply_lesson']
    return planned, rows, applying


def test_a_protected_proposal_takes_no_apply_slot(sandbox, tool):
    protected_then_newer(sandbox)
    planned, rows, applying = planned_rows(sandbox, start(sandbox))
    assert applying == [NEWER]
    assert rows[OLDER]['outcome'] == 'carried' and rows[OLDER]['reason'].startswith(PROTECTED_WAITING)
    assert not rows[OLDER].get('apply_limited') and not rows[NEWER].get('apply_limited')
    assert not planned['batch']['apply_limit_reached'] and planned['batch']['items_over_limit'] == 0


def test_a_protected_proposal_whose_target_changed_is_assessed_again(sandbox, tool):
    checkout = protected_then_newer(sandbox)
    (checkout / 'rules.md').write_text('# Rules\n\nKeep tests green.\nRun the suite first.\n')
    planned, rows, applying = planned_rows(sandbox, start(sandbox))
    assert applying == [OLDER]
    assert rows[NEWER]['apply_limited'] and planned['batch']['items_over_limit'] == 1


@pytest.mark.parametrize('target_name', ['rules.md', 'other.md'])
@pytest.mark.parametrize('same_content', [False, True])
def test_reassessment_records_the_current_protected_proposal(sandbox, tool, target_name, same_content):
    checkout = protected_then_newer(sandbox)
    original = checkout / 'rules.md'
    target = checkout / target_name
    if same_content:
        target.write_bytes(original.read_bytes())
    original.write_text('# Rules\n\nOwner changed the rules.\n')
    write_policy(True, f'lesson-protected-targets:\n  - {checkout}/*.md\n')
    edits = 'Check the result before reporting ready.\n'
    finish(sandbox, start(sandbox), agent(assessment(target, new=edits)))

    recorded = [json.loads(line)['outcome']
                for path in (sandbox[0] / 'handoff-ledger').glob('*.jsonl')
                for line in path.read_text().splitlines()
                if json.loads(line).get('kind') == 'lesson_outcome']
    current = [outcome for outcome in recorded
               if (outcome.get('assessment', {}).get('proposal', outcome)).get('edits') == [{'new': edits}]]
    assert current
    assert all(outcome.get('assessment', {}).get('proposal', outcome)['target'] == str(target.resolve())
               for outcome in current)
    for _ in range(3):
        payload = start(sandbox)
        _, rows, applying = planned_rows(sandbox, payload)
        assert OLDER not in applying
        assert rows[OLDER].get('escalation')
        finish(sandbox, payload, agent({'recommend': 'skip', 'reason': 'Already covered'}))


def test_an_undelivered_protected_proposal_raises_its_recorded_ask_without_an_assessment(sandbox, tool):
    protected_then_newer(sandbox, ask=False)
    planned, rows, applying = planned_rows(sandbox, start(sandbox))
    assert applying == [NEWER] and rows[OLDER]['reason'].startswith(PROTECTED_WAITING)
    ask, = [work for work in planned['work'] if work['operation'] == 'ask']
    assert ask['choices'] == [] and 'not applied' in ask['ask']['text'] and 'Run the suite first.' in ask['ask']['text']


def test_completion_fact_ask_excludes_carry_bookkeeping(sandbox, tool):
    _, extra = knowledge_root(sandbox)
    item = knowledge(keep_record={'first_kept': '2026-01-01T00:00:00Z', 'due': '2026-01-02', 'reason': 'private reason'},
                     delivered_ask={'text': 'previous delivery'}, writer_ask={'text': 'previous writer ask'})
    source(sandbox, PRODUCER, loops=[item])
    configure(sandbox)
    _, rounds = finish(sandbox, start(sandbox, 'knowledge'), agent(knowledge_row=FACT), *extra)
    ask, = rounds[1]
    assert ask['item'] == {k: v for k, v in item.items() if k not in ('keep_record', 'delivered_ask', 'writer_ask')}
    assert all(secret not in json.dumps(ask['ask']) for secret in
               ('keep_record', 'delivered_ask', 'writer_ask', 'private reason'))


# One intent per operation and item identity: every other copy shares its result (hippocampus#786).

HANDOFFS = (PRODUCER, 'successor', 'third')


def copies(sandbox, item, names=HANDOFFS):
    """One item carried by several handoffs, each from its own directory."""
    paths = []
    for name in names:
        (sandbox[0] / name).mkdir(exist_ok=True)
        paths.append(source(sandbox, name, directory=sandbox[0] / name, loops=[item]))
    return paths


def filed_rows(run):
    return [row for section in run['directories'].values() for row in section['filing_outcomes']]


def plan(sandbox, entry, per_handoff=None):
    """An act plan over every copy, with record-write bindings; ``per_handoff`` changes one copy's decision."""
    configure(sandbox)
    bindings = bound_profile(sandbox)
    args = decisions(sandbox, [entry])
    if per_handoff:
        judged = Path(args[1])
        judged.write_text(json.dumps([{**row, **per_handoff.get(Path(row['handoff']).stem, {})}
                                      for row in json.loads(judged.read_text())]))
    result = command(sandbox, 'run', '--scope', 'all', *args, '--user-profile', str(bindings))
    return json.loads(result.stdout)


def answer_with(status):
    def answer(work):
        if status is None:
            return None
        return {'write_id': work['write_id'], 'status': status, 'error': 'stub',
                'receipt': write_receipt(work, 'record:created'), 'destination': 'record:created'}
    return answer


def unbound_item(**changes):
    return {'session_id': PRODUCER, 'produced_at': '2026-11-01T12:00:00Z', 'context': 'Carried work.',
            'disposition': 'consider', **changes}


def rule(operation):
    if operation == 'create_ticket':
        return new_work()
    if operation == 'comment':
        return dict(rule='R2', destination='owner/repo#1', read_status='ok')
    if operation == 'edit_document':
        return dict(rule='R7', destination='docs/notes.md', reason='Stated decision')
    return dict(rule='R3', destination='ask', choices=['keep', 'drop'], reason='Needs a choice')


@pytest.mark.parametrize('status', ['written', 'already_written', 'failed', 'uncertain', None])
@pytest.mark.parametrize('operation', ['ask', 'comment', 'create_ticket', 'edit_document'])
def test_copies_of_one_item_are_one_intent_whose_result_reaches_each(sandbox, tool, operation, status):
    paths = copies(sandbox, unbound_item())
    payload = plan(sandbox, rule(operation))
    work, = payload['work']
    assert work['operation'] == operation
    journal = Path(payload['journal'])
    assert 'pending work: 1' in command(sandbox, 'verify-complete', '--journal', str(journal), code=1).stdout
    run, _ = finish(sandbox, payload, answer_with(status))
    done = status in ('written', 'already_written')
    assert [path.exists() for path in paths] == [not done] * 3
    assert len(filed_rows(run)) == 3
    command(sandbox, 'verify-complete', '--journal', str(journal))
    listed = [row for section in run['directories'].values()
              for key in ('new_tickets', 'comments_added', 'documents_changed') for row in section[key]]
    assert len(listed) == (1 if status == 'written' and operation != 'ask' else 0)
    assert sum(entry['kind'] == 'record' for entry in run['undo_items']) == (
        1 if status == 'written' and operation != 'ask' else 0)


def test_copies_with_their_own_directory_and_ask_payload_share_one_ask(sandbox, tool):
    paths = copies(sandbox, unbound_item())
    payload = plan(sandbox, rule('ask'), {'successor': {'choices': ['later', 'never']}})
    work, = payload['work']
    assert work['ask']['choices'] == ['keep', 'drop'] and work['directory'] == str(sandbox[0] / PRODUCER)
    finish(sandbox, payload, answer_with('written'))
    assert not any(path.exists() for path in paths)


def test_items_with_different_identities_never_share_an_intent(sandbox, tool):
    copies(sandbox, unbound_item(), ['a'])
    copies(sandbox, unbound_item(produced_at='2026-11-02T12:00:00Z'), ['b'])
    copies(sandbox, unbound_item(context='Other work.'), ['c'])
    assert len(plan(sandbox, rule('comment'))['work']) == 3


def test_copies_spend_one_place_under_the_new_ticket_limit(sandbox, tool):
    paths = copies(sandbox, unbound_item())
    config = json.loads(sandbox[2].read_text())
    config['sweep']['new_ticket_limit'] = 1
    sandbox[2].write_text(json.dumps(config))
    payload = plan(sandbox, new_work())
    work, = payload['work']
    assert work['operation'] == 'create_ticket'
    finish(sandbox, payload, answer_with('written'))
    assert not any(path.exists() for path in paths)


@pytest.mark.parametrize('item,destination,operation', [
    (lesson(), 'lessons', 'apply_lesson'), (knowledge(), 'knowledge', 'apply_knowledge')])
@pytest.mark.parametrize('status', ['assessed', 'failed', 'uncertain', 'carried', None])
def test_copies_of_one_applied_item_are_one_intent(sandbox, tool, item, destination, operation, status):
    checkout, _, _ = clone_pair(sandbox[0])
    root, extra = knowledge_root(sandbox)
    paths = copies(sandbox, item)
    configure(sandbox)
    payload = start(sandbox, destination)
    work, = payload['work']
    assert work['operation'] == operation
    write_capture(root)
    applied = agent(assessment(checkout / 'rules.md'), {'capture': 'wiki', 'created': ['wiki/pickup.md']})

    def answer(work):
        if work['operation'] == operation and status != 'assessed':
            return None if status is None else {'write_id': work['write_id'], 'status': status, 'error': 'stub'}
        return applied(work)

    run, _ = finish(sandbox, payload, answer, *extra)
    assert [path.exists() for path in paths] == [status != 'assessed'] * 3
    if status == 'assessed':
        assert len(section_rows(run, 'already_settled')) == 2


def write_capture(root):
    """The capture's file, written during the run as the driving agent does."""
    (root / 'wiki/pickup.md').write_text('# Pickup\n')


def section_rows(run, key):
    return [row for section in run['directories'].values() for row in section.get(key, [])]


@pytest.mark.parametrize('opened', HANDOFFS[:2])
def test_an_open_copy_stays_protected_and_the_others_apply(sandbox, tool, opened):
    checkout, _, _ = clone_pair(sandbox[0])
    paths = copies(sandbox, lesson(session_id='origin-session'))
    configure(sandbox)
    payload = start(sandbox)
    assert len(payload['work']) == 1
    evidence = sandbox[0] / 'evidence.json'
    evidence.write_text(json.dumps({'session_ids': [opened], 'method': 'stub inspection'}))
    run, _ = finish(sandbox, payload, agent(assessment(checkout / 'rules.md')), '--open-sessions', str(evidence))
    assert (checkout / 'rules.md').read_text().count('Run the suite first.') == 1
    assert [path.exists() for path in paths] == [path.stem == opened for path in paths]
    row, = [row for row in filed_rows(run) if row['outcome'] == 'carried']
    assert row['source_handoff'] == str(sandbox[1] / (opened + '.json')) and 'open' in row['reason']


def test_a_run_planned_with_one_intent_per_copy_still_completes(sandbox, tool, monkeypatch):
    checkout, _, _ = clone_pair(sandbox[0])
    paths = copies(sandbox, lesson())
    configure(sandbox)
    args = decisions(sandbox, [dict(rule='R4', destination='lessons')])
    module = in_process(sandbox, monkeypatch)
    monkeypatch.setattr(module, 'shared_intent', lambda *a: None)
    assert module.main(['run', '--scope', 'all', *args, '--user-profile', str(profile(sandbox))]) == 0
    monkeypatch.undo()
    path, = (sandbox[0] / 'reports').glob('*.journal.json')
    journal = json.loads(path.read_text())
    assert len(journal['payload']['work']) == 3
    finish(sandbox, {'report': journal['report']}, agent(assessment(checkout / 'rules.md')))
    assert not any(path.exists() for path in paths)


@pytest.mark.parametrize('item,destination', [(lesson(), 'lessons'), (knowledge(), 'knowledge')])
def test_an_interrupted_completion_reaches_every_copy_on_retry(sandbox, tool, monkeypatch, item, destination):
    checkout, _, _ = clone_pair(sandbox[0])
    root, extra = knowledge_root(sandbox)
    paths = copies(sandbox, item)
    configure(sandbox)
    count = commits(checkout)
    payload = start(sandbox, destination)
    work, = payload['work']
    write_capture(root)
    rows = [agent(assessment(checkout / 'rules.md'), {'capture': 'wiki', 'created': ['wiki/pickup.md']})(work)]
    module = in_process(sandbox, monkeypatch)
    real, saves = module.save_act, []

    def interrupted(path, report):
        saves.append(report)
        if len(saves) == 2:
            raise module.DurableSaveError('interrupted')
        real(path, report)

    monkeypatch.setattr(module, 'save_act', interrupted)
    results = sandbox[0] / 'interrupted.json'
    results.write_text(json.dumps(rows))
    arguments = ['complete', '--run-id', payload['run_id'], '--results', str(results), *extra]
    assert module.main(arguments) == 1
    monkeypatch.undo()
    command(sandbox, *arguments)
    run = read_run(Path(payload['report']))
    if run['phase'] == 'planned':  # A lesson's persist round.
        run, _ = finish(sandbox, payload, agent(), *extra)
    assert not any(path.exists() for path in paths)
    assert commits(checkout) == count + (destination == 'lessons')
    assert len(section_rows(run, 'already_settled')) == 2


def test_a_failed_apply_is_shared_with_later_copies_when_the_first_is_open(sandbox, tool, monkeypatch):
    checkout, _, _ = clone_pair(sandbox[0])
    paths = copies(sandbox, lesson(session_id='origin-session'))
    configure(sandbox)
    payload = start(sandbox)
    evidence = sandbox[0] / 'evidence.json'
    evidence.write_text(json.dumps({'session_ids': [HANDOFFS[0]], 'method': 'stub inspection'}))
    module = in_process(sandbox, monkeypatch)
    real, calls = module.apply_lesson, []

    def fails_once(*args):
        calls.append(args)
        if len(calls) == 1:
            raise RuntimeError('stub apply failure')
        return real(*args)

    monkeypatch.setattr(module, 'apply_lesson', fails_once)
    run = complete_in_process(sandbox, module, payload,
                              [agent(assessment(checkout / 'rules.md'))(payload['work'][0])],
                              '--open-sessions', str(evidence))
    assert [row['outcome'] for row in filed_rows(run)] == ['carried', 'failed', 'failed']
    assert all(path.exists() for path in paths)


def test_copies_bound_for_different_records_keep_their_own_writes(sandbox, tool):
    item = unbound_item(type='commitment')
    for name, extra in (('a', {}), ('b', {'due_at': '2026-12-01T12:00:00Z'})):
        copies(sandbox, {**item, **extra}, [name])
    payload = plan(sandbox, new_work())
    assert sorted(work['binding'] for work in payload['work']) == ['scheduled_jobs', 'tickets']


@pytest.mark.parametrize('status', ['carried', 'nothing', 'declined', 'not configured', 'written'])
def test_leave_it_result_fails_only_its_apply_row(tmp_path, status):
    spec = importlib.util.spec_from_file_location('sweep_results', ENGINE)
    engine = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(engine)
    path = tmp_path / 'results.json'
    work = [dict(write_id='old', operation='apply_lesson'),
            dict(write_id='new', operation='apply_lesson')]
    path.write_text(json.dumps([dict(write_id='old', status=status),
                               dict(write_id='new', status='assessed', lesson={'recommend': 'skip', 'reason': 'obsolete'})]))
    result = engine.load_results(path, work, ('assessed', 'failed', status))
    assert result['old']['status'] == 'failed'
    assert result['new']['status'] == 'assessed'


@pytest.mark.parametrize('choice', ['apply', 'discard'])
def test_escalation_waits_without_using_newer_items_slot(sandbox, tool, choice):
    checkout, _, _ = clone_pair(sandbox[0])
    source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    question = dict(recommend='ask', question='Should the suite rule be added?',
                    evidence='The handoff conflicts with the existing rule.',
                    choices=['apply', 'discard'], recommendation='apply',
                    proposal=assessment(checkout / 'rules.md'))
    run, rounds = finish(sandbox, start(sandbox), agent(question))
    assert [row['operation'] for group in rounds for row in group] == ['apply_lesson', 'ask']
    assert (checkout / 'rules.md').read_text() == '# Rules\n\nKeep tests green.\n'
    payload = start(sandbox)
    work, = payload['work']
    assert work['escalation']['ask_delivered']
    run, rounds = finish(sandbox, payload, agent(dict(answer=choice, reason='Owner decides',
        waiting_status=dict(kind='waiting_status', rows=[dict(reference=work['escalation']['receipt'], title='Suite rule decision', answer=choice, state='answered', link='https://example.test/ask/17')]))))
    assert not section(sandbox, run)['asks_raised']
    assert lesson_row(sandbox, run)['outcome'] == ('written' if choice == 'apply' else 'dropped')


def test_two_refused_results_escalate(sandbox, tool):
    source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    def answer(work):
        if work['operation'] == 'apply_lesson':
            return dict(write_id=work['write_id'], status='carried')
        return agent()(work)
    first, _ = finish(sandbox, start(sandbox), answer)
    assert lesson_row(sandbox, first)['outcome'] == 'failed'
    interrupted, _ = finish(sandbox, start(sandbox), lambda work: None)
    assert lesson_row(sandbox, interrupted)['outcome'] == 'uncertain'
    second, rounds = finish(sandbox, start(sandbox), answer)
    assert len([row for group in rounds for row in group if row['operation'] == 'ask']) == 1
    payload = start(sandbox)
    work, = payload['work']
    assert work['escalation']['assessment']['choices'] == ['reassess', 'discard']
    def recover(work):
        if work['operation'] == 'read_ask':
            return agent(dict(answer='reassess', waiting_status=dict(kind='waiting_status', rows=[dict(
                reference=work['escalation']['receipt'], title='Retry decision', answer='reassess',
                state='answered', link='https://example.test/ask/17')])))(work)
        return agent(dict(recommend='skip', reason='No longer needed'))(work)
    recovered, _ = finish(sandbox, payload, recover)
    assert lesson_row(sandbox, recovered)['outcome'] == 'dropped'


@pytest.mark.parametrize('ending', ['discard', 'ask'])
def test_knowledge_settles_or_waits_for_owner(sandbox, tool, ending):
    source(sandbox, PRODUCER, loops=[knowledge()])
    configure(sandbox)
    assessment_row = dict(recommend=ending, reason='Outdated', question='Save this knowledge in the chosen destination?',
                          evidence='The destination needs approval.', choices=['apply', 'discard'],
                          recommendation='discard', proposal={'capture': 'wiki', 'created': ['wiki/pickup.md']})
    run, rounds = finish(sandbox, start(sandbox, 'knowledge'), agent(knowledge_row=assessment_row))
    row, = section(sandbox, run)['filing_outcomes']
    assert row['outcome'] == ('dropped' if ending == 'discard' else 'escalated')
    assert len([work for group in rounds for work in group if work['operation'] == 'ask']) == (ending == 'ask')


def test_duplicate_questions_fail_both_items_only(tmp_path):
    spec = importlib.util.spec_from_file_location('sweep_questions', ENGINE)
    engine = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(engine)
    work = [dict(write_id=str(n), operation='apply_lesson', identity=dict(session_id='session',
            produced_at='2026-11-01', type='lesson', text=str(n))) for n in range(3)]
    path = tmp_path / 'results.json'
    path.write_text(json.dumps([dict(write_id=str(n), status='assessed', lesson=dict(
        recommend='ask' if n < 2 else 'skip', question='Same question', reason='Obsolete')) for n in range(3)]))
    results = engine.load_results(path, work, ('assessed', 'failed'))
    assert [row['status'] for row in results.values()] == ['failed', 'failed', 'assessed']


def test_copies_share_one_escalation_and_missing_answer_keeps_it_open(sandbox, tool):
    paths = copies(sandbox, lesson())
    configure(sandbox)
    question = dict(recommend='ask', question='Does this rule belong in the selected target?',
        evidence='The target ownership is unclear.', choices=['apply', 'discard'], recommendation='discard',
        proposal=assessment(sandbox[0] / 'rules.md'))
    run, rounds = finish(sandbox, start(sandbox), agent(question))
    assert len([row for group in rounds for row in group if row['operation'] == 'ask']) == 1
    assert all(path.exists() for path in paths)
    run, rounds = finish(sandbox, start(sandbox), agent({}))
    assert not section_rows(run, 'asks_raised')
    assert all(row['outcome'] == 'escalated' for row in section_rows(run, 'filing_outcomes'))


def test_unbound_escalation_is_kept_and_reported(sandbox, tool):
    path = source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    question = dict(recommend='ask', question='Which target should own this rule?', evidence='Targets conflict.',
        choices=['apply', 'discard'], recommendation='discard', proposal=assessment(sandbox[0] / 'rules.md'))
    run, _ = finish(sandbox, start(sandbox, ask=False), agent(question))
    assert path.exists()
    assert 'undelivered' in lesson_row(sandbox, run)['reason']
    assert section(sandbox, run)['asks_raised'][0]['outcome'] == 'unbound'


def test_open_escalation_frees_the_only_apply_slot(sandbox, tool):
    source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    question = dict(recommend='ask', question='Does this rule belong here?', evidence='Unclear ownership.',
        choices=['apply', 'discard'], recommendation='discard', proposal=assessment(sandbox[0] / 'rules.md'))
    finish(sandbox, start(sandbox), agent(question))
    source(sandbox, 'newer-session', loops=[lesson(NEWER, produced_at='2026-11-02T12:00:00Z')])
    config = json.loads(sandbox[2].read_text())
    config['sweep']['apply_limit'] = 1
    sandbox[2].write_text(json.dumps(config))
    payload = start(sandbox)
    assert [row['identity']['text'] for row in payload['work'] if row['operation'] == 'apply_lesson'] == [NEWER]
    assert len([row for row in payload['work'] if row['operation'] == 'read_ask']) == 1
    finish(sandbox, payload, agent({'recommend': 'skip', 'reason': 'Already covered'}))


def test_escalation_delivery_survives_interruption_before_journal(sandbox, tool, monkeypatch):
    source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    payload = start(sandbox)
    module = in_process(sandbox, monkeypatch)
    question = dict(recommend='ask', question='Which rule should prevail?', evidence='Two rules conflict.',
        choices=['apply', 'discard'], recommendation='discard', proposal=assessment(sandbox[0] / 'rules.md'))
    run = complete_in_process(sandbox, module, payload, [agent(question)(payload['work'][0])])
    ask, = [row for row in run['work'] if row['operation'] == 'ask']
    record = module.record_delivered_ask
    def interrupt(row):
        record(row)
        raise RuntimeError('interrupted after ask ledger write')
    monkeypatch.setattr(module, 'record_delivered_ask', interrupt)
    results = sandbox[0] / 'interrupted-results.json'
    results.write_text(json.dumps([agent()(ask)]))
    assert module.main(['complete', '--run-id', payload['run_id'], '--results', str(results)]) == 2
    monkeypatch.setattr(module, 'record_delivered_ask', record)
    run = complete_in_process(sandbox, module, payload, [agent()(ask)])
    assert len([row for row in run['work'] if row['operation'] == 'ask']) == 1
    # A completed run has released its reservation: repeating it is refused without another ask.
    assert module.main(['complete', '--run-id', payload['run_id'], '--results', str(results)]) == 1
    run = read_run(Path(payload['report']))
    assert len([row for row in run['work'] if row['operation'] == 'ask']) == 1


def test_approved_knowledge_plans_capture_before_validation(sandbox, tool):
    root, extra = knowledge_root(sandbox)
    source(sandbox, PRODUCER, loops=[knowledge()])
    configure(sandbox)
    proposal = dict(capture='wiki', created=['wiki/pickup.md'])
    question = dict(recommend='ask', question='Save this topic?', evidence='Destination reviewed',
                    choices=['apply', 'discard'], recommendation='apply', proposal=proposal)
    finish(sandbox, start(sandbox, 'knowledge'), agent(knowledge_row=question), *extra)
    assert not (root / 'wiki/pickup.md').exists()

    def answer(work):
        if work['operation'] == 'read_ask':
            return agent(knowledge_row=dict(answer='apply', waiting_status=dict(kind='waiting_status', rows=[dict(
                reference=work['escalation']['receipt'], title='Capture decision', answer='apply',
                state='answered', link='https://example.test/ask/17')])))(work)
        if work['operation'] == 'apply_knowledge':
            assert work['approved_proposal'] == proposal
            (root / 'wiki/pickup.md').write_text('# Pickup\n')
            return agent(knowledge_row=proposal)(work)
        return agent()(work)

    run, rounds = finish(sandbox, start(sandbox, 'knowledge'), answer, *extra)
    assert [work['operation'] for group in rounds for work in group] == ['read_ask', 'apply_knowledge']
    assert section(sandbox, run)['knowledge_captured'][0]['receipt'] == 'wiki/pickup.md'


@pytest.mark.parametrize('failure', ['driver', 'validation'])
def test_failed_approved_capture_keeps_proposal_and_ask(sandbox, tool, failure):
    root, extra = knowledge_root(sandbox)
    source(sandbox, PRODUCER, loops=[knowledge()])
    configure(sandbox)
    proposal = dict(capture='wiki', created=['wiki/pickup.md'])
    question = dict(recommend='ask', question='Save this topic?', evidence='Destination reviewed',
                    choices=['apply', 'discard'], recommendation='apply', proposal=proposal)
    finish(sandbox, start(sandbox, 'knowledge'), agent(knowledge_row=question), *extra)
    receipts = []

    def answer(work):
        if work['operation'] == 'read_ask':
            receipts.append(work['escalation']['receipt'])
            assert work['escalation']['assessment']['proposal'] == proposal
            return agent(knowledge_row=dict(answer='apply', waiting_status=dict(kind='waiting_status', rows=[dict(
                reference=receipts[-1], title='Capture decision', answer='apply',
                state='answered', link='https://example.test/ask/17')])))(work)
        assert work['operation'] == 'apply_knowledge'
        assert work['approved_proposal'] == proposal
        if failure == 'driver':
            return dict(write_id=work['write_id'], status='failed', error='Capture interrupted')
        # The approved file is absent, so native capture validation fails.
        return agent(knowledge_row=proposal)(work)

    for _ in range(2):
        run, rounds = finish(sandbox, start(sandbox, 'knowledge'), answer, *extra)
        assert [work['operation'] for group in rounds for work in group] == ['read_ask', 'apply_knowledge']
        assert not (root / 'wiki/pickup.md').exists()

    def changed_proposal(work):
        if work['operation'] == 'read_ask':
            return answer(work)
        assert work['approved_proposal'] == proposal
        return agent(knowledge_row=dict(capture='wiki', created=['wiki/other.md']))(work)

    run, rounds = finish(sandbox, start(sandbox, 'knowledge'), changed_proposal, *extra)
    assert any('capture must match the approved proposal' in work.get('error', '')
               for work in run['work'])
    assert len(set(receipts)) == 1
    assert not (root / 'wiki/other.md').exists()


@pytest.mark.parametrize('confirmation', ['deliver-waiting', 'next-sweep', 'resumed'])
def test_readonly_knowledge_waits_for_outside_push(sandbox, tool, confirmation):
    checkout, remote, _ = clone_pair(sandbox[0])
    source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    config = json.loads(sandbox[2].read_text())
    config['knowledge_root'] = str(checkout)
    sandbox[2].write_text(json.dumps(config))
    target = checkout / 'rules.md'
    target.write_text(target.read_text() + 'Concurrent user edit.\n')
    objects = checkout / '.git/objects'
    objects.chmod(0o555)
    try:
        payload = start(sandbox)
        run, rounds = finish(sandbox, payload, agent(assessment(target)))
        assert not archived(sandbox, PRODUCER)
        assert 'Run the suite first.' in target.read_text()
        assert 'Concurrent user edit.' in target.read_text()
        second = start(sandbox)
        assert not any(row['operation'] == 'apply_lesson' for row in second['work'])
        finish(sandbox, second, agent(assessment(target)))
    finally:
        objects.chmod(0o755)
    git(checkout, 'add', '.')
    git(checkout, 'commit', '-qm', 'outside commit')
    git(checkout, 'push', '-q')
    if confirmation == 'resumed':
        config = json.loads(sandbox[2].read_text())
        config['sweep']['open_session_checks'] = ['echo ' + PRODUCER]
        sandbox[2].write_text(json.dumps(config))
    if confirmation in ('deliver-waiting', 'resumed'):
        command(sandbox, 'deliver-waiting', '--report', payload['report'])
        before = Path(payload['report']).read_bytes()
        command(sandbox, 'deliver-waiting', '--report', payload['report'])
        assert Path(payload['report']).read_bytes() == before
    else:
        finish(sandbox, start(sandbox), agent(assessment(target)))
    assert archived(sandbox, PRODUCER) == (confirmation != 'resumed')


@pytest.mark.parametrize('confirmation', ['deliver-waiting', 'next-sweep'])
def test_sequential_replacements_settle_and_archive(sandbox, tool, confirmation):
    checkout, remote, _ = clone_pair(sandbox[0])
    target = checkout / 'rules.md'
    target.write_text('First rule\n')
    git(checkout, 'add', '.')
    git(checkout, 'commit', '-qm', 'original rule')
    git(checkout, 'push', '-q')
    source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    config = json.loads(sandbox[2].read_text())
    config['knowledge_root'] = str(checkout)
    sandbox[2].write_text(json.dumps(config))
    proposal = assessment(target, edits=[
        {'old': 'First rule', 'new': 'Intermediate rule'},
        {'old': 'Intermediate rule', 'new': 'Final rule'},
    ])
    objects = checkout / '.git/objects'
    objects.chmod(0o555)
    try:
        payload = start(sandbox)
        finish(sandbox, payload, agent(proposal))
        assert target.read_text() == 'Final rule\n'
        assert not archived(sandbox, PRODUCER)
    finally:
        objects.chmod(0o755)
    git(checkout, 'commit', '-qam', 'save sequential replacements')
    target.write_text(target.read_text() + 'Unrelated outside edit.\n')
    git(checkout, 'add', '.')
    git(checkout, 'commit', '-qm', 'outside commit')
    git(checkout, 'push', '-q')
    if confirmation == 'deliver-waiting':
        command(sandbox, 'deliver-waiting', '--report', payload['report'])
        run = read_run(Path(payload['report']))
        assert section(sandbox, run)['lessons_applied'][0]['delivery'] == 'pushed'
    else:
        run, _ = finish(sandbox, start(sandbox), agent(proposal))
        assert section(sandbox, run)['already_settled'][0]['delivery'] == 'pushed'
    assert archived(sandbox, PRODUCER)
    assert target.read_text() == 'Final rule\nUnrelated outside edit.\n'


@pytest.mark.parametrize('protection', ['open', 'failed', 'active'])
def test_waiting_external_delivery_holds_resumed_sessions(sandbox, tool, protection):
    checkout, remote, _ = clone_pair(sandbox[0])
    log, routing = pull_request_command(sandbox[0])
    handoff_path = source(sandbox, PRODUCER, loops=[lesson()])
    configure(sandbox)
    write_policy(True, routing + f'lesson-pull-requests:\n  - {sandbox[0].name}/rules\n')
    objects = checkout / '.git/objects'
    objects.chmod(0o555)
    try:
        payload = start(sandbox)
        finish(sandbox, payload, agent(assessment(checkout / 'rules.md')))
    finally:
        objects.chmod(0o755)
    assert not log.exists()
    branches = git(remote, 'for-each-ref')
    config = json.loads(sandbox[2].read_text())
    if protection == 'active':
        original = handoff_path.stat()
        os.utime(handoff_path, None)
    else:
        config['sweep']['open_session_checks'] = ['echo ' + PRODUCER if protection == 'open' else 'false']
        sandbox[2].write_text(json.dumps(config))
    command(sandbox, 'deliver-waiting', '--report', payload['report'])
    assert not log.exists()
    assert git(remote, 'for-each-ref') == branches
    assert not archived(sandbox, PRODUCER)
    assert_checkout_untouched(checkout)
    if protection == 'active':
        os.utime(handoff_path, ns=(original.st_atime_ns, original.st_mtime_ns))
    else:
        config['sweep']['open_session_checks'] = []
        sandbox[2].write_text(json.dumps(config))
    command(sandbox, 'deliver-waiting', '--report', payload['report'])
    assert len(log.read_text().splitlines()) == 1
    # A touched handoff keeps its existing source-change archival protection.
    assert archived(sandbox, PRODUCER) == (protection != 'active')
    command(sandbox, 'deliver-waiting', '--report', payload['report'])
    assert len(log.read_text().splitlines()) == 1
