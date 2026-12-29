"""A wrap with the auto-apply setting on, driven through the checklist's command line."""
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / 'scripts/lib/checklist.py'
SESSION = 'wrap-session'
STEPS = ('record', 'knowledge', 'lessons', 'persist', 'handoff')


def git(cwd, *args, check=True):
    result = subprocess.run(['git', *args], cwd=cwd, text=True, capture_output=True)
    assert not check or result.returncode == 0, result.stderr
    return result.stdout.strip()


def clone_pair(tmp_path, name='rules'):
    """A checkout with one pushed commit, and a second clone that can move the remote."""
    remote = tmp_path / f'{name}.git'
    git(tmp_path, 'init', '-q', '--bare', '-b', 'main', str(remote))
    checkout = tmp_path / name
    git(tmp_path, 'clone', '-q', str(remote), str(checkout))
    for path in (checkout,):
        git(path, 'config', 'user.name', 'Test')
        git(path, 'config', 'user.email', 'test@example.invalid')
    (checkout / 'rules.md').write_text('# Rules\n\nKeep tests green.\n')
    (checkout / 'other.md').write_text('other\n')
    git(checkout, 'add', '.')
    git(checkout, 'commit', '-qm', 'start')
    git(checkout, 'push', '-q', '-u', 'origin', 'main')
    other = tmp_path / f'{name}-other'
    git(tmp_path, 'clone', '-q', str(remote), str(other))
    git(other, 'config', 'user.name', 'Other')
    git(other, 'config', 'user.email', 'other@example.invalid')
    return checkout, remote, other


def move_remote(other, name='moved.md'):
    (other / name).write_text('moved\n')
    git(other, 'add', '.')
    git(other, 'commit', '-qm', f'move {name}')
    git(other, 'push', '-q', 'origin', 'main')


def lesson(text='Run the suite before reporting ready.', **changes):
    return {'type': 'lesson', 'session_id': SESSION, 'produced_at': '2026-11-05T12:00:00Z',
            'disposition': 'route through improve-harness', 'context': text, **changes}


def row(index, target, new='Run the suite first.\n', **changes):
    return {'index': index, 'recommend': 'apply', 'target': str(target), 'change': 'Add the suite rule',
            'evidence': 'A generator reported ready with failing tests.', 'edits': [{'new': new}], **changes}


def write_policy(auto_apply=None, routing=None):
    """The controlled knowledge profile's policy, under the test's isolated XDG_CONFIG_HOME."""
    path = Path(os.environ['XDG_CONFIG_HOME']) / 'hippocampus/profile.md'
    path.parent.mkdir(parents=True, exist_ok=True)
    setting = '' if auto_apply is None else f'auto_apply: {str(auto_apply).lower()}\n'
    section = '' if routing is None else f'\n## Lesson routing\n\n{routing}'
    path.write_text(f'---\nprofile_version: 4\n{setting}---\n{section}')
    return path


class Wrap:
    """One wrap's environment: profile, knowledge policy and the module's commands."""

    def __init__(self, tmp_path, tool, setting=True, persist=True, ask=True, routing=None, session=SESSION):
        self.tmp = tmp_path
        self.tool = tool
        self.session = session
        self.home = tmp_path / 'home'
        self.home.mkdir(exist_ok=True)
        (tmp_path / 'config.json').write_text('{}')
        self.policy = write_policy(True if setting else None, routing)
        profile = {'name': 'user'}
        if persist:
            profile['bindings'] = {'persist': {'command': '/persist', 'consumes': []}}
        if ask:
            profile['ask'] = {'command': '/ask'}
        self.profile = tmp_path / 'profile.md'
        self.profile.write_text('```checklist-profile\n' + json.dumps(profile) + '\n```\n')
        self.handoff_path = tmp_path / 'handoff.json'
        self.env = {**os.environ, 'HOME': str(self.home), 'HIPPOCAMPUS_CONFIG': str(tmp_path / 'config.json'),
                    'CLAUDE_CODE_ENTRYPOINT': 'cli',
                    'HANDOFF_LEDGER_DIR': str(tmp_path / 'ledger'), 'HANDOFF_PATH': str(self.handoff_path),
                    'HANDOFF_STATE_DIR': str(tmp_path / 'state'), 'CHECKLIST_STATE_DIR': str(tmp_path / 'checklist'),
                    'HANDOFF_COMPACT_STATE_DIR': str(tmp_path / 'compact'), 'CLAUDE_CONFIG_DIR': str(tmp_path / 'claude'),
                    'CODEX_HOME': str(tmp_path / 'codex'), 'CLAUDE_SESSION_ID': session,
                    'CLAUDE_CODE_SESSION_ID': session, 'CODEX_THREAD_ID': '', 'HIPPOCAMPUS_HARNESS': tool}
        if tool == 'codex':
            self.env['CODEX_THREAD_ID'] = session
            transcript = tmp_path / f'codex/sessions/{session}.jsonl'
            transcript.parent.mkdir(parents=True, exist_ok=True)
            transcript.write_text(json.dumps({'type': 'session_meta',
                                              'payload': {'id': session, 'source': 'cli'}}) + '\n')

    def run(self, operation, *args):
        return subprocess.run([sys.executable, str(CLI), operation, '--user-profile', str(self.profile), *map(str, args)],
                              text=True, capture_output=True, env=self.env, cwd=self.tmp)

    def save(self, name, data):
        path = self.tmp / name
        path.write_text(json.dumps(data))
        return path

    def payload(self, items, session_items=()):
        return {'schema_version': 1, 'subject': {'session_id': self.session, 'working_directory': str(self.tmp)},
                'session_items': list(session_items),
                'resume': {'headline': 'Worked', 'next_action': 'Continue', 'open_loops': items,
                           'session_summary': 'Worked on the rules.', 'history_entry': 'Worked on the rules.'}}

    def plan(self):
        result = self.run('plan', '--session-id', self.session)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    def apply(self, items, rows, session_items=()):
        result = self.run('apply-lessons', '--handoff', self.save('items.json', self.payload(items, session_items)),
                          '--lessons', self.save('lessons.json', rows))
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    def deliver(self, data):
        result = self.run('deliver-lessons', '--handoff', self.save('applied.json', data))
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    def file(self, data, rows=()):
        result = self.run('file', '--handoff', self.save('delivered.json', data),
                          '--filing', self.save('filing.json', list(rows)))
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    def finish(self, data):
        """Write the handoff, then return the report and the wrap check."""
        written = subprocess.run([sys.executable, str(ROOT / 'scripts/lib/handoff.py'), 'checkpoint', '--cwd',
                                  str(self.tmp), '--session-id', self.session, '--trigger', 'wrap'],
                                 input=json.dumps(data), text=True, capture_output=True, env=self.env)
        assert written.returncode == 0, written.stderr
        results = self.save('results.json', [{'id': step, 'status': 'run', 'writes': []} for step in STEPS])
        report = self.run('report', '--handoff', self.handoff_path, '--results', results)
        wrap = self.run('wrap-check', '--written-handoff', self.handoff_path)
        assert report.stdout, report.stderr
        return json.loads(report.stdout), wrap, json.loads(self.handoff_path.read_text())


@pytest.fixture(params=['claude', 'codex'])
def tool(request):
    return request.param


