"""Agent results drive the sweep; sources use the captured redacted handoff."""
import json
import os
from pathlib import Path
import subprocess
import sys

from test_record_writes import record_write

import pytest
from test_sweep import (sandbox, source, command, decisions, bound_profile,
                        outside_report_snapshot, write_receipt, FIXTURE, archive_test_repository, assert_readable_report, read_run, unfiled)


def rewrite_run(path, run):
    journal = Path(path).with_suffix('.journal.json')
    envelope = json.loads(journal.read_text())
    envelope['payload'] = run
    journal.write_text(json.dumps(envelope))


def act(sandbox, entries=None):
    cfg = json.loads(sandbox[2].read_text())
    cfg['sweep']['mode'] = 'act'
    sandbox[2].write_text(json.dumps(cfg))
    profile = bound_profile(sandbox)
    args = decisions(sandbox, entries or [new_work()])
    result = command(sandbox, 'run', '--scope', 'all', *args, '--user-profile', str(profile))
    payload = json.loads(result.stdout)
    journal = read_run(payload['report'])
    assert payload['work'] == journal['work']
    assert payload['run_id'] == journal['run_id']
    return journal


def new_work():
    return dict(rule='R5', destination='new ticket', read_status='ok', priority='p2', priority_reason='Stated outcome')


def test_terminal_check_and_pending_report(sandbox):
    source(sandbox)
    run = act(sandbox)
    report = sandbox[0] / 'reports' / (run['run_id'] + '.md')
    journal = report.with_suffix('.journal.json')
    assert 'ended_at' not in run
    assert 'binding work remains pending' in report.read_text()
    result = command(sandbox, 'verify-complete', '--journal', str(journal), code=1)
    assert run['run_id'] in result.stdout and 'phase planned' in result.stdout
    assert 'pending work: 1' in result.stdout and 'complete' in result.stderr
    finished = complete(sandbox, run)
    assert finished['ended_at']
    command(sandbox, 'verify-complete', '--journal', str(journal))


def test_invalid_source_does_not_stop_valid_work(sandbox):
    source(sandbox, 'valid')
    invalid = source(sandbox, 'invalid')
    data = json.loads(invalid.read_text())
    data['resume']['session_history'] = []
    invalid.write_text(json.dumps(data))
    run = act(sandbox)
    assert any(str(invalid) in str(error) for error in run['errors'])
    finished = complete(sandbox, run)
    assert finished['phase'] == 'completed'
    assert invalid.exists()
    assert not (sandbox[1] / 'valid.json').exists()


def complete(sandbox, run, statuses=None, verb='complete'):
    statuses = statuses if statuses is not None else ['written'] * len(run['work'])
    rows = []
    for work, status in zip(run['work'], statuses):
        if status is None:
            continue
        rows.append(dict(write_id=work['write_id'], status=status, receipt=write_receipt(work, work.get('destination') or 'record:created'),
                         destination=work.get('destination') or 'record:created', error='rejected'))
    path = sandbox[0] / 'results.json'
    path.write_text(json.dumps(rows))
    done = command(sandbox, verb, '--run-id', run['run_id'], '--results', str(path))
    payload = json.loads(done.stdout)
    return read_run(payload['report'])


@pytest.mark.parametrize('status', ['written', 'already_written', 'failed', 'uncertain', None])
def test_plan_journals_before_return_and_completion_keeps_unknowns(sandbox, status):
    path = source(sandbox)
    original = path.read_bytes()
    run = act(sandbox)
    assert path.read_bytes() == original
    assert run['phase'] == 'planned' and not (sandbox[1] / 'archive').exists()
    work, = run['work']
    assert work['operation'] == 'create_ticket'
    assert work['identity'] == run['directories'][str(sandbox[0])]['filing_outcomes'][0]['identity']
    assert work['session_id'] == work['identity']['session_id']
    assert work['text'] == work['identity']['text']
    assert work['directory'] == str(sandbox[0]) and work['source_handoff'] == str(path)
    assert work['priority'] == 'p2' and work['priority_reason']
    command(sandbox, 'run', '--scope', 'all', code=2)
    done = complete(sandbox, run, [status])
    row = done['directories'][str(sandbox[0])]['filing_outcomes'][0]
    assert row['outcome'] == (status or 'uncertain')
    assert path.exists() == (status not in ('written', 'already_written'))
    assert not list(sandbox[0].glob('binding.sh.called'))
    assert done['phase'] == 'completed'
    assert len(done['undo_items']) == (2 if status == 'written' else 1 if status == 'already_written' else 0)
    if path.exists():
        retry = act(sandbox)
        assert retry['work'][0]['identity'] == work['identity']
        complete(sandbox, retry, ['already_written'])
        assert not path.exists()


def test_watch_and_direct_act_inventory_change_only_report(sandbox):
    source(sandbox, loops=[])
    cfg = json.loads(sandbox[2].read_text())
    cfg['sweep']['mode'] = 'act'
    sandbox[2].write_text(json.dumps(cfg))
    profile = bound_profile(sandbox)
    before = outside_report_snapshot(sandbox)
    result = command(sandbox, 'run', '--scope', 'all', '--user-profile', str(profile))
    run = read_run(result.stdout.strip())
    assert run['mode'] == 'watch-only'
    assert outside_report_snapshot(sandbox) == before


def test_tripwire_is_global_and_retains_excess_sources(sandbox):
    source(sandbox, 'one')
    source(sandbox, 'two', directory=sandbox[0] / 'two')
    source(sandbox, 'three', directory=sandbox[0] / 'three')
    cfg = json.loads(sandbox[2].read_text())
    cfg['sweep']['new_ticket_limit'] = 1
    sandbox[2].write_text(json.dumps(cfg))
    run = act(sandbox)
    assert [w['operation'] for w in run['work']].count('create_ticket') == 1
    asks = [w for w in run['work'] if w['operation'] == 'ask']
    assert len(asks) == 1 and 'limit reached' in asks[0]['text']
    done = complete(sandbox, run)
    assert sum(len(unfiled(s)) for s in done['directories'].values()) == 2
    assert len(list(sandbox[1].glob('*.json'))) == 2


@pytest.mark.parametrize('rule', ['R1', 'R2', 'R5'])
@pytest.mark.parametrize('read_status', [None, 'failed', 'unsupported'])
def test_reads_are_agent_evidence_and_failures_never_file(sandbox, rule, read_status):
    source(sandbox)
    entry = dict(rule=rule, destination='record:existing', reason='Already saved')
    if read_status:
        entry.update(read_status=read_status, error='read unavailable')
    run = act(sandbox, [entry])
    assert not run['work']
    done = complete(sandbox, run)
    assert done['directories'][str(sandbox[0])]['filing_outcomes'][0]['outcome'] == 'read failed'
    assert (sandbox[1] / 'source.json').exists()


