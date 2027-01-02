"""Human presentation never owns sweep recovery state."""
import copy
import json
from pathlib import Path

import pytest

from test_sweep import sandbox, source, command
from test_sweep_apply import in_process
from test_sweep_results import act, complete


def operation():
    return dict(mode='undo', run_id='abc', phase='planned', work=[], items=[],
                archive_restorations=[])


def journal_path(path):
    return path.with_suffix('.journal.json')


def test_complete_payload_roundtrips_and_report_has_no_embedded_state(sandbox, monkeypatch):
    engine = in_process(sandbox, monkeypatch)
    path = sandbox[0] / 'abc.undo.md'
    state = operation()
    state['items'] = [dict(kind='record', receipt={'token': 'original'}, command=['example'],
                           outcome='failed', attempts=[{'error': 'retry me'}])]
    engine.save_operation(path, state)
    envelope = json.loads(journal_path(path).read_text())
    assert envelope['payload'] == state
    assert envelope['revision'] == 1
    assert envelope['report'] == str(path)
    assert engine.read_journal(journal_path(path))['payload'] == state
    text = path.read_text()
    assert '```json' not in text
    assert str(journal_path(path)) in text and 'revision 1' in text
    engine.save_operation(path, state)
    assert json.loads(journal_path(path).read_text())['revision'] == 2


@pytest.mark.parametrize('mode', ['act', 'watch-only'])
def test_report_size_ignores_unoffered_text_and_rows(sandbox, monkeypatch, mode):
    engine = in_process(sandbox, monkeypatch)
    source(sandbox)
    run = act(sandbox)
    run['mode'] = mode
    section = next(iter(run['directories'].values()))
    baseline = engine.render_report(run)
    for count, length in [(1, 10), (1, 10000), (100, 10000)]:
        variant = copy.deepcopy(run)
        rows = [dict(outcome='not offered', item='UNJUDGED' * length,
                     identity={'text': 'UNJUDGED' * length}) for _ in range(count)]
        target = next(iter(variant['directories'].values()))
        target['filing_outcomes'].extend(rows)
        rendered = engine.render_report(variant)
        assert rendered == baseline
        assert 'UNJUDGED' not in rendered
        assert len(section['filing_outcomes']) == 1


@pytest.mark.parametrize('which', ['journal', 'report'])
def test_symlinks_refused_before_journal_publication(sandbox, monkeypatch, which):
    engine = in_process(sandbox, monkeypatch)
    path = sandbox[0] / 'abc.undo.md'
    target = sandbox[0] / 'target'
    target.write_text('preserve')
    selected = path if which == 'report' else journal_path(path)
    selected.symlink_to(target)
    with pytest.raises(engine.DurableSaveError, match='symbolic link'):
        engine.save_operation(path, operation())
    assert target.read_text() == 'preserve'
    assert selected.is_symlink()
    if which == 'report':
        assert not journal_path(path).exists()


def test_missing_human_report_and_changed_location_do_not_block_completion(sandbox):
    source(sandbox)
    run = act(sandbox)
    path = sandbox[0] / 'reports' / (run['run_id'] + '.md')
    path.unlink()
    cfg = json.loads(sandbox[2].read_text())
    cfg['sweep']['report_location'] = str(sandbox[0] / 'elsewhere')
    sandbox[2].write_text(json.dumps(cfg))
    done = complete(sandbox, run)
    assert done['phase'] == 'completed' and path.exists()
    assert not (sandbox[0] / 'elsewhere').exists()


@pytest.mark.parametrize('damage', ['missing', 'json', 'symlink', 'run', 'mode', 'format', 'report', 'work', 'revision', 'shape', 'phase', 'completed-intent', 'sections'])
def test_invalid_journal_preserves_source_and_reservation(sandbox, damage):
    original = source(sandbox)
    before = original.read_bytes()
    run = act(sandbox)
    reservation = sandbox[1].parent / ('.' + sandbox[1].name + '.sweep-pending.json')
    reserved = reservation.read_bytes()
    path = Path(json.loads(reserved)['journal'])
    envelope = json.loads(path.read_text())
    if damage == 'missing':
        path.unlink()
    elif damage == 'json':
        path.write_text('{')
    elif damage == 'symlink':
        target = path.with_suffix('.copy')
        path.rename(target)
        path.symlink_to(target)
    else:
        if damage in ('run', 'mode'):
            envelope['payload']['run_id' if damage == 'run' else 'mode'] = 'bad'
        elif damage == 'revision':
            envelope['revision'] = 0
        elif damage == 'shape':
            envelope['payload']['work'] = ['invalid']
        elif damage == 'completed-intent':
            envelope['payload']['phase'] = 'completed'
        elif damage == 'sections':
            envelope['payload']['directories'] = []
        elif damage == 'phase':
            envelope['payload']['phase'] = 'unknown'
        elif damage == 'work':
            envelope['payload']['directories'][str(sandbox[0])]['filing_outcomes'][0]['outcome'] = 'written'
        else:
            envelope[damage] = 'bad'
        path.write_text(json.dumps(envelope))
    results = sandbox[0] / 'empty.json'
    results.write_text('[]')
    refused = command(sandbox, 'complete', '--run-id', run['run_id'], '--results', str(results), code=1)
    assert 'Traceback' not in refused.stderr
    if damage == 'missing':
        assert 'journal is missing' in refused.stderr
    assert original.read_bytes() == before
    assert reservation.read_bytes() == reserved


