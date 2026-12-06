"""The master index block and the output catalog are regenerated from the knowledge root, and set-up's commit hook runs them."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/knowledge_index.py'
VALIDATE = ROOT / 'scripts/validate_profile.py'
START = '<!-- hippocampus:topics start -->'
END = '<!-- hippocampus:topics end -->'


def profile_path():
    return Path(os.environ['XDG_CONFIG_HOME']) / 'hippocampus/profile.md'


def knowledge_root(extra=''):
    """A complete knowledge root and the profile that names it."""
    root = Path(os.environ['XDG_DATA_HOME']) / 'knowledge'
    for folder in ('raw', 'output', 'docs', 'wiki'):
        (root / folder).mkdir(parents=True, exist_ok=True)
    for name in ('docs/log.md', 'docs/DECISIONS.md', 'wiki/hot.md'):
        (root / name).touch()
    profile = profile_path()
    profile.parent.mkdir(parents=True, exist_ok=True)
    profile.write_text('\n'.join([
        '---', 'profile_version: 4', f'knowledge_root: {root}', 'operation_log_file: docs/log.md',
        'decision_log_file: docs/DECISIONS.md', 'hot_file: wiki/hot.md',
        'wiki_followup_destination: Wiki board', 'artifact_followup_destination: Task list']) + '\n' + extra + '---\n')
    return root


def run(*args, cwd=None):
    return subprocess.run([sys.executable, str(SCRIPT), *args], text=True, capture_output=True, cwd=cwd)


def topic(root, name, articles, index=True):
    folder = root / 'wiki' / name
    folder.mkdir(parents=True)
    for number in range(articles):
        (folder / f'article-{number}.md').write_text('# Article\n')
    if index:
        (folder / '_index.md').write_text(f'# {name}\n')


def block(text):
    return text.split(START, 1)[1].split(END, 1)[0]


def test_index_lists_every_topic_with_counts_and_marks_missing_descriptions():
    root = knowledge_root()
    topic(root, 'ai', 3)
    topic(root, 'cooking', 1)
    topic(root, 'loose', 2, index=False)
    (root / 'wiki/.hidden').mkdir()
    result = run('index')
    assert result.returncode == 0, result.stderr
    lines = [line for line in block((root / 'wiki/_master-index.md').read_text()).splitlines() if line.startswith('- ')]
    assert lines == ['- [[wiki/ai/_index|ai]] · 3 articles — description needed',
                     '- [[wiki/cooking/_index|cooking]] · 1 article — description needed',
                     '- loose · 2 articles — description needed (no _index.md)']
    assert '[[output/catalog|' in block((root / 'wiki/_master-index.md').read_text())


def test_regeneration_keeps_descriptions_and_text_outside_the_block_and_adds_new_folders():
    root = knowledge_root()
    topic(root, 'ai', 2)
    topic(root, 'cooking', 1)
    before, after = '# My map\n\nHand-written intro.\n\n', '\n## Notes\n\nKept exactly.  \n'
    stale = (f'{START}\n- [[wiki/ai/_index|ai]] · 9 articles — Models and agents\n'
             f'- [[wiki/gone/_index|gone]] · 1 article — Removed folder\n{END}')
    (root / 'wiki/_master-index.md').write_bytes((before + stale + after).encode())
    assert run('index', '--check').returncode == 1
    assert run('index').returncode == 0
    text = (root / 'wiki/_master-index.md').read_bytes().decode()
    assert text.startswith(before + START) and text.endswith(END + after)
    lines = [line for line in block(text).splitlines() if line.startswith('- ')]
    assert lines == ['- [[wiki/ai/_index|ai]] · 2 articles — Models and agents',
                     '- [[wiki/cooking/_index|cooking]] · 1 article — description needed']
    assert run('index', '--check').returncode == 0
    topic(root, 'travel', 1)
    assert run('index', '--check').returncode == 1
    run('index')
    assert '[[wiki/travel/_index|travel]] · 1 article' in (root / 'wiki/_master-index.md').read_text()


def test_a_description_survives_while_its_index_file_is_missing():
    root = knowledge_root()
    topic(root, 'ai', 1, index=False)
    (root / 'wiki/_master-index.md').write_text(f'{START}\n- [[wiki/ai/_index|ai]] · 1 article — Models\n{END}\n')
    run('index')
    assert '- ai · 1 article — description needed (no _index.md): Models' in (root / 'wiki/_master-index.md').read_text()
    (root / 'wiki/ai/_index.md').write_text('# ai\n')
    run('index')
    assert '- [[wiki/ai/_index|ai]] · 1 article — Models' in (root / 'wiki/_master-index.md').read_text()


def test_an_unchanged_index_is_not_rewritten_and_a_broken_block_is_refused():
    root = knowledge_root()
    topic(root, 'ai', 1)
    run('index')
    path = root / 'wiki/_master-index.md'
    stamp = path.stat().st_mtime_ns
    assert run('index').returncode == 0 and path.stat().st_mtime_ns == stamp
    path.write_text(f'intro\n{START}\n- half a block\n')
    result = run('index')
    assert result.returncode == 1 and START in result.stderr
    assert path.read_text() == f'intro\n{START}\n- half a block\n'


def test_first_run_seeds_descriptions_from_a_hand_written_master_index():
    root = knowledge_root()
    topic(root, 'ai', 1)
    topic(root, 'cooking', 1)
    topic(root, 'travel', 1)
    hand = ('# Map\n\n- [[wiki/ai/_index|AI]] — Models and agents\n'
            '- [Cooking](cooking/_index.md): Recipes and technique\n- travel has no link\n')
    (root / 'wiki/_master-index.md').write_text(hand)
    run('index')
    text = (root / 'wiki/_master-index.md').read_text()
    assert text.startswith(hand)
    assert [line for line in block(text).splitlines() if line.startswith('- ')] == [
        '- [[wiki/ai/_index|ai]] · 1 article — Models and agents',
        '- [[wiki/cooking/_index|cooking]] · 1 article — Recipes and technique',
        '- [[wiki/travel/_index|travel]] · 1 article — description needed']


def test_a_wiki_disabled_profile_gets_the_catalog_and_no_index():
    root = Path(os.environ['XDG_DATA_HOME']) / 'knowledge'
    for folder in ('raw', 'output', 'docs'):
        (root / folder).mkdir(parents=True)
    for name in ('docs/log.md', 'docs/DECISIONS.md'):
        (root / name).touch()
    profile_path().parent.mkdir(parents=True)
    profile_path().write_text(f'---\nprofile_version: 4\nknowledge_root: {root}\noperation_log_file: docs/log.md\n'
                              'decision_log_file: docs/DECISIONS.md\nartifact_followup_destination: Tasks\n'
                              'wiki_enabled: false\n---\n')
    report(root, '2026-09-03-a.md', '# A\n')
    assert run('all').returncode == 0
    assert (root / 'output/catalog.md').is_file() and not (root / 'wiki').exists()


def report(root, name, text, folder='output'):
    path = root / folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def entries(text):
    return [line for line in text.splitlines() if line.startswith(('- ', '## '))]


def test_catalog_lists_waiting_reports_before_absorbed_ones_with_their_fields_and_fallbacks():
    root = knowledge_root()
    report(root, '2026-09-03-routing.md', '---\ntitle: Model routing\ncreated: 2026-09-03\n'
           'status: decision needed\npromotable_to: wiki/ai/routing.md\n---\n\n# Ignored heading\n')
    report(root, '2026-10-01-heading.md', '# From the heading\n\nbody\n')
    report(root, 'notes/plain.md', 'no heading at all\n')
    report(root, '2026-08-01-done.md', '---\ntitle: Done here\nstatus: absorbed\n---\n')
    report(root, '2026-07-01-retained.md', '---\ntitle: Retained\nstatus: absorbed\ncreated: 2026-07-01\n'
           'promotable_to: wiki/x.md\n---\n', folder='raw/derived')
    report(root, 'synthesis.md', '---\ntitle: Not a report\n---\n', folder='raw/derived')
    assert run('catalog').returncode == 0
    text = (root / 'output/catalog.md').read_text()
    assert entries(text) == [
        '## Waiting for absorb or a decision (3)',
        '- 2026-10-01 · [[output/2026-10-01-heading|From the heading]] · waiting · target: none',
        '- 2026-09-03 · [[output/2026-09-03-routing|Model routing]] · decision needed · target: wiki/ai/routing.md',
        '- undated · [[output/notes/plain|plain]] · waiting · target: none',
        '## Absorbed or closed (2)',
        '- 2026-08-01 · [[output/2026-08-01-done|Done here]] · absorbed · target: none',
        '- 2026-07-01 · [[raw/derived/2026-07-01-retained|Retained]] · absorbed · target: wiki/x.md']


def test_catalog_skips_non_reports_and_treats_closed_statuses_as_done():
    root = knowledge_root()
    report(root, 'README.md', '# About this folder\n')
    report(root, '.drafts/2026-01-01-x.md', '# Draft\n')
    report(root, '_templates/report.md', '# Template\n')
    report(root, '2026-09-01-declined.md', '---\ntitle: Declined\nstatus: declined\n---\n')
    report(root, '2026-09-02-superseded.md', '---\ntitle: Old\nstatus: Superseded\n---\n')
    report(root, '2026-09-03-open.md', '---\n# title: commented out\n---\n\n# Open one\n')
    run('catalog')
    assert entries((root / 'output/catalog.md').read_text()) == [
        '## Waiting for absorb or a decision (1)',
        '- 2026-09-03 · [[output/2026-09-03-open|Open one]] · waiting · target: none',
        '## Absorbed or closed (2)',
        '- 2026-09-02 · [[output/2026-09-02-superseded|Old]] · Superseded · target: none',
        '- 2026-09-01 · [[output/2026-09-01-declined|Declined]] · declined · target: none']


def test_catalog_is_deterministic_and_untouched_when_nothing_changed():
    root = knowledge_root()
    report(root, '2026-09-03-a.md', '# A | with [brackets]\n')
    assert run('catalog', '--check').returncode == 1
    run('catalog')
    path = root / 'output/catalog.md'
    first, stamp = path.read_bytes(), path.stat().st_mtime_ns
    assert '[[output/2026-09-03-a|A - with brackets]]' in first.decode()
    assert run('catalog').returncode == 0 and run('catalog', '--check').returncode == 0
    assert path.read_bytes() == first and path.stat().st_mtime_ns == stamp
    report(root, '2026-09-04-b.md', '# B\n')
    assert run('catalog', '--check').returncode == 1


def test_catalog_path_comes_from_the_profile_and_the_index_links_it():
    root = knowledge_root('output_catalog_file: output/reports.md\n')
    assert subprocess.run([sys.executable, str(VALIDATE), str(profile_path())]).returncode == 0
    report(root, '2026-09-03-a.md', '# A\n')
    assert run('all').returncode == 0
    assert 'output/2026-09-03-a' in (root / 'output/reports.md').read_text()
    assert not (root / 'output/catalog.md').exists()
    assert '[[output/reports|' in (root / 'wiki/_master-index.md').read_text()
    assert run('all', '--check').returncode == 0


@pytest.mark.parametrize('value', ['/abs/catalog.md', '../catalog.md', '', 'output/catalog.txt',
                                   'wiki/_master-index.md'])
def test_profile_refuses_a_catalog_path_outside_the_root(value):
    knowledge_root(f'output_catalog_file: {value}\n')
    result = subprocess.run([sys.executable, str(VALIDATE), str(profile_path())], text=True, capture_output=True)
    assert result.returncode == 1 and 'output_catalog_file' in result.stderr


def git(root, *args):
    return subprocess.run(['git', '-C', str(root), *args], text=True, capture_output=True, check=True).stdout


def hook_plan():
    result = run('hook', 'plan')
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_hook_is_offered_with_an_exact_preview_installed_on_approval_and_not_duplicated():
    root = knowledge_root()
    git(root, 'init', '-q')
    plan = hook_plan()
    hook = Path(plan['hook_path'])
    assert plan['status'] == 'proposed' and not hook.exists()
    assert 'knowledge_index.py' in plan['hook_content']
    refused = run('hook', 'apply', '--approval-fingerprint', 'stale')
    assert refused.returncode == 1 and not hook.exists()
    applied = run('hook', 'apply', '--approval-fingerprint', plan['approval_fingerprint'])
    assert applied.returncode == 0, applied.stderr
    assert hook.read_text() == plan['hook_content'] and os.access(hook, os.X_OK)
    again = hook_plan()
    assert again['status'] == 'installed'
    assert run('hook', 'apply', '--approval-fingerprint', again['approval_fingerprint']).returncode == 0
    assert hook.read_text() == plan['hook_content']
    assert [path.name for path in hook.parent.iterdir() if path.name.startswith('pre-commit') and path.suffix != '.sample'] == ['pre-commit']


def test_commit_regenerates_and_stages_both_files_and_runs_an_existing_hook():
    root = knowledge_root()
    git(root, 'init', '-q')
    existing = root / '.git/hooks/pre-commit'
    existing.write_text('#!/bin/sh\necho ran >> "$(git rev-parse --show-toplevel)/../existing-hook-ran"\n')
    existing.chmod(0o755)
    original = existing.read_text()
    plan = hook_plan()
    assert plan['chain_path'] and plan['status'] == 'proposed'
    assert run('hook', 'apply', '--approval-fingerprint', plan['approval_fingerprint']).returncode == 0
    assert Path(plan['chain_path']).read_text() == original
    topic(root, 'ai', 2)
    report(root, '2026-09-03-a.md', '# A\n')
    git(root, 'add', 'wiki/ai', 'output/2026-09-03-a.md')
    git(root, 'commit', '-q', '-m', 'write outside the skills')
    committed = git(root, 'show', '--name-only', '--format=', 'HEAD').split()
    assert 'wiki/_master-index.md' in committed and 'output/catalog.md' in committed
    assert (root.parent / 'existing-hook-ran').read_text() == 'ran\n'
    assert git(root, 'status', '--porcelain', '--', 'wiki/_master-index.md', 'output/catalog.md') == ''


def test_a_symlinked_existing_hook_is_kept_and_chained(tmp_path):
    root = knowledge_root()
    git(root, 'init', '-q')
    target = tmp_path / 'shared-hook'
    target.write_text('#!/bin/sh\necho shared >> "$(git rev-parse --show-toplevel)/../shared-ran"\n')
    target.chmod(0o755)
    (root / '.git/hooks/pre-commit').symlink_to(target)
    plan = hook_plan()
    assert run('hook', 'apply', '--approval-fingerprint', plan['approval_fingerprint']).returncode == 0
    assert Path(plan['chain_path']).is_symlink() and Path(plan['chain_path']).resolve() == target
    report(root, '2026-09-03-a.md', '# A\n')
    git(root, 'add', 'output/2026-09-03-a.md')
    git(root, 'commit', '-q', '-m', 'one')
    assert (root.parent / 'shared-ran').read_text() == 'shared\n'


def test_stage_leaves_a_gitignored_catalog_unstaged():
    root = knowledge_root()
    git(root, 'init', '-q')
    (root / '.gitignore').write_text('output/catalog.md\n')
    report(root, '2026-09-03-a.md', '# A\n')
    result = run('all', '--stage')
    assert result.returncode == 0, result.stderr
    staged = git(root, 'diff', '--cached', '--name-only').split()
    assert staged == ['wiki/_master-index.md']


def test_hook_plan_reports_a_root_that_is_not_a_git_repository():
    knowledge_root()
    plan = hook_plan()
    assert plan['status'] == 'not-a-repository' and not plan.get('hook_content')
