"""The checklist's knowledge step refreshes the session cache and operation log after a knowledge-root change."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from test_auto_apply_knowledge import KnowledgeWrap
from test_auto_apply_lessons import ROOT, git


@pytest.fixture(params=['claude', 'codex'])
def tool(request):
    return request.param


def refresh(wrap, expect=0):
    result = wrap.run('knowledge-refresh', '--knowledge-profile', wrap.knowledge_profile, '--session-id', wrap.session)
    assert result.returncode == expect, result.stderr
    return json.loads(result.stdout) if expect == 0 else result


def follow(wrap, state):
    """What the knowledge step does on `needed`: rewrite the cache whole and append one log entry."""
    files = state['files']
    if 'hot_file' in files:
        wrap.write(files['hot_file'], '# Hot\n\n## Last updated\n\nChecklist refresh.\n')
    log = wrap.root / files['operation_log_file']
    log.write_text(log.read_text() + '- refreshed after hand edits\n')


def test_changed_root_gets_one_refresh_and_no_second(tmp_path, tool):
    wrap = KnowledgeWrap(tmp_path, tool)
    wrap.plan()
    wrap.write('wiki/hand-edit.md')
    state = refresh(wrap)
    assert state['refresh'] == 'needed'
    assert state['changed'] == ['wiki/hand-edit.md']
    assert state['files'] == {'hot_file': 'wiki/hot.md', 'operation_log_file': 'docs/log.md'}
    follow(wrap, state)
    assert refresh(wrap)['refresh'] == 'done'
    assert (wrap.root / 'docs/log.md').read_text().count('refreshed') == 1


def test_unchanged_root_writes_nothing(tmp_path, tool):
    wrap = KnowledgeWrap(tmp_path, tool)
    wrap.plan()
    state = refresh(wrap)
    assert state['refresh'] == 'none' and state['changed'] == []


def test_a_compile_that_wrote_both_gets_no_duplicate(tmp_path, tool):
    wrap = KnowledgeWrap(tmp_path, tool)
    wrap.plan()
    wrap.write('wiki/compiled.md')
    wrap.write('wiki/hot.md', '# Hot\n')
    wrap.write('docs/log.md', '# Start\n- compiled\n')
    state = refresh(wrap)
    assert state['refresh'] == 'done' and state['changed'] == ['wiki/compiled.md']


def test_a_change_after_the_compile_still_needs_a_refresh(tmp_path, tool):
    wrap = KnowledgeWrap(tmp_path, tool)
    wrap.plan()
    wrap.write('wiki/compiled.md')
    wrap.write('wiki/hot.md', '# Hot\n')
    wrap.write('docs/log.md', '# Start\n- compiled\n')
    later = wrap.write('output/report.md')
    stamp = later.stat().st_mtime + 5
    os.utime(later, (stamp, stamp))
    assert refresh(wrap)['refresh'] == 'needed'


def test_a_compile_that_wrote_only_the_cache_still_needs_the_log(tmp_path, tool):
    wrap = KnowledgeWrap(tmp_path, tool)
    wrap.plan()
    wrap.write('wiki/compiled.md')
    wrap.write('wiki/hot.md', '# Hot\n')
    assert refresh(wrap)['refresh'] == 'needed'


def test_hidden_folders_and_files_before_the_session_do_not_count(tmp_path, tool):
    wrap = KnowledgeWrap(tmp_path, tool)
    wrap.plan()
    wrap.write('.app-state/workspace.json', '{}')
    assert refresh(wrap)['refresh'] == 'none'


def test_wiki_disabled_profile_refreshes_only_the_operation_log(tmp_path, tool):
    wrap = KnowledgeWrap(tmp_path, tool, wiki=False)
    wrap.plan()
    wrap.write('raw/research/source.md')
    state = refresh(wrap)
    assert state['refresh'] == 'needed' and state['files'] == {'operation_log_file': 'docs/log.md'}
    follow(wrap, state)
    assert refresh(wrap)['refresh'] == 'done'


def test_no_knowledge_profile_is_not_configured(tmp_path, tool):
    wrap = KnowledgeWrap(tmp_path, tool)
    wrap.plan()
    wrap.knowledge_profile.unlink()
    assert refresh(wrap)['refresh'] == 'not configured'


def git_root(wrap):
    git(wrap.root, 'init', '-q', '-b', 'main')
    git(wrap.root, 'config', 'user.name', 'Test')
    git(wrap.root, 'config', 'user.email', 'test@example.invalid')
    git(wrap.root, 'add', '.')
    git(wrap.root, 'commit', '-qm', 'start', '--date=2001-09-09T01:46:40Z')
    subprocess.run(['git', 'commit', '-q', '--amend', '--no-edit', '--date=2001-09-09T01:46:40Z'], cwd=wrap.root,
                   env={**os.environ, 'GIT_COMMITTER_DATE': '2001-09-09T01:46:40Z'}, check=True)


def test_git_root_counts_commits_and_uncommitted_files_from_this_session(tmp_path, tool):
    wrap = KnowledgeWrap(tmp_path, tool)
    git_root(wrap)
    wrap.write('wiki/dirty-before.md')
    os.utime(wrap.root / 'wiki/dirty-before.md', (1_000_000_000, 1_000_000_000))
    wrap.plan()
    assert refresh(wrap)['refresh'] == 'none'
    (wrap.root / 'wiki/index.md').unlink()
    git(wrap.root, 'commit', '-qam', 'remove index')
    assert refresh(wrap)['changed'] == ['wiki/index.md']
    wrap.write('raw/research/new.md')
    state = refresh(wrap)
    assert state['refresh'] == 'needed' and state['changed'] == ['raw/research/new.md', 'wiki/index.md']


def test_files_the_session_recorded_count_even_when_deleted(tmp_path, tool):
    wrap = KnowledgeWrap(tmp_path, tool)
    git_root(wrap)
    wrap.plan()
    path = wrap.write('wiki/scratch.md')
    recorded = subprocess.run([sys.executable, str(ROOT / 'scripts/lib/handoff.py'), 'ledger-file', str(path),
                               '--session-id', wrap.session, '--cwd', str(wrap.root)],
                              env=wrap.env, text=True, capture_output=True)
    assert recorded.returncode == 0, recorded.stderr
    path.unlink()
    assert refresh(wrap)['changed'] == ['wiki/scratch.md']


def test_a_commit_after_the_refresh_is_not_a_new_change(tmp_path, tool):
    wrap = KnowledgeWrap(tmp_path, tool)
    git_root(wrap)
    wrap.plan()
    wrap.write('wiki/edited.md')
    follow(wrap, refresh(wrap))
    later = wrap.root / 'docs/log.md'
    stamp = later.stat().st_mtime + 5
    os.utime(wrap.root / 'wiki/hot.md', (stamp, stamp))
    os.utime(later, (stamp, stamp))
    git(wrap.root, 'add', '.')
    subprocess.run(['git', 'commit', '-qm', 'persist'], cwd=wrap.root, check=True,
                   env={**os.environ, 'GIT_COMMITTER_DATE': f'@{int(stamp) + 60}', 'GIT_AUTHOR_DATE': f'@{int(stamp) + 60}'})
    assert refresh(wrap)['refresh'] == 'done'


def test_hidden_and_temporary_files_do_not_count_in_a_git_root(tmp_path, tool):
    wrap = KnowledgeWrap(tmp_path, tool)
    wrap.write('.app-state/workspace.json', '{}')
    git_root(wrap)
    wrap.plan()
    wrap.write('.app-state/workspace.json', '{"open": 1}')
    wrap.write('wiki/draft.md~')
    wrap.write('output/~$report.docx')
    assert refresh(wrap)['refresh'] == 'none'


def test_temporary_files_and_broken_links_outside_git(tmp_path, tool):
    wrap = KnowledgeWrap(tmp_path, tool)
    wrap.plan()
    wrap.write('wiki/draft.md~')
    (wrap.root / 'wiki/gone.md').symlink_to(wrap.root / 'wiki/missing.md')
    assert refresh(wrap)['refresh'] == 'none'


def test_a_ledgered_file_deleted_outside_git_counts(tmp_path, tool):
    wrap = KnowledgeWrap(tmp_path, tool)
    wrap.plan()
    # A tool's file row, as the session ledger keeps it; the file is gone by the wrap.
    ledger = next((tmp_path / 'ledger').glob('session-touched-paths.*.jsonl'))
    row = {'kind': 'file', 'path': str(wrap.root / 'wiki/removed.md'), 'session_id': wrap.session,
           'ts': datetime.now(timezone.utc).isoformat()}
    with ledger.open('a') as handle:
        handle.write(json.dumps(row) + '\n')
    state = refresh(wrap)
    assert state['refresh'] == 'needed' and state['changed'] == ['wiki/removed.md']


def test_a_sweep_or_scheduled_session_never_refreshes(tmp_path, tool):
    wrap = KnowledgeWrap(tmp_path, tool)
    wrap.plan()
    wrap.write('wiki/hand-edit.md')
    wrap.env['CLAUDE_CODE_ENTRYPOINT'] = 'sdk-cli'
    if tool == 'codex':
        transcript = tmp_path / f'codex/sessions/{wrap.session}.jsonl'
        transcript.write_text(json.dumps({'type': 'session_meta', 'payload': {'id': wrap.session, 'source': 'exec'}}) + '\n')
    result = refresh(wrap, expect=1)
    assert result.stdout == ''
    assert (wrap.root / 'wiki/hot.md').stat().st_mtime == 1_000_000_000
