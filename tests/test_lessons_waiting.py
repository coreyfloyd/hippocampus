"""Read-only Git delivery keeps edits and waits for remote receipts."""
import json
from pathlib import Path

import pytest
from test_auto_apply_lessons import clone_pair, git, load_lessons_module, row


def test_readonly_knowledge_preserves_work(tmp_path, monkeypatch):
    lessons = load_lessons_module()
    checkout, remote, other = clone_pair(tmp_path)
    config = tmp_path / 'config.json'
    config.write_text(json.dumps({'knowledge_root': str(checkout)}))
    monkeypatch.setattr(lessons, 'config_file', lambda: config)
    monkeypatch.setattr(lessons, '_source', lambda path: (path, []))
    monkeypatch.setattr(lessons, '_git_writable', lambda path: False)
    target = checkout / 'rules.md'
    target.write_text(target.read_text() + 'Concurrent edit.\n')
    result = lessons._apply_one(row(0, target))
    assert result['delivery'] == lessons.WRITTEN_WAITING
    assert 'Concurrent edit.' in target.read_text()
    assert 'Run the suite first.' in target.read_text()
    assert git(checkout, 'log', '--format=%s') == 'start'


def test_other_checkout_untouched(tmp_path, monkeypatch):
    lessons = load_lessons_module()
    checkout, _, _ = clone_pair(tmp_path)
    monkeypatch.setattr(lessons, '_source', lambda path: (path, []))
    monkeypatch.setattr(lessons, '_git_writable', lambda path: False)
    monkeypatch.setattr(lessons, '_knowledge_checkout', lambda path: False)
    target = checkout / 'rules.md'
    before = target.read_bytes()
    result = lessons._apply_one(row(0, target))
    assert result['delivery'] == lessons.DELIVERY_WAITING
    assert target.read_bytes() == before


def test_probe_readonly(tmp_path):
    lessons = load_lessons_module()
    checkout, _, _ = clone_pair(tmp_path)
    objects = checkout / '.git/objects'
    objects.chmod(0o555)
    try:
        assert not lessons._git_writable(checkout)
    finally:
        objects.chmod(0o755)


class Store:
    def __init__(self, outcome):
        self.rows = [{'kind': 'lesson_outcome', 'outcome': outcome}]

    def ledger_sessions(self):
        return ['session']

    def ledger_path(self, session):
        return session

    def _ledger_records(self, path):
        return self.rows

    def append_ledger(self, session, record):
        self.rows.append(record)


@pytest.mark.parametrize("relative_remote", [False, True])
def test_delivery_retry_and_no_checkout_hook(tmp_path, monkeypatch, relative_remote):
    lessons = load_lessons_module()
    checkout, remote, _ = clone_pair(tmp_path)
    if relative_remote:
        git(checkout, 'remote', 'set-url', 'origin', '../' + remote.name)
    hook_marker = tmp_path / 'hook-ran'
    hook = checkout / '.git/hooks/pre-commit'
    hook.write_text(f'#!/bin/sh\ntouch "{hook_marker}"\n')
    hook.chmod(0o755)
    command = tmp_path / 'open.sh'
    command.write_text('#!/bin/sh\nexit 1\n')
    command.chmod(0o755)
    monkeypatch.setattr(lessons, '_protected', lambda row: None)
    monkeypatch.setattr(lessons, '_requires_pull_request', lambda *args: True)
    outcome = dict(row(0, checkout / 'rules.md'), identity=['test'], status='applied',
                   checkout=str(checkout), branch='main', delivery=lessons.DELIVERY_WAITING)
    store = Store(outcome)
    rules = {'command': str(command)}
    lessons.deliver_waiting(store, 'session', rules)
    assert lessons.outcomes(store, 'session')[0]['delivery'] == lessons.DELIVERY_WAITING
    command.write_text('#!/bin/sh\ncat >/dev/null\necho https://example.invalid/pull/1\n')
    lessons.deliver_waiting(store, 'session', rules)
    delivered = lessons.outcomes(store, 'session')[0]
    assert delivered['delivery'] == lessons.PULL_REQUEST, delivered
    assert not hook_marker.exists()
    assert git(checkout, 'status', '--porcelain') == ''
    count = len(store.rows)
    lessons.deliver_waiting(store, 'session', rules)
    assert len(store.rows) == count