def test_each_lesson_is_one_commit_a_revert_removes_exactly(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    target = checkout / 'rules.md'
    data = wrap.apply([lesson('First lesson.'), lesson('Second lesson.')],
                      [row(0, target, 'First rule.\n', change='Add the first rule'),
                       row(1, target, 'Second rule.\n', change='Add the second rule')])
    assert data['resume']['open_loops'] == []
    data = wrap.deliver(data)
    assert git(checkout, 'log', '--format=%s', '-2').splitlines() == ['lesson: Add the second rule',
                                                                       'lesson: Add the first rule']
    first = data['lesson_outcomes'][0]['commit']
    assert git(checkout, 'rev-list', 'HEAD', '--not', '--remotes') == ''
    report, check, handoff = wrap.finish(wrap.file(data))
    assert check.returncode == 0, check.stderr
    assert report['report'] == 'ok'
    assert report['saved_line'].startswith('All saved and pushed:') and 'rules (main)' in report['saved_line']
    applied = report['lessons']['applied']
    assert [(r['target'], r['change'], r['branch'], r['delivery']) for r in applied] == [
        (str(target.resolve()), 'Add the first rule', 'main', 'pushed'),
        (str(target.resolve()), 'Add the second rule', 'main', 'pushed')]
    assert applied[0]['commit'] == first
    assert handoff['resume']['open_loops'] == []
    git(checkout, 'revert', '--no-edit', applied[1]['commit'])
    assert 'First rule.' in target.read_text() and 'Second rule.' not in target.read_text()
    assert git(checkout, 'diff', '--stat', f'{first}', 'HEAD') == ''


def test_commit_holds_only_the_lessons_lines_in_a_changed_file(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    target = checkout / 'rules.md'
    target.write_text('# Rules\n\nUncommitted user line.\n\nKeep tests green.\n')
    (checkout / 'other.md').write_text('staged user change\n')
    git(checkout, 'add', 'other.md')
    data = wrap.apply([lesson()], [row(0, target, change='Replace the green rule') | {
        'edits': [{'old': 'Keep tests green.', 'new': 'Keep every suite green.'}]}])
    assert data['lesson_outcomes'][0]['status'] == 'applied'
    assert wrap.deliver(data)['lesson_outcomes'][0]['delivery'] == 'pushed'
    shown = git(checkout, 'show', '--format=', '--unified=0', 'HEAD')
    assert '+Keep every suite green.' in shown and '-Keep tests green.' in shown
    assert 'Uncommitted user line' not in shown and 'other.md' not in shown
    assert 'Uncommitted user line.' in target.read_text() and 'Keep every suite green.' in target.read_text()
    status = subprocess.run(['git', 'status', '--porcelain=v1'], cwd=checkout, text=True, capture_output=True)
    assert sorted(status.stdout.splitlines()) == [' M rules.md', 'M  other.md']
    assert 'Uncommitted user line' in git(checkout, 'diff', '--', 'rules.md')


def test_target_outside_git_is_written_without_a_commit(tmp_path, tool):
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    target = tmp_path / 'plain/notes.md'
    data = wrap.apply([lesson()], [row(0, target)])
    assert target.read_text() == 'Run the suite first.\n'
    report, check, _ = wrap.finish(wrap.file(wrap.deliver(data)))
    assert check.returncode == 0, check.stderr
    assert report['lessons']['applied'][0]['delivery'] == 'not in a git repository'
    assert 'commit' not in report['lessons']['applied'][0]


def test_skip_is_dropped_and_listed_and_dictated_rule_applies_anyway(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    data = wrap.apply([lesson('Noise lesson.'), lesson('Dictated lesson.')], [
        {'index': 0, 'recommend': 'skip', 'reason': 'Advisory noise only', 'target': 'a hook'},
        row(1, checkout / 'rules.md', recommend='skip', dictated=True, change='Add the dictated rule')])
    assert data['resume']['open_loops'] == []
    report, check, handoff = wrap.finish(wrap.file(wrap.deliver(data)))
    assert check.returncode == 0, check.stderr
    assert report['lessons']['dropped'] == [{'target': 'a hook', 'change': 'Noise lesson.',
                                             'reason': 'Advisory noise only'}]
    assert report['asks'] == []
    assert [r['change'] for r in report['lessons']['applied']] == ['Add the dictated rule']
    assert handoff['resume']['open_loops'] == []


@pytest.mark.parametrize('kind', ['user-rules', 'imported', 'composed'])
def test_always_loaded_target_is_applied_and_raises_a_text_ask(tmp_path, tool, kind):
    checkout, _, _ = clone_pair(tmp_path)
    target = checkout / 'rules.md'
    routing = None
    home = tmp_path / ('claude' if tool == 'claude' else 'codex')
    home.mkdir(exist_ok=True)
    rules = home / ('CLAUDE.md' if tool == 'claude' else 'AGENTS.md')
    if kind == 'user-rules':
        rules.symlink_to(target)
    elif kind == 'imported':
        rules.write_text(f'@{target}\n')
    else:
        routing = (f'Produced surfaces:\n  {target}:\n    - path: {tmp_path}/made/CLAUDE.md\n'
                   '      regeneration command: "make rules"\n')
    wrap = Wrap(tmp_path, tool, routing=routing)
    wrap.plan()
    data = wrap.deliver(wrap.apply([lesson(choices=['approve', 'decline'])], [row(0, target)]))
    commit = data['lesson_outcomes'][0]['commit']
    [ask] = data['lesson_asks']
    assert ask['choices'] == []
    assert 'choices' not in data['resume']['open_loops'][0]
    filed = wrap.file(data, [{'index': 0, 'rule': 'R3', 'status': 'filed', 'destination': 'ask receipt 7'}])
    report, check, handoff = wrap.finish(filed)
    assert check.returncode == 0, check.stderr
    assert handoff['resume']['open_loops'] == []
    [raised] = report['asks']
    for text in (str(target.resolve()), 'Run the suite first.', 'A generator reported ready', commit,
                 'already applied', 'reverting that commit', "repository's normal delivery"):
        assert text in raised['text']
    assert raised['choices'] == []
    assert 'approve' not in json.dumps(report)
    assert report['saved_line'].startswith('All saved and pushed:')


def test_a_new_lesson_found_during_the_wrap_raises_its_ask(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    target = checkout / 'rules.md'
    found = lesson('Found this wrap.')
    data = wrap.apply([], [row(0, target, always_loaded=True)], session_items=[found])
    assert data['resume']['open_loops'] == [] and data['session_items'][0]['applied'] is True
    data = wrap.deliver(data)
    [ask] = data['lesson_asks']
    assert ask['choices'] == [] and 'already applied' in ask['text']
    assert ask['text'] == data['session_items'][0]['ask_text']
    filed = wrap.file(data, [{'index': 0, 'rule': 'R3', 'status': 'filed', 'destination': 'ask receipt 9'}])
    report, check, handoff = wrap.finish(filed)
    assert check.returncode == 0, check.stderr
    assert [raised['text'] for raised in report['asks']] == [ask['text']]
    assert handoff['resume']['open_loops'] == []
    assert wrap.plan()['handoff']['resume']['open_loops'] == []


def test_dictated_rule_for_an_always_loaded_target_still_raises_the_ask(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    data = wrap.deliver(wrap.apply([lesson()], [row(0, checkout / 'rules.md', recommend='skip', dictated=True,
                                                    always_loaded=True)]))
    assert len(data['lesson_asks']) == 1
    filed = wrap.file(data, [{'index': 0, 'rule': 'R3', 'status': 'filed', 'destination': 'ask receipt 8'}])
    report, check, _ = wrap.finish(filed)
    assert check.returncode == 0, check.stderr
    assert 'already applied' in report['asks'][0]['text']


def test_ask_with_nothing_bound_stays_in_the_report_and_is_not_applied_again(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    wrap = Wrap(tmp_path, tool, ask=False)
    wrap.plan()
    target = checkout / 'rules.md'
    data = wrap.deliver(wrap.apply([lesson()], [row(0, target, always_loaded=True)]))
    filed = wrap.file(data, [{'index': 0, 'rule': 'R3', 'status': 'filed', 'destination': 'ask'}])
    report, check, handoff = wrap.finish(filed)
    assert check.returncode == 0, check.stderr
    assert 'already applied' in report['asks'][0]['text']
    [carried] = handoff['resume']['open_loops']
    assert carried['applied'] is True
    again = wrap.apply([carried], [row(0, target, always_loaded=True)])
    assert target.read_text().count('Run the suite first.') == 1
    assert again['resume']['open_loops'] == [carried]


def test_rejected_push_brings_in_the_remote_and_retries(tmp_path, tool):
    checkout, _, other = clone_pair(tmp_path)
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    data = wrap.apply([lesson()], [row(0, checkout / 'rules.md')])
    move_remote(other)
    report, check, _ = wrap.finish(wrap.file(wrap.deliver(data)))
    assert check.returncode == 0, check.stderr
    [applied] = report['lessons']['applied']
    assert (applied['delivery'], applied['attempts']) == ('pushed', 2)
    assert git(remote_of(checkout), 'show', '--format=%s', '-s', applied['commit']) == 'lesson: Add the suite rule'
    assert applied['commit'] in git(remote_of(checkout), 'rev-list', 'main').split()
    assert (checkout / 'moved.md').exists()


def remote_of(checkout):
    return Path(git(checkout, 'remote', 'get-url', 'origin'))


def committed_unpushed(tmp_path, tool, checkout):
    """Apply and deliver with persist unbound, so the lesson is committed in the checkout only."""
    wrap = Wrap(tmp_path, tool, persist=False)
    wrap.plan()
    data = wrap.deliver(wrap.apply([lesson()], [row(0, checkout / 'rules.md')]))
    [outcome] = data['lesson_outcomes']
    assert outcome['delivery'] == 'committed, not pushed'
    assert outcome['commit'] == git(checkout, 'rev-parse', 'HEAD')
    bound = Wrap(tmp_path, tool)
    bound.plan()
    return bound, data, outcome['commit']


def backup_remote(tmp_path, checkout):
    """A second remote, starting level with the checkout's branch."""
    backup = tmp_path / 'backup.git'
    git(tmp_path, 'init', '-q', '--bare', '-b', 'main', str(backup))
    git(checkout, 'remote', 'add', 'backup', str(backup))
    git(checkout, 'push', '-q', 'backup', 'main')
    return backup


def test_commit_on_another_remote_is_still_pushed_to_the_selected_one(tmp_path, tool):
    checkout, remote, _ = clone_pair(tmp_path)
    backup = backup_remote(tmp_path, checkout)
    wrap, data, commit = committed_unpushed(tmp_path, tool, checkout)
    git(checkout, 'push', '-q', 'backup', 'main')
    assert git(remote, 'rev-parse', 'main') != commit
    report, check, _ = wrap.finish(wrap.file(wrap.deliver(data)))
    assert check.returncode == 0, check.stderr
    [applied] = report['lessons']['applied']
    assert (applied['delivery'], applied['attempts']) == ('pushed', 1)
    assert git(remote, 'rev-parse', 'main') == commit == git(backup, 'rev-parse', 'main')


def test_commit_on_the_fetch_remote_is_still_pushed_to_the_push_remote(tmp_path, tool):
    checkout, remote, _ = clone_pair(tmp_path)
    backup = backup_remote(tmp_path, checkout)
    git(checkout, 'config', 'branch.main.pushRemote', 'backup')
    wrap, data, commit = committed_unpushed(tmp_path, tool, checkout)
    git(checkout, 'push', '-q', 'origin', 'main')
    data = wrap.deliver(data)
    assert data['lesson_outcomes'][0]['delivery'] == 'pushed'
    assert git(backup, 'rev-parse', 'main') == commit


def test_push_rejected_twice_is_committed_not_pushed_and_not_saved(tmp_path, tool):
    checkout, _, other = clone_pair(tmp_path)
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    data = wrap.apply([lesson()], [row(0, checkout / 'rules.md')])
    move_remote(other)
    # The remote moves again at every push, so the one retry is rejected too.
    hook = checkout / '.git/hooks/pre-push'
    hook.write_text(f'#!/bin/sh\nunset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE\ncd "{other}"\n'
                    'echo $$ >> again.md && git add . && git commit -qm again && git push -q origin main\n')
    hook.chmod(hook.stat().st_mode | stat.S_IEXEC)
    report, check, _ = wrap.finish(wrap.file(wrap.deliver(data)))
    [applied] = report['lessons']['applied']
    assert (applied['delivery'], applied['attempts']) == ('committed, not pushed', 2)
    assert 'rejected' in applied['error']
    assert 'Not saved:' in report['saved_line'] and 'committed, not pushed' in report['saved_line']
    assert check.returncode == 1
    # The merge made for the retry is undone, so the branch holds only the lesson commit.
    assert git(checkout, 'rev-parse', 'HEAD') == applied['commit']
    assert not (checkout / 'moved.md').exists()


def test_retry_never_merges_into_another_checked_out_branch(tmp_path, tool):
    checkout, _, other = clone_pair(tmp_path)
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    data = wrap.apply([lesson()], [row(0, checkout / 'rules.md')])
    move_remote(other)
    git(checkout, 'switch', '-q', '-c', 'feature')
    feature = git(checkout, 'rev-parse', 'HEAD')
    [applied] = wrap.deliver(data)['lesson_outcomes']
    assert applied['delivery'] == 'committed, not pushed'
    assert 'not main' in applied['error'] and 'not brought in' in applied['error']
    assert git(checkout, 'rev-parse', 'HEAD') == feature and not (checkout / 'moved.md').exists()


def pull_request_command(tmp_path):
    """A user's command: logs its request and prints the pull request's reference."""
    log = tmp_path / 'requests.log'
    command = tmp_path / 'open-request.sh'
    command.write_text(f'#!/bin/sh\ncat >> "{log}"\necho >> "{log}"\necho https://example.invalid/pull/7\n')
    command.chmod(0o755)
    return log, f'lesson-pull-request-command: {command}\n'


def assert_pull_request_delivery(report, check, checkout, remote, log, target_line='Run the suite first.'):
    assert check.returncode == 0, check.stderr
    [applied] = report['lessons']['applied']
    assert applied['delivery'] == 'pull request'
    assert applied['pull_request'] == 'https://example.invalid/pull/7'
    branch = applied['lesson_branch']
    assert target_line in git(remote, 'show', f'{branch}:rules.md')
    assert git(remote, 'rev-parse', branch) == applied['commit']
    assert target_line not in git(remote, 'show', 'main:rules.md')
    request = json.loads(log.read_text().splitlines()[0])
    assert (request['base'], request['branch'], request['remote']) == ('main', branch, 'origin')
    assert request['title'] == 'lesson: Add the suite rule'
    assert report['saved_line'].startswith('All saved and pushed:')


def assert_checkout_untouched(checkout):
    """The checkout's branch equals its remote's, and nothing in it is changed or staged."""
    assert git(checkout, 'rev-parse', 'main') == git(remote_of(checkout), 'rev-parse', 'main')
    assert git(checkout, 'status', '--porcelain') == ''


def refuse_main(remote):
    hook = remote / 'hooks/update'
    hook.write_text('#!/bin/sh\nif [ "$1" = refs/heads/main ]; then\n'
                    'echo "Changes must be made through a pull request." >&2\nexit 1\nfi\n')
    hook.chmod(0o755)


def test_refused_direct_push_goes_to_its_own_branch_and_pull_request(tmp_path, tool):
    checkout, remote, _ = clone_pair(tmp_path)
    refuse_main(remote)
    log, routing = pull_request_command(tmp_path)
    wrap = Wrap(tmp_path, tool, routing=routing)
    wrap.plan()
    data = wrap.deliver(wrap.apply([lesson()], [row(0, checkout / 'rules.md')]))
    report, check, _ = wrap.finish(wrap.file(data))
    assert_pull_request_delivery(report, check, checkout, remote, log)


def test_pull_request_command_named_through_home_opens_the_pull_request(tmp_path, tool):
    checkout, remote, _ = clone_pair(tmp_path)
    refuse_main(remote)
    log, _ = pull_request_command(tmp_path)
    (tmp_path / 'home/bin').mkdir(parents=True)
    (tmp_path / 'open-request.sh').rename(tmp_path / 'home/bin/open-pr')
    wrap = Wrap(tmp_path, tool, routing='lesson-pull-request-command: $HOME/bin/open-pr\n')
    wrap.plan()
    data = wrap.deliver(wrap.apply([lesson()], [row(0, checkout / 'rules.md')]))
    report, check, _ = wrap.finish(wrap.file(data))
    assert_pull_request_delivery(report, check, checkout, remote, log)


def test_several_lessons_for_one_file_all_reach_the_pull_request(tmp_path, tool):
    checkout, remote, _ = clone_pair(tmp_path)
    refuse_main(remote)
    log, routing = pull_request_command(tmp_path)
    wrap = Wrap(tmp_path, tool, routing=routing)
    wrap.plan()
    target = checkout / 'rules.md'
    data = wrap.deliver(wrap.apply([lesson('One.'), lesson('Two.')], [
        row(0, target, 'First rule.\n', change='Add the first rule'),
        row(1, target, 'Second rule.\n', change='Add the second rule')]))
    report, check, _ = wrap.finish(wrap.file(data))
    assert check.returncode == 0, check.stderr
    applied = report['lessons']['applied']
    assert [(r['change'], r['delivery'], r['pull_request']) for r in applied] == [
        ('Add the first rule', 'pull request', 'https://example.invalid/pull/7'),
        ('Add the second rule', 'pull request', 'https://example.invalid/pull/7')]
    [branch] = {r['lesson_branch'] for r in applied}
    shown = git(remote, 'show', f'{branch}:rules.md')
    assert 'First rule.' in shown and 'Second rule.' in shown
    assert git(remote, 'log', '--format=%s', 'main..' + branch).splitlines() == [
        'lesson: Add the second rule', 'lesson: Add the first rule']
    assert git(remote, 'rev-parse', branch) == applied[1]['commit']
    assert git(remote, 'rev-parse', branch + '^') == applied[0]['commit']
    [request] = [json.loads(line) for line in log.read_text().splitlines() if line]
    assert request['title'] == 'lessons: 2 applied at wrap'
    assert [entry['commit'] for entry in request['lessons']] == [r['commit'] for r in applied]
    assert report['saved_line'].startswith('All saved and pushed:')


def test_a_duplicate_index_is_rejected_before_anything_is_applied(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    target = checkout / 'rules.md'
    head = git(checkout, 'rev-parse', 'HEAD')
    for rows in ([row(0, target), row(0, target)],
                 [{'index': 0, 'recommend': 'skip', 'reason': 'Noise'}, row(0, target)]):
        result = wrap.run('apply-lessons', '--handoff', wrap.save('items.json', wrap.payload([lesson()])),
                          '--lessons', wrap.save('lessons.json', rows))
        assert result.returncode == 1 and 'index 0 appears more than once' in result.stderr
    assert git(checkout, 'rev-parse', 'HEAD') == head
    assert 'Run the suite first.' not in target.read_text()


def test_rows_for_copies_of_one_lesson_apply_it_once(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    target = checkout / 'rules.md'
    head = git(checkout, 'rev-parse', 'HEAD')
    # The same lesson carried twice (as a resumed chain copies it), judged once per copy.
    copy = dict(lesson(), disposition='carried from the earlier session')
    data = wrap.apply([lesson(), copy], [row(0, target), row(1, target, 'Run the suite first, again.\n')])
    assert data['resume']['open_loops'] == []
    data = wrap.deliver(data)
    assert git(checkout, 'rev-list', '--count', f'{head}..HEAD') == '1'
    assert target.read_text().count('Run the suite first.') == 1 and 'again' not in target.read_text()
    assert [o['status'] for o in data['lesson_outcomes']] == ['applied']


def test_a_skipped_lesson_drops_its_copies_too(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    target = checkout / 'rules.md'
    copy = dict(lesson(), disposition='carried from the earlier session')
    data = wrap.apply([lesson(), copy], [{'index': 0, 'recommend': 'skip', 'reason': 'Noise'}, row(1, target)])
    assert data['resume']['open_loops'] == []
    assert 'Run the suite first.' not in target.read_text()
    assert [o['status'] for o in data['lesson_outcomes']] == ['dropped']


def test_a_later_local_merge_is_still_unpushed_after_pull_request_delivery(tmp_path, tool):
    checkout, remote, other = clone_pair(tmp_path)
    refuse_main(remote)
    log, routing = pull_request_command(tmp_path)
    wrap = Wrap(tmp_path, tool, routing=routing)
    wrap.plan()
    data = wrap.deliver(wrap.apply([lesson()], [row(0, checkout / 'rules.md')]))
    report, check, _ = wrap.finish(wrap.file(data))
    assert_pull_request_delivery(report, check, checkout, remote, log)

    # The user merges a local topic branch into main; that merge commit is not on any remote.
    git(checkout, 'switch', '-q', '-c', 'topic')
    (checkout / 'topic.md').write_text('topic\n')
    git(checkout, 'add', '.')
    git(checkout, 'commit', '-qm', 'topic work')
    git(checkout, 'switch', '-q', 'main')
    git(checkout, 'merge', '-q', '--no-ff', '--no-edit', 'topic')
    later = Wrap(tmp_path, tool, routing=routing, session='later-session')
    later.plan()
    data = later.deliver(later.apply([lesson('Later.')], [row(0, checkout / 'other.md', 'Later rule.\n')]))
    report, check, _ = later.finish(later.file(data))
    assert check.returncode == 1
    assert 'Not saved:' in report['saved_line'] and 'changes were not pushed' in report['saved_line']


def test_a_later_wrap_passes_after_pull_request_delivery(tmp_path, tool):
    checkout, remote, other = clone_pair(tmp_path)
    refuse_main(remote)
    log, routing = pull_request_command(tmp_path)
    wrap = Wrap(tmp_path, tool, routing=routing)
    wrap.plan()
    data = wrap.deliver(wrap.apply([lesson()], [row(0, checkout / 'rules.md')]))
    report, check, _ = wrap.finish(wrap.file(data))
    assert_pull_request_delivery(report, check, checkout, remote, log)
    [first] = report['lessons']['applied']
    # Nothing is committed on the checkout's branch: the lesson reached the remote only on its branch.
    assert 'local_commit' not in first
    assert_checkout_untouched(checkout)

    # A later session wraps in the same checkout before the request merges.
    later = Wrap(tmp_path, tool, routing=routing, session='later-session')
    later.plan()
    data = later.deliver(later.apply([lesson('Later.')], [row(0, checkout / 'other.md', 'Later rule.\n')]))
    report, check, _ = later.finish(later.file(data))
    assert check.returncode == 0, check.stderr
    assert report['saved_line'].startswith('All saved and pushed:')
    assert report['lessons']['applied'][0]['delivery'] == 'pull request'

    # The first request merges as a squash and its branch is deleted.
    git(other, 'fetch', '-q', 'origin')
    git(other, 'merge', '-q', '--squash', 'origin/' + first['lesson_branch'])
    git(other, 'commit', '-qm', 'squash lesson')
    hook = remote / 'hooks/update'
    hook.unlink()
    git(other, 'push', '-q', 'origin', 'main')
    git(other, 'push', '-q', 'origin', '--delete', first['lesson_branch'])
    refuse_main(remote)
    git(checkout, 'fetch', '-q', '--prune', 'origin')
    last = Wrap(tmp_path, tool, routing=routing, session='last-session')
    last.plan()
    data = last.deliver(last.apply([lesson('Last.')], [row(0, checkout / 'other.md', 'Last rule.\n')]))
    report, check, _ = last.finish(last.file(data))
    assert check.returncode == 0, check.stderr
    assert report['saved_line'].startswith('All saved and pushed:')


def test_a_failed_pull_request_command_leaves_the_checkout_untouched(tmp_path, tool):
    checkout, remote, _ = clone_pair(tmp_path)
    refuse_main(remote)
    failing = tmp_path / 'fail-request.sh'
    failing.write_text('#!/bin/sh\ncat > /dev/null\necho "could not open the request" >&2\nexit 1\n')
    failing.chmod(0o755)
    wrap = Wrap(tmp_path, tool, routing=f'lesson-pull-request-command: {failing}\n')
    wrap.plan()
    applied = wrap.apply([lesson()], [row(0, checkout / 'rules.md')])
    data = wrap.deliver(applied)
    [failed] = data['lesson_outcomes']
    assert failed['delivery'] == 'carried, not pushed' and not failed.get('commit')
    assert 'no pull request was opened' in failed['error'] and 'could not open the request' in failed['error']
    pushed = git(remote, 'rev-parse', failed['lesson_branch'])
    assert_checkout_untouched(checkout)
    report, check, _ = wrap.finish(wrap.file(data))
    assert check.returncode == 1
    assert 'carried, not pushed' in report['saved_line'] and 'could not open the request' in report['saved_line']

    # A later wrap in the checkout delivers it again and still does not report it saved.
    report, check, _ = wrap.finish(wrap.file(wrap.deliver(applied)))
    assert check.returncode == 1 and not report['saved_line'].startswith('All saved')
    assert_checkout_untouched(checkout)

    # Once the command works, a retry reuses the pushed lesson commit and opens the request.
    _, routing = pull_request_command(tmp_path)
    fixed = Wrap(tmp_path, tool, routing=routing)
    fixed.plan()
    [retried] = fixed.deliver(applied)['lesson_outcomes']
    assert retried['delivery'] == 'pull request' and retried['commit'] == pushed
    assert 'local_commit' not in retried
    assert_checkout_untouched(checkout)


def test_refused_push_with_no_pull_request_command_is_reported_not_saved(tmp_path, tool):
    checkout, remote, _ = clone_pair(tmp_path)
    hook = remote / 'hooks/update'
    hook.write_text('#!/bin/sh\necho "Changes must be made through a pull request." >&2\nexit 1\n')
    hook.chmod(0o755)
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    data = wrap.deliver(wrap.apply([lesson()], [row(0, checkout / 'rules.md')]))
    report, check, _ = wrap.finish(wrap.file(data))
    [applied] = report['lessons']['applied']
    assert applied['delivery'] == 'carried, not pushed' and 'commit' not in applied
    assert 'lesson-pull-request-command' in applied['error']
    assert 'carried, not pushed' in report['saved_line']
    assert check.returncode == 1
    assert_checkout_untouched(checkout)


@pytest.mark.parametrize('listed', [False, True])
def test_retry_merge_conflict_explains_explicit_routing(tmp_path, tool, listed):
    checkout, remote, other = clone_pair(tmp_path)
    log, command = pull_request_command(tmp_path)
    routing = command
    if listed:
        routing += f'lesson-pull-requests:\n  - {tmp_path.name}/rules\n'
    wrap = Wrap(tmp_path, tool, routing=routing)
    wrap.plan()
    data = wrap.apply([lesson()], [row(0, checkout / 'rules.md')])
    (other / 'rules.md').write_text('# Rules\n\nKeep tests green.\nA different rule.\n')
    git(other, 'add', '.')
    git(other, 'commit', '-qm', 'remote rule')
    git(other, 'push', '-q', 'origin', 'main')
    refuse_main(remote)
    pushes = tmp_path / 'pushes.log'
    hook = checkout / '.git/hooks/pre-push'
    hook.write_text(f'#!/bin/sh\ncat >> "{pushes}"\n')
    hook.chmod(0o755)
    head = git(checkout, 'rev-parse', 'HEAD')
    original = (checkout / 'rules.md').read_text()
    report, check, _ = wrap.finish(wrap.file(wrap.deliver(data)))
    [applied] = report['lessons']['applied']
    if listed:
        assert_pull_request_delivery(report, check, checkout, remote, log)
        assert 'refs/heads/main' not in pushes.read_text()
        assert git(checkout, 'rev-parse', 'HEAD') == head
        assert (checkout / 'rules.md').read_text() == original
    else:
        assert (applied['delivery'], applied['attempts']) == ('committed, not pushed', 1)
        assert 'CONFLICT' in applied['error']
        assert 'lesson-pull-requests' in applied['error']
        assert 'knowledge profile' in applied['error']
        assert 'avoids the direct push' in applied['error']
        assert check.returncode == 1
        assert 'Not saved:' in report['saved_line']
        assert not log.exists()
        assert len(pushes.read_text().splitlines()) == 1
        assert git(checkout, 'rev-parse', 'HEAD') == applied['commit']
    assert git(checkout, 'status', '--porcelain') == ''
    assert not (checkout / '.git/MERGE_HEAD').exists()
    assert not (checkout / '.git/MERGE_MSG').exists()
    assert '<<<<<<<' not in (checkout / 'rules.md').read_text()
    assert git(remote, 'rev-parse', 'main') == git(other, 'rev-parse', 'HEAD')


def test_lesson_routing_requires_a_pull_request_for_a_repository(tmp_path, tool):
    checkout, remote, _ = clone_pair(tmp_path)
    _, command = pull_request_command(tmp_path)
    routing = f'{command}lesson-pull-requests:\n  - {tmp_path.name}/rules\n'
    pushes = tmp_path / 'pushes.log'
    hook = remote / 'hooks/update'
    hook.write_text(f'#!/bin/sh\necho "$1" >> "{pushes}"\n')
    hook.chmod(0o755)
    wrap = Wrap(tmp_path, tool, routing=routing)
    wrap.plan()
    data = wrap.deliver(wrap.apply([lesson('One.'), lesson('Two.')], [
        row(0, checkout / 'rules.md'), row(1, checkout / 'other.md', 'Second rule.\n')]))
    assert [r['delivery'] for r in data['lesson_outcomes']] == ['pull request', 'pull request']
    # No push to main was attempted, and the checkout holds no lesson commit.
    assert 'refs/heads/main' not in pushes.read_text().split()
    assert_checkout_untouched(checkout)
    first, second = data['lesson_outcomes']
    assert first['lesson_branch'] == second['lesson_branch']
    assert git(remote, 'show', '--format=', '--name-only', first['commit']).split() == ['rules.md']
    assert git(remote, 'show', '--format=', '--name-only', second['commit']).split() == ['other.md']
    report, check, _ = wrap.finish(wrap.file(data))
    assert check.returncode == 0, check.stderr
    assert report['saved_line'].startswith('All saved and pushed:')


def test_persist_unbound_on_a_listed_repository_commits_nothing(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    _, command = pull_request_command(tmp_path)
    wrap = Wrap(tmp_path, tool, persist=False, routing=f'{command}lesson-pull-requests:\n  - {tmp_path.name}/rules\n')
    wrap.plan()
    report, _, _ = wrap.finish(wrap.file(wrap.deliver(wrap.apply([lesson()], [row(0, checkout / 'rules.md')]))))
    [applied] = report['lessons']['applied']
    assert applied['delivery'] == 'carried, not pushed' and 'commit' not in applied
    assert 'persist is unbound' in applied['error']
    assert 'carried, not pushed' in report['saved_line']
    assert_checkout_untouched(checkout)


def test_branch_other_than_default_is_named_in_the_report(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    git(checkout, 'remote', 'set-head', 'origin', 'main')
    git(checkout, 'switch', '-q', '-c', 'topic')
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    data = wrap.deliver(wrap.apply([lesson()], [row(0, checkout / 'rules.md')]))
    filed = wrap.file(data)
    report, check, _ = wrap.finish(filed)
    assert check.returncode == 0, check.stderr
    [applied] = report['lessons']['applied']
    assert (applied['branch'], applied['note']) == ('topic', 'Reaches main when topic does.')
    assert report['saved_line'].startswith('All saved and pushed:')

    git(checkout, 'update-ref', '-d', 'refs/remotes/origin/topic')
    report, check, _ = wrap.finish(filed)
    assert check.returncode != 0 and 'changes were not pushed' in report['saved_line']


def test_persist_unbound_keeps_the_existing_not_pushed_rule(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    wrap = Wrap(tmp_path, tool, persist=False)
    wrap.plan()
    data = wrap.deliver(wrap.apply([lesson()], [row(0, checkout / 'rules.md')]))
    report, check, _ = wrap.finish(wrap.file(data))
    assert check.returncode == 0, check.stderr
    assert report['lessons']['applied'][0]['delivery'] == 'committed, not pushed'
    assert 'Not pushed:' in report['saved_line'] and 'committed, not pushed' in report['saved_line']


@pytest.mark.parametrize('case', ['missing text', 'hook refuses', 'detached'])
def test_failed_lesson_is_reported_kept_and_the_wrap_continues(tmp_path, tool, case):
    checkout, _, _ = clone_pair(tmp_path)
    target = checkout / 'rules.md'
    before = target.read_text()
    failing = row(0, target, change='Change a line') | {'edits': [{'old': 'No such line', 'new': 'x'}]}
    if case == 'hook refuses':
        failing = row(0, target)
        hook = checkout / '.git/hooks/pre-commit'
        hook.write_text('#!/bin/sh\necho refused by hook >&2\nexit 1\n')
        hook.chmod(0o755)
    elif case == 'detached':
        failing = row(0, target)
        git(checkout, 'switch', '-q', '--detach')
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    item = lesson()
    head = git(checkout, 'rev-parse', 'HEAD')
    data = wrap.apply([item, lesson('Good lesson.')], [failing, row(1, tmp_path / 'plain.md', 'Good.\n')])
    assert data['resume']['open_loops'] == [item]
    assert target.read_text() == before and git(checkout, 'rev-parse', 'HEAD') == head
    assert (tmp_path / 'plain.md').read_text() == 'Good.\n'
    error = data['lesson_outcomes'][0]['error']
    assert error
    data = wrap.deliver(data)
    filed = wrap.file(data, [{'index': 0, 'rule': 'R4', 'status': 'failed', 'error': error}])
    report, check, handoff = wrap.finish(filed)
    assert check.returncode == 0, check.stderr
    assert report['report'] == 'incomplete'
    assert report['lessons']['failed'][0]['error'] == error
    assert handoff['resume']['open_loops'] == [item]
    assert 'stays carried' in report['saved_line']


def test_generated_copy_is_never_edited(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    source = checkout / 'rules.md'
    made = checkout / 'other.md'
    routing = f'Produced surfaces:\n  {source}:\n    - path: {made}\n      regeneration command: "make rules"\n'
    wrap = Wrap(tmp_path, tool, routing=routing)
    wrap.plan()
    data = wrap.apply([lesson()], [row(0, made)])
    wrap.deliver(data)
    [outcome] = data['lesson_outcomes']
    assert outcome['target'] == str(source.resolve())
    assert outcome['surfaces'][0]['regeneration command'] == 'make rules'
    assert 'Run the suite first.' in source.read_text() and made.read_text() == 'other\n'

    header = tmp_path / 'composed.md'
    header.write_text('<!-- hippocampus-rules: generated from ["a"]; do not hand-edit -->\nrules\n')
    data = wrap.apply([lesson('Second.')], [row(0, header)])
    assert data['lesson_outcomes'][-1]['status'] == 'failed'
    assert 'generated copy' in data['lesson_outcomes'][-1]['error']
    assert 'Run the suite' not in header.read_text()


def test_an_applied_lesson_is_settled_and_never_applied_twice(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    wrap = Wrap(tmp_path, tool)
    target = checkout / 'rules.md'
    item = lesson()
    wrap.deliver(wrap.apply([item], [row(0, target)]))
    again = wrap.apply([item], [row(0, target)])
    assert again['resume']['open_loops'] == []
    assert target.read_text().count('Run the suite first.') == 1
    assert wrap.plan()['handoff']['resume']['open_loops'] == []


def test_plan_runs_auto_apply_unattended_too(tmp_path, tool):
    wrap = Wrap(tmp_path, tool)
    result = wrap.run('plan', '--session-id', SESSION, '--unattended')
    assert json.loads(result.stdout)['auto_apply'] == {'lessons': 'apply', 'knowledge': 'apply'}


def test_lesson_routing_that_requires_proposals_wins_and_the_report_says_so(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    wrap = Wrap(tmp_path, tool, routing='lesson-policy: propose\n')
    assert wrap.plan()['auto_apply']['lessons'] == 'propose'
    target = checkout / 'rules.md'
    before = target.read_text()
    item = lesson(choices=['approve', 'decline'])
    data = wrap.apply([item], [row(0, target)])
    assert target.read_text() == before and data['resume']['open_loops'] == [item]
    filed = wrap.file(wrap.deliver(data), [{'index': 0, 'rule': 'R4', 'status': 'filed', 'destination': 'ask',
                                            'choices': item['choices']}])
    report, check, handoff = wrap.finish(filed)
    assert check.returncode == 0, check.stderr
    assert report['lessons']['reason'] == (f'lessons were carried because the knowledge profile {wrap.policy} '
                                           'sets lesson-policy: propose')
    assert report['lessons']['carried'] == [item['context']]
    assert handoff['resume']['open_loops'] == [item]


def test_setting_off_changes_nothing(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    head = git(checkout, 'rev-parse', 'HEAD')
    wrap = Wrap(tmp_path, tool, setting=False)
    plan = wrap.plan()
    assert 'auto_apply' not in plan
    refused = wrap.run('apply-lessons', '--handoff', wrap.save('i.json', wrap.payload([lesson()])),
                       '--lessons', wrap.save('l.json', [row(0, checkout / 'rules.md')]))
    assert refused.returncode == 1 and 'setting is off' in refused.stderr
    assert git(checkout, 'rev-parse', 'HEAD') == head and git(checkout, 'status', '--porcelain') == ''
    item = lesson(choices=['approve', 'decline'])
    filed = wrap.file(wrap.payload([item]), [{'index': 0, 'rule': 'R4', 'status': 'pending',
                                              'reason': 'Awaiting approval'}])
    assert 'lessons' not in filed['filing']
    report, _, handoff = wrap.finish(filed)
    assert 'lessons' not in report
    assert handoff['resume']['open_loops'] == [item]
    assert [ask['text'] for ask in report['asks']] == [item['context']]


@pytest.mark.parametrize('broken', ['setting', 'duplicate section'])
def test_a_profile_problem_refuses_auto_apply_but_the_wrap_still_plans_and_finishes(tmp_path, tool, broken):
    wrap = Wrap(tmp_path, tool)
    if broken == 'setting':
        write_policy('yes')
    else:
        write_policy(True, 'lesson-policy: apply\n\n## Lesson routing\n\nlesson-policy: propose\n')
    plan = wrap.plan()
    expected = 'auto_apply must be true or false' if broken == 'setting' else 'duplicate ## Lesson routing'
    if broken == 'setting':
        assert 'auto_apply' not in plan and expected in plan['auto_apply_refused']
    else:
        assert plan['auto_apply']['knowledge'] == 'apply'
        assert plan['auto_apply']['lessons'] == 'failed' and expected in plan['auto_apply']['reason']
    applied = wrap.run('apply-lessons', '--handoff', wrap.save('items.json', wrap.payload([lesson()])),
                       '--lessons', wrap.save('rows.json', []))
    assert applied.returncode == 1 and expected in applied.stderr  # Validation is not weakened.
    report, check, _ = wrap.finish(wrap.file(wrap.payload([])))
    assert report['report'] == 'ok' and check.returncode == 0 and expected in report['lessons']['auto_apply_refused']


def test_a_broken_routing_section_with_the_setting_off_plans_as_off(tmp_path, tool):
    wrap = Wrap(tmp_path, tool, setting=False)
    write_policy(None, 'x\n\n## Lesson routing\n\ny\n')
    assert 'auto_apply' not in wrap.plan()


@pytest.mark.parametrize('retired', ['config on', 'config off', 'routing file', 'environment'])
def test_a_retired_policy_owner_refuses_auto_apply_but_the_wrap_still_plans(tmp_path, tool, retired):
    wrap = Wrap(tmp_path, tool)
    if retired.startswith('config'):
        (tmp_path / 'config.json').write_text(json.dumps({'auto_apply_lessons': retired == 'config on'}))
    elif retired == 'routing file':
        (wrap.policy.parent / 'routing.md').write_text('lesson-policy: apply\n')
    else:
        wrap.env['HIPPOCAMPUS_ROUTING'] = str(tmp_path / 'elsewhere.md')
    owners = [tmp_path / 'config.json', wrap.policy, wrap.policy.parent / 'routing.md']
    before = [path.read_bytes() if path.exists() else None for path in owners]
    plan = wrap.plan()  # The wrap still plans every step, with the setting refused.
    assert 'auto_apply' not in plan and [step['id'] for step in plan['steps']].count('lessons') == 1
    assert 'knowledge profile' in plan['auto_apply_refused'] and 'hippocampus-set-up' in plan['auto_apply_refused']
    item = lesson()
    applied = wrap.run('apply-lessons', '--handoff', wrap.save('items.json', wrap.payload([item])),
                       '--lessons', wrap.save('rows.json', []))
    assert applied.returncode == 1 and 'hippocampus-set-up' in applied.stderr and 'Traceback' not in applied.stderr
    knowledge = wrap.run('apply-knowledge', '--handoff', wrap.save('k.json', wrap.payload([])),
                         '--knowledge', wrap.save('rows-k.json', []))
    assert knowledge.returncode == 1 and 'hippocampus-set-up' in knowledge.stderr  # Same refusal as the plan.
    report, check, _ = wrap.finish(wrap.file(wrap.payload([])))  # Run as the plan said, the wrap finishes.
    assert report['report'] == 'ok' and check.returncode == 0, (report, check.stderr)
    assert 'hippocampus-set-up' in report['lessons']['auto_apply_refused']
    assert [path.read_bytes() if path.exists() else None for path in owners] == before  # No silent migration.


def load_lessons_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location('lessons', ROOT / 'scripts/lib/lessons.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_repository_instruction_file_is_always_loaded_and_raises_its_ask(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    target = checkout / ('CLAUDE.md' if tool == 'claude' else 'AGENTS.md')
    target.write_text('# Instructions\n')
    git(checkout, 'add', '.')
    git(checkout, 'commit', '-qm', 'instructions')
    git(checkout, 'push', '-q')
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    data = wrap.deliver(wrap.apply([lesson()], [row(0, target)]))
    [ask] = data['lesson_asks']
    assert 'already applied' in ask['text'] and ask['choices'] == []


def test_a_malformed_edit_is_rejected_before_anything_is_applied(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    head = git(checkout, 'rev-parse', 'HEAD')
    bad = row(0, checkout / 'rules.md')
    bad['edits'] = [{'old': 5, 'new': 'x'}]
    result = wrap.run('apply-lessons', '--handoff', wrap.save('i.json', wrap.payload([lesson()])),
                      '--lessons', wrap.save('l.json', [bad]))
    assert result.returncode == 1 and 'requires target, change, evidence and edits' in result.stderr
    assert 'Traceback' not in result.stderr and git(checkout, 'rev-parse', 'HEAD') == head


def test_a_malformed_lesson_routing_is_an_error_not_a_traceback(tmp_path, tool):
    wrap = Wrap(tmp_path, tool, routing='lesson-pull-request-command: "unterminated\n')
    plan = wrap.plan()  # Knowledge still applies; lesson operations retain their strict gate.
    assert plan['auto_apply']['knowledge'] == 'apply' and plan['auto_apply']['lessons'] == 'failed'
    assert 'invalid quoted string' in plan['auto_apply']['reason']
    delivered = wrap.run('deliver-lessons', '--handoff', wrap.save('h.json', wrap.payload([])))
    assert delivered.returncode == 1 and 'Traceback' not in delivered.stderr
    assert 'invalid quoted string' in delivered.stderr
    handoff = wrap.save('h.json', wrap.payload([lesson()]))
    rows = wrap.save('rows.json', [])
    # This lesson-only fixture has no knowledge root; capture reaches its own validation.
    refused = wrap.run('apply-knowledge', '--handoff', handoff, '--knowledge', rows)
    assert refused.returncode == 1 and 'knowledge_root' in refused.stderr
    assert 'invalid quoted string' not in refused.stderr and 'Traceback' not in refused.stderr
    commands = [('apply-lessons', '--handoff', handoff, '--lessons', rows)]
    # The over-limit record ships with its own ticket; once this module offers it, it is held
    # to the same rule.
    if 'record-over-limit' in wrap.run('--help').stdout:
        commands.append(('record-over-limit', '--handoff', handoff, '--measure', rows, '--duplicates', rows))
    for command in commands:
        result = wrap.run(*command)
        assert result.returncode == 1 and 'Traceback' not in result.stderr, (command[0], result.stderr)
        assert 'invalid quoted string' in result.stderr, (command[0], result.stderr)
    report, _, _ = wrap.finish(wrap.payload([]))  # Reported as the plan reported it, not a failed wrap.
    assert report['report'] == 'ok' and 'invalid quoted string' in report['lessons']['auto_apply_refused']


def test_routing_keys_allow_comments_and_ignore_fenced_examples(tmp_path, tool):
    routing = ('### Routing\n\n```\nlesson-policy: propose\n```\n\n'
               'lesson-policy: apply  # applied at wrap\n'
               'lesson-pull-requests:\n  - Owner/One  # protected\n  - "owner/two"  # quoted, with a comment\n\n'
               '- Produced surfaces are listed below, not a repository\n'
               'Other prose: not a key\n  - owner/not-listed\n')
    wrap = Wrap(tmp_path, tool, routing=routing)
    assert wrap.plan()['auto_apply']['lessons'] == 'apply'
    rules = load_lessons_module().routing_rules()
    assert rules['pull_requests'] == ['owner/one', 'owner/two'] and rules['propose'] is False


def test_lesson_branches_are_valid_and_distinct_per_session():
    lessons = load_lessons_module()
    first = lessons._lesson_branch('codex-session-0001-aaaa')
    second = lessons._lesson_branch('codex-session-0001-bbbb')
    assert first != second
    # Two ids that read the same once unsafe characters are replaced still get their own branch.
    assert lessons._lesson_branch('a.b') != lessons._lesson_branch('a-b')
    assert lessons._lesson_branch('x' * 200).startswith('lesson/' + 'x' * 40 + '-')
    for name in (first, second, lessons._lesson_branch('a..b.lock'), lessons._lesson_branch('.x/y'),
                 lessons._lesson_branch('a.b'), lessons._lesson_branch('a-b'), lessons._lesson_branch('x' * 200)):
        assert subprocess.run(['git', 'check-ref-format', f'refs/heads/{name}']).returncode == 0, name


def test_a_failed_lesson_on_the_lesson_branch_leaves_nothing_for_the_next(tmp_path, tool):
    checkout, remote, _ = clone_pair(tmp_path)
    refuse_main(remote)
    log, routing = pull_request_command(tmp_path)
    wrap = Wrap(tmp_path, tool, routing=routing)
    wrap.plan()
    data = wrap.apply([lesson(), lesson('Second.')], [row(0, checkout / 'rules.md'),
                                                       row(1, checkout / 'other.md', 'Second rule.\n')])
    assert all(row['status'] == 'applied' for row in data['lesson_outcomes'])
    # From here a hook refuses any commit holding rules.md: the first lesson's commit on the
    # lesson branch fails after its file is staged.
    hook = checkout / '.git/hooks/pre-commit'
    hook.write_text('#!/bin/sh\nif git diff --cached --name-only | grep -qx rules.md; then\n'
                    '  echo "rules.md is frozen" >&2\n  exit 1\nfi\n')
    hook.chmod(0o755)
    outcomes = wrap.deliver(data)['lesson_outcomes']
    failed = next(row for row in outcomes if row['target'].endswith('rules.md'))
    second = next(row for row in outcomes if row['target'].endswith('other.md'))
    assert failed['delivery'] == 'carried, not pushed' and second['delivery'] == 'pull request'
    assert_checkout_untouched(checkout)
    names = git(remote, 'show', '--format=', '--name-only', second['commit']).split()
    assert names == ['other.md']


def test_a_target_through_a_symlinked_path_still_reaches_its_pull_request(tmp_path, tool):
    real = tmp_path / 'real'
    real.mkdir()
    checkout, remote, _ = clone_pair(real)
    link = tmp_path / 'link'
    link.symlink_to(real)
    refuse_main(remote)
    log, routing = pull_request_command(tmp_path)
    wrap = Wrap(tmp_path, tool, routing=routing)
    wrap.plan()
    data = wrap.apply([lesson()], [row(0, link / 'rules' / 'rules.md')])
    [applied] = wrap.deliver(data)['lesson_outcomes']
    assert applied['delivery'] == 'pull request', applied.get('error')


def test_an_applied_lesson_filed_under_another_rule_fails_alone(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    data = wrap.deliver(wrap.apply([lesson()], [row(0, checkout / 'rules.md', always_loaded=True)]))
    other = {'type': 'progress', 'session_id': SESSION, 'produced_at': '2026-11-05T12:00:00Z',
             'disposition': 'drop', 'context': 'Done already.'}
    data['resume']['open_loops'].append(other)
    filed = wrap.run('file', '--handoff', wrap.save('d.json', data), '--filing', wrap.save('f.json', [
        {'index': 0, 'rule': 'R4', 'status': 'filed', 'destination': 'lessons'},
        {'index': 1, 'rule': 'R1', 'status': 'dropped', 'reason': 'Information only', 'information_only': True}]))
    output = json.loads(filed.stdout)
    rows = output['filing']['items']
    assert rows[0]['status'] == 'failed' and 'files under R3' in rows[0]['error']
    assert rows[1]['status'] == 'dropped'
    assert [item['context'] for item in output['resume']['open_loops']] == [data['resume']['open_loops'][0]['context']]


@pytest.mark.parametrize('ignored', [False, True])
def test_an_untracked_target_in_a_repository_is_written_without_a_commit(tmp_path, tool, ignored):
    checkout, _, _ = clone_pair(tmp_path)
    target = checkout / 'local-rules.md'
    body = ''.join(f'Rule {number}.\n' for number in range(100))
    target.write_text(body)
    if ignored:
        (checkout / '.git/info/exclude').write_text('local-rules.md\n')
    head = git(checkout, 'rev-parse', 'HEAD')
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    data = wrap.apply([lesson()], [row(0, target)])
    [outcome] = data['lesson_outcomes']
    assert outcome['status'] == 'applied' and outcome['commit'] is None
    assert outcome['delivery'] == ('ignored by its repository' if ignored else 'not tracked by its repository')
    assert target.read_text() == body + 'Run the suite first.\n'
    assert git(checkout, 'rev-parse', 'HEAD') == head
    assert git(checkout, 'diff', '--cached', '--name-only') == ''


@pytest.mark.parametrize('ignored', [False, True])
def test_a_lesson_creating_a_new_file_in_a_repository_is_committed_unless_ignored(tmp_path, tool, ignored):
    checkout, remote, _ = clone_pair(tmp_path)
    target = checkout / 'new-rules.md'
    if ignored:
        (checkout / '.git/info/exclude').write_text('new-rules.md\n')
    head = git(checkout, 'rev-parse', 'HEAD')
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    data = wrap.apply([lesson()], [row(0, target)])
    [outcome] = data['lesson_outcomes']
    assert outcome['status'] == 'applied'
    if ignored:
        assert target.read_text() == 'Run the suite first.\n'
        assert outcome['commit'] is None and outcome['delivery'] == 'ignored by its repository'
        assert git(checkout, 'rev-parse', 'HEAD') == head
        return
    [delivered] = wrap.deliver(data)['lesson_outcomes']
    assert delivered['delivery'] == 'pushed', delivered.get('error')
    assert target.read_text() == 'Run the suite first.\n'
    assert delivered['commit'] == git(checkout, 'rev-parse', 'HEAD') != head
    assert git(checkout, 'show', '--format=', '--name-only', 'HEAD').split() == ['new-rules.md']
    assert git(checkout, 'status', '--porcelain=v1') == ''
    assert git(remote, 'show', '--format=', '--name-only', delivered['commit']).split() == ['new-rules.md']


def routing_rules_for(tmp_path, text):
    write_policy(routing=text)
    return load_lessons_module().routing_rules()


@pytest.mark.parametrize('entries', ['\t- Owner/One\n\t- owner/two\n', '- Owner/One\n- owner/two\n',
                                     '  - Owner/One\n\t- owner/two\n'])
def test_pull_request_entries_parse_however_they_are_indented(tmp_path, entries):
    rules = routing_rules_for(tmp_path, f'lesson-pull-requests:\n{entries}lesson-policy: apply\n')
    assert rules['pull_requests'] == ['owner/one', 'owner/two'] and rules['propose'] is False


@pytest.mark.parametrize('entry', ['\t-owner/one', '-owner/one', '\t- "unterminated', '  - "owner/one" trailing'])
def test_an_unreadable_pull_request_entry_is_an_error_not_a_skip(tmp_path, tool, entry):
    wrap = Wrap(tmp_path, tool, routing=f'lesson-pull-requests:\n{entry}\n')
    refused = wrap.plan()['auto_apply']['reason']
    assert 'lesson-pull-requests' in refused or 'invalid quoted string' in refused
    delivered = wrap.run('deliver-lessons', '--handoff', wrap.save('h.json', wrap.payload([])))
    assert delivered.returncode == 1 and 'Traceback' not in delivered.stderr
    assert 'lesson-pull-requests' in delivered.stderr or 'invalid quoted string' in delivered.stderr


def test_a_comment_after_a_quoted_routing_value_is_stripped(tmp_path):
    rules = routing_rules_for(tmp_path, 'lesson-pull-request-command: "gh pr create --fill"  # opens it\n'
                                        "lesson-pull-requests:\n  - 'Owner/One' # main\n")
    assert rules['command'] == 'gh pr create --fill' and rules['pull_requests'] == ['owner/one']


@pytest.mark.parametrize('text', ['lesson-pull-requests:\n  - owner/one\n\n- A prose bullet after the list\n',
                                  'lesson-pull-requests:\n  - owner/one\n  a prose line ends the list\n  - owner/two\n',
                                  'lesson-pull-requests:\n  - owner/one\n  # a comment ends the list\n  - owner/two\n'])
def test_the_pull_request_list_ends_at_a_blank_line_or_a_non_entry(tmp_path, text):
    assert routing_rules_for(tmp_path, text)['pull_requests'] == ['owner/one']


def test_one_bad_target_fails_only_its_row_in_a_continued_pull_request_group(tmp_path, tool):
    checkout, remote, _ = clone_pair(tmp_path)
    refuse_main(remote)
    log, routing = pull_request_command(tmp_path)
    wrap = Wrap(tmp_path, tool, routing=routing)
    wrap.plan()
    data = wrap.deliver(wrap.apply([lesson('One.'), lesson('Two.')], [
        row(0, checkout / 'rules.md'), row(1, checkout / 'other.md', 'Second rule.\n', change='Add the second rule')]))
    first, second = data['lesson_outcomes']
    assert first['delivery'] == second['delivery'] == 'pull request'
    # The same lessons come back for the session's existing branch, and one target has moved outside.
    lessons = load_lessons_module()
    good = {**first, 'commit': None, 'lesson_commit': first['commit']}
    bad = {**second, 'commit': None, 'lesson_commit': second['commit'], 'target': str(tmp_path / 'outside.md')}
    updates = lessons._pull_requests(Path(checkout), 'origin', SESSION, [good, bad], str(tmp_path / 'open-request.sh'))
    assert updates[0]['delivery'] == 'pull request' and updates[0]['commit'] == first['commit']
    assert updates[1]['delivery'] == 'carried, not pushed' and 'is not inside' in updates[1]['error']
    request = json.loads(log.read_text().strip().splitlines()[-1])
    assert [entry['path'] for entry in request['lessons']] == ['rules.md']


@pytest.mark.parametrize('target', ['missing', 'present'])
def test_the_routing_variable_refusal_names_the_unset_step(tmp_path, tool, target):
    wrap = Wrap(tmp_path, tool)
    exported = tmp_path / 'elsewhere.md'
    if target == 'present':
        exported.write_text('lesson-policy: apply\n')
    wrap.env['HIPPOCAMPUS_ROUTING'] = str(exported)
    refused = wrap.plan()['auto_apply_refused']
    assert 'unset HIPPOCAMPUS_ROUTING' in refused and 'hippocampus-set-up' in refused
    assert ('does not exist' in refused) == (target == 'missing')
    applied = wrap.run('apply-lessons', '--handoff', wrap.save('items.json', wrap.payload([lesson()])),
                       '--lessons', wrap.save('rows.json', []))
    assert applied.returncode == 1 and 'unset HIPPOCAMPUS_ROUTING' in applied.stderr
    assert exported.exists() == (target == 'present')


PROPOSAL = ('New skill release-check: the four-step release check (bump the version, regenerate the '
            'metadata, run the quick checks, tag) was done by hand twice. Nearest skill: release-signing, '
            'which signs checksums and runs none of these steps.')
CHOICES = ['create the skill', 'edit release-signing instead', 'decline']


def test_new_skill_lesson_is_asked_and_never_written_even_with_auto_apply_on(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    head = git(checkout, 'rev-parse', 'HEAD')
    skill = checkout / 'skills/release-check/SKILL.md'
    new = {'index': 0, 'recommend': 'apply', 'new_skill': True, 'choices': CHOICES, 'target': str(skill),
           'evidence': 'The release check was run by hand twice this session.'}
    data = wrap.apply([], [new], session_items=[lesson(PROPOSAL)])
    [outcome] = data['lesson_outcomes']
    assert outcome['status'] == 'asked' and outcome.get('commit') is None
    [carried] = data['session_items']
    assert carried['context'] == PROPOSAL and carried['new_skill'] is True and carried['choices'] == CHOICES
    [ask] = data['new_skill_asks']
    assert ask['text'] == PROPOSAL and ask['choices'] == CHOICES
    assert not skill.exists() and git(checkout, 'rev-parse', 'HEAD') == head
    assert git(checkout, 'status', '--porcelain') == ''
    again = wrap.apply([data['session_items'][0]], [{**new, 'choices': CHOICES}])
    assert again['resume']['open_loops'][0]['choices'] == CHOICES and not skill.exists()
    assert git(checkout, 'rev-parse', 'HEAD') == head


def test_new_skill_lesson_without_choices_is_refused(tmp_path, tool):
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    result = wrap.run('apply-lessons', '--handoff', wrap.save('items.json', wrap.payload([lesson(PROPOSAL)])),
                      '--lessons', wrap.save('lessons.json', [{'index': 0, 'recommend': 'apply', 'new_skill': True}]))
    assert result.returncode == 1 and "requires the user's choices" in result.stderr


def asked_once(wrap):
    """A new-skill lesson asked in an earlier call, as the carried item the next call reads."""
    new = {'index': 0, 'recommend': 'apply', 'new_skill': True, 'choices': CHOICES}
    data = wrap.apply([lesson(PROPOSAL)], [new])
    assert data['lesson_outcomes'][0]['status'] == 'asked'
    return data['resume']['open_loops'][0]


def test_carried_new_skill_lesson_without_a_row_or_choices_does_not_fail_the_call(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    unanswered = lesson(PROPOSAL, new_skill=True)
    data = wrap.apply([lesson(), unanswered], [row(0, checkout / 'rules.md')])
    assert [outcome['status'] for outcome in data['lesson_outcomes']] == ['applied']
    assert data['new_skill_asks'] == [] and data['resume']['open_loops'] == [unanswered]


def test_skip_after_a_new_skill_ask_drops_it_with_its_reason(tmp_path, tool):
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    asked_once(wrap)
    data = wrap.apply([lesson(PROPOSAL)], [{'index': 0, 'recommend': 'skip', 'reason': 'The user declined'}])
    assert data['resume']['open_loops'] == [] and data['new_skill_asks'] == []
    assert data['lesson_outcomes'][-1]['status'] == 'dropped'
    assert data['lesson_outcomes'][-1]['reason'] == 'The user declined'


def test_approved_on_the_item_with_a_raised_ask_but_no_recorded_answer_is_not_handed_off(tmp_path, tool):
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    approved = {**asked_once(wrap), 'approved': True}
    data = wrap.apply([approved], [{'index': 0, 'recommend': 'apply', 'new_skill': True, 'choices': CHOICES}])
    assert data['skill_creator_handoffs'] == [] and lessons_ledger(tmp_path) == []
    [kept] = data['resume']['open_loops']
    assert kept['context'] == PROPOSAL and kept['choices'] == CHOICES and 'approved' not in kept


def test_an_approved_item_without_choices_and_no_recorded_yes_is_asked_from_the_recorded_choices(tmp_path, tool):
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    asked = asked_once(wrap)
    approved = {**{key: value for key, value in asked.items() if key != 'choices'}, 'approved': True}
    data = wrap.apply([approved], [{'index': 0, 'recommend': 'apply'}])
    assert data['skill_creator_handoffs'] == [] and lessons_ledger(tmp_path) == []
    [kept] = data['resume']['open_loops']
    assert kept['choices'] == CHOICES and 'approved' not in kept


def test_dictated_skip_drops_a_new_skill_lesson(tmp_path, tool):
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    data = wrap.apply([lesson(PROPOSAL, new_skill=True)],
                      [{'index': 0, 'recommend': 'skip', 'dictated': True, 'new_skill': True,
                        'reason': 'The user said to drop it'}])
    assert data['resume']['open_loops'] == [] and data['new_skill_asks'] == []
    assert data['lesson_outcomes'][0]['status'] == 'dropped'


def test_answer_create_the_skill_approves_it_and_hands_the_proposal_to_the_skill_creator(tmp_path, tool):
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    asked = asked_once(wrap)
    data = wrap.apply([asked], [{'index': 0, 'recommend': 'apply', 'answer': 'create the skill'}])
    [kept] = data['resume']['open_loops']
    assert kept['approved'] is True and kept['context'] == PROPOSAL
    assert data['skill_creator_handoffs'] == [kept] and data['new_skill_asks'] == []


def test_a_handed_off_lesson_is_reported_waiting_at_the_next_wrap_and_not_handed_again(tmp_path, tool):
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    data = wrap.apply([asked_once(wrap)], [{'index': 0, 'recommend': 'apply', 'answer': 'create the skill'}])
    [kept] = data['resume']['open_loops']
    successor = Wrap(tmp_path, tool, session='successor-session')
    successor.plan()
    later = successor.apply([kept], [{'index': 0, 'recommend': 'apply'}])
    assert later['new_skill_asks'] == [] and later['skill_creator_handoffs'] == []
    assert later['skill_creator_waiting'] == [{'proposal': kept, 'kept_in': 'resume.open_loops'}]
    assert later['resume']['open_loops'] == [kept]


def test_a_repeated_create_the_skill_answer_leaves_a_handed_off_lesson_waiting(tmp_path, tool):
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    answer = [{'index': 0, 'recommend': 'apply', 'answer': 'create the skill'}]
    [kept] = wrap.apply([asked_once(wrap)], answer)['resume']['open_loops']
    again = wrap.apply([kept], answer)
    assert again['skill_creator_handoffs'] == []
    assert again['skill_creator_waiting'] == [{'proposal': kept, 'kept_in': 'resume.open_loops'}]


def test_a_hand_off_with_no_recorded_answer_is_never_handed_again_by_an_answer(tmp_path, tool):
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    asked_once(wrap)
    # A hand-off the ledger records with no answer: the user's yes was handed over already.
    identity = [SESSION, lesson()['produced_at'], 'lesson', PROPOSAL]
    with (tmp_path / 'ledger' / f'session-touched-paths.{SESSION}.jsonl').open('a') as handle:
        handle.write(json.dumps({'kind': 'lesson_outcome', 'outcome': {
            'identity': identity, 'status': 'asked', 'new_skill': True, 'choices': CHOICES, 'approved': True,
            'creator_handed_off': True}}) + '\n')
    kept = {**lesson(PROPOSAL), 'new_skill': True, 'approved': True}
    answer = [{'index': 0, 'recommend': 'apply', 'answer': 'create the skill'}]
    for _ in range(2):
        again = wrap.apply([kept], answer)
        assert again['skill_creator_handoffs'] == []
        assert again['skill_creator_waiting'] == [{'proposal': kept, 'kept_in': 'resume.open_loops'}]


def test_a_waiting_lesson_is_reported_by_apply_lessons_but_never_filed_or_written(tmp_path, tool):
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    [kept] = wrap.apply([asked_once(wrap)], [{'index': 0, 'recommend': 'apply', 'answer': 'create the skill'}]
                        )['resume']['open_loops']
    data = wrap.apply([kept], [{'index': 0, 'recommend': 'apply'}])
    assert data['skill_creator_waiting'] == [{'proposal': kept, 'kept_in': 'resume.open_loops'}]
    filed = wrap.file(data, [{'index': 0, 'rule': 'R4', 'status': 'pending',
                              'reason': 'Handed to the skill creator, waiting for the skill'}])
    assert 'skill_creator_waiting' not in filed
    _, _, handoff = wrap.finish(filed)
    assert 'skill_creator_waiting' not in handoff and handoff['resume']['open_loops'] == [kept]


def test_one_call_hands_an_approved_lesson_to_the_skill_creator_once(tmp_path, tool):
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    asked = asked_once(wrap)
    answer = {'recommend': 'apply', 'answer': 'create the skill'}
    data = wrap.apply([asked], [{**answer, 'index': 0}, {**answer, 'index': 1}], session_items=[asked])
    [kept] = data['resume']['open_loops']
    assert data['skill_creator_handoffs'] == [kept]


def test_a_skip_reporting_the_skill_written_settles_an_approved_lesson(tmp_path, tool):
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    data = wrap.apply([asked_once(wrap)], [{'index': 0, 'recommend': 'apply', 'answer': 'create the skill'}])
    done = wrap.apply(data['resume']['open_loops'],
                      [{'index': 0, 'recommend': 'skip', 'reason': 'The skill creator wrote release-check'}])
    assert done['resume']['open_loops'] == [] and done['skill_creator_handoffs'] == []
    assert done['lesson_outcomes'][-1]['status'] == 'dropped'


def test_an_answered_ask_is_carried_without_choices_so_no_report_lists_it_again(tmp_path, tool):
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    data = wrap.apply([asked_once(wrap)], [{'index': 0, 'recommend': 'apply', 'answer': 'create the skill'}])
    [kept] = data['resume']['open_loops']
    assert 'choices' not in kept and kept['approved'] is True


def test_answer_decline_drops_the_lesson_with_that_reason(tmp_path, tool):
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    data = wrap.apply([asked_once(wrap)], [{'index': 0, 'recommend': 'skip', 'answer': 'decline'}])
    assert data['resume']['open_loops'] == [] and data['skill_creator_handoffs'] == []
    assert data['lesson_outcomes'][-1]['status'] == 'dropped'
    assert 'decline' in data['lesson_outcomes'][-1]['reason']


def refused(wrap, items, rows):
    return wrap.run('apply-lessons', '--handoff', wrap.save('items.json', wrap.payload(items)),
                    '--lessons', wrap.save('lessons.json', rows))


def test_an_answer_that_is_not_one_of_the_choices_is_refused(tmp_path, tool):
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    result = refused(wrap, [asked_once(wrap)], [{'index': 0, 'recommend': 'apply', 'answer': 'yes'}])
    assert result.returncode == 1 and 'one of the ask' in result.stderr


def test_an_answer_with_no_raised_ask_approves_nothing(tmp_path, tool):
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    result = refused(wrap, [lesson(PROPOSAL)], [{'index': 0, 'recommend': 'apply', 'new_skill': True,
                                                 'choices': CHOICES, 'answer': 'create the skill'}])
    assert result.returncode == 1 and 'ask raised first' in result.stderr
    assert lessons_ledger(tmp_path) == []


@pytest.mark.parametrize('recommend,answer', [('skip', 'create the skill'), ('apply', 'decline')])
def test_a_recommendation_that_contradicts_the_answer_is_refused(tmp_path, tool, recommend, answer):
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    asked = asked_once(wrap)
    result = refused(wrap, [asked], [{'index': 0, 'recommend': recommend, 'answer': answer, 'reason': 'Duplicate'}])
    assert result.returncode == 1 and 'contradicts the answer' in result.stderr


def test_an_answer_in_another_session_reads_the_choices_its_ask_recorded(tmp_path, tool):
    first = Wrap(tmp_path, tool)
    first.plan()
    asked_once(first)
    successor = Wrap(tmp_path, tool, session='successor-session')
    successor.plan()
    data = successor.apply([lesson(PROPOSAL, new_skill=True)], [{'index': 0, 'recommend': 'apply',
                                                                 'answer': 'create the skill'}])
    assert [item['context'] for item in data['skill_creator_handoffs']] == [PROPOSAL]


def lessons_ledger(tmp_path):
    return [json.loads(line)['outcome'] for path in sorted((tmp_path / 'ledger').glob('*.jsonl'))
            for line in path.read_text().splitlines() if json.loads(line).get('kind') == 'lesson_outcome'
            and json.loads(line)['outcome'].get('approved')]


def test_unanswered_new_skill_lesson_whose_ask_was_delivered_is_unchanged_and_not_asked_again(tmp_path, tool):
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    new = {'index': 0, 'recommend': 'apply', 'new_skill': True, 'choices': CHOICES}
    data = wrap.apply([lesson(PROPOSAL)], [new])
    [ask] = data['new_skill_asks']
    filed = wrap.file(data, [{'index': 0, 'rule': 'R4', 'status': 'filed', 'destination': 'ask', 'choices': CHOICES}])
    [carried] = filed['resume']['open_loops']
    again = wrap.apply([carried], [new])
    assert again['new_skill_asks'] == [] and again['skill_creator_handoffs'] == []
    assert again['resume']['open_loops'] == [carried]
