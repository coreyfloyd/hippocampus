"""Lessons whose target the lesson routing declares protected go to an ask; they are never written or committed."""
import json
import sys
from pathlib import Path

from test_auto_apply_lessons import ROOT, Wrap, clone_pair, git, lesson, row, tool  # noqa: F401

sys.path.insert(0, str(ROOT / 'scripts'))
import compose_rules  # noqa: E402


def protected_wrap(tmp_path, tool, pattern):
    wrap = Wrap(tmp_path, tool, routing=f'lesson-protected-targets:\n  - {pattern}\n')
    wrap.plan()
    return wrap


def asked_rows(tmp_path):
    return [json.loads(line)['outcome'] for path in sorted((tmp_path / 'ledger').glob('*.jsonl'))
            for line in path.read_text().splitlines()
            if json.loads(line).get('kind') == 'lesson_outcome' and json.loads(line)['outcome']['status'] == 'asked']


def test_a_protected_target_is_asked_with_the_proposed_change_and_nothing_is_written(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    target = checkout / 'rules.md'
    before, head = target.read_text(), git(checkout, 'rev-parse', 'HEAD')
    wrap = protected_wrap(tmp_path, tool, f'{checkout}/*.md')
    data = wrap.apply([lesson('Apply only on the user\'s yes: run the suite first.')], [row(0, target)])
    [outcome] = data['lesson_outcomes']
    assert outcome['status'] == 'asked' and outcome['protected'] is True and outcome.get('commit') is None
    assert outcome['target'] == str(target.resolve()) and outcome['edits'] == [{'new': 'Run the suite first.\n'}]
    [ask] = data['protected_asks']
    assert ask['choices'] == [] and 'not applied' in ask['text']
    for part in (str(target.resolve()), 'Run the suite first.', 'A generator reported ready with failing tests.',
                 "Apply only on the user's yes"):
        assert part in ask['text']
    assert ask['proposed']['edits'] == [{'new': 'Run the suite first.\n'}]
    [carried] = data['resume']['open_loops']
    assert not carried.get('applied') and carried['proposed']['target'] == str(target.resolve())
    assert target.read_text() == before and git(checkout, 'rev-parse', 'HEAD') == head
    assert git(checkout, 'status', '--porcelain') == ''


def test_a_delivered_ask_is_reused_on_replay_and_never_reported_applied(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    target = checkout / 'rules.md'
    wrap = protected_wrap(tmp_path, tool, f'{checkout}/*.md')
    data = wrap.apply([lesson()], [row(0, target)])
    filed = wrap.file(data, [{'index': 0, 'rule': 'R4', 'status': 'filed', 'destination': 'ask',
                              'receipt': 'ask-1'}])
    [carried] = filed['resume']['open_loops']
    assert filed['filing']['lessons']['applied'] == [] and len(filed['filing']['lessons']['asked']) == 1
    again = wrap.apply([carried], [row(0, target)])
    assert again['protected_asks'] == [] and again['resume']['open_loops'] == [carried]
    assert len([row for row in asked_rows(tmp_path) if not row.get('ask_delivered')]) == 1
    assert 'Run the suite first.' not in target.read_text()


def test_a_failed_ask_delivery_keeps_the_lesson_and_its_reason_and_asks_again_from_the_same_record(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    target = checkout / 'rules.md'
    wrap = protected_wrap(tmp_path, tool, f'{checkout}/*.md')
    data = wrap.apply([lesson()], [row(0, target)])
    filed = wrap.file(data, [{'index': 0, 'rule': 'R4', 'status': 'failed', 'destination': 'ask',
                              'error': 'the ask binding was unreachable'}])
    [carried] = filed['resume']['open_loops']
    assert any('the ask binding was unreachable' in failure for failure in filed['filing']['failures'])
    again = wrap.apply([carried], [row(0, target)])
    assert len(again['protected_asks']) == 1 and len(asked_rows(tmp_path)) == 1
    assert 'Run the suite first.' not in target.read_text()


def test_a_skip_after_the_owner_applied_the_proposal_drops_the_lesson(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    target = checkout / 'rules.md'
    wrap = protected_wrap(tmp_path, tool, f'{checkout}/*.md')
    [carried] = wrap.apply([lesson()], [row(0, target)])['resume']['open_loops']
    done = wrap.apply([carried], [{'index': 0, 'recommend': 'skip', 'reason': 'Already present in the file'}])
    assert done['resume']['open_loops'] == [] and done['lesson_outcomes'][-1]['status'] == 'dropped'


def test_a_target_outside_the_protected_globs_still_applies_and_commits(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    protected, _, _ = clone_pair(tmp_path, 'protected')
    (checkout / 'sub').mkdir()
    (checkout / 'sub/deep.md').write_text('deep\n')
    git(checkout, 'add', '.')
    git(checkout, 'commit', '-qm', 'deep')
    wrap = protected_wrap(tmp_path, tool, f'{protected}/*.md')
    data = wrap.apply([lesson('First.'), lesson('Second.')],
                      [row(0, checkout / 'rules.md'), row(1, checkout / 'sub/deep.md', change='Deep rule')])
    assert [outcome['status'] for outcome in data['lesson_outcomes']] == ['applied', 'applied']
    assert data['protected_asks'] == []
    wrap.deliver(data)
    assert git(checkout, 'log', '--format=%s', '-1') == 'lesson: Deep rule'


def test_a_star_matches_within_one_path_segment_only(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    (checkout / 'sub').mkdir()
    (checkout / 'sub/deep.md').write_text('deep\n')
    git(checkout, 'add', '.')
    git(checkout, 'commit', '-qm', 'deep')
    wrap = protected_wrap(tmp_path, tool, f'{checkout}/*.md')
    data = wrap.apply([lesson()], [row(0, checkout / 'sub/deep.md')])
    assert data['lesson_outcomes'][0]['status'] == 'applied'


def test_without_the_key_a_lesson_applies_as_before(tmp_path, tool):
    checkout, _, _ = clone_pair(tmp_path)
    wrap = Wrap(tmp_path, tool)
    wrap.plan()
    data = wrap.apply([lesson()], [row(0, checkout / 'rules.md')])
    assert data['lesson_outcomes'][0]['status'] == 'applied' and data['protected_asks'] == []


def test_the_routing_parser_reads_protected_globs_and_refuses_a_relative_one():
    rules = compose_rules.parse_lesson_delivery(
        ['lesson-protected-targets:', '  - /repo/AGENTS.md  # root rules', "  - '/repo/charter/*.md'", '',
         'lesson-pull-requests:', '  - owner/one'], 'fixture')
    assert rules['protected_targets'] == ['/repo/AGENTS.md', '/repo/charter/*.md']
    assert rules['pull_requests'] == ['owner/one']
    assert compose_rules.parse_lesson_delivery([], 'fixture')['protected_targets'] == []
    try:
        compose_rules.parse_lesson_delivery(['lesson-protected-targets:', '  - charter/*.md'], 'fixture')
    except compose_rules.ComposeError as error:
        assert 'absolute' in str(error)
    else:
        raise AssertionError('a relative protected glob was accepted')