@pytest.mark.parametrize("relative_remote", [False, True])
def test_remote_confirmation_and_lost_edit(tmp_path, monkeypatch, relative_remote):
    lessons, checkout, target, outcome = written_lesson(
        tmp_path, monkeypatch, b'Original rule\n', [{'new': 'Run the suite first.'}])
    if relative_remote:
        remote = git(checkout, 'remote', 'get-url', 'origin')
        git(checkout, 'remote', 'set-url', 'origin', '../' + Path(remote).name)
    saved = target.read_bytes()
    target.write_bytes(b'Original rule\n')
    store = Store(outcome)
    lessons.confirm_waiting(store, 'session')
    assert lessons.outcomes(store, 'session')[0]['status'] == 'failed'
    target.write_bytes(saved)
    git(checkout, 'add', '.')
    git(checkout, 'commit', '-qm', 'outside commit')
    git(checkout, 'push', '-q')
    store = Store(outcome)
    lessons.confirm_waiting(store, 'session')
    assert lessons.outcomes(store, 'session')[0]['delivery'] == 'pushed'


@pytest.mark.parametrize('kind', ['parent', 'symlink', 'unlisted', 'protected'])
def test_untrusted_waiting_target_refused(tmp_path, monkeypatch, kind):
    lessons = load_lessons_module()
    checkout, _, _ = clone_pair(tmp_path)
    target = checkout / 'rules.md'
    if kind == 'parent':
        target = checkout / '..' / 'outside.md'
    if kind == 'symlink':
        target = checkout / 'escape.md'
        target.symlink_to(tmp_path / 'outside.md')
    monkeypatch.setattr(lessons, '_protected', lambda row: str(target) if kind == 'protected' else None)
    monkeypatch.setattr(lessons, '_requires_pull_request', lambda *args: kind != 'unlisted')
    monkeypatch.setattr(lessons, '_clean_clone', lambda *args: pytest.fail('refused delivery must not clone'))
    store = Store(dict(row(0, target), identity=['test'], status='applied', checkout=str(checkout),
                       branch='main', delivery=lessons.DELIVERY_WAITING))
    lessons.deliver_waiting(store, 'session', {'command': 'unused'})
    result = lessons.outcomes(store, 'session')[0]
    assert result['delivery'] == lessons.DELIVERY_WAITING
    assert result['error']


def test_replacement_confirmation_requires_remote_edit(tmp_path, monkeypatch):
    lessons, checkout, target, outcome = written_lesson(
        tmp_path, monkeypatch, b'Do not run tests\n',
        [{'old': 'Do not run tests', 'new': 'run tests'}])
    store = Store(outcome)
    lessons.confirm_waiting(store, 'session')
    assert lessons.outcomes(store, 'session')[0]['delivery'] == lessons.WRITTEN_WAITING
    git(checkout, 'add', '.')
    git(checkout, 'commit', '-qm', 'replacement')
    git(checkout, 'push', '-q')
    lessons.confirm_waiting(store, 'session')
    assert lessons.outcomes(store, 'session')[0]['delivery'] == 'pushed'
    target.write_text('Do not run tests\n')
    git(checkout, 'add', '.')
    git(checkout, 'commit', '-qm', 'restore rule')
    git(checkout, 'push', '-q')
    store = Store(outcome)
    lessons.confirm_waiting(store, 'session')
    assert lessons.outcomes(store, 'session')[0]['delivery'] == 'pushed'