@pytest.mark.parametrize('rule,operation', [('R2', 'comment'), ('R7', 'edit_document'), ('R3', 'ask'), ('R4', 'native_step')])
def test_all_operations_are_planned_and_no_binding_executes(sandbox, rule, operation):
    source(sandbox)
    entry = dict(rule=rule, destination='knowledge' if rule == 'R4' else 'record:existing',
                 read_status='ok', choices=['save', 'leave it'])
    run = act(sandbox, [entry])
    assert run['work'][0]['operation'] == operation
    if rule == 'R4':
        assert run['work'][0]['native_step'] == 'knowledge'
        done = complete(sandbox, run, ['carried'])
        assert unfiled(done['directories'][str(sandbox[0])])
        return
    done = complete(sandbox, run)
    assert not unfiled(done['directories'][str(sandbox[0])])
    undo = json.loads(command(sandbox, 'undo', '--run-id', done['run_id'], '--user-started').stdout)
    reversal = read_run(undo['report'])
    if rule != 'R3':
        assert reversal['work'][0]['write_operation'] == operation
    complete(sandbox, reversal, ['reversed'] * len(reversal['work']), 'complete-undo')
    assert not (sandbox[0] / 'binding.sh.called').exists()


@pytest.mark.parametrize('status', ['reversed', 'conflict', 'failed'])
def test_undo_plan_completion_and_retry_only_failed(sandbox, status):
    path = source(sandbox)
    original = path.read_bytes()
    done = complete(sandbox, act(sandbox))
    planned = json.loads(command(sandbox, 'undo', '--run-id', done['run_id'], '--user-started').stdout)
    undo = read_run(planned['report'])
    assert_readable_report(Path(planned['report']).read_text(), undo)
    assert not path.exists()
    assert len(undo['work']) == 1 and undo['archive_restorations']
    restored = complete(sandbox, undo, [status], 'complete-undo')
    assert path.read_bytes() == original
    assert_readable_report(Path(planned['report']).read_text(), restored)
    assert restored['items'][0]['outcome'] == status
    retry = json.loads(command(sandbox, 'undo', '--run-id', done['run_id'], '--user-started').stdout)
    assert len(retry['work']) == (1 if status == 'failed' else 0)


@pytest.mark.parametrize('rewrite', ['same-bytes', 'formatting', 'replacement', 'changed'])
def test_completion_rechecks_source_snapshot(sandbox, rewrite):
    path = source(sandbox)
    run = act(sandbox)
    original = path.read_bytes()
    if rewrite == 'replacement':
        path.unlink()
    if rewrite == 'formatting':
        path.write_text(json.dumps(json.loads(original), indent=2))
    elif rewrite == 'changed':
        data = json.loads(original)
        data['context'] = 'Changed after planning'
        path.write_text(json.dumps(data))
    else:
        path.write_bytes(original)
    done = complete(sandbox, run)
    assert path.exists()
    assert not done['directories'][str(sandbox[0])]['handoffs_archived']


@pytest.mark.parametrize('kind', ['clean', 'dirty', 'unmerged', 'locked', 'main', 'open', 'failed-check'])
@pytest.mark.parametrize('subdirectory', [False, True])
def test_removal_rechecks_and_protects_shared_worktrees(sandbox, kind, subdirectory):
    root, directory = archive_test_repository(sandbox, ('main' if kind == 'main' else 'linked') +
                                               ('-subdirectory' if subdirectory else ''))
    path = source(sandbox, directory=directory, loops=[])
    run = act(sandbox)
    assert root.exists() and path.exists()
    if kind == 'dirty':
        (root / 'untracked').write_bytes(FIXTURE.read_bytes())
    if kind == 'unmerged':
        subprocess.run(['git', '-C', str(root), '-c', 'user.name=Test', '-c', 'user.email=test@example.test',
                        'commit', '--allow-empty', '-qm', 'work'], check=True)
    if kind == 'locked':
        subprocess.run(['git', '-C', str(root), 'worktree', 'lock', str(root)], check=True)
    if kind in ('open', 'failed-check'):
        check = sandbox[0] / 'check.sh'
        check.write_text('exit 1\n' if kind == 'failed-check' else 'echo live\n')
        source(sandbox, 'live', directory=root / 'docs', loops=[])
        cfg = json.loads(sandbox[2].read_text())
        cfg['sweep']['open_session_checks'] = ['sh ' + str(check)]
        sandbox[2].write_text(json.dumps(cfg))
    done = complete(sandbox, run)
    # A newly discovered protection is honored even after the plan was returned.
    assert root.exists() == (kind != 'clean')
    if kind in ('dirty', 'unmerged', 'locked'):
        assert done['phase'] == 'planned'
        assert any(w['operation'] == 'ask' for w in done['work'])
        assert 'ended_at' not in done
        report = sandbox[0] / 'reports' / (run['run_id'] + '.md')
        assert 'receipt' in report.read_text().lower()
        command(sandbox, 'verify-complete', '--journal', str(report.with_suffix('.journal.json')), code=1)
        done = complete(sandbox, done)
        assert done['phase'] == 'completed'
        assert done['ended_at']
        command(sandbox, 'verify-complete', '--journal', str(report.with_suffix('.journal.json')))
    if kind == 'clean':
        assert not path.exists()


def test_undo_archive_conflict_preserves_newer_handoff(sandbox):
    path = source(sandbox)
    done = complete(sandbox, act(sandbox))
    source(sandbox, loops=[])
    newer = path.read_bytes()
    payload = json.loads(command(sandbox, 'undo', '--run-id', done['run_id'], '--user-started').stdout)
    undo = read_run(payload['report'])
    result = complete(sandbox, undo, ['conflict'], 'complete-undo')
    assert path.read_bytes() == newer
    assert all(row['outcome'] == 'conflict' for row in result['items'])


def test_pending_native_step_keeps_source_without_applying_or_asking(sandbox):
    path = source(sandbox)
    run = act(sandbox, [dict(rule='R4', destination='knowledge')])
    done = complete(sandbox, run, ['failed'])
    assert done['phase'] == 'completed'
    assert len(done['work']) == 1
    assert path.exists()
    assert not any(r['kind'] == 'record' for r in done['undo_items'])


