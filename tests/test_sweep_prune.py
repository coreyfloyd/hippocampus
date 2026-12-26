"""prune-reports deletes old sweep reports and journals, and nothing a run still needs."""
import json
import os
import time
import uuid
from pathlib import Path

import pytest

from test_sweep import sandbox, source, command
from test_sweep_apply import in_process
from test_sweep_results import act, complete


def reports_dir(sandbox):
    path = sandbox[0] / 'reports'
    path.mkdir(exist_ok=True)
    return path


def age(path, days=8):
    when = time.time() - days * 86400
    os.utime(path, (when, when), follow_symlinks=False)


def put(directory, name, text='report', days=8):
    path = directory / name
    path.write_text(text)
    age(path, days)
    return path


def journal(directory, run_id, mode='act', phase='completed', days=8):
    stem = run_id + ('.undo' if mode == 'undo' else '')
    state = (dict(directories={}, discovery={}, undo_items=[]) if mode == 'act'
             else dict(items=[], archive_restorations=[]))
    envelope = dict(format='hippocampus-sweep-journal-v1', report=str(directory / (stem + '.md')), revision=1,
                    payload=dict(state, run_id=run_id, mode=mode, phase=phase, work=[]))
    return put(directory, stem + '.journal.json', json.dumps(envelope), days)


def run_id():
    return uuid.uuid4().hex


def listing(directory):
    return sorted(str(path.relative_to(directory)) for path in directory.rglob('*'))


def prune(sandbox, *args, code=0):
    return json.loads(command(sandbox, 'prune-reports', *args, code=code).stdout)


def test_dry_run_reports_and_apply_deletes_exactly_old_runs(sandbox):
    reports = reports_dir(sandbox)
    acted, watched, undone, recent, mixed = (run_id() for _ in range(5))
    doomed = [
        journal(reports, acted), put(reports, acted + '.md'),
        put(reports, watched + '.md'), put(reports, watched + '.md.gz'),
        journal(reports, undone), put(reports, undone + '.md'),
        journal(reports, undone, mode='undo'), put(reports, undone + '.undo.md'),
    ]
    put(reports, recent + '.md', days=6)
    journal(reports, mixed)
    put(reports, mixed + '.md', days=1)
    for name in ('judged-items.json', 'open-session-asks.json', run_id() + '.retention.md', 'notes.md',
                 '20261225.md', run_id() + '.md.tmp', run_id() + '.json'):
        put(reports, name)
    (reports / 'nested').mkdir()
    put(reports / 'nested', run_id() + '.md')
    outside = put(sandbox[0], 'outside.md')
    link = reports / (run_id() + '.md')
    link.symlink_to(outside)
    age(link)
    before = listing(reports)
    size = sum(path.stat().st_size for path in doomed)

    planned = prune(sandbox)

    assert listing(reports) == before
    assert (planned['applied'], planned['days'], planned['files'], planned['bytes']) == (False, 7, len(doomed), size)
    assert planned['errors'] == []
    assert planned['kept'] == [dict(path=str(link), reason='not a regular file')]
    assert prune(sandbox, '--apply') == dict(planned, applied=True)
    assert listing(reports) == sorted(set(before) - {path.name for path in doomed})
    assert outside.exists()
    again = prune(sandbox, '--apply')
    assert (again['files'], again['bytes']) == (0, 0)


def test_days_sets_the_window(sandbox):
    reports = reports_dir(sandbox)
    put(reports, run_id() + '.md', days=3)
    assert prune(sandbox)['files'] == 0
    assert prune(sandbox, '--days', '2')['files'] == 1
    result = command(sandbox, 'prune-reports', '--days', '0', '--apply', code=1)
    assert '--days' in result.stderr
    assert len(listing(reports)) == 1