@pytest.mark.parametrize('knowledge', [True, False])
@pytest.mark.parametrize('ignored', [True, False])
def test_readonly_untracked_targets_still_delivered_in_place(tmp_path, monkeypatch, knowledge, ignored):
    lessons = load_lessons_module()
    checkout, _, _ = clone_pair(tmp_path)
    monkeypatch.setattr(lessons, '_source', lambda path: (path, []))
    monkeypatch.setattr(lessons, '_knowledge_checkout', lambda path: knowledge)
    target = checkout / 'local.md'
    target.write_text('Existing local edit.\n')
    if ignored:
        (checkout / '.gitignore').write_text('local.md\n')
    objects = checkout / '.git/objects'
    objects.chmod(0o555)
    try:
        result = lessons._apply_one(row(0, target))
    finally:
        objects.chmod(0o755)
    assert result['delivery'] == ('ignored by its repository' if ignored else 'not tracked by its repository')
    assert target.read_text() == 'Existing local edit.\nRun the suite first.\n'
    assert result['commit'] is None


def test_clean_clone_preserves_only_trusted_credential_helpers(tmp_path, monkeypatch):
    lessons = load_lessons_module()
    checkout, remote, _ = clone_pair(tmp_path)
    marker = tmp_path / 'checkout-helper-ran'
    git(checkout, 'config', 'credential.helper', f'!touch "{marker}"')
    system = tmp_path / 'system-config'
    global_config = tmp_path / 'global-config'
    system.write_text('')
    global_config.write_text('')
    monkeypatch.setenv('GIT_CONFIG_SYSTEM', str(system))
    monkeypatch.setenv('GIT_CONFIG_GLOBAL', str(global_config))
    git(tmp_path, 'config', '--system', 'credential.helper', '!f() { echo username=test; }; f')
    git(tmp_path, 'config', '--global', 'credential.https://example.invalid.helper',
        '!f() { echo password=secret; }; f')
    git(tmp_path, 'config', '--global', 'core.sshCommand', 'untrusted-global-command')
    destination = tmp_path / 'isolated'
    destination.mkdir()
    clone_arguments = []
    original = lessons._must

    def capture(cwd, *args, **kwargs):
        if 'clone' in args:
            clone_arguments.extend(args)
        return original(cwd, *args, **kwargs)

    monkeypatch.setattr(lessons, '_must', capture)
    with lessons._clean_clone(str(remote), destination) as clean:
        filled = lessons._git(clean, 'credential', 'fill', stdin=b'protocol=https\nhost=example.invalid\n\n')
        assert filled.returncode == 0, filled.stderr
        assert b'username=test' in filled.stdout
        assert b'password=secret' in filled.stdout
        assert lessons._git(clean, 'config', '--get', 'core.sshCommand').returncode == 1
        assert not marker.exists()
    assert 'credential.helper=!f() { echo username=test; }; f' in clone_arguments
    assert 'credential.https://example.invalid.helper=!f() { echo password=secret; }; f' in clone_arguments
    assert not any(str(marker) in argument for argument in clone_arguments)


@pytest.mark.parametrize('before,edits,saved', [
    (b'First Second\n', [{'old': 'First', 'new': 'Alpha'},
                          {'old': 'Second', 'new': 'Beta'},
                          {'old': 'Alpha Beta', 'new': 'Final'}], b'Final\n'),
    (b'Base\n', [{'new': 'Middle'}, {'old': 'Base\nMiddle', 'new': 'Final'}], b'Final\n'),
], ids=['spanning-replacements', 'spanning-append'])
def test_confirm_saved_spanning_edits(tmp_path, monkeypatch, before, edits, saved):
    lessons, checkout, target, outcome = written_lesson(tmp_path, monkeypatch, before, edits)
    assert target.read_bytes() == saved
    git(checkout, 'add', '.')
    git(checkout, 'commit', '-qm', 'save lesson')
    git(checkout, 'push', '-q')
    store = Store(outcome)
    lessons.confirm_waiting(store, 'session')
    result = lessons.outcomes(store, 'session')[0]
    assert result['delivery'] == 'pushed', result


