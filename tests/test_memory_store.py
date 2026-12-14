"""The knowledge-root memory layer: set-up creates it only on the user's choice, both tools
write entries through one command, the sweep's listing proposes and writes nothing, and an
entry leaves memory/ only after its target is written."""
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / 'scripts/memory_store.py'
SETUP = ROOT / 'scripts/knowledge_setup.py'
ROUTES = ('--wiki-followup', 'Wiki maintenance board', '--artifact-followup', 'Project task list')
TOOL_SESSIONS = ('CODEX_THREAD_ID', 'CLAUDE_SESSION_ID', 'CLAUDE_CODE_SESSION_ID', 'HIPPOCAMPUS_HARNESS')


def run(script, *args, stdin='', env=None):
    environment = {key: value for key, value in os.environ.items() if key not in TOOL_SESSIONS}
    return subprocess.run([sys.executable, str(script), *args], text=True, capture_output=True,
                          input=stdin, env={**environment, **(env or {})})


def knowledge_root():
    return Path(os.environ['XDG_DATA_HOME']) / 'knowledge'


def set_up(*memory):
    knowledge_root().parent.mkdir(parents=True, exist_ok=True)
    plan = run(SETUP, 'plan', '--root', str(knowledge_root()), *ROUTES, *memory)
    assert plan.returncode == 0, plan.stderr
    fingerprint = json.loads(plan.stdout)['approval_fingerprint']
    applied = run(SETUP, 'apply', '--root', str(knowledge_root()), *ROUTES, *memory,
                  '--approval-fingerprint', fingerprint)
    assert applied.returncode == 0, applied.stderr
    return json.loads(plan.stdout)


def write(kind, title, body, *extra, env=None):
    result = run(STORE, 'write', '--kind', kind, '--title', title, *extra, stdin=body, env=env)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def tree(root):
    return {str(path): path.read_bytes() if path.is_file() else 'directory' for path in root.rglob('*')}


def test_set_up_creates_the_memory_layer_only_on_the_users_choice():
    plan = set_up()
    root = knowledge_root()
    assert plan['memory'] == {'current': False, 'proposed': False}
    assert not (root / 'memory').exists()
    refused = run(STORE, 'write', '--kind', 'fact', '--title', 'Anything', stdin='text')
    assert refused.returncode == 1 and 'memory layer is off' in refused.stderr
    assert not (root / 'memory').exists()

    plan = set_up('--memory', 'on')
    assert plan['memory'] == {'current': False, 'proposed': True}
    assert str(root / 'memory') in plan['create_directories']
    assert (root / 'memory').is_dir()
    assert 'memory_enabled: true' in plan['profile_diff']

    (root / 'memory/kept.md').write_text('kept entry\n')
    plan = set_up('--memory', 'off')
    assert plan['memory'] == {'current': True, 'proposed': False}
    assert (root / 'memory/kept.md').read_text() == 'kept entry\n'
    rerun = run(SETUP, 'plan')
    assert json.loads(rerun.stdout)['status'] == 'complete'
    assert 'memory' in json.loads(rerun.stdout)['lookup']['detected']  # A plain folder once the layer is off.


def test_both_tools_write_an_entry_and_the_listing_proposes_destinations_without_writing():
    set_up('--memory', 'on')
    root = knowledge_root()
    (root / 'wiki/devices').mkdir()
    (root / 'wiki/devices/build-server.md').write_text('# Build server\n')
    fact = write('fact', 'Build server runs nightly', 'The build server runs at 02:00.\n',
                 '--subject', 'Build server', env={'CLAUDE_SESSION_ID': 'claude-session'})
    lesson = write('lesson', 'Check the branch first', 'Read the branch before pushing.\n',
                   env={'CODEX_THREAD_ID': 'codex-thread'})
    assert fact['written_by'] == 'claude-code' and lesson['written_by'] == 'codex'
    assert 'session_id: codex-thread' in (root / lesson['entry']).read_text()

    before = tree(root)
    listed = run(STORE, 'list')
    assert listed.returncode == 0, listed.stderr
    assert tree(root) == before
    entries = {row['entry']: row for row in json.loads(listed.stdout)['entries']}
    fact_row, lesson_row = entries[fact['entry']], entries[lesson['entry']]
    assert fact_row['proposal']['destination'] == 'wiki page'
    assert fact_row['proposal']['target'] == 'wiki/devices/build-server.md'
    assert lesson_row['proposal']['destination'] == 'rules'
    # No rules section in the profile: the lesson names the package's default rules source.
    assert lesson_row['proposal']['target'] == 'context/rules.md'


def test_write_names_the_codex_harness_and_refuses_any_line_separator():
    set_up('--memory', 'on')
    entry = write('lesson', 'Harness only', 'body\n', env={'HIPPOCAMPUS_HARNESS': 'codex'})
    assert entry['written_by'] == 'codex'
    inherited = write('lesson', 'Started from Claude', 'body\n',
                      env={'HIPPOCAMPUS_HARNESS': 'codex', 'CLAUDE_CODE_SESSION_ID': 'parent-claude'})
    text = (knowledge_root() / inherited['entry']).read_text()
    assert inherited['written_by'] == 'codex' and 'parent-claude' not in text
    sneaky = run(STORE, 'write', '--kind', 'fact', '--title', 'A\u2028kind: lesson', stdin='body')
    assert sneaky.returncode == 1 and 'one line' in sneaky.stderr


def test_a_long_title_still_writes_an_entry():
    set_up('--memory', 'on')
    entry = write('fact', 'word ' * 60, 'body\n')
    assert (knowledge_root() / entry['entry']).is_file()
    again = write('fact', 'word ' * 60, 'body\n')
    assert again['entry'] != entry['entry']