def test_interactive_open_session_is_presented_even_with_unbound_ask(sandbox):
    source(sandbox, loops=[])
    cfg = json.loads(sandbox[2].read_text())
    cfg['sweep']['mode'] = 'act'
    sandbox[2].write_text(json.dumps(cfg))
    choices = sandbox[0] / 'choices.json'
    choices.write_text('[]')
    evidence = sandbox[0] / 'open.json'
    evidence.write_text(json.dumps(dict(session_ids=['source'], method='read-only fixture')))
    payload = json.loads(command(sandbox, 'run', '--scope', 'all', '--decisions', str(choices),
                                 '--interactive', '--open-sessions', str(evidence)).stdout)
    run = read_run(payload['report'])
    assert not run['work']
    checked = complete(sandbox, run)
    assert checked['work'][0]['delivery'] == 'direct'
    complete(sandbox, checked)
    payload = json.loads(command(sandbox, 'run', '--scope', 'all', '--decisions', str(choices),
                                 '--interactive', '--open-sessions', str(evidence)).stdout)
    assert not payload['work']
    complete(sandbox, read_run(payload['report']))


def test_store_reservation_survives_report_location_change(sandbox):
    path = source(sandbox)
    run = act(sandbox)
    cfg = json.loads(sandbox[2].read_text())
    cfg['sweep']['report_location'] = str(sandbox[0] / 'other-reports')
    sandbox[2].write_text(json.dumps(cfg))
    command(sandbox, 'run', '--scope', 'all', code=2)
    assert not (sandbox[0] / 'other-reports').exists()
    complete(sandbox, run, [None])
    assert path.exists()
    retry = act(sandbox)
    complete(sandbox, retry, ['already_written'])
    assert not path.exists()


def test_carried_successor_identity_and_existing_archive_are_preserved(sandbox):
    item = json.loads(FIXTURE.read_text())['resume']['open_loops'][0]
    paths = [source(sandbox, 'original', loops=[item]), source(sandbox, 'successor', loops=[item])]
    archive = sandbox[1] / 'archive'
    archive.mkdir()
    existing = archive / paths[0].name
    existing.write_bytes(FIXTURE.read_bytes())
    run = act(sandbox)
    work, = run['work']
    first, second = run['directories'][str(sandbox[0])]['filing_outcomes']
    assert first['identity'] == second['identity'] and second['shares_ask'] == work['write_id']
    done = complete(sandbox, run, ['written'])
    assert not any(p.exists() for p in paths)
    assert existing.read_bytes() == FIXTURE.read_bytes()
    assert len(done['directories'][str(sandbox[0])]['new_tickets']) == 1
    assert len([r for r in done['undo_items'] if r['kind'] == 'record']) == 1


@pytest.mark.parametrize('bad', ['duplicate', 'unknown', 'malformed-receipt', 'string-receipt',
                                  'wrong-identity', 'wrong-destination', 'bad-status'])
def test_invalid_results_leave_the_intent_and_source_reserved(sandbox, bad):
    source(sandbox)
    run = act(sandbox)
    row = dict(write_id=run['work'][0]['write_id'], status='written', receipt=write_receipt(run['work'][0], 'record:created'), destination='record:created')
    if bad == 'unknown':
        row['write_id'] = 'unknown'
    elif bad == 'malformed-receipt':
        row['receipt'] = ''
    elif bad == 'string-receipt':
        row['receipt'] = 'old-string-receipt'
    elif bad == 'wrong-identity':
        row['receipt']['identity'] = {}
    elif bad == 'wrong-destination':
        row['destination'] = 'record:other'
    elif bad == 'bad-status':
        row['status'] = 'success'
    path = sandbox[0] / 'invalid-results.json'
    path.write_text(json.dumps([row, row] if bad == 'duplicate' else [row]))
    command(sandbox, 'complete', '--run-id', run['run_id'], '--results', str(path), code=1)
    command(sandbox, 'run', '--scope', 'all', code=2)
    assert read_run(sandbox[0] / 'reports' / (run['run_id'] + '.md'))['work'][0]['outcome'] == 'intent'
    complete(sandbox, run, [None])