def test_confirm_saved_replacement_with_old_wording_elsewhere(tmp_path, monkeypatch):
    lessons, checkout, target, outcome = written_lesson(
        tmp_path, monkeypatch, b'First\n', [{'old': 'First', 'new': 'Final'}])
    save(checkout)
    target.write_bytes(target.read_bytes() + b'Example of old wording: First\n')
    git(checkout, 'add', '.')
    git(checkout, 'commit', '-qm', 'save lesson and example')
    git(checkout, 'push', '-q')
    store = Store(outcome)
    lessons.confirm_waiting(store, 'session')
    result = lessons.outcomes(store, 'session')[0]
    assert result['delivery'] == 'pushed', result


@pytest.mark.parametrize('before', [b'Rule\n', b'Paragraph containing Rule already.\n'])
def test_confirm_append_waits_for_added_occurrence(tmp_path, monkeypatch, before):
    lessons, checkout, target, outcome = written_lesson(
        tmp_path, monkeypatch, before, [{'new': 'Rule'}])
    store = Store(outcome)
    lessons.confirm_waiting(store, 'session')
    result = lessons.outcomes(store, 'session')[0]
    assert result['delivery'] == lessons.WRITTEN_WAITING, result
    assert result['commit'] is None
    git(checkout, 'add', '.')
    git(checkout, 'commit', '-qm', 'save appended occurrence')
    git(checkout, 'push', '-q')
    lessons.confirm_waiting(store, 'session')
    assert lessons.outcomes(store, 'session')[0]['delivery'] == 'pushed'


def written_lesson(tmp_path, monkeypatch, before, edits):
    lessons = load_lessons_module()
    checkout, _, _ = clone_pair(tmp_path)
    target = checkout / 'rules.md'
    target.write_bytes(before)
    git(checkout, 'add', '.')
    git(checkout, 'commit', '-qm', 'baseline')
    git(checkout, 'push', '-q')
    monkeypatch.setattr(lessons, '_source', lambda path: (path, []))
    monkeypatch.setattr(lessons, '_git_writable', lambda path: False)
    monkeypatch.setattr(lessons, '_knowledge_checkout', lambda path: True)
    lesson = dict(row(0, target), edits=edits)
    outcome = dict(lesson, **lessons._apply_one(lesson), identity=['test'], status='applied')
    # Exercise the same JSON representation the durable ledger reads.
    return lessons, checkout, target, json.loads(json.dumps(outcome))


@pytest.mark.parametrize('before,edits', [
    (b'Base', [{'new': 'Rule'}]),
    (b'First', [{'old': 'First', 'new': 'Final'}]),
    (b'First\n', [{'old': 'First\n', 'new': ''}]),
])
def test_confirm_without_final_newline_or_added_lines(tmp_path, monkeypatch, before, edits):
    lessons, checkout, target, outcome = written_lesson(tmp_path, monkeypatch, before, edits)
    store = Store(outcome)
    lessons.confirm_waiting(store, 'session')
    assert lessons.outcomes(store, 'session')[0]['delivery'] == lessons.WRITTEN_WAITING
    git(checkout, 'add', '.')
    git(checkout, 'commit', '-qm', 'save lesson')
    git(checkout, 'push', '-q')
    lessons.confirm_waiting(store, 'session')
    assert lessons.outcomes(store, 'session')[0]['delivery'] == 'pushed'


def test_confirm_later_change_to_same_long_line_is_conservative(tmp_path, monkeypatch):
    before = b'A long paragraph with First and unrelated wording.\n'
    lessons, checkout, target, outcome = written_lesson(
        tmp_path, monkeypatch, before, [{'old': 'First', 'new': 'Final'}])
    target.write_bytes(target.read_bytes().replace(b'unrelated', b'revised'))
    git(checkout, 'add', '.')
    git(checkout, 'commit', '-qm', 'save lesson and nearby edit')
    git(checkout, 'push', '-q')
    store = Store(outcome)
    lessons.confirm_waiting(store, 'session')
    result = lessons.outcomes(store, 'session')[0]
    assert result['sweep_escalation']