def test_old_reservation_and_completed_report_are_refused_without_writes(sandbox):
    original = source(sandbox)
    reports = sandbox[0] / 'reports'
    reports.mkdir()
    path = reports / 'abc.md'
    path.write_text('```json\n' + json.dumps(dict(mode='act', run_id='abc', phase='completed')) + '\n```\n')
    reservation = sandbox[1].parent / ('.' + sandbox[1].name + '.sweep-pending.json')
    old = dict(run_id='abc', mode='act', report=str(path))
    reservation.write_text(json.dumps(old))
    before = {p: p.read_bytes() for p in (original, path, reservation)}
    results = sandbox[0] / 'empty.json'
    results.write_text('[]')
    refused = command(sandbox, 'complete', '--run-id', 'abc', '--results', str(results), code=1)
    assert 'old embedded-Markdown' in refused.stderr and 'docs/sweep.md#previous-format-recovery' in refused.stderr
    assert all(p.read_bytes() == raw for p, raw in before.items())
    reservation.unlink()
    refused = command(sandbox, 'undo', '--run-id', 'abc', '--user-started', code=1)
    assert 'old embedded-Markdown' in refused.stderr
    assert path.read_bytes() == before[path] and original.read_bytes() == before[original]


def fail_report_once(engine, monkeypatch, predicate):
    atomic = engine.atomic_write
    failed = []
    def injected(path, text, mtime_ns=None):
        if path.suffix == '.md' and not failed:
            state = json.loads(engine.journal_path(path).read_text())['payload']
            if predicate(state):
                failed.append(path)
                raise OSError('injected publication failure')
        return atomic(path, text, mtime_ns)
    monkeypatch.setattr(engine, 'atomic_write', injected)
    return failed


def test_plan_publication_failure_keeps_journal_and_same_run_retry(sandbox, monkeypatch, capsys):
    engine = in_process(sandbox, monkeypatch)
    path = source(sandbox)
    from test_sweep import decisions, bound_profile
    from test_sweep_results import new_work
    cfg = json.loads(sandbox[2].read_text())
    cfg['sweep']['mode'] = 'act'
    sandbox[2].write_text(json.dumps(cfg))
    args = ['run', '--scope', 'all', *decisions(sandbox, [new_work()]),
            '--user-profile', str(bound_profile(sandbox))]
    failed = fail_report_once(engine, monkeypatch, lambda state: True)
    assert engine.main(args) == 1
    error = capsys.readouterr().err
    reservation = json.loads(engine.pending_path().read_text())
    journal = Path(reservation['journal'])
    before = engine.read_journal(journal)
    assert str(journal) in error and path.exists()
    assert set(reservation) == {'run_id', 'mode', 'journal'} and failed
    assert engine.main(args) == 0
    retried = json.loads(capsys.readouterr().out)
    assert retried['run_id'] == reservation['run_id']
    assert retried['work'] == before['payload']['work']
    assert engine.read_journal(journal) == before
    assert Path(retried['report']).exists()


@pytest.mark.parametrize('point', ['pre-archive', 'pre-removal', 'end'])
def test_completion_publication_failure_stops_next_effect_and_recovers(sandbox, monkeypatch, capsys, point):
    from test_sweep import archive_test_repository
    engine = in_process(sandbox, monkeypatch)
    directory = archive_test_repository(sandbox, 'linked')[1] if point == 'pre-removal' else sandbox[0]
    path = source(sandbox, directory=directory, loops=[])
    run = act(sandbox)
    results = sandbox[0] / 'empty.json'
    results.write_text('[]')
    def boundary(state):
        if point == 'end':
            return state['phase'] == 'completed'
        key = 'worktrees_removed' if point == 'pre-removal' else 'handoffs_archived'
        return any(row['outcome'] == 'uncertain' for section in state['directories'].values()
                   for row in section[key])
    failed = fail_report_once(engine, monkeypatch, boundary)
    removals = []
    git_read = engine.git_read
    def git(directory, *args):
        if args[:2] == ('worktree', 'remove'):
            removals.append(args)
        return git_read(directory, *args)
    monkeypatch.setattr(engine, 'git_read', git)
    args = ['complete', '--run-id', run['run_id'], '--results', str(results)]
    assert engine.main(args) == 1
    assert failed and engine.pending_path().exists()
    assert str(engine.journal_path(failed[0])) in capsys.readouterr().err
    if point != 'end':
        assert path.exists() and not removals
        if point == 'pre-removal':
            assert Path(directory).exists()
    # Restart in a new process against the committed journal.
    done = json.loads(command(sandbox, *args).stdout)
    assert done['phase'] == 'completed' and not engine.pending_path().exists()
    assert not path.exists()
    if point == 'pre-removal':
        assert not Path(directory).exists()
    assert Path(done['report']).read_text() == engine.render_report(
        engine.read_journal(Path(done['journal']))['payload'], Path(done['journal']),
        engine.read_journal(Path(done['journal']))['revision'])


