"""Which tool is running, when each tool's variables are inherited from the other (#774).

The fake tools are bash under the names `claude` and `codex`, so the real process
ancestry is read.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HANDOFF = ROOT / 'scripts/lib/handoff.py'
CHECKLIST = ROOT / 'scripts/lib/checklist.py'
LIBRARY = ROOT / 'scripts/lib/handoff.sh'
# Outer tool first: the last one is the tool that is running.
CLAUDE_UNDER_CODEX = ('codex', 'claude')
CODEX_UNDER_CLAUDE = ('claude', 'codex')
OWN_ID = {'claude': 'claude-own', 'codex': 'codex-own'}


@pytest.fixture
def nested(tmp_path, under_tools):
    """Run a command below fake tool processes, with both tools' variables set."""
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(('CLAUDE', 'CODEX')) and key not in ('HIPPOCAMPUS_HARNESS', 'HANDOFF_PATH')}
    env.update(HOME=str(tmp_path / 'home'), CODEX_HOME=str(tmp_path / 'codex-home'),
               HANDOFF_STATE_DIR=str(tmp_path / 'state'), HANDOFF_LEDGER_DIR=str(tmp_path / 'ledger'),
               HANDOFF_TIMER_DIR=str(tmp_path / 'timers'), CHECKLIST_STATE_DIR=str(tmp_path / 'checklist'),
               HIPPOCAMPUS_CONFIG=str(tmp_path / 'config.json'),
               CLAUDECODE='1', CLAUDE_CODE_SESSION_ID=OWN_ID['claude'], CLAUDE_CODE_ENTRYPOINT='cli',
               CODEX_THREAD_ID=OWN_ID['codex'])

    def run(tools, argv, payload=None, **extra):
        return subprocess.run(under_tools(tools, argv), input=json.dumps(payload) if payload else '', cwd=tmp_path,
                              env={**env, **extra}, text=True, capture_output=True)

    return run


def rollout(tmp_path, source):
    path = tmp_path / 'codex-home/sessions/2026/rollout-codex-own.jsonl'
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({'type': 'session_meta', 'payload': {'id': 'codex-own', 'source': source}}) + '\n')


def guard(nested, tools, payload_extra=None, **env):
    payload = {'session_id': OWN_ID[tools[-1]], 'tool_input': {'command': 'bash checkpoint.sh --durable'},
               **(payload_extra or {})}
    result = nested(tools, [sys.executable, CHECKLIST, 'actor-guard'], payload, **env)
    assert result.returncode == 0, result.stderr
    return result.stdout


@pytest.mark.parametrize('tools', [CLAUDE_UNDER_CODEX, CODEX_UNDER_CLAUDE])
def test_the_running_tool_keys_the_handoff(nested, tmp_path, tools):
    own = f'-{OWN_ID[tools[-1]]}.json'
    commands = [[sys.executable, HANDOFF, 'resolve', tmp_path]] + [
        ['bash', '-c', f'. "$1"; {function} "$2"', '_', LIBRARY, tmp_path]
        for function in ('resolve_handoff_path', 'resolve_handoff_subject_path')]
    for command in commands:
        result = nested(tools, command)
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip().endswith(own), command


def test_claude_with_an_inherited_codex_id_runs_the_checklist(nested, tmp_path):
    assert guard(nested, CLAUDE_UNDER_CODEX) == ''
    result = nested(CLAUDE_UNDER_CODEX, [sys.executable, CHECKLIST, 'plan'])
    assert result.returncode == 0, result.stderr
    assert (tmp_path / 'ledger/session-touched-paths.claude-own.jsonl').exists()


def test_a_claude_hook_needs_only_the_project_variable(nested):
    assert guard(nested, CLAUDE_UNDER_CODEX, CLAUDECODE='', CLAUDE_CODE_SESSION_ID='',
                 CLAUDE_PROJECT_DIR='/project') == ''


@pytest.mark.parametrize('payload_extra, env', [({'agent_id': 'child'}, {}), (None, {'CLAUDE_CODE_ENTRYPOINT': 'sdk-cli'})])
def test_claude_subagents_and_headless_sessions_stay_refused(nested, tmp_path, payload_extra, env):
    rollout(tmp_path, 'cli')  # The inherited Codex session is interactive; that is not this session's evidence.
    assert 'deny' in guard(nested, CLAUDE_UNDER_CODEX, payload_extra, **env)


def test_codex_under_claude_is_judged_by_its_own_thread(nested, tmp_path):
    rollout(tmp_path, 'cli')
    result = nested(CODEX_UNDER_CLAUDE, [sys.executable, CHECKLIST, 'plan'], CLAUDE_CODE_ENTRYPOINT='sdk-cli')
    assert result.returncode == 0, result.stderr
    assert (tmp_path / 'ledger/session-touched-paths.codex-own.jsonl').exists()


def test_a_headless_codex_under_claude_stays_refused(nested, tmp_path):
    rollout(tmp_path, 'exec')
    result = nested(CODEX_UNDER_CLAUDE, [sys.executable, CHECKLIST, 'plan'])
    assert result.returncode != 0 and 'never runs' in result.stderr


def test_the_harness_marker_outranks_the_process_ancestry(nested, tmp_path):
    result = nested(CLAUDE_UNDER_CODEX, [sys.executable, HANDOFF, 'resolve', tmp_path], HIPPOCAMPUS_HARNESS='codex')
    assert result.stdout.strip().endswith('-codex-own.json'), result.stderr


def test_an_unreadable_process_list_leaves_the_codex_id_in_charge(nested, tmp_path):
    result = nested(CLAUDE_UNDER_CODEX, [sys.executable, HANDOFF, 'resolve', tmp_path], PATH=str(tmp_path / 'tool-processes'))
    assert result.stdout.strip().endswith('-codex-own.json'), result.stderr


@pytest.mark.parametrize('tools, tool', [(CLAUDE_UNDER_CODEX, 'claude-code'), (CODEX_UNDER_CLAUDE, 'codex')])
def test_a_memory_entry_cites_the_running_session(nested, tmp_path, tools, tool):
    script = ('import importlib.util, pathlib, sys\n'
              's = importlib.util.spec_from_file_location("m", sys.argv[1]); m = importlib.util.module_from_spec(s)\n'
              's.loader.exec_module(m); m.store = lambda profile: (None, None, pathlib.Path("."))\n'
              'm.write(None, "fact", "Title", "Body")\n')
    result = nested(tools, [sys.executable, '-c', script, ROOT / 'scripts/memory_store.py'])
    assert result.returncode == 0, result.stderr
    entry = next(tmp_path.glob('*-title.md')).read_text()
    assert f'written_by: {tool}\nsession_id: {OWN_ID[tools[-1]]}\n' in entry