def test_confirm_record_without_content_evidence_stays_waiting(tmp_path, monkeypatch):
    lessons, _, _, outcome = written_lesson(
        tmp_path, monkeypatch, b'First\n', [{'old': 'First', 'new': 'Final'}])
    del outcome['written_content']
    store = Store(outcome)
    lessons.confirm_waiting(store, 'session')
    result = lessons.outcomes(store, 'session')[0]
    assert result['delivery'] == lessons.WRITTEN_WAITING
    assert result['commit'] is None
    assert 'no saved content evidence' in result['error']


def save(checkout):
    git(checkout, 'add', '.')
    git(checkout, 'commit', '-qm', 'outside edit')
    git(checkout, 'push', '-q')
    return git(checkout, 'rev-parse', 'HEAD')


@pytest.mark.parametrize('before,edits,remote,expected', [
    ('Base\n', [{'new': 'Rule'}], 'Base\nRule\n', 'applied'),
    ('First\n', [{'old': 'First', 'new': 'Final'}], 'Final\nExample of old wording: First\n', 'asked'),
    ('Base\n', [{'new': 'First\nSecond'}], 'Base\nSecond\nFirst\n', 'asked'),
    ('Old rule\n', [{'old': 'Old rule', 'new': 'New rule'}], 'Old rule\nNew rule\n', 'asked'),
    ('Heading\n\nA\nB\nC\nBase\n', [{'new': '\nRule\n'}], 'Heading\nA\nB\nC\nBase\n\nRule\n', 'applied'),
    ('Obsolete\nBase\n', [{'old': 'Obsolete\n', 'new': ''}], 'Base\nOther\n', 'applied'),
    ('Base\n', [{'new': 'Rule'}], 'Base\nRule\nOther\n', 'asked'),
    ('Base\n', [{'new': 'Rule'}], 'Base\nRevised rule\n', 'asked'),
    ('Base\n', [{'new': 'Rule'}], 'Base\n', 'failed'),
    ('A\nB\nC\nD\nE\nBase\n', [{'new': 'Rule'}], 'A2\nB\nC\nD\nE\nBase\n', 'failed'),
], ids=['exact', 'quoted', 'order', 'old-retained', 'blank-long', 'deletion', 'adjacent',
        'rewritten', 'untouched', 'other-only'])
def test_merge_confirmation(tmp_path, monkeypatch, before, edits, remote, expected):
    lessons, checkout, target, outcome = written_lesson(tmp_path, monkeypatch, before.encode(), edits)
    target.write_text(remote)
    if remote != before:
        save(checkout)
    store = Store(outcome)
    lessons.confirm_waiting(store, 'session')
    lessons.confirm_waiting(store, 'session')
    result = lessons.outcomes(store, 'session')[0]
    assert result['status'] == expected
    if expected == 'applied':
        assert result['delivery'] == 'pushed'
    elif expected == 'asked':
        assert result['sweep_escalation'] and len(store.rows) == 2
        assert 'written_content' not in result


@pytest.mark.parametrize('edit', [{'new': 'Other'}, {'old': 'Rule', 'new': 'Revised rule'}])
def test_linked_edits_confirm_at_tip(tmp_path, monkeypatch, edit):
    lessons, checkout, target, first = written_lesson(tmp_path, monkeypatch, b'Base\n', [{'new': 'Rule'}])
    first_receipt = save(checkout)
    second = row(1, target, edits=[edit])
    store = Store(first)
    lessons._record(store, 'session', dict(second, **lessons._apply_one(second), identity=['second'], status='applied'))
    tip = save(checkout)
    lessons.confirm_waiting(store, 'session')
    expected_first = first_receipt if 'old' in edit else tip
    assert [o['commit'] for o in lessons.outcomes(store, 'session')] == [expected_first, tip]


