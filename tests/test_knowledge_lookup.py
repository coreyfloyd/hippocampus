"""Both adapters remind each session of the knowledge lookup at start and after compaction."""
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / 'scripts/lib/handoff.py'
CLAUDE = ROOT / 'scripts/post-compact-restore.sh'
CODEX = ROOT / 'scripts/codex-hook.py'
LIMIT = runpy.run_path(str(ROOT / 'scripts/lib/restore_projection.py'))['POST_COMPACT_CONTEXT_BYTES']
REMINDER = runpy.run_path(str(ENGINE))['LOOKUP_REMINDER']


@pytest.fixture
def runtime(tmp_path):
    env = os.environ | {
        'HOME': str(tmp_path / 'home'),
        'XDG_CONFIG_HOME': str(tmp_path / 'config'),
        'HANDOFF_STATE_DIR': str(tmp_path / 'handoffs'),
        'HANDOFF_LEDGER_DIR': str(tmp_path / 'ledger'),
        'HANDOFF_COMPACT_STATE_DIR': str(tmp_path / 'compact'),
        'HIPPOCAMPUS_CONFIG': str(tmp_path / 'config.json'),
        'CLAUDE_CODE_ENTRYPOINT': 'cli',
    }
    transcript = tmp_path / 'session.jsonl'
    transcript.write_text(json.dumps({'type': 'session_meta', 'payload': {'id': 'test', 'source': 'cli'}}) + '\n')
    return tmp_path, env, transcript


def contexts(runtime, source):
    directory, env, transcript = runtime
    payload = json.dumps({'cwd': str(directory), 'session_id': 'test', 'transcript_path': str(transcript),
                          'source': source})
    claude = subprocess.run(['bash', str(CLAUDE)], cwd=directory, input=payload, env=env,
                            text=True, capture_output=True, timeout=9)
    codex = subprocess.run([sys.executable, str(CODEX), 'post-compact'], cwd=directory, input=payload,
                           env=env, text=True, capture_output=True, timeout=9)
    assert claude.returncode == codex.returncode == 0, claude.stderr + codex.stderr
    return [json.loads(result.stdout)['hookSpecificOutput']['additionalContext'] for result in (claude, codex)]


def checkpoint(runtime, summary):
    directory, env, _ = runtime
    handoff = {'resume': {'headline': 'Continue', 'next_action': 'Verify', 'session_summary': summary,
                          'open_loops': []}, 'spawned_processes': [], 'suggested_skills': []}
    result = subprocess.run([sys.executable, str(ENGINE), 'checkpoint', '--session-id', 'test'], cwd=directory,
                            input=json.dumps(handoff), env=env, text=True, capture_output=True, timeout=9)
    assert result.returncode == 0, result.stderr


def test_the_reminder_names_a_shipped_skill():
    shipped = {path.parent.name for path in ROOT.glob('skills/*/SKILL.md')}
    assert shipped & set(re.findall(r'[a-z][a-z-]+', REMINDER))


def test_startup_without_any_handoff_still_carries_the_reminder_in_both_tools(runtime):
    claude, codex = contexts(runtime, 'startup')
    assert claude == codex
    assert REMINDER in claude


def test_compaction_restore_carries_the_reminder_and_stays_inside_the_budget(runtime):
    checkpoint(runtime, 'Implemented parser validation.')
    for text in contexts(runtime, 'compact'):
        assert REMINDER in text and 'Continue' in text
        assert len(text.encode()) <= LIMIT


def test_a_restore_that_fits_only_alone_is_kept_whole_without_the_reminder(capsys):
    engine = runpy.run_path(str(ENGINE))
    restore = 'Session handoff — your last checkpoint:\n\n' + 'y' * (LIMIT - len(REMINDER) - 10)
    assert len(restore.encode()) <= LIMIT < len((REMINDER + '\n\n' + restore).encode())
    assert engine['_context_fits'](restore)
    engine['_emit_hook_context'](restore)
    assert json.loads(capsys.readouterr().out)['hookSpecificOutput']['additionalContext'] == restore


