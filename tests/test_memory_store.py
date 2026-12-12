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
TOOL_SESSIONS = ('CODEX_THREAD_ID', 'CLAUDE_SESSION_ID', 'CLAUDE_CODE_SESSION_ID')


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


def test_an_entry_leaves_memory_only_after_its_target_is_written():
    set_up('--memory', 'on')
    root = knowledge_root()
    page = root / 'wiki/build-server.md'
    page.write_text('# Build server\n')
    fact = write('fact', 'Build server runs nightly', 'Runs at 02:00.\n', '--subject', 'Build server')
    citation = json.loads(run(STORE, 'list').stdout)['entries'][0]['proposal']['citation']

    uncited = run(STORE, 'retire', '--entry', fact['entry'], '--target', 'wiki/build-server.md')
    assert uncited.returncode == 1 and (root / fact['entry']).is_file()

    page.write_text(f'# Build server\n\nRuns nightly.\n\n## Sources\n\n- {citation}\n')
    retired = run(STORE, 'retire', '--entry', fact['entry'], '--target', 'wiki/build-server.md')
    assert retired.returncode == 0, retired.stderr
    assert not (root / fact['entry']).exists() and (root / citation).is_file()

    lesson = write('lesson', 'Check the branch', 'Read the branch first.\n')
    missing = run(STORE, 'retire', '--entry', lesson['entry'], '--target', str(root / 'rules/agent-rules.md'))
    assert missing.returncode == 1 and (root / lesson['entry']).is_file()
    (root / 'rules').mkdir()
    (root / 'rules/agent-rules.md').write_text('- Read the branch first.\n')
    deleted = run(STORE, 'retire', '--entry', lesson['entry'], '--target', str(root / 'rules/agent-rules.md'))
    assert deleted.returncode == 0, deleted.stderr
    assert not (root / lesson['entry']).exists()