@pytest.mark.parametrize('conflict', [False, True], ids=['blank-removed', 'one-ask'])
def test_next_sweep(tmp_path, monkeypatch, conflict):
    import runpy
    from test_auto_apply_lessons import lesson
    sweep = runpy.run_path(str(Path(__file__).parents[1] / 'scripts/lib/sweep.py'))
    handoff = sweep['handoff']
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    edits = [{'new': '\nRule\n'}]
    lessons, checkout, target, outcome = written_lesson(tmp_path, monkeypatch, b'Heading\n\nBase\n', edits)
    item = lesson()
    key = handoff.session_item_identity(item)
    outcome['identity'] = list(key)
    lessons._record(handoff, 'session', outcome)
    target.write_bytes(b'Heading\n\nBase\nRevised\n' if conflict else b'Heading\nBase\n\nRule\n')
    save(checkout)
    lessons.confirm_waiting(handoff, 'session')
    result = lessons.outcomes(handoff, 'session')[0]
    planned = dict(binding='lessons', item=item, identity=dict(session_id=item['session_id'],
                   produced_at=item['produced_at'], text=item['context']))
    section = dict(would_apply=[], already_settled=[], asks_raised=[])
    sweep['plan_apply'](section, planned, 'session', dict(found={key: [('session', result)]}, damaged=set()),
                        str(checkout), None)
    if conflict:
        assert planned['outcome'] == 'waiting'
        planned['directory'] = str(checkout)
        report = dict(directories={str(checkout): section}, ask_bound=False, ask_binding=None)
        assessment = planned['escalation']['assessment']
        sweep['escalate_item'](report, planned, assessment)
        ask, = section['asks_raised']
        assert ask['ask']['choices'] == ['reassess', 'discard']
        assert 'written_content' not in json.dumps(ask)
        lessons.deliver_ask(handoff, 'session', result, 'receipt')
        lessons.confirm_waiting(handoff, 'session')
        sweep['escalate_item'](report, planned, assessment)
        assert len(section['asks_raised']) == 1
        return
    monkeypatch.setattr(lessons, '_protected', lambda r: None)
    monkeypatch.setattr(handoff, 'touched_checkouts', lambda *args: None)
    applied = lessons.apply({'resume': {'open_loops': [item]}}, [row(0, target, edits=edits)], handoff, 'session')
    assert 'written_content' not in json.dumps(applied)
    assert target.read_bytes() == b'Heading\nBase\n\nRule\n'
    assert not section['would_apply'] and result['delivery'] == 'pushed'


def test_before_image_stays_in_ledger(tmp_path, monkeypatch):
    lessons, _, _, outcome = written_lesson(tmp_path, monkeypatch, b'Private baseline\n', [{'new': 'Rule'}])
    store = Store(outcome)
    delivered = lessons.deliver(store, 'session', False, {})
    assert 'written_content' not in json.dumps(delivered)
    assert 'written_content' not in json.dumps(lessons.report_section([outcome]))
    assert 'written_content' in lessons.outcomes(store, 'session')[0]


def test_missing_evidence_with_identical_files_needs_decision(tmp_path, monkeypatch):
    lessons, checkout, _, outcome = written_lesson(tmp_path, monkeypatch, b'Base\n', [{'new': 'Rule'}])
    save(checkout)
    del outcome['written_content']
    store = Store(outcome)
    lessons.confirm_waiting(store, 'session')
    assert lessons.outcomes(store, 'session')[0]['sweep_escalation']


