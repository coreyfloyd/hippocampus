"""The unattended slim: the helper's command line against rule files recorded from real ones."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from test_auto_apply_lessons import write_policy
from test_over_limit_records import Session, git

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / 'scripts/lib/slim.py'
HARNESS = ROOT / 'skills/slim-harness/scripts/harness.py'
RULES = (ROOT / 'tests/fixtures/slim-harness/rules.md').read_text().splitlines(keepends=True)
SKILL = (ROOT / 'tests/fixtures/slim-harness/SKILL.md').read_text()
REPOSITORY = 'acme/rules'
ADDRESS = 'https://example.invalid/acme/rules.git'
# Real rules from the fixture, each once in it: the slims below cut these exact lines.
START = next(number for number, line in enumerate(RULES) if line.startswith('- **Questions are not authorization.**'))
CUT = ''.join(RULES[START:START + 2])
HEADING = '## Push back on contradictions (IMPORTANT)\n'


def text(lines):
    return ''.join(RULES[:lines])


class Remote:
    """A hosted repository: a bare remote behind a hosted address, and the user's checkout of it."""

    def __init__(self, tmp_path, name='rules', slug=REPOSITORY, address=ADDRESS):
        self.tmp, self.slug, self.address = tmp_path, slug, address
        self.bare = tmp_path / f'{name}.git'
        git(tmp_path, 'init', '-q', '--bare', '-b', 'main', str(self.bare))
        self.checkout = tmp_path / name
        self.checkout.mkdir()
        git(self.checkout, 'init', '-q', '-b', 'main')
        git(self.checkout, 'config', 'user.name', 'Example')
        git(self.checkout, 'config', 'user.email', 'example@example.invalid')
        git(self.checkout, 'remote', 'add', 'origin', address)

    def publish(self, files):
        """Commit files to the checkout and the hosted default branch."""
        for path, content in files.items():
            target = self.checkout / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)
        git(self.checkout, 'add', '-A')
        git(self.checkout, 'commit', '-q', '-m', 'Publish rules')
        git(self.checkout, 'push', '-q', str(self.bare), 'main')

    def show(self, branch, path):
        return git(self.bare, 'show', f'{branch}:{path}')

    def branches(self):
        return git(self.bare, 'for-each-ref', '--format=%(refname:short)', 'refs/heads').split()

    def snapshot(self):
        files = {path: path.read_bytes() for path in self.checkout.rglob('*')
                 if path.is_file() and '.git' not in path.parts}
        return files, git(self.checkout, 'rev-parse', 'HEAD'), git(self.checkout, 'status', '--porcelain')


class Slim:
    """The slim step's environment; wraps record into its store through the real commands."""

    def __init__(self, tmp_path, tool, *remotes):
        self.tmp, self.tool, self.remotes = tmp_path, tool, remotes
        self.session = Session(tmp_path, tool, 'wrap')
        self.configure()
        gitconfig = tmp_path / 'gitconfig'
        gitconfig.write_text('[user]\n\tname = Example\n\temail = example@example.invalid\n' + ''.join(
            f'[url "file://{remote.bare}"]\n\tinsteadOf = {remote.address}\n' for remote in remotes))
        self.env = {**self.session.env, 'GIT_CONFIG_GLOBAL': str(gitconfig)}
        self.count = 0

    def configure(self):
        (self.tmp / 'config.json').write_text(json.dumps({'slim_checkouts': {
            remote.slug: str(remote.checkout) for remote in self.remotes}}))

    def wrap(self, session='wrap'):
        """A wrap's session; starting one rewrites the shared configuration, so restore it."""
        wrap = Session(self.tmp, self.tool, session)
        self.configure()
        return wrap

    def records(self, *paths, session='wrap'):
        """A wrap's over-limit records, measured from the checkout's rules files, as a records file."""
        wrap = self.wrap(session)
        wrap.record(*paths)
        return self.export(wrap)

    def export(self, wrap=None):
        self.count += 1
        path = self.tmp / f'records-{self.count}.json'
        path.write_text(json.dumps({'records': (wrap or self.session).records()}))
        return path

    def run(self, *args):
        return subprocess.run([sys.executable, str(CLI), *map(str, args)], text=True, capture_output=True,
                              env=self.env, cwd=self.tmp)

    def ok(self, *args):
        result = self.run(*args)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    def plan(self, *records):
        return self.ok('plan', *[arg for record in records for arg in ('--records', record)])

    def begin(self, run):
        return self.ok('begin', '--run', run['run_id'])

    def finish(self, run, result):
        self.count += 1
        path = self.tmp / f'result-{self.count}.json'
        path.write_text(json.dumps(result))
        return self.ok('finish', '--run', run['run_id'], '--result', path)

    def complete(self, run):
        """Finish every file with no edits and return the closed run."""
        while True:
            brief = self.begin(run)
            if brief['done']:
                return brief
            self.finish(run, {'left': 'Nothing could go without changing intent.'})


def cut_result(path=None, repository=REPOSITORY, old=CUT, **extra):
    return {'rules': [{'path': path or 'AGENTS.md', 'action': 'removed', 'text': old.strip(), 'reason': 'Default behavior.'}],
            'changes': [{'repository': repository, 'path': path or 'AGENTS.md', 'edits': [{'old': old, 'new': ''}]}],
            'left': 'The remaining rules are still needed.', **extra}


@pytest.fixture(params=['claude', 'codex'])
def tool(request):
    return request.param


@pytest.fixture
def remote(tmp_path):
    return Remote(tmp_path)