def test_an_oversized_handoff_projects_with_the_reminder_inside_the_budget(runtime):
    checkpoint(runtime, 'x' * (LIMIT * 2))
    for text in contexts(runtime, 'compact'):
        assert REMINDER in text
        assert len(text.encode()) <= LIMIT


GUARD_CLAUDE = ROOT / 'scripts/context-guard.sh'


def prompt_outputs(runtime, prompt):
    """What each tool's prompt hook adds for this prompt: Claude Code reads stdout, Codex reads its JSON."""
    directory, env, transcript = runtime
    payload = json.dumps({'cwd': str(directory), 'session_id': 'test', 'transcript_path': str(transcript),
                          'prompt': prompt, 'hook_event_name': 'UserPromptSubmit'})
    claude = subprocess.run(['bash', str(GUARD_CLAUDE)], cwd=directory, input=payload, env=env,
                            text=True, capture_output=True, timeout=9)
    codex = subprocess.run([sys.executable, str(CODEX), 'context-guard'], cwd=directory, input=payload,
                           env=env, text=True, capture_output=True, timeout=9)
    assert claude.returncode == codex.returncode == 0, claude.stderr + codex.stderr
    codex_text = json.loads(codex.stdout)['hookSpecificOutput']['additionalContext'] if codex.stdout.strip() else ''
    return claude.stdout.strip(), codex_text


def knowledge_profile(runtime, section):
    directory, env, _ = runtime
    root = directory / 'knowledge'
    profile = Path(env['XDG_CONFIG_HOME']) / 'hippocampus/profile.md'
    profile.parent.mkdir(parents=True, exist_ok=True)
    profile.write_text(f'---\nprofile_version: 4\nknowledge_root: {root}\nhot_file: notes/cache.md\n---\n\n{section}')
    return root / 'notes/cache.md'


LOOKUP_PROMPT = 'Where is the note about parser budgets?'


def test_a_lookup_prompt_gets_the_configured_session_cache_and_skill_in_both_tools(runtime):
    cache = knowledge_profile(runtime, '## Knowledge lookup\n\nPrompt reminder: on\n')
    claude, codex = prompt_outputs(runtime, LOOKUP_PROMPT)
    assert claude == codex
    assert str(cache) in claude and 'knowledge-lookup' in claude


@pytest.mark.parametrize('prompt', [
    'Refactor the parser and run the tests', 'where is the bug in parse()', 'did we break the build',
    'find the file that defines Foo', 'where do I put this function', 'is there a way to do this in python', 123])
def test_other_prompts_get_nothing(runtime, prompt):
    knowledge_profile(runtime, '## Knowledge lookup\n\nPrompt reminder: on\n')
    assert prompt_outputs(runtime, prompt) == ('', '')


@pytest.mark.parametrize('prompt', ['Did we already decide on the cache size?', 'Is there a report on vector stores?'])
def test_other_lookup_prompts_get_the_reminder(runtime, prompt):
    knowledge_profile(runtime, '## Knowledge lookup\n\nPrompt reminder: on\n')
    claude, codex = prompt_outputs(runtime, prompt)
    assert claude == codex and 'knowledge-lookup' in claude


def test_a_malformed_profile_or_a_doubled_section_is_a_safe_no_op(runtime):
    _, env, _ = runtime
    profile = Path(env['XDG_CONFIG_HOME']) / 'hippocampus/profile.md'
    profile.parent.mkdir(parents=True, exist_ok=True)
    profile.write_text('---\nknowledge_root /no/colon\n\n## Knowledge lookup\n\nPrompt reminder: on\n')
    assert prompt_outputs(runtime, LOOKUP_PROMPT) == ('', '')
    knowledge_profile(runtime, '## Knowledge lookup\n\nPrompt reminder: on\n\n## Knowledge lookup\n\nPrompt reminder: on\n')
    assert prompt_outputs(runtime, LOOKUP_PROMPT) == ('', '')


@pytest.mark.parametrize('section', ['', '## Knowledge lookup\n\n- `media`\n', None])
def test_without_the_approved_switch_or_a_profile_the_hook_is_a_safe_no_op(runtime, section):
    if section is not None:
        knowledge_profile(runtime, section)
    assert prompt_outputs(runtime, LOOKUP_PROMPT) == ('', '')