@pytest.mark.parametrize('before', [b'Base\n', b'Base\r\n', b'Base'])
@pytest.mark.parametrize('count,cross_session,committed', [
    (2, False, 2), (3, False, 3), (2, True, 2), (3, True, 3), (3, True, 2),
])
@pytest.mark.parametrize('historical', [False, True])
def test_saved_batch(tmp_path, monkeypatch, before, count, cross_session, committed, historical):
    import runpy
    sweep = runpy.run_path(str(Path(__file__).parents[1] / 'scripts/lib/sweep.py'))
    handoff = sweep['handoff']
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    lessons, checkout, target, first = written_lesson(tmp_path, monkeypatch, before, [{'new': 'Rule one'}])
    lessons._record(handoff, 'first', first)
    images = [target.read_bytes()]
    locations = [('first', first['identity'])]
    for index in range(1, count):
        session = 'other' if cross_session else 'first'
        candidate = dict(row(index, target), edits=[{'new': 'Rule ' + str(index + 1)}])
        outcome = dict(candidate, **lessons._apply_one(candidate), identity=[str(index)], status='applied')
        lessons._record(handoff, session, outcome)
        locations.append((session, outcome['identity']))
        images.append(target.read_bytes())
    target.write_bytes(images[committed - 1])
    receipt = save(checkout)
    if historical:
        target.write_bytes(before)
        save(checkout)
    # Confirm the later session first: its confirmed rows must remain usable as links.
    for session in reversed(list(dict.fromkeys(s for s, _ in locations))):
        lessons.confirm_waiting(handoff, session)
    for index, (session, identity) in enumerate(locations):
        result = next(o for o in lessons.outcomes(handoff, session) if o['identity'] == identity)
        if index < committed:
            assert result['delivery'] == 'pushed', result
            assert result['commit'] == receipt
        else:
            assert result.get('delivery') != 'pushed', result


@pytest.mark.parametrize('alteration', ['delete', 'reword'])
def test_batch_requires_exact_link(tmp_path, monkeypatch, alteration):
    lessons, checkout, target, first = written_lesson(tmp_path, monkeypatch, b'Base\n', [{'new': 'Rule one'}])
    target.write_bytes(b'Base\n' if alteration == 'delete' else b'Base\nReworded\n')
    second = dict(row(1, target), edits=[{'new': 'Rule two'}])
    second = dict(second, **lessons._apply_one(second), identity=['second'], status='applied')
    store = Store(first)
    lessons._record(store, 'session', second)
    save(checkout)
    lessons.confirm_waiting(store, 'session')
    assert lessons.outcomes(store, 'session')[0].get('delivery') != 'pushed'


def test_uncertain_history_does_not_reapply(tmp_path, monkeypatch):
    import runpy
    from test_auto_apply_lessons import lesson
    sweep = runpy.run_path(str(Path(__file__).parents[1] / 'scripts/lib/sweep.py'))
    handoff = sweep['handoff']
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    lessons, checkout, target, outcome = written_lesson(tmp_path, monkeypatch, b'Base\n', [{'new': 'Rule'}])
    item = lesson()
    key = handoff.session_item_identity(item)
    outcome['identity'] = list(key)
    lessons._record(handoff, 'session', outcome)
    target.write_bytes(target.read_bytes() + b'Other\n')
    save(checkout)
    target.write_bytes(b'Base\n')
    save(checkout)
    lessons.confirm_waiting(handoff, 'session')
    result = lessons.outcomes(handoff, 'session')[0]
    assert result['status'] == 'asked', result
    planned = dict(binding='lessons', item=item, identity=dict(session_id=item['session_id'],
                   produced_at=item['produced_at'], text=item['context']))
    section = dict(would_apply=[], already_settled=[], asks_raised=[])
    sweep['plan_apply'](section, planned, 'session', dict(found={key: [('session', result)]}, damaged=set()),
                        str(checkout), None)
    assert not section['would_apply']
    assert planned['outcome'] == 'waiting'
    records = len(handoff._ledger_records(handoff.ledger_path('session')))
    lessons.confirm_waiting(handoff, 'session')
    sweep['plan_apply'](section, planned, 'session', sweep['ledger_index']('lesson', []),
                        str(checkout), None)
    assert planned['outcome'] == 'waiting'
    assert not section['would_apply']
    assert len(handoff._ledger_records(handoff.ledger_path('session'))) == records
    assert target.read_bytes() == b'Base\n'