def test_undo_reserves_the_store_until_its_results_arrive(sandbox):
    source(sandbox)
    run = complete(sandbox, act(sandbox))
    command(sandbox, 'undo', '--run-id', run['run_id'], code=1)
    payload = json.loads(command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started').stdout)
    command(sandbox, 'run', '--scope', 'all', code=2)
    # Reopening a pending undo returns its original work, without performing it.
    repeated = json.loads(command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started').stdout)
    assert payload['work'] == repeated['work']
    complete(sandbox, read_run(payload['report']), ['reversed'], 'complete-undo')
    command(sandbox, 'run', '--scope', 'all')


@pytest.mark.parametrize('status', ['failed', 'uncertain', None, 'already_written'])
def test_undo_excludes_unconfirmed_and_preexisting_writes(sandbox, status):
    source(sandbox)
    run = complete(sandbox, act(sandbox), [status])
    payload = json.loads(command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started').stdout)
    assert not payload['work']
    complete(sandbox, read_run(payload['report']), [], 'complete-undo')


@pytest.mark.parametrize('change', ['missing', 'modified', 'replacement'])
def test_undo_preserves_missing_or_changed_archives(sandbox, change):
    source(sandbox)
    run = complete(sandbox, act(sandbox))
    target = next(Path(r['archive']) for r in run['undo_items'] if r['kind'] == 'handoff')
    raw = target.read_bytes()
    if change in ('missing', 'replacement'):
        target.unlink()
    if change == 'replacement':
        target.write_bytes(raw)
    elif change == 'modified':
        target.write_bytes(raw + b'\n')
    payload = json.loads(command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started').stdout)
    result = complete(sandbox, read_run(payload['report']), ['reversed'], 'complete-undo')
    archived = next(r for r in result['items'] if r['kind'] == 'handoff')
    assert archived['outcome'] == ('failed' if change == 'missing' else 'conflict')


@pytest.mark.parametrize('status', ['failed', 'uncertain', None])
def test_unconfirmed_asks_keep_sources(sandbox, status):
    path = source(sandbox)
    run = act(sandbox, [dict(rule='R3', destination='ask', choices=['save', 'leave it'])])
    done = complete(sandbox, run, [status])
    assert path.exists()
    assert not done['directories'][str(sandbox[0])]['handoffs_archived']


def test_recorded_dirty_files_are_named_and_keep_source_after_delivered_ask(sandbox):
    path = source(sandbox, loops=[])
    data = json.loads(path.read_text())
    data['uncommitted_files'] = [str(sandbox[0] / 'changed.txt')]
    path.write_text(json.dumps(data))
    import time
    os.utime(path, (time.time() - 5 * 86400,) * 2)
    run = act(sandbox)
    work, = run['work']
    assert work['operation'] == 'ask'
    assert all(value in work['text'] for value in ('source', str(sandbox[0]), 'changed.txt'))
    done = complete(sandbox, run)
    assert path.exists() and done['directories'][str(sandbox[0])]['handoffs_kept']


def test_act_and_undo_change_only_declared_surfaces(sandbox):
    path = source(sandbox)
    raw = path.read_bytes()
    cfg = json.loads(sandbox[2].read_text())
    cfg['sweep']['mode'] = 'act'
    sandbox[2].write_text(json.dumps(cfg))
    profile = bound_profile(sandbox)
    args = decisions(sandbox, [new_work()])
    results = sandbox[0] / 'surface-results.json'
    results.write_text('[]')
    before = outside_report_snapshot(sandbox)
    payload = json.loads(command(sandbox, 'run', '--scope', 'all', *args, '--user-profile', str(profile)).stdout)
    run = read_run(payload['report'])
    after = outside_report_snapshot(sandbox)
    changed = {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)}
    assert changed == {'.handoffs.sweep-pending.json'}
    work = run['work'][0]
    results.write_text(json.dumps([dict(write_id=work['write_id'], status='written', receipt=write_receipt(work, 'record:new'), destination='record:new')]))
    before = outside_report_snapshot(sandbox)
    command(sandbox, 'complete', '--run-id', run['run_id'], '--results', str(results))
    after = outside_report_snapshot(sandbox)
    changed = {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)}
    # Directory metadata is excluded by the snapshot helper; contents and file times are checked.
    assert changed == {'.handoffs.sweep-pending.json', 'handoffs/source.json',
                       'handoffs/archive/source.json'}
    payload = json.loads(command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started').stdout)
    undo = read_run(payload['report'])
    results.write_text(json.dumps([dict(write_id=undo['work'][0]['write_id'], status='reversed')]))
    before = outside_report_snapshot(sandbox)
    command(sandbox, 'complete-undo', '--run-id', run['run_id'], '--results', str(results))
    after = outside_report_snapshot(sandbox)
    changed = {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)}
    assert changed == {'.handoffs.sweep-pending.json', 'handoffs/source.json', 'handoffs/archive/source.json'}
    assert path.read_bytes() == raw
    assert not (sandbox[0] / 'binding.sh.called').exists()


def test_completion_stops_cleanup_when_transcript_discovery_becomes_unsafe(sandbox):
    root, directory = archive_test_repository(sandbox, 'linked')
    path = source(sandbox, directory=directory, loops=[])
    run = act(sandbox)
    sessions = Path(sandbox[3]['CODEX_HOME']) / 'sessions'
    sessions.parent.mkdir(parents=True)
    relocated = sandbox[0] / 'relocated'
    relocated.mkdir()
    sessions.symlink_to(relocated, target_is_directory=True)
    result = complete(sandbox, run)
    assert root.exists() and path.exists()
    assert any(error.get('blocks_sweep') for error in result['errors'])


def test_newly_discovered_old_sibling_with_unfiled_work_protects_worktree(sandbox):
    root, directory = archive_test_repository(sandbox, 'linked')
    source(sandbox, directory=directory, loops=[])
    run = act(sandbox)
    sibling = root / 'docs'
    sibling.mkdir()
    path = source(sandbox, 'newly-discovered', directory=sibling)
    result = complete(sandbox, run)
    assert root.exists() and path.exists()
    assert not any(section['worktrees_removed'] for section in result['directories'].values())


def test_undo_recovers_restoration_after_lost_report_save(sandbox):
    path = source(sandbox)
    run = complete(sandbox, act(sandbox))
    payload = json.loads(command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started').stdout)
    result = complete(sandbox, read_run(payload['report']), ['reversed'], 'complete-undo')
    for row in result['items']:
        if row['kind'] == 'handoff':
            row['outcome'] = 'failed'
    rewrite_run(payload['report'], result)
    payload = json.loads(command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started').stdout)
    result = complete(sandbox, read_run(payload['report']), [], 'complete-undo')
    assert path.exists()
    assert all(row['outcome'] == 'reversed' for row in result['items'])


@pytest.mark.parametrize('matches', [['record:one'], ['record:one', 'record:two']])
def test_agent_search_evidence_names_matches_in_the_report(sandbox, matches):
    source(sandbox)
    entry = (dict(rule='R2', destination=matches[0], read_status='ok', matches=matches)
             if len(matches) == 1 else dict(rule='R3', destination='ask', matches=matches,
                                            choices=['use ' + match for match in matches]))
    run = act(sandbox, [entry])
    work, = run['work']
    assert work['operation'] == ('comment' if len(matches) == 1 else 'ask')
    done = complete(sandbox, run)
    row = done['directories'][str(sandbox[0])]['filing_outcomes'][0]
    assert row['matches'] == matches
    if len(matches) == 1:
        assert row['destination'] == matches[0]
    else:
        assert all(match in ' '.join(row['choices']) for match in matches)


@pytest.mark.parametrize('bound', [False, True])
@pytest.mark.parametrize('merged_after_filing', [False, True])
def test_retention_asks_wait_for_post_write_eligibility(sandbox, bound, merged_after_filing):
    from test_sweep import act_profile
    root, directory = archive_test_repository(sandbox, 'linked')
    source(sandbox, directory=directory)
    git = lambda *args: subprocess.run(['git', '-C', str(root), *args],
                                      check=True, text=True, capture_output=True)
    git('-c', 'user.name=Test', '-c', 'user.email=test@example.test',
        'commit', '--allow-empty', '-qm', 'work')
    profile = act_profile(sandbox)
    if not bound:
        data = json.loads(profile.read_text())
        data.pop('ask')
        profile.write_text(json.dumps(data))
    args = decisions(sandbox, [new_work()])
    payload = json.loads(command(sandbox, 'run', '--scope', 'all', *args,
                                 '--user-profile', str(profile)).stdout)
    run = read_run(payload['report'])
    assert [row['operation'] for row in run['work']] == ['create_ticket']
    assert not run['directories'][str(directory)]['asks_raised']
    original_marks = run['discovery']['candidates'][0]['items']
    source(sandbox, 'later-source', loops=[{'context': 'Later item', 'disposition': 'consider'}])
    if merged_after_filing:
        git('push', 'origin', 'HEAD:main')
    checked = complete(sandbox, run)
    section = checked['directories'][str(directory)]
    assert checked['discovery']['candidates'][0]['items'] == original_marks
    assert 'items' not in next(c for c in checked['discovery']['candidates']
                               if c['session_id'] == 'later-source')
    if merged_after_filing:
        assert not root.exists()
        assert not section['asks_raised']
        assert checked['phase'] == 'completed'
    else:
        assert root.exists()
        ask, = section['asks_raised']
        assert 'not contained' in ask['ask']['text']
        assert ask['outcome'] == ('intent' if bound else 'unbound')
        assert checked['phase'] == ('planned' if bound else 'completed')
        if bound:
            finished = complete(sandbox, checked)
            assert len(finished['directories'][str(directory)]['asks_raised']) == 1
            assert finished['phase'] == 'completed'
            assert finished['discovery']['candidates'][0]['items'] == original_marks


@pytest.mark.parametrize('change', ['closed', 'active', 'unchanged', 'new-idle-activity'])
@pytest.mark.parametrize('legacy_plan', [False, True])
def test_open_session_ask_uses_post_write_checks_and_activity(sandbox, change, legacy_plan):
    from test_sweep import configure_checks
    path = source(sandbox, loops=[])
    open_ids = sandbox[0] / 'open-ids.txt'
    open_ids.write_text('source\n')
    configure_checks(sandbox, ['cat ' + str(open_ids)])
    run = act(sandbox)
    assert not run['work']
    assert not run['directories'][str(sandbox[0])]['asks_raised']
    if legacy_plan:
        run['discovery'].pop('open_session_evidence')
        journal = sandbox[0] / 'reports' / (run['run_id'] + '.md')
        rewrite_run(journal, run)
    if change == 'closed':
        open_ids.write_text('')
    elif change == 'active':
        os.utime(path, None)
    elif change == 'new-idle-activity':
        activity = path.stat().st_mtime + 60
        os.utime(path, (activity, activity))
    checked = complete(sandbox, run)
    section = checked['directories'][str(sandbox[0])]
    if change in ('closed', 'active'):
        assert not section['asks_raised']
        assert checked['phase'] == 'completed'
        if change == 'closed':
            assert not section['open_sessions']
    else:
        ask, = section['asks_raised']
        assert checked['phase'] == 'planned'
        assert ask['activity_at'] == path.stat().st_mtime
        finished = complete(sandbox, checked)
        assert finished['phase'] == 'completed'
        history = json.loads((sandbox[0] / 'reports/open-session-asks.json').read_text())
        assert history['source'] == path.stat().st_mtime


def test_completion_accepts_refreshed_agent_session_evidence(sandbox):
    source(sandbox, loops=[])
    cfg = json.loads(sandbox[2].read_text())
    cfg['sweep']['mode'] = 'act'
    sandbox[2].write_text(json.dumps(cfg))
    choices = sandbox[0] / 'choices.json'
    choices.write_text('[]')
    evidence = sandbox[0] / 'open.json'
    evidence.write_text(json.dumps(dict(session_ids=['source'], method='initial inspection')))
    payload = json.loads(command(sandbox, 'run', '--scope', 'all', '--decisions', str(choices),
                                 '--interactive', '--open-sessions', str(evidence)).stdout)
    assert not payload['work']
    evidence.write_text(json.dumps(dict(session_ids=[], method='post-write inspection')))
    results = sandbox[0] / 'results.json'
    results.write_text('[]')
    payload = json.loads(command(sandbox, 'complete', '--run-id', payload['run_id'], '--results', str(results),
                                 '--open-sessions', str(evidence)).stdout)
    checked = read_run(payload['report'])
    assert checked['phase'] == 'completed' and not checked['work']
    assert not checked['directories'][str(sandbox[0])]['open_sessions']
    assert checked['open_session_checks'][0]['method'] == 'post-write inspection'


@pytest.mark.parametrize('destination', ['knowledge', 'lessons'])
def test_sweep_native_steps_are_unattended_carry_only(sandbox, destination):
    path = source(sandbox)
    run = act(sandbox, [dict(rule='R4', destination=destination)])
    work, = run['work']
    assert work['operation'] == 'native_step'
    assert work['native_step'] == destination
    assert work['unattended'] is True
    assert work['command'] == '/hippocampus:' + ('knowledge-capture' if destination == 'knowledge' else 'improve-harness')
    done = complete(sandbox, run, ['carried'])
    assert path.exists()
    assert unfiled(done['directories'][str(sandbox[0])])
    assert not any(row['kind'] == 'record' for row in done['undo_items'])


def test_sweep_rejects_applied_native_results(sandbox):
    source(sandbox)
    run = act(sandbox, [dict(rule='R4', destination='lessons')])
    results = sandbox[0] / 'native-results.json'
    results.write_text(json.dumps([dict(write_id=run['work'][0]['write_id'], status='written',
                                       receipt='applied', destination='rules')]))
    result = command(sandbox, 'complete', '--run-id', run['run_id'], '--results', str(results), code=1)
    assert 'unattended native step' in result.stderr


@pytest.mark.parametrize('kind', ['knowledge', 'lesson'])
def test_native_r4_ask_is_delivered_but_never_consumes_sweep_item(sandbox, kind):
    item = dict(type=kind, context='Approve native capture', session_id='producer',
                produced_at='2026-10-23T12:00:00Z', disposition='carry')
    path = source(sandbox, loops=[item])
    run = act(sandbox, [dict(rule='R4', destination='ask', choices=['save', 'leave'])])
    work, = run['work']
    assert work['operation'] == 'ask'
    assert work['ask']['text'] == item['context']
    done = complete(sandbox, run, ['written'])
    assert path.exists()
    assert unfiled(done['directories'][str(sandbox[0])])
    assert done['directories'][str(sandbox[0])]['asks_raised'][0]['receipt']


@pytest.mark.parametrize('rejection_exit', [None, 0, 1])
@pytest.mark.parametrize('rule,kind,operation', [
    ('R2', 'tickets', 'comment'), ('R5', 'tickets', 'create_ticket'),
    ('R7', 'documents', 'edit_document')])
def test_record_write_command_is_carried_from_filing_through_undo(sandbox, rule, kind, operation, rejection_exit):
    path = source(sandbox, loops=[dict(context=text, disposition='consider',
        session_id='producer', produced_at='2026-10-01T00:00:00Z')
        for text in ('Follow through', 'Continue undo')])
    cfg = json.loads(sandbox[2].read_text())
    cfg['sweep']['mode'] = 'act'
    sandbox[2].write_text(json.dumps(cfg))
    store = sandbox[0] / 'record-store.py'
    requests = sandbox[0] / 'requests.jsonl'
    store.write_text("""import json, sys
from pathlib import Path
request = json.load(sys.stdin)
with Path(sys.argv[1]).open('a') as handle:
    handle.write(json.dumps(request) + '\\n')
if request['operation'] == 'lookup':
    response = {'status': 'not_found'}
elif request['operation'] == 'write':
    response = {'status': 'saved', 'receipt': {'identity': request['identity'],
        'destination': 'record:target', 'version': {'token': 'original-write'}}}
elif request['identity']['text'] == 'Follow through' and sys.argv[2] != 'None':
    response = {'status': 'failed', 'error': 'Store refused reversal'}
else:
    response = {'status': 'reversed'}
print(json.dumps(response))
sys.exit(int(sys.argv[2]) if response['status'] == 'failed' else 0)
""")
    binding = {'command': [sys.executable, str(store), str(requests), str(rejection_exit)]}
    profile = json.loads(bound_profile(sandbox).read_text())
    profile['record_writes'][kind] = binding
    profile_path = sandbox[0] / 'profile.json'
    profile_path.write_text(json.dumps(profile))
    args = decisions(sandbox, [dict(new_work(), rule=rule, destination='record:target')])
    payload = json.loads(command(sandbox, 'run', '--scope', 'all', *args,
                                 '--user-profile', str(profile_path)).stdout)
    run = read_run(payload['report'])
    rows = []
    receipts = {}
    for work in run['work']:
        assert work['binding'] == kind and work['operation'] == operation
        assert work['command'] == binding['command']
        filed = record_write.execute({'command': work['command']}, kind, work['item'], work,
                                     context={'run_id': run['run_id'], 'write_operation': operation})
        assert filed['status'] == 'filed', filed
        receipts[work['write_id']] = filed['receipt']
        rows.append(dict(write_id=work['write_id'], status='written',
                         receipt=filed['receipt'], destination=filed['destination']))
    results = sandbox[0] / 'results.json'
    results.write_text(json.dumps(rows))
    payload = json.loads(command(sandbox, 'complete', '--run-id', run['run_id'], '--results', str(results)).stdout)
    done = read_run(payload['report'])
    for work in done['work']:
        assert work['receipt'] == receipts[work['write_id']]
    for row in done['directories'][str(sandbox[0])]['filing_outcomes']:
        assert row['receipt'] == receipts[row['write_id']]
    assert_readable_report(Path(payload['report']).read_text(), done)
    assert not path.exists()
    payload = json.loads(command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started').stdout)
    undo = read_run(payload['report'])
    rows = []
    for reversal in undo['work']:
        assert reversal['receipt'] == receipts[reversal['write_id']]
        response = record_write.reverse({'command': reversal['command']}, reversal['binding'],
            reversal['identity'], reversal['receipt'], run_id=undo['run_id'],
            write_operation=reversal['write_operation'])
        expected = ({'status': 'failed', 'error': 'Store refused reversal'}
                    if rejection_exit is not None and reversal['text'] == 'Follow through'
                    else {'status': 'reversed'})
        assert response == expected
        rows.append(dict(write_id=reversal['write_id'], **response))
    sent = [json.loads(line) for line in requests.read_text().splitlines()]
    assert [row['operation'] for row in sent] == ['lookup', 'write', 'lookup', 'write', 'reverse', 'reverse']
    for request, original in zip(sent[-2:], run['work']):
        assert request == dict(operation='reverse', kind=kind, identity=original['identity'],
                               receipt=receipts[original['write_id']], run_id=run['run_id'],
                               write_operation=operation)
    results.write_text(json.dumps(rows))
    payload = json.loads(command(sandbox, 'complete-undo', '--run-id', run['run_id'], '--results', str(results)).stdout)
    finished = read_run(payload['report'])
    records = [row for row in finished['items'] if row['kind'] == 'record']
    assert [row['outcome'] for row in records] == (['reversed', 'reversed'] if rejection_exit is None
                                                else ['failed', 'reversed'])
    if rejection_exit is not None:
        assert records[0]['reason'] == 'Store refused reversal'
    assert finished['phase'] == 'completed' and path.exists()
    assert_readable_report(Path(payload['report']).read_text(), finished)
    retry = json.loads(command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started').stdout)
    assert [row['write_id'] for row in retry['work']] == ([records[0]['write_id']] if rejection_exit is not None else [])


def test_sweep_refuses_retired_record_binding_without_a_report(sandbox):
    source(sandbox)
    profile = sandbox[0] / 'profile.json'
    profile.write_text(json.dumps({'name': 'user', 'bindings': {'record': None}}))
    result = command(sandbox, 'run', '--scope', 'all', '--user-profile', str(profile), code=1)
    assert 'retired bindings.record' in result.stderr and 'record_writes' in result.stderr


@pytest.mark.parametrize('kind,disposition', [('lesson', 'applied'), ('knowledge', 'captured'),
                                             ('decision', 'recorded')])
@pytest.mark.parametrize('producer_fields', [False, True])
def test_r1_evidence_persists_source_identity(sandbox, kind, disposition, producer_fields, monkeypatch):
    sandbox[3]['HANDOFF_LEDGER_DIR'] = str(sandbox[0] / 'ledger')
    item = dict(type=kind, context='Existing fixture finding', disposition='carry')
    if kind == 'decision':
        item.update(entry='agent_log', author_role='agent')
    if producer_fields:
        item.update(session_id='original-producer', produced_at='2026-12-12T16:42:00+00:00')
    if producer_fields:
        source(sandbox, loops=[item])
        run = act(sandbox, [dict(rule='R1', read_status='ok', reason='Already saved',
                                 destination='record:existing')])
        row, = next(iter(run['directories'].values()))['filing_outcomes']
    else:
        # Exercise the source-derived identity boundary independently of handoff schema lint.
        import importlib.util
        from test_sweep import ENGINE
        spec = importlib.util.spec_from_file_location('sweep_receipt_test', ENGINE)
        sweep = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sweep)
        monkeypatch.setenv('HANDOFF_LEDGER_DIR', sandbox[3]['HANDOFF_LEDGER_DIR'])
        monkeypatch.setattr(sweep, 'save_act', lambda *args: None)
        row = dict(item=item, identity=dict(session_id='source',
                   produced_at='2026-12-12T16:42:00+00:00', text=item['context']),
                   rule='R1', outcome='dry run', destination='record:existing')
        report = dict(directories={str(sandbox[0]): dict(filing_outcomes=[row], asks_raised=[])})
        sweep.plan_act(report, dict(candidates=[]), None, {}, sandbox[0] / 'report')
    assert row['outcome'] == 'already_written'
    receipt = row['receipt']
    assert receipt['identity'] == dict(row['identity'], type=kind)
    assert receipt['disposition'] == disposition
    assert receipt['destination'] == 'record:existing'
    stored = Path(sandbox[3]['HANDOFF_LEDGER_DIR']) / 'settled-identities.jsonl'
    assert [json.loads(line) for line in stored.read_text().splitlines()] == [receipt]

@pytest.mark.parametrize('provider', ['claude', 'codex'])
@pytest.mark.parametrize('rule', ['R5', 'R2', 'R7', 'R3', 'R4', 'fallback'])
def test_work_entries_exclude_carry_bookkeeping(sandbox, provider, rule):
    sandbox[3].update(HIPPOCAMPUS_HARNESS=provider, CLAUDE_CONFIG_DIR=str(sandbox[0] / 'claude'),
                      CODEX_THREAD_ID='driver' if provider == 'codex' else '')
    item = {'context': 'A work item', 'disposition': 'consider',
            'keep_record': {'first_kept': '2026-01-01T00:00:00Z', 'due': '2026-01-02', 'reason': 'private reason'},
            'delivered_ask': {'text': 'previous delivery'}, 'writer_ask': {'text': 'previous writer ask'}}
    if rule == 'fallback':
        del item['context']
        item['text'] = 'A work item'
    path = source(sandbox, loops=[item])
    original = path.read_bytes()
    decision = new_work() if rule == 'R5' else dict(rule='R3' if rule == 'fallback' else rule,
        destination='knowledge' if rule == 'R4' else 'record:existing', read_status='ok', choices=['save', 'leave'])
    run = act(sandbox, [decision])
    work, = run['work']
    assert work['item'] == {k: v for k, v in item.items() if k not in ('keep_record', 'delivered_ask', 'writer_ask')}
    if 'ask' in work:
        assert all(secret not in json.dumps(work['ask']) for secret in
                   ('keep_record', 'delivered_ask', 'writer_ask', 'private reason'))
    complete(sandbox, run, ['carried' if rule == 'R4' else 'failed'])
    assert path.read_bytes() == original
    inspected = json.loads(command(sandbox, 'inspect', '--scope', 'all').stdout)
    assert inspected['candidates'][0]['items'][0]['item'] == item


def drive_as(sandbox, session):
    """Make the sandbox's commands come from one driver session, never the test runner's."""
    env = sandbox[3]
    for name in ('CODEX_THREAD_ID', 'CLAUDE_SESSION_ID', 'CLAUDE_CODE_SESSION_ID'):
        env.pop(name, None)
    if session:
        env['CLAUDE_CODE_SESSION_ID'] = session


def quiet(path, seconds=86400):
    then = os.stat(path).st_mtime - seconds
    os.utime(path, (then, then))


def planned_run(sandbox, session='driver', transcript=True):
    drive_as(sandbox, session)
    run = act(sandbox)
    drive_as(sandbox, 'next-driver')
    journal = sandbox[0] / 'reports' / (run['run_id'] + '.journal.json')
    log = sandbox[0] / 'home/.claude/projects/project/driver.jsonl'
    if transcript:
        log.parent.mkdir(parents=True)
        log.write_text('{}\n')
    return run, journal, log


def inspect(sandbox, open_sessions=()):
    """Inspect with evidence naming ``open_sessions``; None means no inspection was made."""
    args = []
    if open_sessions is not None:
        evidence = sandbox[0] / 'open.json'
        evidence.write_text(json.dumps({'session_ids': list(open_sessions), 'method': 'test'}))
        args = ['--open-sessions', str(evidence)]
    return json.loads(command(sandbox, 'inspect', '--scope', 'all', *args).stdout)


def test_leftover_run_is_named_completed_and_a_new_sweep_runs(sandbox):
    path = source(sandbox)
    run, journal, log = planned_run(sandbox)
    quiet(journal)
    quiet(log)
    found = inspect(sandbox)
    assert next(iter(found)) == 'reservation'
    held = found['reservation']
    assert (held['run_id'], held['phase'], held['pending'], held['state']) == (run['run_id'], 'planned', 1, 'leftover')
    assert held['age_seconds'] >= 0 and 'complete --run-id ' + run['run_id'] in held['recovery']
    assert '--open-sessions' in held['recovery']
    finished = complete(sandbox, run, ['failed'])
    assert finished['phase'] == 'completed' and not finished['undo_items']
    assert path.exists()
    assert 'reservation' not in inspect(sandbox)
    retry = act(sandbox)
    assert retry['run_id'] != run['run_id'] and retry['work'][0]['identity'] == run['work'][0]['identity']


@pytest.mark.parametrize('case,state', [
    ('transcript active', 'live'), ('journal active', 'live'), ('session open', 'live'),
    ('no session recorded', 'unknown'), ('no transcript', 'unknown'), ('check failed', 'unknown'),
    ('not inspected', 'unknown')])
def test_run_that_may_be_live_is_left_alone_with_its_reason(sandbox, case, state):
    source(sandbox)
    run, journal, log = planned_run(sandbox, session=None if case == 'no session recorded' else 'driver',
                                    transcript=case != 'no transcript')
    if case != 'journal active':
        quiet(journal)
    if log.exists() and case != 'transcript active':
        quiet(log)
    open_sessions = {'session open': ['driver'], 'not inspected': None}.get(case, [])
    if case == 'check failed':
        cfg = json.loads(sandbox[2].read_text())
        cfg['sweep']['open_session_checks'] = ['false']
        sandbox[2].write_text(json.dumps(cfg))
    before = journal.read_bytes()
    held = inspect(sandbox, open_sessions)['reservation']
    assert held['state'] == state and held['reason'] and held['recovery'] is None
    command(sandbox, 'run', '--scope', 'all', code=2)
    assert journal.read_bytes() == before


def test_unreadable_reserved_journal_is_reported_not_recovered(sandbox):
    source(sandbox)
    _, journal, _ = planned_run(sandbox)
    journal.write_text('{}')
    held = inspect(sandbox)['reservation']
    assert held['state'] == 'unknown' and held['recovery'] is None and 'journal' in held['reason']


@pytest.mark.parametrize('case,state', [
    ('valid', 'leftover'), ('wrong run', 'unknown'), ('wrong driver', 'unknown'),
    ('descendants alive', 'unknown'), ('missing end', 'unknown'), ('future', 'unknown'),
    ('stale', 'unknown'), ('journal newer', 'live'), ('transcript newer', 'live'),
    ('open', 'live'), ('failed check', 'unknown'), ('no transcript', 'unknown'),
    ('conflicting', 'unknown')])
def test_supervisor_ended_driver_evidence(sandbox, case, state):
    from datetime import datetime, timezone, timedelta
    source(sandbox)
    run, journal, log = planned_run(sandbox, transcript=case != 'no transcript')
    ended = datetime.now(timezone.utc)
    proof = dict(run_id=run['run_id'], driver_session_id='driver',
                 ended_at=ended.isoformat(), descendants_ended=True)
    if case == 'wrong run':
        proof['run_id'] = 'another-run'
    if case == 'wrong driver':
        proof['driver_session_id'] = 'another-driver'
    if case == 'descendants alive':
        proof['descendants_ended'] = False
    if case == 'missing end':
        del proof['ended_at']
    if case in ('future', 'stale'):
        proof['ended_at'] = (ended + timedelta(days=1 if case == 'future' else -1)).isoformat()
    if case in ('journal newer', 'transcript newer'):
        path = journal if case == 'journal newer' else log
        later = ended.timestamp() + 1
        os.utime(path, (later, later))
    if case == 'failed check':
        cfg = json.loads(sandbox[2].read_text())
        cfg['sweep']['open_session_checks'] = ['false']
        sandbox[2].write_text(json.dumps(cfg))
    evidence = sandbox[0] / 'ended.json'
    evidence.write_text(json.dumps(dict(session_ids=['driver'] if case == 'open' else [],
                                        method='supervisor inspected process tree',
                                        ended_drivers=[proof, proof] if case == 'conflicting' else [proof])))
    before = journal.read_bytes()
    held = json.loads(command(sandbox, 'inspect', '--scope', 'all',
                              '--open-sessions', str(evidence)).stdout)['reservation']
    assert held['state'] == state and held['reason']
    assert bool(held['recovery']) == (state == 'leftover')
    assert journal.read_bytes() == before
    if case == 'valid':
        results = sandbox[0] / 'results.json'
        results.write_text(json.dumps([dict(write_id=run['work'][0]['write_id'],
                                             status='failed', error='lookup found no write')]))
        finished = command(sandbox, 'complete', '--run-id', run['run_id'],
                           '--results', str(results), '--open-sessions', str(evidence))
        assert json.loads(finished.stdout)['phase'] == 'completed'
        assert 'reservation' not in inspect(sandbox)
        assert act(sandbox)['run_id'] != run['run_id']


def test_ended_proof_is_rechecked_at_completion(sandbox):
    from datetime import datetime, timezone
    source(sandbox)
    run, journal, log = planned_run(sandbox)
    evidence = sandbox[0] / 'ended.json'
    evidence.write_text(json.dumps(dict(session_ids=[], method='process tree inspection',
        ended_drivers=[dict(run_id=run['run_id'], driver_session_id='driver',
                           ended_at=datetime.now(timezone.utc).isoformat(), descendants_ended=True)])))
    results = sandbox[0] / 'results.json'
    results.write_text(json.dumps([{'write_id': run['work'][0]['write_id'], 'status': 'failed', 'error': 'no write occurred'}]))
    later = os.stat(log).st_mtime + 2
    os.utime(log, (later, later))
    before = journal.read_bytes()
    rejected = command(sandbox, 'complete', '--run-id', run['run_id'], '--results', str(results),
                       '--open-sessions', str(evidence), code=1)
    assert 'after the stated end' in rejected.stderr
    assert journal.read_bytes() == before


@pytest.mark.parametrize('activity', [None, 'journal', 'transcript', 'open'])
def test_ended_driver_recovery_can_complete_multiple_rounds(sandbox, activity):
    from datetime import datetime, timezone
    root, directory = archive_test_repository(sandbox, 'linked')
    source(sandbox, directory=directory, loops=[])
    (root / 'untracked').write_text('keep this worktree')
    run, journal, log = planned_run(sandbox)
    original_driver = run['driver_session_id']
    proof = dict(run_id=run['run_id'], driver_session_id=original_driver,
                 ended_at=datetime.now(timezone.utc).isoformat(), descendants_ended=True)
    evidence = sandbox[0] / 'ended.json'
    checks = dict(session_ids=[], method='process tree inspection', ended_drivers=[proof])
    evidence.write_text(json.dumps(checks))
    results = sandbox[0] / 'results.json'
    results.write_text('[]')
    args = ('complete', '--run-id', run['run_id'], '--results', str(results),
            '--open-sessions', str(evidence))
    first = json.loads(command(sandbox, *args).stdout)
    assert first['phase'] == 'planned'
    saved = read_run(first['report'])
    assert saved['driver_session_id'] == original_driver
    assert any(row['operation'] == 'ask' and row['outcome'] == 'intent' for row in saved['work'])
    held = json.loads(command(sandbox, 'inspect', '--scope', 'all',
                              '--open-sessions', str(evidence)).stdout)['reservation']
    assert held['state'] == 'leftover'
    results.write_text(json.dumps([dict(write_id=row['write_id'], status='failed', error='no receipt')
                                  for row in saved['work'] if row['outcome'] == 'intent']))
    if activity in ('journal', 'transcript'):
        target = journal if activity == 'journal' else log
        later = journal.stat().st_mtime_ns + 2_000_000_000
        os.utime(target, ns=(later, later))
    elif activity == 'open':
        checks['session_ids'] = [original_driver]
        evidence.write_text(json.dumps(checks))
    before = journal.read_bytes()
    result = command(sandbox, *args, code=1 if activity else 0)
    if activity:
        assert 'ended-driver recovery refused' in result.stderr
        assert journal.read_bytes() == before
    else:
        assert json.loads(result.stdout)['phase'] == 'completed'
        assert root.exists()
        assert 'reservation' not in inspect(sandbox)


@pytest.mark.parametrize('provider', ['claude', 'codex'])
def test_public_protection_evidence_keeps_unknowns_and_nested_subjects(sandbox, provider):
    sandbox[3]['HIPPOCAMPUS_HARNESS'] = provider
    root = sandbox[0] / 'subject'
    source(sandbox, 'outer', directory=root, loops=[])
    source(sandbox, 'inner', directory=root / 'nested', loops=[])
    inspected = inspect(sandbox, None)['protection_evidence']
    rows = {row['session_id']: row for row in inspected['subjects']}
    assert len(rows) == 2
    assert all(row['open_session'] == 'unknown' and row['retained'] == 'unknown'
               and row['substantive_activity'] == 'unknown' for row in rows.values())
    outer = next(row for row in rows.values() if row['directory'] == str(root))
    assert outer['nested_subjects'][0]['directory'] == str(root / 'nested')
    run = act(sandbox)
    assert run['protection_evidence']['subjects']
    done = complete(sandbox, run)
    assert done['protection_evidence']['subjects']
    assert all(row['source_handoff'] and row['session_id']
               for row in done['protection_evidence']['subjects'])


def test_protection_exports_open_and_dirty_worktree_observations(sandbox):
    root, directory = archive_test_repository(sandbox, 'linked')
    path = source(sandbox, 'live', directory=directory, loops=[])
    (root / 'untracked').write_text('preserve work')
    evidence = inspect(sandbox, ['live'])['protection_evidence']
    row, = evidence['subjects']
    assert row['source_handoff'] == str(path)
    assert row['open_session'] == 'yes' and row['active'] == 'yes'
    assert row['uncommitted_work'] == 'yes'
    assert row['archive_worktree_check']['clean'] is False
    assert root.exists() and path.exists()
