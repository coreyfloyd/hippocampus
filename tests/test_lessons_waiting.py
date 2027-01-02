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
def test_remote_confirmation_and_lost_edit(tmp_path, relative_remote):
    lessons = load_lessons_module()
    checkout, remote, _ = clone_pair(tmp_path)
    if relative_remote:
        git(checkout, 'remote', 'set-url', 'origin', '../' + remote.name)
    target = checkout / 'rules.md'
    outcome = dict(row(0, target), identity=['test'], status='applied', checkout=str(checkout),
                   branch='main', delivery=lessons.WRITTEN_WAITING)
    store = Store(outcome)
    lessons.confirm_waiting(store, 'session')
    assert lessons.outcomes(store, 'session')[0]['status'] == 'failed'
    target.write_text(target.read_text() + 'Run the suite first.\n')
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


def test_replacement_confirmation_requires_remote_edit(tmp_path):
    lessons = load_lessons_module()
    checkout, _, _ = clone_pair(tmp_path)
    target = checkout / 'rules.md'
    target.write_text('Do not run tests\n')
    git(checkout, 'add', '.')
    git(checkout, 'commit', '-qm', 'original rule')
    git(checkout, 'push', '-q')
    outcome = dict(row(0, target), identity=['replacement'], status='applied', checkout=str(checkout),
                   branch='main', delivery=lessons.WRITTEN_WAITING,
                   edits=[{'old': 'Do not run tests', 'new': 'run tests'}])
    target.write_text('run tests\n')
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
    assert lessons.outcomes(store, 'session')[0]['status'] == 'failed'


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