def test_receipt_through_ours_merge(tmp_path, monkeypatch):
    lessons, checkout, target, outcome = written_lesson(tmp_path, monkeypatch, b'Base\n', [{'new': 'Rule'}])
    git(checkout, 'branch', 'side', 'HEAD')
    receipt = save(checkout)
    git(checkout, 'checkout', 'side')
    (checkout / 'other.md').write_text('Side edit\n')
    git(checkout, 'add', '.')
    git(checkout, 'commit', '-qm', 'side edit')
    git(checkout, 'merge', '-s', 'ours', '--no-ff', '-qm', 'merge', 'main')
    git(checkout, 'push', '-q', 'origin', 'HEAD:main')
    store = Store(outcome)
    lessons.confirm_waiting(store, 'session')
    result = lessons.outcomes(store, 'session')[0]
    assert result['delivery'] == 'pushed', result
    assert result['commit'] == receipt


@pytest.mark.parametrize('before,changed', [
    (b'Base\r\n', b'Base\n'), (b'Base\n', b'Base\r\n'),
], ids=['crlf-to-lf', 'lf-to-crlf'])
def test_linked_line_ending_reversal_before_first_save_is_not_saved(tmp_path, monkeypatch,
                                                                  before, changed):
    import runpy
    sweep = runpy.run_path(str(Path(__file__).parents[1] / 'scripts/lib/sweep.py'))
    handoff = sweep['handoff']
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    lessons, checkout, target, first = written_lesson(
        tmp_path, monkeypatch, before,
        [{'old': before.decode(), 'new': changed.decode()}])
    assert target.read_bytes() == changed
    lessons._record(handoff, 'first', first)
    second = dict(row(1, target), edits=[
        {'old': changed.decode(), 'new': before.decode()}, {'new': 'Other'}])
    lessons._record(handoff, 'second', dict(second, **lessons._apply_one(second),
                                           identity=['second'], status='applied'))
    expected = before + b'Other\n'
    assert target.read_bytes() == expected
    receipt = save(checkout)
    assert lessons._blob(checkout, receipt, 'rules.md')[1] == expected
    lessons.confirm_waiting(handoff, 'first')
    result = lessons.outcomes(handoff, 'first')[0]
    assert result.get('delivery') != 'pushed', result
    assert result.get('commit') is None
    assert result['status'] == 'asked', result
    assert result['sweep_escalation']


@pytest.mark.parametrize('before,first_edits,second_edits', [
    (b'Base\n', [{'new': 'Rule'}], [{'old': 'Rule', 'new': 'Revised'}]),
    (b'Base\n', [{'new': 'Rule'}], [{'old': 'Base\nRule', 'new': 'Base\nOther'}]),
    (b'Obsolete\nBase\n', [{'old': 'Obsolete\n', 'new': ''}],
     [{'old': 'Base', 'new': 'Obsolete\nBase\nOther'}]),
], ids=['reword', 'replace-block', 'restore-deleted-line'])
@pytest.mark.parametrize('later_append', [False, True])
def test_linked_rewrite_before_first_save_is_not_saved(tmp_path, monkeypatch, before,
                                                      first_edits, second_edits, later_append):
    lessons, checkout, target, first = written_lesson(tmp_path, monkeypatch, before, first_edits)
    store = Store(first)
    second = dict(row(1, target), edits=second_edits)
    lessons._record(store, 'session', dict(second, **lessons._apply_one(second),
                                         identity=['second'], status='applied'))
    # Nothing behind a rewriting link may be used as a batch receipt either.
    if later_append:
        third = dict(row(2, target), edits=[{'new': 'Later'}])
        lessons._record(store, 'session', dict(third, **lessons._apply_one(third),
                                             identity=['third'], status='applied'))
    save(checkout)
    lessons.confirm_waiting(store, 'session')
    result = lessons.outcomes(store, 'session')[0]
    assert result.get('delivery') != 'pushed', result
    assert result.get('commit') is None
    if first_edits[0].get('new'):
        assert result['status'] == 'asked', result
        assert result['sweep_escalation']
    else:
        assert result['status'] == 'failed', result