def test_pre_restore_publication_failure_stops_restore_and_restart_finishes(sandbox, monkeypatch, capsys):
    path = source(sandbox, loops=[])
    run = complete(sandbox, act(sandbox))
    undo = json.loads(command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started').stdout)
    engine = in_process(sandbox, monkeypatch)
    failed = fail_report_once(engine, monkeypatch, lambda state: state['mode'] == 'undo')
    results = sandbox[0] / 'empty.json'
    results.write_text('[]')
    args = ['complete-undo', '--run-id', run['run_id'], '--results', str(results)]
    assert engine.main(args) == 1
    assert failed and not path.exists() and engine.pending_path().exists()
    assert undo['journal'] in capsys.readouterr().err
    restored = json.loads(command(sandbox, *args).stdout)
    assert restored['phase'] == 'completed' and path.exists()
    assert not engine.pending_path().exists()


def test_failure_before_journal_replace_keeps_last_committed_state(sandbox, monkeypatch):
    engine = in_process(sandbox, monkeypatch)
    path = sandbox[0] / 'abc.undo.md'
    state = operation()
    engine.save_operation(path, state)
    journal = journal_path(path)
    before = journal.read_bytes()
    atomic = engine.atomic_write
    def fail(path, text, mtime_ns=None):
        if path == journal:
            raise OSError('before replacement')
        atomic(path, text, mtime_ns)
    monkeypatch.setattr(engine, 'atomic_write', fail)
    state['phase'] = 'completed'
    with pytest.raises(engine.DurableSaveError, match='Journal save failed'):
        engine.save_operation(path, state)
    assert journal.read_bytes() == before
    assert engine.pending_path().exists()


def test_undo_location_change_clears_original_reoffer_record(sandbox):
    path = source(sandbox)
    run = complete(sandbox, act(sandbox))
    command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started')
    record = sandbox[0] / 'reports/judged-items.json'
    assert json.loads(record.read_text())['judged']
    cfg = json.loads(sandbox[2].read_text())
    cfg['sweep']['report_location'] = str(sandbox[0] / 'moved')
    sandbox[2].write_text(json.dumps(cfg))
    results = sandbox[0] / 'reverse.json'
    undo = json.loads((sandbox[0] / 'reports' / (run['run_id'] + '.undo.journal.json')).read_text())['payload']
    results.write_text(json.dumps([dict(write_id=row['write_id'], status='reversed') for row in undo['work']]))
    payload = json.loads(command(sandbox, 'complete-undo', '--run-id', run['run_id'], '--results', str(results)).stdout)
    assert payload['phase'] == 'completed' and path.exists()
    assert not json.loads(record.read_text())['judged']
    assert not (sandbox[0] / 'moved').exists()


def test_unoffered_ambiguous_inventory_does_not_expand_human_report(sandbox, monkeypatch):
    engine = in_process(sandbox, monkeypatch)
    source(sandbox)
    run = act(sandbox)
    section = next(iter(run['directories'].values()))
    row = dict(outcome='ambiguous identity', item='AMBIGUOUS_PRIVATE_TEXT',
               identity={'text': 'AMBIGUOUS_PRIVATE_TEXT'}, reason='manual judgment required')
    section['filing_outcomes'].append(row)
    baseline = engine.render_report(run)
    section['filing_outcomes'].extend([dict(row, item='AMBIGUOUS_PRIVATE_TEXT' * 1000)] * 100)
    assert engine.render_report(run) == baseline
    assert 'AMBIGUOUS_PRIVATE_TEXT' not in baseline


def test_planned_report_names_retained_source_without_listing_pending_inventory(sandbox):
    source_path = source(sandbox)
    run = act(sandbox)
    text = (sandbox[0] / 'reports' / (run['run_id'] + '.md')).read_text()
    assert '### Handoffs kept' in text
    assert str(source_path) in text and 'pending completion' in text


@pytest.mark.parametrize('recreated', [False, True])
def test_archive_move_survives_lost_following_save_without_duplicate_undo(sandbox, monkeypatch, capsys, recreated):
    source_path = source(sandbox, loops=[])
    original = source_path.read_bytes()
    run = act(sandbox)
    engine = in_process(sandbox, monkeypatch)
    atomic = engine.atomic_write
    failed = []
    def fail_after_move(path, text, mtime_ns=None):
        if path.suffix == '.json' and not source_path.exists() and not failed:
            failed.append(path)
            raise OSError('lost save after archive move')
        return atomic(path, text, mtime_ns)
    monkeypatch.setattr(engine, 'atomic_write', fail_after_move)
    results = sandbox[0] / 'empty.json'
    results.write_text('[]')
    args = ['complete', '--run-id', run['run_id'], '--results', str(results)]
    assert engine.main(args) == 1
    assert failed and engine.pending_path().exists() and not source_path.exists()
    assert str(failed[0]) in capsys.readouterr().err
    if recreated:
        source(sandbox, loops=[{'context': 'New pending work', 'disposition': 'consider'}])
        replacement = source_path.read_bytes()
    payload = json.loads(command(sandbox, *args).stdout)
    done = json.loads(Path(payload['journal']).read_text())['payload']
    assert done['phase'] == 'completed' and not engine.pending_path().exists()
    archives = [row for row in done['undo_items'] if row['kind'] == 'handoff']
    assert len(archives) == 1
    archive = Path(archives[0]['archive'])
    assert archive.read_bytes() == original
    if recreated:
        assert source_path.read_bytes() == replacement
    undo = json.loads(command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started').stdout)
    command(sandbox, 'complete-undo', '--run-id', run['run_id'], '--results', str(results))
    restored = json.loads(Path(undo['journal']).read_text())['payload']
    item = next(row for row in restored['items'] if row['kind'] == 'handoff')
    if recreated:
        assert item['outcome'] == 'conflict'
        assert source_path.read_bytes() == replacement
        assert archive.read_bytes() == original
    else:
        assert item['outcome'] == 'reversed'
        assert source_path.read_bytes() == original


def test_corrupt_completed_undo_refuses_before_report_publication(sandbox):
    source(sandbox, loops=[])
    run = complete(sandbox, act(sandbox))
    undo = json.loads(command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started').stdout)
    report = Path(undo['report'])
    journal = Path(undo['journal'])
    before = report.read_bytes()
    envelope = json.loads(journal.read_text())
    envelope['payload'].update(phase='completed', items=None)
    journal.write_text(json.dumps(envelope))
    results = sandbox[0] / 'empty.json'
    results.write_text('[]')
    command(sandbox, 'complete-undo', '--run-id', run['run_id'], '--results', str(results), code=1)
    assert report.read_bytes() == before
    reservation = sandbox[1].parent / ('.' + sandbox[1].name + '.sweep-pending.json')
    assert reservation.exists()


def test_pre_removal_reservation_read_failure_stops_the_command(sandbox, monkeypatch, capsys):
    from test_sweep import archive_test_repository
    root, directory = archive_test_repository(sandbox, 'linked')
    source_path = source(sandbox, directory=directory, loops=[])
    run = act(sandbox)
    engine = in_process(sandbox, monkeypatch)
    read = engine.read_reservation
    calls = []
    def transient_failure():
        calls.append(True)
        if len(calls) == 2:
            raise OSError('transient reservation read failure')
        return read()
    monkeypatch.setattr(engine, 'read_reservation', transient_failure)
    results = sandbox[0] / 'empty.json'
    results.write_text('[]')
    assert engine.main(['complete', '--run-id', run['run_id'], '--results', str(results)]) == 1
    assert 'transient reservation read failure' in capsys.readouterr().err
    assert root.exists() and source_path.exists() and engine.pending_path().exists()


@pytest.mark.parametrize('published', [False, True], ids=['publication-failed', 'release-interrupted'])
def test_run_releases_a_completed_reservation(sandbox, monkeypatch, capsys, published):
    engine = in_process(sandbox, monkeypatch)
    source(sandbox, loops=[])
    run = act(sandbox)
    results = sandbox[0] / 'empty.json'
    results.write_text('[]')
    args = ['complete', '--run-id', run['run_id'], '--results', str(results)]
    if published:
        reservation = engine.pending_path().read_text()
        assert engine.main(args) == 0
        engine.pending_path().write_text(reservation)
    else:
        failed = fail_report_once(engine, monkeypatch, lambda state: state['phase'] == 'completed')
        assert engine.main(args) == 1 and failed
    assert engine.pending_path().exists()
    command(sandbox, 'run', '--scope', 'all')
    assert not engine.pending_path().exists()
    command(sandbox, 'run', '--scope', 'all')
    report = Path(sandbox[0] / 'reports' / (run['run_id'] + '.md'))
    assert 'binding work remains pending' not in report.read_text()