def test_unfinished_and_unreadable_journals_keep_the_whole_run_and_say_why(sandbox):
    reports = reports_dir(sandbox)
    planned, undoing, garbage, linked = (run_id() for _ in range(4))
    journal(reports, planned, phase='planned')
    put(reports, planned + '.md')
    journal(reports, undoing)
    put(reports, undoing + '.md')
    journal(reports, undoing, mode='undo', phase='planned')
    put(reports, garbage + '.journal.json', '{"format":')
    put(reports, garbage + '.md')
    target = put(sandbox[0], 'elsewhere.json')
    link = reports / (linked + '.journal.json')
    link.symlink_to(target)
    age(link)
    put(reports, linked + '.md')
    before = listing(reports)

    result = prune(sandbox, '--apply')

    assert listing(reports) == before
    assert (result['files'], result['bytes'], result['errors']) == (0, 0, [])
    reasons = {Path(row['path']).name: row['reason'] for row in result['kept']}
    assert reasons[planned + '.journal.json'] == 'unfinished sweep run'
    assert reasons[undoing + '.undo.journal.json'] == 'unfinished sweep run'
    assert reasons[garbage + '.journal.json'].startswith('unreadable journal: ')
    assert reasons[linked + '.journal.json'] == 'not a regular file'
    assert len(reasons) == 4


def test_the_reserved_run_is_kept_until_it_completes_then_cannot_be_undone_once_pruned(sandbox):
    source(sandbox)
    run = act(sandbox)
    reports = reports_dir(sandbox)
    files = [reports / (run['run_id'] + suffix) for suffix in ('.md', '.journal.json')]
    for path in files:
        age(path)

    held = prune(sandbox, '--apply')

    assert held['kept'] == [dict(path=str(files[1]), reason='reserved by the store reservation')]
    assert all(path.exists() for path in files)
    complete(sandbox, run)
    for path in files:
        age(path)
    assert prune(sandbox, '--apply')['files'] == 2
    assert not any(path.exists() for path in files)
    refused = command(sandbox, 'undo', '--run-id', run['run_id'], '--user-started', code=1)
    assert 'journal is missing' in refused.stderr


def test_unreadable_reservation_deletes_nothing(sandbox):
    reports = reports_dir(sandbox)
    put(reports, run_id() + '.md')
    store = sandbox[1]
    (store.parent / ('.' + store.name + '.sweep-pending.json')).write_text('{}')
    result = command(sandbox, 'prune-reports', '--apply', code=1)
    assert 'invalid sweep reservation' in result.stderr
    assert len(listing(reports)) == 1


def test_a_sweep_cannot_start_while_reports_are_being_pruned(sandbox, monkeypatch, capsys):
    source(sandbox)
    engine = in_process(sandbox, monkeypatch)
    reports = reports_dir(sandbox)
    journal(reports, run_id())
    read = engine.read_journal
    started = []

    def read_while_a_sweep_starts(path):
        started.append(command(sandbox, 'run', '--scope', 'all', code=2).stderr)
        return read(path)

    monkeypatch.setattr(engine, 'read_journal', read_while_a_sweep_starts)
    assert engine.main(['prune-reports', '--apply']) == 0
    assert json.loads(capsys.readouterr().out)['files'] == 1
    assert 'already running' in started[0]


def test_missing_report_directory_exits_cleanly_and_stays_missing(sandbox):
    result = prune(sandbox, '--apply')
    assert (result['files'], result['bytes'], result['kept'], result['errors']) == (0, 0, [], [])
    assert not (sandbox[0] / 'reports').exists()


@pytest.mark.parametrize('stuck_suffix', ['.md', '.journal.json'])
def test_a_file_that_cannot_be_deleted_is_named_and_the_rest_are_handled(sandbox, monkeypatch, capsys, stuck_suffix):
    engine = in_process(sandbox, monkeypatch)
    reports = reports_dir(sandbox)
    stuck, other = sorted(run_id() for _ in range(2))
    journal(reports, stuck)
    put(reports, stuck + '.md')
    put(reports, other + '.md')
    unlink = Path.unlink

    def refuse(path, *args, **kwargs):
        if path.name == stuck + stuck_suffix:
            raise PermissionError('not permitted')
        unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'unlink', refuse)
    assert engine.main(['prune-reports', '--apply']) == 1
    result = json.loads(capsys.readouterr().out)
    assert result['errors'] == [dict(path=str(reports / (stuck + stuck_suffix)), reason='not permitted')]
    assert not (reports / (other + '.md')).exists()
    # The journal goes last, so a failed delete never leaves a report without one.
    assert (reports / (stuck + '.journal.json')).exists()
    assert (reports / (stuck + '.md')).exists() == (stuck_suffix == '.md')
    assert result['files'] == (1 if stuck_suffix == '.md' else 2)