def test_a_subject_given_as_a_page_path_proposes_that_page():
    set_up('--memory', 'on')
    root = knowledge_root()
    (root / 'wiki/build-server.md').write_text('# Build server\n')
    fact = write('fact', 'Nightly', 'Runs at 02:00.\n', '--subject', 'wiki/build-server.md')
    row = json.loads(run(STORE, 'list').stdout)['entries'][0]
    assert row['entry'] == fact['entry'] and row['proposal']['target'] == 'wiki/build-server.md'


def test_an_entry_leaves_memory_only_after_its_target_is_written():
    set_up('--memory', 'on')
    root = knowledge_root()
    page = root / 'wiki/build-server.md'
    fact = write('fact', 'Build server runs nightly', 'Runs at 02:00.\n', '--subject', 'Build server')
    citation = json.loads(run(STORE, 'list').stdout)['entries'][0]['proposal']['citation']

    page.write_text('# Build server\n')  # Written after the entry, without the citation.
    uncited = run(STORE, 'retire', '--entry', fact['entry'], '--target', 'wiki/build-server.md')
    assert uncited.returncode == 1 and 'does not cite' in uncited.stderr
    assert (root / fact['entry']).is_file()

    page.write_text(f'# Build server\n\nRuns nightly.\n\n## Sources\n\n- {citation}\n')
    retired = run(STORE, 'retire', '--entry', fact['entry'], '--target', 'wiki/build-server.md')
    assert retired.returncode == 0, retired.stderr
    assert not (root / fact['entry']).exists() and (root / citation).is_file()

    again = write('fact', 'Build server runs nightly', 'Still at 02:00.\n')
    assert again['entry'] != fact['entry']  # The archived name is taken.

    lesson = write('lesson', 'Check the branch', 'Read the branch first.\n')
    for itself in (lesson['entry'], again['entry']):
        refused = run(STORE, 'retire', '--entry', lesson['entry'], '--target', itself)
        assert refused.returncode == 1 and 'memory layer' in refused.stderr
    assert (root / lesson['entry']).is_file()
    missing = run(STORE, 'retire', '--entry', lesson['entry'], '--target', str(root / 'rules/agent-rules.md'))
    assert missing.returncode == 1 and (root / lesson['entry']).is_file()
    (root / 'rules').mkdir()
    (root / 'rules/agent-rules.md').write_text('- Read the branch first.\n')
    deleted = run(STORE, 'retire', '--entry', lesson['entry'], '--target', str(root / 'rules/agent-rules.md'))
    assert deleted.returncode == 0, deleted.stderr
    assert json.loads(deleted.stdout)['action'] == 'archived'
    assert not (root / lesson['entry']).exists()
    assert (root / 'raw/archive/memory' / Path(lesson['entry']).name).is_file()


def test_retire_reads_the_written_field_not_the_entry_files_time():
    set_up('--memory', 'on')
    root = knowledge_root()
    fact = write('fact', 'Build server runs nightly', 'Runs at 02:00.\n', '--subject', 'Build server')
    lesson = write('lesson', 'Check the branch', 'Read the branch first.\n')
    citation = json.loads(run(STORE, 'list').stdout)['entries'][0]['proposal']['citation']
    (root / 'wiki/build-server.md').write_text(f'# Build server\n\n## Sources\n\n- {citation}\n')
    (root / 'context').mkdir(exist_ok=True)
    (root / 'context/rules.md').write_text('# Rules\n\n- Read the branch before you push.\n')
    later = (root / 'context/rules.md').stat().st_mtime + 3600
    for entry in (fact, lesson):  # A git sync rewrote the entries after their targets.
        os.utime(root / entry['entry'], (later, later))
    for entry, target in ((fact, 'wiki/build-server.md'), (lesson, 'context/rules.md')):
        retired = run(STORE, 'retire', '--entry', entry['entry'], '--target', target)
        assert retired.returncode == 0, retired.stderr


def test_a_missing_memory_folder_stops_only_the_memory_layer():
    set_up('--memory', 'on')
    root = knowledge_root()
    (root / 'memory').rmdir()
    profile = Path(os.environ['XDG_CONFIG_HOME']) / 'hippocampus/profile.md'
    checked = run(ROOT / 'scripts/validate_profile.py', str(profile))
    assert checked.returncode == 0, checked.stderr
    refused = run(STORE, 'write', '--kind', 'fact', '--title', 'Anything', stdin='text')
    assert refused.returncode == 1 and 'is missing' in refused.stderr
    assert not (root / 'memory').exists()


def test_a_lesson_retires_only_to_a_rules_document_or_a_file_holding_it():
    set_up('--memory', 'on')
    root = knowledge_root()
    lesson = write('lesson', 'Check the branch', 'Read the branch first.\n')
    (root / 'docs/log.md').write_text('# Log\n\nUnrelated work.\n')
    unrelated = run(STORE, 'retire', '--entry', lesson['entry'], '--target', 'docs/log.md')
    assert unrelated.returncode == 1 and 'does not hold the lesson' in unrelated.stderr
    assert (root / lesson['entry']).is_file()

    (root / 'context').mkdir(exist_ok=True)
    (root / 'context/rules.md').write_text('# Rules\n\n- Read the branch before you push.\n')
    reworded = run(STORE, 'retire', '--entry', lesson['entry'], '--target', 'context/rules.md')
    assert reworded.returncode == 0, reworded.stderr  # The rules source, reworded.
    assert not (root / lesson['entry']).exists()