def test_a_run_analyzes_three_files_largest_overage_first(tmp_path, tool, remote):
    remote.publish({'a.md': text(230), 'b.md': text(260), 'c.md': text(290), 'd.md': text(308), 'small.md': text(100)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(*[remote.checkout / name for name in ('a.md', 'b.md', 'c.md', 'd.md', 'small.md')])
    run = slim.plan(records)
    assert run['queued'] == 5  # small.md shares rules with the others, so it is recorded with no overage.
    seen = []
    while True:
        brief = slim.begin(run)
        if brief['done']:
            break
        assert slim.begin(run)['path'] == brief['path'], 'a slim stays open until it is finished'
        seen.append(brief['path'])
        slim.finish(run, {'left': 'Nothing could go.'})
    assert seen == ['d.md', 'c.md', 'b.md']
    assert brief['analyzed'] == 3
    assert [row['path'] for row in brief['waiting']] == ['a.md', 'small.md']


def test_overage_compares_units_as_a_share_of_each_limit(tmp_path, tool, remote):
    remote.publish({'rules.md': text(290)})
    skill = remote.checkout / 'skills/x/SKILL.md'
    remote.publish({'skills/x/SKILL.md': SKILL})
    slim = Slim(tmp_path, tool, remote)
    wrap = slim.wrap()
    wrap.record(remote.checkout / 'rules.md', (skill, 'skill', 'full'))
    run = slim.plan(slim.export(wrap))
    # The skill is 10% over in body lines but 106% over in body bytes; rules.md is 45% over in lines.
    assert slim.begin(run)['path'] == 'skills/x/SKILL.md'


def test_records_of_one_file_from_several_machines_are_one_slim(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    first = slim.records(remote.checkout / 'AGENTS.md', session='first')
    second = tmp_path / 'other-machine.json'
    [row] = json.loads(first.read_text())['records']
    second.write_text(json.dumps({'records': [{**row, 'sessions': ['elsewhere'], 'last_recorded': '2999-01-01T00:00:00Z',
                                               'limits': [{**row['limits'][0], 'measured': 400}]}]}))
    run = slim.plan(first, second)
    assert run['queued'] == 1
    brief = slim.begin(run)
    assert [limit['measured'] for limit in brief['limits']] == [400]


def test_a_slim_cuts_a_branch_from_the_hosted_default_and_leaves_the_checkout_alone(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    # A lesson committed locally and an unsaved edit: neither may reach the slim's branch.
    (remote.checkout / 'AGENTS.md').write_text(text(308) + 'A lesson committed here.\n')
    git(remote.checkout, 'commit', '-q', '-am', 'lesson: A lesson')
    (remote.checkout / 'AGENTS.md').write_text(text(308) + 'A lesson committed here.\nUnsaved work.\n')
    before = remote.snapshot()
    run = slim.plan(records)
    brief = slim.begin(run)
    assert Path(brief['file']).read_text() == text(308)
    finished = slim.finish(run, cut_result())
    assert finished['status'] == 'slimmed'
    closed = slim.begin(run)
    [branch] = finished['branches']
    assert remote.snapshot() == before
    assert sorted(remote.branches()) == sorted(['main', branch['branch']])
    assert CUT.strip() not in remote.show(branch['branch'], 'AGENTS.md')
    assert 'A lesson committed here' not in remote.show(branch['branch'], 'AGENTS.md')
    assert remote.show('main', 'AGENTS.md') == text(308).rstrip('\n'), 'the package never merges'
    log = git(remote.bare, 'log', '--format=%s', f"main..{branch['branch']}").splitlines()
    assert log == ['slim: AGENTS.md']
    [ask] = closed['asks']
    assert ask['choices'] == [] and 'default' not in ask and 'deadline' not in ask
    assert not Path(brief['file']).exists(), 'the temporary clone is removed'


def test_a_duplicate_is_removed_and_a_contradiction_listed_first(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308), 'owner.md': text(60)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md', remote.checkout / 'owner.md')
    [entry] = [row for row in json.loads(records.read_text())['records'] if row['path'] == 'AGENTS.md']
    assert entry['duplicates'], 'the wrap recorded the cross-file duplicate'
    run = slim.plan(records)
    brief = slim.begin(run)
    assert brief['path'] == 'AGENTS.md' and brief['duplicates']
    slim.finish(run, {
        'contradictions': [{'rules': 'AGENTS.md says wait; owner.md says act.', 'winner': 'wait', 'reason': 'Safer.'}],
        'duplicates': [{'rule': CUT.strip(), 'owner': 'owner.md', 'reason': 'It keeps the procedure.'}],
        'rules': [{'path': 'AGENTS.md', 'action': 'removed', 'text': CUT.strip(), 'reason': 'Owned by owner.md.'}],
        'changes': [{'path': 'AGENTS.md', 'edits': [{'old': CUT, 'new': ''}]}],
        'left': 'The rest is in use.'})
    # The other file was recorded too, and shares no change, so it is slimmed next.
    assert slim.begin(run)['path'] == 'owner.md'
    slim.finish(run, {})
    [ask] = slim.begin(run)['asks']
    positions = [ask['text'].index(title) for title in (
        'Contradictions and the winner chosen:', 'Cross-file duplicates and the owner chosen:',
        'Rules removed or rewritten:', 'Sizes against each limit:', 'Branches:', 'To undo or stop it:')]
    assert positions == sorted(positions)
    assert 'Winner: wait' in ask['text'] and 'Owner: owner.md' in ask['text']
    assert f'{tool} lines: 308 before, 306 after, limit 200' in ask['text']
    assert CUT.strip() in remote.show('main', 'owner.md'), 'the owner keeps the rule'


def test_a_best_effort_result_says_what_is_left_and_why(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    run = slim.plan(slim.records(remote.checkout / 'AGENTS.md'))
    slim.begin(run)
    without = {key: value for key, value in cut_result().items() if key != 'left'}
    path = tmp_path / 'incomplete.json'
    path.write_text(json.dumps(without))
    refused = slim.run('finish', '--run', run['run_id'], '--result', path)
    assert refused.returncode == 1 and 'requires left' in refused.stderr
    assert remote.branches() == ['main'], 'a refused result changes nothing'
    assert slim.finish(run, cut_result(left='100 lines over: every remaining rule is a boundary.'))['status'] == 'slimmed'
    [ask] = slim.begin(run)['asks']
    assert 'Still over a limit: 100 lines over: every remaining rule is a boundary.' in ask['text']


def test_a_file_awaiting_its_decision_is_skipped_by_later_runs(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    run = slim.plan(records)
    slim.begin(run)
    slim.finish(run, cut_result())
    slim.begin(run)
    later = slim.plan(records)
    assert later['queued'] == 0
    assert [row['reason'] for row in later['skipped']] == ['slim branch awaiting its decision']


def rejected(slim, remote, records):
    run = slim.plan(records)
    slim.begin(run)
    [branch] = slim.finish(run, cut_result())['branches']
    slim.begin(run)
    return branch['branch']


def test_a_rejected_file_waits_until_a_session_measures_it_larger(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    branch = rejected(slim, remote, records)
    assert slim.ok('decide', '--repository', REPOSITORY, '--branch', branch, '--decision', 'rejected')['status'] == 'rejected'
    later = slim.plan(records)
    assert later['queued'] == 0
    [row] = later['skipped']
    assert row['line'].startswith('over limit, slim rejected: acme/rules AGENTS.md')
    remote.publish({'AGENTS.md': text(308) + 'A rule added after the rejection.\n'})
    assert slim.plan(slim.records(remote.checkout / 'AGENTS.md'))['queued'] == 1


def test_a_branch_deleted_without_merging_is_a_rejection(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    branch = rejected(slim, remote, records)
    git(remote.bare, 'branch', '-q', '-D', branch)
    assert [row['reason'] for row in slim.plan(records)['skipped']] == ['over limit, slim rejected']


def test_a_merged_branch_frees_the_file(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    branch = rejected(slim, remote, records)
    remote.publish({'AGENTS.md': text(308).replace(CUT, '')})  # The user's own automation merged it.
    git(remote.bare, 'branch', '-q', '-D', branch)
    later = slim.plan(records)
    assert later['skipped'] == [] and later['queued'] == 1


def test_a_later_merge_replaces_an_earlier_rejection(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    branch = rejected(slim, remote, slim.records(remote.checkout / 'AGENTS.md'))
    slim.ok('decide', '--repository', REPOSITORY, '--branch', branch, '--decision', 'rejected')
    remote.publish({'AGENTS.md': text(308) + 'A rule added after the rejection.\n'})
    records = slim.records(remote.checkout / 'AGENTS.md')
    branch = rejected(slim, remote, records)
    slim.ok('decide', '--repository', REPOSITORY, '--branch', branch, '--decision', 'merged')
    # After the merge the file is smaller than at the rejection, and still over its limit.
    remote.publish({'AGENTS.md': text(250)})
    later = slim.plan(slim.records(remote.checkout / 'AGENTS.md'))
    assert later['skipped'] == [] and later['queued'] == 1


def test_a_file_an_earlier_slim_changed_is_left_alone_and_deferred(tmp_path, tool, remote):
    remote.publish({'first.md': text(308), 'second.md': text(280), 'third.md': text(260)})
    slim = Slim(tmp_path, tool, remote)
    run = slim.plan(slim.records(*[remote.checkout / name for name in ('first.md', 'second.md', 'third.md')]))
    assert slim.begin(run)['path'] == 'first.md'
    # The first slim also reaches third.md, which is itself recorded.
    result = cut_result('first.md')
    result['changes'].append({'path': 'third.md', 'edits': [{'old': CUT, 'new': ''}]})
    [first] = slim.finish(run, result)['branches']
    brief = slim.begin(run)
    assert brief['path'] == 'second.md'
    assert {'repository': REPOSITORY, 'path': 'first.md', 'changed_by': first['branch']} in brief['frozen']
    # The second slim tries to edit a frozen file: that edit is dropped, its own stands.
    result = cut_result('second.md')
    result['changes'].append({'path': 'first.md', 'edits': [{'old': HEADING, 'new': '## Contradictions\n'}]})
    [second] = slim.finish(run, result)['branches']
    assert second['changed'] == ['second.md']
    closed = slim.begin(run)
    assert closed['analyzed'] == 2, 'a deferred file is not analyzed'
    assert [row['path'] for row in closed['deferred']] == ['third.md']
    first_ask = next(ask for ask in closed['asks'] if ask['path'] == 'first.md')
    second_ask = next(ask for ask in closed['asks'] if ask['path'] == 'second.md')
    assert 'Deferred to a later run' in second_ask['text'] and 'acme/rules first.md: already changed by' in second_ask['text']
    assert 'acme/rules third.md: already changed by' in first_ask['text']
    assert HEADING.strip() in remote.show(first['branch'], 'first.md')
    assert HEADING.strip() in remote.show(second['branch'], 'second.md')


def test_a_frozen_file_defers_every_change_grouped_with_it(tmp_path, tool, remote):
    remote.publish({'first.md': text(308), 'second.md': text(280), 'other.md': text(50)})
    slim = Slim(tmp_path, tool, remote)
    run = slim.plan(slim.records(remote.checkout / 'first.md', remote.checkout / 'second.md'))
    slim.begin(run)
    slim.finish(run, cut_result('first.md'))
    slim.begin(run)
    result = cut_result('second.md')
    result['changes'] = [
        {'path': 'second.md', 'group': 'move', 'edits': [{'old': CUT, 'new': ''}]},
        {'path': 'first.md', 'group': 'move', 'edits': [{'new': CUT}]}]
    assert slim.finish(run, result)['status'] == 'unchanged'
    assert len(remote.branches()) == 2


def test_edits_in_two_repositories_make_one_branch_each_under_one_ask(tmp_path, tool, remote):
    other = Remote(tmp_path, 'shared', 'acme/shared', 'https://example.invalid/acme/shared.git')
    remote.publish({'AGENTS.md': text(308)})
    other.publish({'core.md': text(60)})
    slim = Slim(tmp_path, tool, remote, other)
    run = slim.plan(slim.records(remote.checkout / 'AGENTS.md'))
    slim.begin(run)
    workspace = slim.ok('workspace', '--run', run['run_id'], '--repository', 'acme/shared')['workspace']
    assert (Path(workspace) / 'core.md').read_text() == text(60)
    result = cut_result()
    result['changes'].append({'repository': 'acme/shared', 'path': 'core.md', 'edits': [{'old': HEADING, 'new': '## Pushback\n'}]})
    branches = slim.finish(run, result)['branches']
    assert [row['repository'] for row in branches] == [REPOSITORY, 'acme/shared']
    assert len(other.branches()) == 2
    [ask] = slim.begin(run)['asks']
    assert 'acme/rules slim/' in ask['text'] and 'acme/shared slim/' in ask['text']


def routing(tmp_path, source, surface):
    write_policy(True, f'Produced surfaces:\n  {source}:\n    - path: {surface}\n'
                       '      regeneration command: compose --refresh\n')


def test_an_unverified_surface_produces_no_branch_and_an_ordinary_ask(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    surface = tmp_path / 'composed.md'
    routing(tmp_path, remote.checkout.resolve() / 'AGENTS.md', surface)
    run = slim.plan(records)
    assert [row['path'] for row in slim.begin(run)['surfaces']] == [str(surface)]
    assert slim.finish(run, cut_result())['status'] == 'unverified'
    closed = slim.begin(run)
    assert remote.branches() == ['main']
    [ask] = closed['asks']
    assert 'produced no branch' in ask['text'] and str(surface) in ask['text']
    assert ask['choices'] and not ask['applied']


def test_a_verified_surface_builds_the_branch_and_names_its_regeneration(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    surface = tmp_path / 'composed.md'
    routing(tmp_path, remote.checkout.resolve() / 'AGENTS.md', surface)
    run = slim.plan(records)
    slim.begin(run)
    assert slim.finish(run, cut_result(surfaces_verified=[str(surface)]))['status'] == 'slimmed'
    [ask] = slim.begin(run)['asks']
    assert 'compose --refresh' in ask['text'] and ask['choices'] == []


def test_an_undelivered_ask_returns_until_its_receipt(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    run = slim.plan(records)
    slim.begin(run)
    slim.finish(run, cut_result())
    [ask] = slim.begin(run)['asks']
    assert slim.plan(records)['undelivered_asks'] == [ask]
    slim.ok('ask-delivered', '--ask', ask['id'], '--receipt', 'delivered-1')
    assert slim.plan(records)['undelivered_asks'] == []


@pytest.mark.parametrize('receipt, kept', [
    ('null', None), ('false', None), ('0', None), ('123', None), ('', None), ('  ', None), ('""', None), ('{}', None),
    ('"123"', '123'), ('{"destination": "fixture-store", "id": 7}', {'destination': 'fixture-store', 'id': 7}),
])
def test_a_command_only_receipt_is_a_nonempty_object_or_token(tmp_path, tool, remote, receipt, kept):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    run = slim.plan(records)
    slim.begin(run)
    slim.finish(run, cut_result())
    [ask] = slim.begin(run)['asks']
    result = slim.run('ask-delivered', '--ask', ask['id'], '--receipt', receipt)
    if kept is None:
        assert result.returncode == 1 and 'nonempty JSON object or token' in result.stderr
        assert slim.plan(records)['undelivered_asks'] == [ask]
    else:
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)['receipt'] == kept
        assert slim.plan(records)['undelivered_asks'] == []


def test_a_repository_with_no_checkout_is_reported_and_waits(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    (tmp_path / 'config.json').write_text('{}')
    run = slim.plan(records)
    assert run['queued'] == 0
    assert 'slim_checkouts' in run['unreachable'][0]['reason']


def test_the_setting_off_or_a_propose_policy_refuses(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    write_policy(True, 'lesson-policy: propose\n')
    refused = slim.run('plan', '--records', records)
    assert refused.returncode == 1 and 'sets lesson-policy: propose' in refused.stderr
    write_policy(None)
    refused = slim.run('plan', '--records', records)
    assert refused.returncode == 1 and 'the auto-apply setting is off' in refused.stderr
    assert not (tmp_path / 'ledger/slim-state.json').exists()


@pytest.mark.parametrize('setting', [True, False])
def test_the_attended_review_still_refuses_to_run_unattended(tmp_path, setting):
    target = tmp_path / 'AGENTS.md'
    target.write_text(text(308))
    request = tmp_path / 'request.json'
    request.write_text(json.dumps({'path': str(target), 'before': HEADING, 'after': '## Other\n', 'mode': 'unattended'}))
    write_policy(setting)
    result = subprocess.run([sys.executable, str(HARNESS), 'edit', str(request), str(tmp_path / 'journal.json')],
                            text=True, capture_output=True)
    assert json.loads(result.stdout)['needs_user'] is True
    assert target.read_text() == text(308)


def test_the_documents_state_the_ask_and_the_levels():
    glossary = (ROOT / 'docs/glossary.md').read_text()
    assert 'An ask is text: it reports what happened and how to undo or stop it, and carries no choice that runs anything.' in glossary
    guide = (ROOT / 'docs/session-guide.md').read_text()
    for level in ('Low', 'Medium', 'High', 'Critical'):
        assert f'| {level} |' in guide
    assert 'slim-unattended' in guide and 'ships no scheduler' in guide


# Round-1 review: each test below fails against the first version of the helper.

def refused(slim, run, result):
    path = slim.tmp / 'refused.json'
    path.write_text(json.dumps(result))
    outcome = slim.run('finish', '--run', run['run_id'], '--result', path)
    assert outcome.returncode == 1 and 'Traceback' not in outcome.stderr, outcome.stderr
    return outcome.stderr


def test_a_refused_result_can_be_corrected_when_it_reached_another_repository(tmp_path, tool, remote):
    other = Remote(tmp_path, 'shared', 'acme/shared', 'https://example.invalid/acme/shared.git')
    remote.publish({'AGENTS.md': text(308)})
    other.publish({'core.md': text(60)})
    slim = Slim(tmp_path, tool, remote, other)
    run = slim.plan(slim.records(remote.checkout / 'AGENTS.md'))
    slim.begin(run)
    result = cut_result()
    result['changes'].append({'repository': 'acme/shared', 'path': 'core.md', 'edits': [{'old': HEADING, 'new': '## Pushback\n'}]})
    assert 'requires left' in refused(slim, run, {key: value for key, value in result.items() if key != 'left'})
    assert slim.finish(run, result)['status'] == 'slimmed'
    assert len(other.branches()) == 2


def test_a_run_that_stopped_early_still_raises_its_asks(tmp_path, tool, remote):
    remote.publish({'first.md': text(308), 'second.md': text(280)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'first.md', remote.checkout / 'second.md')
    run = slim.plan(records)
    slim.begin(run)
    [branch] = slim.finish(run, cut_result('first.md'))['branches']
    open_slim = slim.begin(run)  # The driver stops here, with the second file open.
    later = slim.plan(records)
    [ask] = later['undelivered_asks']
    assert ask['path'] == 'first.md' and branch['branch'] in ask['text']
    assert not Path(open_slim['file']).exists()
    assert later['queued'] == 1, 'the file left open starts over'


@pytest.mark.parametrize('path', ['.git/hooks/pre-commit', '.git/config', 'sub/.git/config', '.GIT/config'])
def test_a_change_inside_git_is_refused(tmp_path, remote, path):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, 'claude', remote)
    run = slim.plan(slim.records(remote.checkout / 'AGENTS.md'))
    brief = slim.begin(run)
    result = {'left': 'Nothing.', 'changes': [{'path': path, 'edits': [{'new': '#!/bin/sh\ntouch ran\n'}]}]}
    assert 'inside .git' in refused(slim, run, result)
    assert not (Path(brief['file']).parent / path).exists() or path.endswith('config')
    assert remote.branches() == ['main']


def test_no_hook_runs_during_a_slim(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    marker = tmp_path / 'hook-ran'
    hooks = tmp_path / 'template/hooks'
    hooks.mkdir(parents=True)
    for name in ('pre-commit', 'commit-msg', 'post-commit', 'post-checkout', 'pre-push'):
        (hooks / name).write_text(f'#!/bin/sh\necho {name} >> {marker}\n')
        (hooks / name).chmod(0o755)
    gitconfig = Path(slim.env['GIT_CONFIG_GLOBAL'])
    gitconfig.write_text(gitconfig.read_text() + f'[init]\n\ttemplateDir = {tmp_path / "template"}\n')
    run = slim.plan(records)
    slim.begin(run)
    assert slim.finish(run, cut_result())['status'] == 'slimmed'
    assert not marker.exists(), marker.read_text()


def refuse_pushes(remote):
    hook = remote.bare / 'hooks/pre-receive'
    hook.write_text('#!/bin/sh\necho refused by policy >&2\nexit 1\n')
    hook.chmod(0o755)


def test_a_file_that_keeps_failing_is_reported_and_stops_taking_a_slot(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308), 'next.md': text(230)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    refuse_pushes(remote)
    run = slim.plan(records)
    slim.begin(run)
    assert slim.finish(run, cut_result())['status'] == 'failed'
    assert slim.begin(run)['asks'] == [], 'one failure may be passing'
    run = slim.plan(records)
    slim.begin(run)
    slim.finish(run, cut_result())
    [ask] = slim.begin(run)['asks']
    assert 'refused by policy' in ask['text'] and 'no branch in 2 runs' in ask['text'] and ask['choices']
    later = slim.plan(records)
    assert later['queued'] == 0
    assert [row['reason'] for row in later['skipped']] == ['over limit, slim stalled']
    slim.ok('retry', '--repository', REPOSITORY, '--path', 'AGENTS.md')
    assert slim.plan(records)['queued'] == 1


def test_a_stalled_file_returns_when_measured_larger(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    for _ in range(2):
        run = slim.plan(records)
        slim.begin(run)
        slim.finish(run, {'left': 'Every rule is a boundary.'})
        slim.begin(run)
    assert slim.plan(records)['queued'] == 0
    remote.publish({'AGENTS.md': text(308) + 'A rule added later.\n'})
    assert slim.plan(slim.records(remote.checkout / 'AGENTS.md'))['queued'] == 1


@pytest.mark.parametrize('old', ['Text that is not in the file.\n', '## '], ids=['stale', 'ambiguous'])
def test_an_old_string_that_does_not_fit_is_a_refusal(tmp_path, remote, old):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, 'claude', remote)
    run = slim.plan(slim.records(remote.checkout / 'AGENTS.md'))
    brief = slim.begin(run)
    assert 'not once' in refused(slim, run, cut_result(old=old))
    assert slim.begin(run)['slim_id'] == brief['slim_id'] and Path(brief['file']).read_text() == text(308)
    assert slim.finish(run, cut_result())['status'] == 'slimmed'


def test_clones_are_shallow(tmp_path, remote):
    remote.publish({'AGENTS.md': text(300)})
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, 'claude', remote)
    run = slim.plan(slim.records(remote.checkout / 'AGENTS.md'))
    brief = slim.begin(run)
    assert git(Path(brief['file']).parent, 'rev-parse', '--is-shallow-repository') == 'true'
    assert slim.finish(run, cut_result())['status'] == 'slimmed'


def test_no_remote_work_happens_under_the_state_lock(tmp_path, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, 'claude', remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    log = tmp_path / 'git-calls'
    shim = tmp_path / 'shim/git'
    shim.parent.mkdir()
    real = subprocess.run(['which', 'git'], text=True, capture_output=True).stdout.strip()
    shim.write_text(f'''#!{sys.executable}
import fcntl, os, sys
if sys.argv[1:2] and sys.argv[1] in ('clone', 'ls-remote', 'push'):
    lock = open({str(tmp_path / 'ledger/slim-state.json.lock')!r}, 'a')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = 'free'
    except BlockingIOError:
        state = 'held'
    lock.close()
    open({str(log)!r}, 'a').write(state + ' ' + sys.argv[1] + '\\n')
os.execv({real!r}, ['git', *sys.argv[1:]])
''')
    shim.chmod(0o755)
    slim.env['PATH'] = f"{shim.parent}{os.pathsep}{slim.env['PATH']}"
    run = slim.plan(records)
    slim.begin(run)
    [branch] = slim.finish(run, cut_result())['branches']
    slim.begin(run)
    slim.plan(records)
    slim.ok('decide', '--repository', REPOSITORY, '--branch', branch['branch'], '--decision', 'rejected')
    calls = log.read_text().splitlines()
    assert {'free clone', 'free push', 'free ls-remote'} <= set(calls)
    assert not [call for call in calls if call.startswith('held')], calls


def test_a_gone_branch_is_rejected_when_only_other_commits_moved_its_file(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    branch = rejected(slim, remote, records)
    remote.publish({'AGENTS.md': text(308).replace(HEADING, HEADING.replace('Push back', 'Always push back'))})
    git(remote.bare, 'branch', '-q', '-D', branch)
    assert [row['reason'] for row in slim.plan(records)['skipped']] == ['over limit, slim rejected']


def test_a_gone_branch_counts_as_merged_when_later_commits_moved_its_file(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    branch = rejected(slim, remote, records)
    remote.publish({'AGENTS.md': text(308).replace(CUT, '').replace(HEADING, '## Contradictions\n')})
    git(remote.bare, 'branch', '-q', '-D', branch)
    later = slim.plan(records)
    assert later['skipped'] == [] and later['queued'] == 1


def test_a_rejected_duplicate_only_file_returns_on_a_new_duplicate(tmp_path, tool, remote):
    shared = ''.join(RULES[100:110])
    remote.publish({'a.md': text(60) + shared, 'b.md': text(60)})
    slim = Slim(tmp_path, tool, remote)
    files = [remote.checkout / 'a.md', remote.checkout / 'b.md']
    records = slim.records(*files)
    run = slim.plan(records)
    assert slim.begin(run)['path'] == 'a.md'
    [branch] = slim.finish(run, cut_result('a.md'))['branches']
    slim.complete(run)
    slim.ok('decide', '--repository', REPOSITORY, '--branch', branch['branch'], '--decision', 'rejected')
    assert 'a.md' in [row['path'] for row in slim.plan(records)['skipped']]
    remote.publish({'b.md': text(60) + shared})
    later = slim.plan(slim.records(*files))
    assert 'a.md' not in [row['path'] for row in later['skipped']]


@pytest.mark.parametrize('field,value', [('group', ['a']), ('group', 7), ('repository', 42), ('repository', ['a'])])
def test_a_malformed_change_is_refused_without_a_traceback(tmp_path, remote, field, value):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, 'claude', remote)
    run = slim.plan(slim.records(remote.checkout / 'AGENTS.md'))
    slim.begin(run)
    result = cut_result()
    result['changes'][0][field] = value
    assert f'{field} must be text' in refused(slim, run, result)
    assert slim.finish(run, cut_result())['status'] == 'slimmed'


@pytest.mark.parametrize('first,second', [('merged', 'rejected'), ('rejected', 'merged'), ('rejected', 'rejected')])
def test_a_settled_branch_refuses_a_second_decision(tmp_path, remote, first, second):
    remote.publish({'AGENTS.md': text(308), 'next.md': text(230)})
    slim = Slim(tmp_path, 'claude', remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    run = slim.plan(records)
    slim.begin(run)
    # A second branch keeps a merged slim in the state, where a late decision could find it.
    result = cut_result()
    result['changes'].append({'path': 'next.md', 'edits': [{'old': HEADING, 'new': '## Pushback\n'}]})
    [branch] = slim.finish(run, result)['branches']
    slim.begin(run)
    decide = ('decide', '--repository', REPOSITORY, '--branch', branch['branch'], '--decision')
    slim.ok(*decide, first)
    outcome = slim.run(*decide, second)
    assert outcome.returncode == 1 and 'already settled' in outcome.stderr


# Round-2 review: each test below fails against the helper before its fix.

def two_slims(slim, remote, second_result):
    """Slim first.md, then finish second.md with the given result; the closed run and both branches."""
    remote.publish({'first.md': text(308), 'second.md': text(280)})
    run = slim.plan(slim.records(remote.checkout / 'first.md', remote.checkout / 'second.md'))
    assert slim.begin(run)['path'] == 'first.md'
    [first] = slim.finish(run, cut_result('first.md'))['branches']
    assert slim.begin(run)['path'] == 'second.md'
    finished = slim.finish(run, second_result)
    return slim.begin(run), first, finished


@pytest.mark.parametrize('spelling', ['./first.md', 'sub/../first.md', 'first.md/'])
def test_a_frozen_file_stays_frozen_however_its_path_is_spelled(tmp_path, remote, spelling):
    slim = Slim(tmp_path, 'claude', remote)
    result = cut_result('second.md')
    result['changes'].append({'path': spelling, 'edits': [{'old': HEADING, 'new': '## Contradictions\n'}]})
    closed, first, finished = two_slims(slim, remote, result)
    [second] = finished['branches']
    assert second['changed'] == ['second.md']
    assert HEADING.strip() in remote.show(first['branch'], 'first.md')
    assert HEADING.strip() in remote.show(second['branch'], 'second.md')
    second_ask = next(ask for ask in closed['asks'] if ask['path'] == 'second.md')
    assert 'acme/rules first.md: already changed by' in second_ask['text']


def test_a_file_changed_under_another_spelling_is_frozen_by_its_own_path(tmp_path, tool, remote):
    remote.publish({'first.md': text(308), 'second.md': text(280), 'third.md': text(260)})
    slim = Slim(tmp_path, tool, remote)
    run = slim.plan(slim.records(*[remote.checkout / name for name in ('first.md', 'second.md', 'third.md')]))
    slim.begin(run)
    result = cut_result('first.md')
    result['changes'].append({'path': './third.md', 'edits': [{'old': CUT, 'new': ''}]})
    [first] = slim.finish(run, result)['branches']
    assert first['changed'] == ['first.md', 'third.md']
    brief = slim.begin(run)
    assert brief['path'] == 'second.md'
    assert {'repository': REPOSITORY, 'path': 'third.md', 'changed_by': first['branch']} in brief['frozen']
    slim.finish(run, cut_result('second.md'))
    closed = slim.begin(run)
    assert closed['analyzed'] == 2
    assert [row['path'] for row in closed['deferred']] == ['third.md']


def test_sizes_are_measured_however_the_recorded_file_is_spelled(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    run = slim.plan(slim.records(remote.checkout / 'AGENTS.md'))
    slim.begin(run)
    finished = slim.finish(run, cut_result('./AGENTS.md'))
    [branch] = finished['branches']
    assert branch['changed'] == ['AGENTS.md']
    assert [(row['before'], row['after']) for row in finished['sizes']] == [(308, 306)]
    [ask] = slim.begin(run)['asks']
    assert f'{tool} lines: 308 before, 306 after' in ask['text']


def test_a_path_through_a_link_is_refused(tmp_path, remote):
    remote.publish({'AGENTS.md': text(308)})
    os.symlink('.', remote.checkout / 'link')
    git(remote.checkout, 'add', 'link')
    git(remote.checkout, 'commit', '-q', '-m', 'Add a link')
    git(remote.checkout, 'push', '-q', str(remote.bare), 'main')
    slim = Slim(tmp_path, 'claude', remote)
    run = slim.plan(slim.records(remote.checkout / 'AGENTS.md'))
    slim.begin(run)
    assert 'name the file by its own path' in refused(slim, run, cut_result('link/AGENTS.md'))
    assert remote.branches() == ['main']
    assert slim.finish(run, cut_result())['status'] == 'slimmed'


def publish_bytes(remote, path, content):
    (remote.checkout / path).write_bytes(content)
    git(remote.checkout, 'add', '-A')
    git(remote.checkout, 'commit', '-q', '-m', 'Publish bytes')
    git(remote.checkout, 'push', '-q', str(remote.bare), 'main')


def test_a_file_that_is_not_utf8_in_a_second_repository_still_makes_both_branches(tmp_path, tool, remote):
    other = Remote(tmp_path, 'shared', 'acme/shared', 'https://example.invalid/acme/shared.git')
    remote.publish({'AGENTS.md': text(308)})
    core = HEADING.encode() + b'Caf\xe9 rules.\n'
    publish_bytes(other, 'core.md', core)
    slim = Slim(tmp_path, tool, remote, other)
    records = slim.records(remote.checkout / 'AGENTS.md')
    run = slim.plan(records)
    slim.begin(run)
    result = cut_result()
    result['changes'].append({'repository': 'acme/shared', 'path': 'core.md', 'edits': [{'old': HEADING, 'new': '## Pushback\n'}]})
    finished = slim.finish(run, result)
    assert finished['status'] == 'slimmed' and [row['repository'] for row in finished['branches']] == [REPOSITORY, 'acme/shared']
    assert len(remote.branches()) == 2 and len(other.branches()) == 2
    [ask] = slim.begin(run)['asks']
    assert 'acme/rules slim/' in ask['text'] and 'acme/shared slim/' in ask['text']
    # Both merged by the user's automation: the binary diff still shows the change is there.
    remote.publish({'AGENTS.md': text(308).replace(CUT, '')})
    publish_bytes(other, 'core.md', core.replace(HEADING.encode(), b'## Pushback\n'))
    for branch in finished['branches']:
        git((remote if branch['repository'] == REPOSITORY else other).bare, 'branch', '-q', '-D', branch['branch'])
    later = slim.plan(records)
    assert later['skipped'] == [] and later['queued'] == 1


def test_a_second_repository_whose_push_is_refused_fails_alone(tmp_path, tool, remote):
    other = Remote(tmp_path, 'shared', 'acme/shared', 'https://example.invalid/acme/shared.git')
    remote.publish({'AGENTS.md': text(308)})
    other.publish({'core.md': text(60)})
    refuse_pushes(other)
    slim = Slim(tmp_path, tool, remote, other)
    run = slim.plan(slim.records(remote.checkout / 'AGENTS.md'))
    slim.begin(run)
    result = cut_result()
    result['changes'].append({'repository': 'acme/shared', 'path': 'core.md', 'edits': [{'old': HEADING, 'new': '## Pushback\n'}]})
    finished = slim.finish(run, result)
    assert finished['status'] == 'slimmed' and [row['repository'] for row in finished['branches']] == [REPOSITORY]
    [ask] = slim.begin(run)['asks']
    assert 'Branches not pushed:' in ask['text'] and 'refused by policy' in ask['text']


def test_a_branch_pushed_before_a_crash_is_recovered_by_the_next_plan(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    shim = tmp_path / 'shim/git'
    shim.parent.mkdir()
    real = subprocess.run(['which', 'git'], text=True, capture_output=True).stdout.strip()
    shim.write_text(f'''#!{sys.executable}
import os, signal, subprocess, sys
code = subprocess.run([{real!r}, *sys.argv[1:]]).returncode
if sys.argv[1:2] == ['push']:
    os.kill(os.getppid(), signal.SIGKILL)  # The helper dies right after the push lands.
sys.exit(code)
''')
    shim.chmod(0o755)
    slim.env['PATH'] = f"{shim.parent}{os.pathsep}{slim.env['PATH']}"
    run = slim.plan(records)
    brief = slim.begin(run)
    result = tmp_path / 'crash.json'
    result.write_text(json.dumps(cut_result()))
    crashed = slim.run('finish', '--run', run['run_id'], '--result', result)
    assert crashed.returncode != 0
    assert len(remote.branches()) == 2, 'the branch landed before the crash'
    slim.env['PATH'] = slim.env['PATH'].split(os.pathsep, 1)[1]
    later = slim.plan(records)
    [ask] = later['undelivered_asks']
    [branch] = [name for name in remote.branches() if name != 'main']
    assert ask['path'] == 'AGENTS.md' and branch in ask['text'] and ask['choices'] == []
    assert [row['reason'] for row in later['skipped']] == ['slim branch awaiting its decision']
    assert later['queued'] == 0
    assert not Path(brief['file']).parents[1].exists(), 'the recovered slim\'s clones are removed'
    slim.complete(later)
    assert len(remote.branches()) == 2, 'no second branch for the file'


def test_an_ask_marks_choices_whose_edit_a_frozen_file_deferred_as_not_done(tmp_path, tool, remote):
    slim = Slim(tmp_path, tool, remote)
    result = cut_result('second.md')
    result['contradictions'] = [{'rules': 'first.md says wait; second.md says act.', 'winner': 'act', 'path': 'first.md'}]
    result['duplicates'] = [{'rule': HEADING.strip(), 'owner': 'second.md', 'path': 'first.md'}]
    result['rules'].append({'path': 'first.md', 'action': 'rewritten', 'text': HEADING.strip()})
    result['changes'].append({'path': 'first.md', 'edits': [{'old': HEADING, 'new': '## Contradictions\n'}]})
    closed, first, _ = two_slims(slim, remote, result)
    ask = next(ask for ask in closed['asks'] if ask['path'] == 'second.md')
    body = ask['text']
    done, deferred = body.split('Chosen but not done, their file is deferred:')
    assert f'removed in second.md: {CUT.strip()}' in done
    assert 'rewritten in first.md' not in done and 'Winner: act' not in done and 'Owner: second.md' not in done
    assert 'rewritten in first.md' in deferred and 'Winner: act' in deferred and 'Owner: second.md' in deferred
    assert f"already changed by {first['branch']}" in deferred
    assert body.index('Chosen but not done') < body.index('Deferred to a later run')


def test_a_directory_path_is_refused(tmp_path, remote):
    remote.publish({'AGENTS.md': text(308), 'docs/guide.md': text(20)})
    slim = Slim(tmp_path, 'claude', remote)
    run = slim.plan(slim.records(remote.checkout / 'AGENTS.md'))
    brief = slim.begin(run)
    result = cut_result()
    result['changes'].append({'path': 'docs', 'edits': [{'new': 'A rule.\n'}]})
    assert 'is not a file' in refused(slim, run, result)
    assert slim.begin(run)['slim_id'] == brief['slim_id'] and remote.branches() == ['main']
    assert slim.finish(run, cut_result())['status'] == 'slimmed'


def test_an_edit_that_changes_nothing_is_refused(tmp_path, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, 'claude', remote)
    run = slim.plan(slim.records(remote.checkout / 'AGENTS.md'))
    brief = slim.begin(run)
    assert 'leave the file as it is' in refused(slim, run, cut_result(old=HEADING, **{'changes': [
        {'path': 'AGENTS.md', 'edits': [{'old': HEADING, 'new': HEADING}]}]}))
    assert slim.begin(run)['slim_id'] == brief['slim_id'] and remote.branches() == ['main']
    assert slim.finish(run, cut_result())['status'] == 'slimmed'


def test_a_duplicate_in_a_repository_with_no_checkout_is_reported_at_plan_time(tmp_path, tool, remote):
    other = Remote(tmp_path, 'shared', 'acme/shared', 'https://example.invalid/acme/shared.git')
    remote.publish({'AGENTS.md': text(308)})
    other.publish({'core.md': text(60)})
    slim = Slim(tmp_path, tool, remote, other)
    records = slim.records(remote.checkout / 'AGENTS.md', other.checkout / 'core.md')
    [entry] = [row for row in json.loads(records.read_text())['records'] if row['path'] == 'AGENTS.md']
    assert {span['repository'] for finding in entry['duplicates'] for span in finding['spans']} >= {'acme/shared'}
    (tmp_path / 'config.json').write_text(json.dumps({'slim_checkouts': {REPOSITORY: str(remote.checkout)}}))
    run = slim.plan(records)
    assert run['queued'] == 0
    row = next(row for row in run['unreachable'] if row['path'] == 'AGENTS.md')
    assert 'acme/shared' in row['reason'] and 'duplicate' in row['reason']
    assert slim.begin(run)['asks'] == []


def test_a_recorded_file_frozen_by_an_earlier_run_gets_one_ask(tmp_path, tool, remote):
    remote.publish({'first.md': text(308), 'third.md': text(260)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'first.md', remote.checkout / 'third.md')
    run = slim.plan(records)
    slim.begin(run)
    result = cut_result('first.md')
    result['changes'].append({'path': 'third.md', 'edits': [{'old': CUT, 'new': ''}]})
    [first] = slim.finish(run, result)['branches']
    slim.complete(run)
    later = slim.plan(records)
    assert [row['path'] for row in later['deferred']] == ['third.md']
    [ask] = slim.complete(later)['asks']
    assert ask['path'] == 'third.md' and ask['choices'] == []
    assert 'left as it is' in ask['text'] and first['branch'] in ask['text'] and 'lines' in ask['text']
    again = slim.plan(records)
    assert [row['path'] for row in again['deferred']] == ['third.md']
    assert slim.complete(again)['asks'] == [], 'the deferral is reported once per branch'


# Round-2 review: each test below fails against the helper before its fix.

def spelled(records, spelling):
    """A records file whose rows name their path another way, as another machine's export might."""
    data = json.loads(records.read_text())
    for row in data['records']:
        row['path'] = spelling(row['path'])
    records.write_text(json.dumps(data))
    return records


def test_a_record_spelled_another_way_is_sized_and_frozen_by_its_canonical_path(tmp_path, tool, remote):
    remote.publish({'first.md': text(308), 'third.md': text(260)})
    slim = Slim(tmp_path, tool, remote)
    records = spelled(slim.records(remote.checkout / 'first.md', remote.checkout / 'third.md'), lambda p: f'./{p}')
    run = slim.plan(records)
    brief = slim.begin(run)
    assert brief['path'] == 'first.md'
    result = cut_result('first.md')
    result['changes'].append({'path': 'third.md', 'edits': [{'old': CUT, 'new': ''}]})
    finished = slim.finish(run, result)
    assert finished['status'] == 'slimmed' and [(row['before'], row['after']) for row in finished['sizes']] == [(308, 306)]
    closed = slim.begin(run)
    assert closed['analyzed'] == 1 and [row['path'] for row in closed['deferred']] == ['third.md']
    later = slim.plan(records)
    assert [row['path'] for row in later['skipped']] == ['first.md'] and [row['path'] for row in later['deferred']] == ['third.md']


def test_retry_and_the_stall_count_share_one_spelling(tmp_path, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, 'claude', remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    for _ in range(2):
        run = slim.plan(records)
        slim.begin(run)
        slim.finish(run, {'left': 'Every rule is a boundary.'})
        slim.begin(run)
    assert slim.plan(records)['queued'] == 0
    assert slim.ok('retry', '--repository', REPOSITORY, '--path', './AGENTS.md')['path'] == 'AGENTS.md'
    assert slim.plan(records)['queued'] == 1


def git_shim(tmp_path, slim, body):
    """Put a git on the slim's PATH that runs `body` (python, with real_git and argv) before the real git."""
    shim = tmp_path / 'shim/git'
    shim.parent.mkdir(exist_ok=True)
    real = subprocess.run(['which', 'git'], text=True, capture_output=True).stdout.strip()
    shim.write_text(f'#!{sys.executable}\nimport os, subprocess, sys, time\nreal_git = {real!r}\nargv = sys.argv[1:]\n'
                    f'{body}\nos.execv(real_git, ["git", *argv])\n')
    shim.chmod(0o755)
    slim.env['PATH'] = f"{shim.parent}{os.pathsep}{slim.env['PATH']}"


def two_repositories(tmp_path, tool, remote):
    other = Remote(tmp_path, 'shared', 'acme/shared', 'https://example.invalid/acme/shared.git')
    remote.publish({'AGENTS.md': text(308)})
    other.publish({'core.md': text(290)})
    slim = Slim(tmp_path, tool, remote, other)
    records = slim.records(remote.checkout / 'AGENTS.md', other.checkout / 'core.md')
    run = slim.plan(records)
    for path in ('AGENTS.md', 'core.md'):
        assert slim.begin(run)['path'] == path
        slim.finish(run, cut_result(path, repository=REPOSITORY if path == 'AGENTS.md' else 'acme/shared'))
    slim.begin(run)
    return other, slim, records


def test_a_hung_remote_is_a_warning_and_the_plan_still_runs(tmp_path, tool, remote):
    other, slim, records = two_repositories(tmp_path, tool, remote)
    slim.env['HIPPOCAMPUS_SLIM_REMOTE_TIMEOUT'] = '1'
    git_shim(tmp_path, slim, "if argv[:1] == ['ls-remote'] and any('shared' in a for a in argv): time.sleep(3)")
    later = slim.plan(records)
    assert len(later['warnings']) == 1 and 'acme/shared' in later['warnings'][0]
    assert sorted(row['path'] for row in later['skipped']) == ['AGENTS.md', 'core.md']
    assert all(row['reason'] == 'slim branch awaiting its decision' for row in later['skipped'])


def test_a_push_the_remote_took_before_the_error_is_tracked(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    git_shim(tmp_path, slim, "if argv[:1] == ['push']:\n    subprocess.run([real_git, *argv])\n"
                             "    print('connection reset by peer', file=sys.stderr); sys.exit(1)")
    run = slim.plan(records)
    slim.begin(run)
    finished = slim.finish(run, cut_result())
    assert finished['status'] == 'slimmed' and len(finished['branches']) == 1
    [ask] = slim.begin(run)['asks']
    assert finished['branches'][0]['branch'] in ask['text']
    later = slim.plan(records)
    assert [row['reason'] for row in later['skipped']] == ['slim branch awaiting its decision']
    assert len(remote.branches()) == 2


def test_a_gone_branch_stays_pending_when_patch_checks_are_inconclusive(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    branch = rejected(slim, remote, records)
    neighbour = RULES[START + 2]
    remote.publish({'AGENTS.md': text(308).replace(CUT, '').replace(neighbour, neighbour.replace('- **', '- **Always: '))})
    git(remote.bare, 'branch', '-q', '-D', branch)
    later = slim.plan(slim.records(remote.checkout / 'AGENTS.md'))
    assert later['queued'] == 0 and later['warnings']
    assert [row['reason'] for row in later['skipped']] == ['slim branch awaiting its decision']


def test_a_git_error_while_settling_a_gone_branch_keeps_it_pending(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    branch = rejected(slim, remote, records)
    git(remote.bare, 'branch', '-q', '-D', branch)
    git_shim(tmp_path, slim, "if argv[:1] == ['apply']: print('fatal: unable to read index', file=sys.stderr); sys.exit(128)")
    later = slim.plan(records)
    assert len(later['warnings']) == 1 and branch in later['warnings'][0]
    assert [row['reason'] for row in later['skipped']] == ['slim branch awaiting its decision']


def test_a_plan_clones_each_repository_once(tmp_path, tool, remote):
    remote.publish({'first.md': text(308), 'second.md': text(280)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'first.md', remote.checkout / 'second.md')
    run = slim.plan(records)
    branches = []
    for path in ('first.md', 'second.md'):
        slim.begin(run)
        [branch] = slim.finish(run, cut_result(path))['branches']
        branches.append(branch['branch'])
    slim.begin(run)
    for name in branches:  # Both closed without merging.
        git(remote.bare, 'branch', '-q', '-D', name)
    log = tmp_path / 'clones'
    git_shim(tmp_path, slim, f"if argv[:1] == ['clone']: open({str(log)!r}, 'a').write('clone\\n')")
    later = slim.plan(records)
    assert [row['reason'] for row in later['skipped']] == ['over limit, slim rejected'] * 2
    assert log.read_text().count('clone') == 1


def test_workspace_refuses_with_the_setting_off(tmp_path, remote):
    other = Remote(tmp_path, 'shared', 'acme/shared', 'https://example.invalid/acme/shared.git')
    remote.publish({'AGENTS.md': text(308)})
    other.publish({'core.md': text(60)})
    slim = Slim(tmp_path, 'claude', remote, other)
    run = slim.plan(slim.records(remote.checkout / 'AGENTS.md'))
    slim.begin(run)
    write_policy(False)
    refused = slim.run('workspace', '--run', run['run_id'], '--repository', 'acme/shared')
    assert refused.returncode == 1 and 'the auto-apply setting is off' in refused.stderr
    assert not list(tmp_path.glob('**/core.md.clone')), 'nothing was cloned'
    write_policy(True)
    assert slim.ok('workspace', '--run', run['run_id'], '--repository', 'acme/shared')['repository'] == 'acme/shared'


def test_a_file_with_a_kept_change_is_changed_not_deferred(tmp_path, tool, remote):
    slim = Slim(tmp_path, tool, remote)
    result = {'rules': [{'path': 'second.md', 'action': 'rewritten', 'text': HEADING.strip()}],
              'changes': [{'path': 'second.md', 'group': 'move', 'edits': [{'old': CUT, 'new': ''}]},
                          {'path': 'second.md', 'edits': [{'old': HEADING, 'new': '## Contradictions\n'}]},
                          {'path': 'first.md', 'group': 'move', 'edits': [{'new': CUT}]}],
              'left': 'The rest is in use.'}
    closed, first, finished = two_slims(slim, remote, result)
    [second] = finished['branches']
    assert second['changed'] == ['second.md']
    assert CUT.strip() in remote.show(second['branch'], 'second.md'), 'the grouped edit was deferred'
    assert '## Contradictions' in remote.show(second['branch'], 'second.md')
    ask = next(ask for ask in closed['asks'] if ask['path'] == 'second.md')
    done, deferred = ask['text'].split('Deferred to a later run, left as they are:')
    assert f'rewritten in second.md: {HEADING.strip()}' in done and 'Chosen but not done' not in ask['text']
    assert 'acme/rules second.md' not in deferred and 'acme/rules first.md: already changed by' in deferred


def test_a_reported_deferral_is_forgotten_when_its_branch_settles(tmp_path, tool, remote):
    remote.publish({'first.md': text(308), 'third.md': text(260)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'first.md', remote.checkout / 'third.md')
    run = slim.plan(records)
    slim.begin(run)
    result = cut_result('first.md')
    result['changes'].append({'path': 'third.md', 'edits': [{'old': CUT, 'new': ''}]})
    [first] = slim.finish(run, result)['branches']
    slim.complete(run)
    [ask] = slim.complete(slim.plan(records))['asks']
    state = tmp_path / 'ledger/slim-state.json'
    assert len(json.loads(state.read_text())['deferred_reported']) == 1
    slim.ok('decide', '--repository', REPOSITORY, '--branch', first['branch'], '--decision', 'merged')
    assert json.loads(state.read_text())['deferred_reported'] == []


@pytest.mark.parametrize('applied', [True, False])
def test_deleted_branch_with_changed_neighbour_stays_decidable(tmp_path, tool, remote, applied):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    branch = rejected(slim, remote, records)
    neighbour = RULES[START + 2]
    content = text(308).replace(CUT, '') if applied else text(308)
    remote.publish({'AGENTS.md': content.replace(neighbour, neighbour.replace('- **', '- **Always: '))})
    git(remote.bare, 'branch', '-q', '-D', branch)
    later = slim.plan(records)
    assert later['queued'] == 0 and later['warnings']
    assert [row['reason'] for row in later['skipped']] == ['slim branch awaiting its decision']
    slim.ok('decide', '--repository', REPOSITORY, '--branch', branch, '--decision', 'rejected')
    measured = slim.records(remote.checkout / 'AGENTS.md')
    assert slim.plan(measured)['skipped'][0]['reason'] == 'over limit, slim rejected'


def test_unknown_push_keeps_file_frozen_until_reconciled(tmp_path, tool, remote):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    marker = tmp_path / 'pushed'
    git_shim(tmp_path, slim,
             f"if argv[:1] == ['push']:\n    subprocess.run([real_git, *argv])\n"
             f"    open({str(marker)!r}, 'w').close(); sys.exit(1)\n"
             f"if argv[:1] == ['ls-remote'] and os.path.exists({str(marker)!r}): sys.exit(1)")
    run = slim.plan(records)
    slim.begin(run)
    finished = slim.finish(run, cut_result())
    assert finished['status'] == 'pending-unverified'
    [ask] = slim.begin(run)['asks']
    assert 'unverified' in ask['text'] and finished['branches'][0]['branch'] in ask['text']
    later = slim.plan(records)
    assert later['queued'] == 0 and later['warnings']
    slim.complete(later)
    assert len(remote.branches()) == 2
    slim.env['PATH'] = slim.env['PATH'].split(os.pathsep, 1)[1]
    assert slim.plan(records)['queued'] == 0
    state = json.loads((tmp_path / 'ledger/slim-state.json').read_text())
    assert state['slims'][0]['branches'][0]['push_status'] == 'verified'


def test_partial_deferral_reports_each_edit_truthfully(tmp_path, tool, remote):
    slim = Slim(tmp_path, tool, remote)
    result = cut_result('second.md')
    result['changes'][0]['group'] = 'move'
    result['changes'] += [
        {'path': 'first.md', 'group': 'move', 'edits': [{'new': CUT}]},
        {'path': 'second.md', 'edits': [{'old': HEADING, 'new': '## Contradictions\n'}]}]
    result['rules'].append({'path': 'second.md', 'action': 'rewritten', 'text': HEADING.strip()})
    closed, _, finished = two_slims(slim, remote, result)
    [branch] = finished['branches']
    assert CUT.strip() in remote.show(branch['branch'], 'second.md')
    ask = next(row for row in closed['asks'] if row['path'] == 'second.md')
    done, deferred = ask['text'].split('Chosen but not done, their file is deferred:')
    assert f'rewritten in second.md: {HEADING.strip()}' in done
    assert f'removed in second.md: {CUT.strip()}' not in done
    assert f'removed in second.md: {CUT.strip()}' in deferred


@pytest.mark.parametrize('primary,secondary,reason', [
    ('merged', 'rejected', None),
    ('merged', None, None),
    ('rejected', None, 'over limit, slim rejected'),
    (None, 'merged', 'slim branch awaiting its decision'),
])
def test_recorded_file_eligibility_uses_its_own_branch(tmp_path, tool, remote, primary, secondary, reason):
    other = Remote(tmp_path, 'shared', 'acme/shared', 'https://example.invalid/acme/shared.git')
    remote.publish({'AGENTS.md': text(308)})
    other.publish({'core.md': text(290)})
    slim = Slim(tmp_path, tool, remote, other)
    records = slim.records(remote.checkout / 'AGENTS.md')
    run = slim.plan(records)
    slim.begin(run)
    result = cut_result()
    result['changes'].append({'repository': 'acme/shared', 'path': 'core.md',
                              'edits': [{'old': HEADING, 'new': '## Pushback\n'}]})
    branches = slim.finish(run, result)['branches']
    slim.begin(run)
    for branch, decision in zip(branches, (primary, secondary)):
        if decision:
            slim.ok('decide', '--repository', branch['repository'], '--branch', branch['branch'], '--decision', decision)
    later = slim.plan(records)
    assert later['queued'] == (1 if reason is None else 0)
    assert [row['reason'] for row in later['skipped']] == ([] if reason is None else [reason])
    if secondary is None:
        # Eligibility must not discard the secondary branch's frozen-file protection.
        frozen_records = slim.records(other.checkout / 'core.md')
        again = slim.plan(frozen_records)
        assert again['queued'] == (1 if primary == 'merged' else 0)
        assert again['deferred'][0]['path'] == 'core.md'


@pytest.mark.parametrize('edits', [
    [{'old': 'A rule not in this file.', 'new': ''}],
    [{'old': '\n', 'new': ''}],
    [{'old': HEADING, 'new': HEADING}],
    [{'old': CUT, 'new': ''}, {'old': HEADING, 'new': HEADING}],
])
def test_unverified_surface_does_not_accept_invalid_edits(tmp_path, tool, remote, edits):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    records = slim.records(remote.checkout / 'AGENTS.md')
    routing(tmp_path, remote.checkout.resolve() / 'AGENTS.md', tmp_path / 'composed.md')
    run = slim.plan(records)
    brief = slim.begin(run)
    result = cut_result()
    result['changes'][0]['edits'] = edits
    assert 'slim finish:' in refused(slim, run, result)
    assert slim.begin(run)['slim_id'] == brief['slim_id']
    assert remote.branches() == ['main']
    assert slim.finish(run, cut_result())['status'] == 'unverified'
    assert len(slim.begin(run)['asks']) == 1


@pytest.mark.parametrize('settlement', ['decide', 'deleted'])
def test_a_newer_merge_never_revives_an_older_rejection(tmp_path, tool, remote, settlement):
    other = Remote(tmp_path, 'shared', 'acme/shared', 'https://example.invalid/acme/shared.git')
    remote.publish({'AGENTS.md': text(304)})
    other.publish({'core.md': text(290)})
    slim = Slim(tmp_path, tool, remote, other)
    run = slim.plan(slim.records(remote.checkout / 'AGENTS.md'))
    slim.begin(run)
    result = cut_result()
    result['changes'].append({'repository': 'acme/shared', 'path': 'core.md',
                              'edits': [{'old': HEADING, 'new': '## Pushback\n'}]})
    branches = slim.finish(run, result)['branches']
    slim.begin(run)
    primary = next(row for row in branches if row['repository'] == REPOSITORY)
    secondary = next(row for row in branches if row['repository'] == 'acme/shared')
    slim.ok('decide', '--repository', REPOSITORY, '--branch', primary['branch'], '--decision', 'rejected')
    remote.publish({'AGENTS.md': text(305)})
    run = slim.plan(slim.records(remote.checkout / 'AGENTS.md'))
    assert run['queued'] == 1
    slim.begin(run)
    [newer] = slim.finish(run, cut_result())['branches']
    slim.begin(run)
    remote.publish({'AGENTS.md': remote.show(newer['branch'], 'AGENTS.md')})
    if settlement == 'decide':
        slim.ok('decide', '--repository', REPOSITORY, '--branch', newer['branch'], '--decision', 'merged')
    else:
        git(remote.bare, 'branch', '-q', '-D', newer['branch'])
    records = slim.records(remote.checkout / 'AGENTS.md')
    for _ in range(2):
        later = slim.plan(records)
        assert later['queued'] == 1 and later['skipped'] == []
    frozen = slim.plan(slim.records(other.checkout / 'core.md', session='secondary'))
    assert [row['path'] for row in frozen['deferred']] == ['core.md']
    slim.ok('decide', '--repository', 'acme/shared', '--branch', secondary['branch'], '--decision', 'merged')
    later = slim.plan(records)
    assert later['queued'] == 1 and later['skipped'] == [] and later['deferred'] == []


@pytest.mark.parametrize('path', ['/outside.md', '../outside.md'])
def test_a_malformed_deferred_path_is_refused_before_any_commit(tmp_path, tool, remote, path):
    remote.publish({'AGENTS.md': text(308)})
    slim = Slim(tmp_path, tool, remote)
    run = slim.plan(slim.records(remote.checkout / 'AGENTS.md'))
    brief = slim.begin(run)
    workspace = Path(brief['file']).parent
    before = git(workspace, 'rev-parse', 'HEAD')
    checkout = remote.snapshot()
    result = cut_result(deferred=[{'repository': REPOSITORY, 'path': path, 'reason': 'Later.'}])
    assert 'not a path inside its repository' in refused(slim, run, result)
    assert git(workspace, 'rev-parse', 'HEAD') == before
    assert git(workspace, 'status', '--porcelain') == ''
    assert remote.branches() == ['main'] and remote.snapshot() == checkout
    assert slim.begin(run)['slim_id'] == brief['slim_id']
    assert slim.finish(run, cut_result())['status'] == 'slimmed'
    assert len(slim.begin(run)['asks']) == 1


def test_a_retired_routing_owner_is_named_in_the_briefing_not_shown_as_no_surfaces(monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location('slim_briefing', Path(__file__).resolve().parents[1] / 'scripts/lib/slim.py')
    slim = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(slim)
    compose = slim.lessons._compose_rules()

    def refused(*_):
        raise compose.RetiredOwner('lesson routing moved to the knowledge profile; run hippocampus-set-up')

    monkeypatch.setattr(slim, '_surfaces', refused)
    monkeypatch.setattr(slim.handoff, 'read_config', lambda: {})
    record = {'repository': 'acme/rules', 'path': 'CLAUDE.md', 'limits': [], 'duplicates': []}
    briefing = slim._briefing({'slims': []}, {'id': 'r', 'current': {'id': 's', 'record': record,
                                                                     'workspaces': {'acme/rules': '/w'}}})
    assert briefing['surfaces'] == [] and 'hippocampus-set-up' in briefing['surfaces_error']


@pytest.mark.parametrize('routing', ['lesson-policy: sometimes\n',
                                     'lesson-policy: apply\n\n## Lesson routing (mine)\n'])
def test_broken_lesson_routing_never_authorizes_slim(tmp_path, tool, routing):
    slim = Slim(tmp_path, tool)
    write_policy(True, routing)
    records = tmp_path / 'empty-records.json'
    records.write_text(json.dumps({'records': []}))
    refused = slim.run('plan', '--records', records)
    assert refused.returncode == 1 and not refused.stdout
    assert 'Traceback' not in refused.stderr
    assert 'lesson-policy' in refused.stderr or 'Lesson routing' in refused.stderr
