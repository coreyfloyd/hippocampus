"""durable-due answers when a scheduled durable pass is due, from the session's transcript."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / 'scripts/lib/handoff.py'
SESSION = 'durable-due-test'
PASS = 'Scheduled durable checkpoint: run a checkpoint with durable selected.'


def ago(**delta):
    return (datetime.now(timezone.utc) - timedelta(**delta)).isoformat().replace('+00:00', 'Z')


def prompt(harness, text, when):
    if harness == 'codex':
        return {'timestamp': when, 'type': 'response_item',
                'payload': {'type': 'message', 'role': 'user', 'content': [{'type': 'input_text', 'text': text}]}}
    return {'timestamp': when, 'type': 'user', 'message': {'role': 'user', 'content': text}}


def reply(harness, when):
    if harness == 'codex':
        return {'timestamp': when, 'type': 'response_item',
                'payload': {'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': 'Done.'}]}}
    return {'timestamp': when, 'type': 'assistant', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': 'Done.'}]}}


def leading(harness, when):
    """Rows the tools write before a turn's prompt: turn start, injected context, a queued prompt."""
    if harness == 'codex':
        return [{'timestamp': when, 'type': 'event_msg', 'payload': {'type': 'task_started'}},
                {'timestamp': when, 'type': 'turn_context', 'payload': {}},
                {'timestamp': when, 'type': 'response_item',
                 'payload': {'type': 'message', 'role': 'developer', 'content': [{'type': 'input_text', 'text': 'rules'}]}},
                prompt(harness, '<environment_context>cwd</environment_context>', when)]
    return [{'timestamp': when, 'type': 'queue-operation', 'operation': 'enqueue', 'content': PASS}]


@pytest.fixture(params=['claude', 'codex'])
def session(tmp_path, request):
    harness = request.param
    home = tmp_path / 'home'
    if harness == 'codex':
        transcript = home / '.codex/sessions/2026/12/06' / f'rollout-2026-12-06T00-00-00-{SESSION}.jsonl'
    else:
        transcript = home / '.claude/projects/-work' / f'{SESSION}.jsonl'
    transcript.parent.mkdir(parents=True)
    env = {key: value for key, value in os.environ.items()
           if key not in {'CLAUDE_CONFIG_DIR', 'CODEX_HOME', 'HANDOFF_TIMER_DIR', 'HIPPOCAMPUS_HARNESS',
                          'CODEX_THREAD_ID', 'HIPPOCAMPUS_CONFIG', 'CHECKLIST_STATE_DIR'}}
    env |= {'HOME': str(home), 'XDG_CONFIG_HOME': str(tmp_path / 'config'), 'XDG_DATA_HOME': str(tmp_path / 'data'),
            'HANDOFF_STATE_DIR': str(tmp_path / 'state/handoffs'), 'HANDOFF_LEDGER_DIR': str(tmp_path / 'ledger'),
            'HANDOFF_COMPACT_STATE_DIR': str(tmp_path / 'compact'), 'CLAUDE_CODE_ENTRYPOINT': 'cli'}

    def write(*rows):
        meta = [{'type': 'session_meta', 'payload': {'id': SESSION, 'source': 'cli'}}] if harness == 'codex' else []
        transcript.write_text(''.join(json.dumps(row) + '\n' for row in meta + list(rows)))

    def due(*extra, enrolled=None, last_pass=None):
        command = [sys.executable, str(ENGINE), 'durable-due', '--session-id', SESSION, '--harness', harness,
                   '--enrolled', enrolled or ago(hours=24), *extra]
        if last_pass:
            command += ['--last-pass', last_pass]
        result = subprocess.run(command, env=env, text=True, capture_output=True, timeout=30)
        return result.returncode, json.loads(result.stdout) if result.stdout.strip() else result.stderr

    return harness, write, due, env, tmp_path


def test_quiet_session_with_activity_since_its_last_pass_is_idle_due(session):
    harness, write, due, *_ = session
    write(prompt(harness, 'Fix the parser', ago(minutes=70)), reply(harness, ago(minutes=60)))
    code, answer = due(last_pass=ago(hours=2))
    assert code == 0
    assert answer['due'] == 'idle' and answer['excluded'] is None
    assert answer['last_activity_at'] is not None


def test_recent_activity_inside_four_hours_is_not_due(session):
    harness, write, due, *_ = session
    write(prompt(harness, 'Fix the parser', ago(minutes=20)), reply(harness, ago(minutes=10)))
    assert due(last_pass=ago(hours=1))[1]['due'] is None


def test_busy_session_gets_an_active_pass_four_hours_after_its_last_pass(session):
    harness, write, due, *_ = session
    write(prompt(harness, 'Fix the parser', ago(minutes=20)), reply(harness, ago(minutes=10)))
    assert due(last_pass=ago(hours=4, minutes=5))[1]['due'] == 'active'
    assert due(enrolled=ago(hours=4, minutes=5))[1]['due'] == 'active'


def test_no_activity_since_the_last_pass_gets_no_pass_even_after_four_hours(session):
    harness, write, due, *_ = session
    write(prompt(harness, 'Fix the parser', ago(hours=6)), reply(harness, ago(hours=5, minutes=50)))
    code, answer = due(last_pass=ago(hours=5))
    assert code == 0 and answer['due'] is None


def test_session_enrolled_after_its_only_activity_is_idle_due(session):
    harness, write, due, *_ = session
    write(prompt(harness, 'Fix the parser', ago(minutes=70)), reply(harness, ago(minutes=60)))
    code, answer = due(enrolled=ago(minutes=55))
    assert code == 0
    assert answer['due'] == 'idle' and answer['excluded'] is None
    assert answer['last_activity_at'] is not None


def test_session_enrolled_after_its_activity_is_not_due_until_quiet(session):
    harness, write, due, *_ = session
    write(prompt(harness, 'Fix the parser', ago(minutes=12)), reply(harness, ago(minutes=10)))
    assert due('--idle-minutes', '50', enrolled=ago(minutes=5))[1]['due'] is None


def test_activity_before_a_pass_is_not_new_even_with_an_older_enrollment(session):
    harness, write, due, *_ = session
    write(prompt(harness, 'Fix the parser', ago(hours=6)), reply(harness, ago(hours=5, minutes=50)))
    assert due(enrolled=ago(hours=7), last_pass=ago(hours=5))[1]['due'] is None


def test_session_with_no_activity_is_never_due(session):
    harness, write, due, *_ = session
    write()
    code, answer = due(enrolled=ago(hours=24))
    assert code == 0 and answer['due'] is None


def test_a_pass_turn_is_never_activity(session):
    harness, write, due, *_ = session
    real = [prompt(harness, 'Fix the parser', ago(hours=6)), reply(harness, ago(hours=5, minutes=55))]
    # The pass ran recently, after a last-pass record 5 hours old: its own turns
    # would make the session look active and due if they counted.
    write(*real, prompt(harness, PASS, ago(minutes=10)), reply(harness, ago(minutes=5)))
    answer = due(last_pass=ago(hours=5))[1]
    assert answer['due'] is None
    assert answer['last_activity_at'] == real[1]['timestamp'][:19] + 'Z'
    relayed = f'<hc from="t1 scheduler">{PASS}</hc>'
    write(*real, prompt(harness, relayed, ago(minutes=10)), reply(harness, ago(minutes=5)))
    assert due(last_pass=ago(hours=5))[1]['due'] is None


LOADERS = [
    'Base directory for this skill: /fixture/skills/checkpoint\n# Checkpoint\nRun the checkpoint.',
    'Skill /hippocampus:checkpoint is already loaded above; instructions unchanged. Arguments: durable',
    'Skill /hippocampus:checkpoint was loaded earlier (see the invoked-skills reminder above); this is a NEW '
    'invocation — follow those instructions now, including any setup steps. Arguments: durable',
]
# A skill loaded without arguments gets the same notices with no Arguments: tail.
LOADERS += [loader.removesuffix(' Arguments: durable') for loader in LOADERS[1:]]
CLAUDE_LOADERS = LOADERS + [
    '(Re-invocation of /hippocampus:checkpoint — the skill instructions were previously loaded; '
    'the arguments or dynamic output below are new.)',
    'A previously unseen skill-load notice.',
]


def skill_load(harness, text, when):
    row = prompt(harness, text, when)
    if harness == 'claude':
        row.update(isMeta=True, sourceToolUseID='load')
    return row


def tool_result(harness, when):
    if harness == 'codex':
        return {'timestamp': when, 'type': 'response_item',
                'payload': {'type': 'function_call_output', 'call_id': 'load', 'output': 'loaded'}}
    return {'timestamp': when, 'type': 'user', 'message': {'role': 'user', 'content': [
        {'type': 'tool_result', 'tool_use_id': 'load', 'content': 'loaded'}]}}


@pytest.mark.parametrize('text', [
    PASS,
    f'<hc from="t1 scheduler">{PASS}</hc>',
    f'<pasted_content id="fixture">\n{PASS}\n</pasted_content>',
    f'<pasted_content id="fixture">\n<hc from="t1 scheduler">{PASS}</hc>\n</pasted_content>',
])
@pytest.mark.parametrize('pass_count', [1, 3])
def test_wrapped_passes_preserve_prior_activity(session, text, pass_count):
    harness, write, due, *_ = session
    real = [prompt(harness, 'Fix the parser', ago(hours=10)), reply(harness, ago(hours=9))]
    rows = list(real)
    for hours in (3, 2, 1)[:pass_count]:
        sent = ago(hours=hours)
        rows += [*leading(harness, sent), prompt(harness, text, sent),
                 skill_load(harness, LOADERS[0], sent), tool_result(harness, sent), reply(harness, sent)]
        write(*rows)
        # The pass record precedes all scheduled rows. Without exclusion, each
        # threshold would admit those rows as fresh idle or active activity.
        for idle_minutes in ('17', '600'):
            code, answer = due('--idle-minutes', idle_minutes, '--active-hours', '3',
                               last_pass=ago(hours=8))
            assert code == 0
            assert answer['last_activity_at'] == real[-1]['timestamp'][:19] + 'Z'
            assert answer['due'] is None


@pytest.mark.parametrize('loader', CLAUDE_LOADERS)
@pytest.mark.parametrize('elapsed_hours', [1, 6])
def test_skill_load_does_not_rearm_a_pass(session, loader, elapsed_hours):
    harness, write, due, *_ = session
    if harness == 'codex' and loader not in LOADERS:
        pytest.skip('Claude-specific notices')
    real = [prompt(harness, 'Fix the parser', ago(hours=10)), reply(harness, ago(hours=9))]
    sent = ago(hours=elapsed_hours, minutes=5)
    write(*real, *leading(harness, sent), prompt(harness, PASS, sent),
          skill_load(harness, loader, ago(hours=elapsed_hours, minutes=4)),
          tool_result(harness, ago(hours=elapsed_hours, minutes=3)),
          reply(harness, ago(hours=elapsed_hours)))
    for _ in range(2):
        code, answer = due('--idle-minutes', '17', '--active-hours', '3', last_pass=sent)
        assert code == 0
        assert answer['last_activity_at'] == real[-1]['timestamp'][:19] + 'Z'
        assert answer['due'] is None


def test_relayed_pass_with_multiple_skill_loads_has_no_activity(session):
    harness, write, due, *_ = session
    sent = ago(hours=6)
    write(*leading(harness, sent), prompt(harness, f'<hc from="t1 scheduler">{PASS}</hc>', sent),
          *(skill_load(harness, loader, ago(hours=5, minutes=55)) for loader in LOADERS),
          tool_result(harness, ago(hours=5, minutes=50)), reply(harness, ago(hours=5)))
    code, answer = due('--idle-minutes', '17', '--active-hours', '3', last_pass=sent)
    assert code == 0
    assert answer['last_activity_at'] is None and answer['due'] is None


@pytest.mark.parametrize('loader', CLAUDE_LOADERS)
def test_several_passes_in_a_row_stay_quiet(session, loader):
    harness, write, due, *_ = session
    if harness == 'codex' and loader not in LOADERS:
        pytest.skip('Claude-specific notices')
    real = [prompt(harness, 'Fix the parser', ago(hours=10)), reply(harness, ago(hours=9))]
    rows = list(real)
    for hours in (3, 2, 1):
        sent = ago(hours=hours)
        rows += [*leading(harness, sent), prompt(harness, PASS, sent), skill_load(harness, loader, sent),
                 tool_result(harness, sent), reply(harness, sent)]
        write(*rows)
        code, answer = due('--idle-minutes', '17', '--active-hours', '3', last_pass=sent)
        assert code == 0
        assert answer['last_activity_at'] == real[-1]['timestamp'][:19] + 'Z'
        assert answer['due'] is None


@pytest.mark.parametrize('text', ['Please review the skill loading code',
    f'<pasted_content id="fixture">Please review this note.\n{PASS}\n</pasted_content>',
    '/hippocampus:checkpoint durable',
    '<command-message>hippocampus:checkpoint</command-message>\n'
    '<command-name>/hippocampus:checkpoint</command-name>\n<command-args>durable</command-args>'])
@pytest.mark.parametrize('after_pass', [False, True])
def test_real_work_and_manual_checkpoint_commands_restore_activity(session, text, after_pass):
    harness, write, due, *_ = session
    before = [prompt(harness, f'<pasted_content id="fixture">{PASS}</pasted_content>', ago(hours=6)),
              skill_load(harness, LOADERS[0], ago(hours=5, minutes=59)),
              reply(harness, ago(hours=5, minutes=58))] if after_pass else []
    real = [prompt(harness, text, ago(minutes=2)), reply(harness, ago(minutes=1))]
    write(*before, *real)
    for flags, expected in [(('--idle-minutes', '17', '--active-hours', '8'), None),
                            (('--idle-minutes', '17', '--active-hours', '3'), 'active'),
                            (('--idle-minutes', '0.5', '--active-hours', '8'), 'idle')]:
        code, answer = due(*flags, last_pass=ago(hours=6))
        assert code == 0
        assert answer['last_activity_at'] == real[-1]['timestamp'][:19] + 'Z'
        assert answer['due'] == expected


@pytest.mark.parametrize('loader', CLAUDE_LOADERS)
def test_loader_text_outside_a_pass_does_not_suppress_work(session, loader):
    harness, write, due, *_ = session
    real = [skill_load(harness, loader, ago(minutes=30)), reply(harness, ago(minutes=25))]
    write(*real)
    code, answer = due('--idle-minutes', '17', last_pass=ago(hours=1))
    assert code == 0 and answer['due'] == 'idle'
    assert answer['last_activity_at'] == real[-1]['timestamp'][:19] + 'Z'


def test_a_real_prompt_after_a_pass_is_activity_again(session):
    harness, write, due, *_ = session
    write(prompt(harness, PASS, ago(hours=3)), reply(harness, ago(hours=2, minutes=55)),
          prompt(harness, 'Now review the change', ago(minutes=55)), reply(harness, ago(minutes=52)))
    assert due(last_pass=ago(hours=3))[1]['due'] == 'idle'


def test_one_idle_pass_per_quiet_period(session):
    harness, write, due, *_ = session
    real = [*leading(harness, ago(minutes=75)), prompt(harness, 'Fix the parser', ago(minutes=75)),
            reply(harness, ago(minutes=60))]
    write(*real)
    assert due(last_pass=ago(hours=3))[1]['due'] == 'idle'
    # The scheduler records the pass when it sends; the pass's leading rows land after that.
    sent = ago(minutes=55)
    write(*real, *leading(harness, ago(minutes=54)), prompt(harness, PASS, ago(minutes=54)), reply(harness, ago(minutes=50)))
    answer = due(last_pass=sent)[1]
    assert answer['due'] is None
    assert answer['last_activity_at'] == real[-1]['timestamp'][:19] + 'Z'


def test_trailing_rows_after_real_work_are_activity(session):
    harness, write, due, *_ = session
    lead = leading(harness, ago(minutes=55))
    write(prompt(harness, 'Fix the parser', ago(hours=2)), reply(harness, ago(hours=2)), *lead)
    assert due(last_pass=ago(hours=3))[1]['last_activity_at'] == lead[-1]['timestamp'][:19] + 'Z'
    write(prompt(harness, PASS, ago(hours=2)), reply(harness, ago(hours=2)), *lead)
    assert due(last_pass=ago(hours=3))[1]['last_activity_at'] is None


@pytest.mark.parametrize('injected', ['<user_instructions>be brief</user_instructions>', '<turn_aborted>',
                                      '<subagent_notification>done</subagent_notification>'])
def test_injected_codex_rows_are_not_prompts(session, injected):
    harness, write, due, *_ = session
    if harness != 'codex':
        pytest.skip('Codex writes these as user rows')
    write(prompt(harness, 'Fix the parser', ago(hours=6)), reply(harness, ago(hours=6)),
          prompt(harness, PASS, ago(minutes=10)), prompt(harness, injected, ago(minutes=8)), reply(harness, ago(minutes=5)))
    assert due(last_pass=ago(hours=5))[1]['due'] is None


def test_thresholds_are_inclusive(session):
    harness, write, due, *_ = session
    idle = 23  # Test-controlled threshold; defaults may change without breaking this boundary check.
    write(prompt(harness, 'Fix the parser', ago(minutes=idle)))
    assert due('--idle-minutes', str(idle), last_pass=ago(hours=1))[1]['due'] == 'idle'
    write(prompt(harness, 'Fix the parser', ago(minutes=idle - 1, seconds=30)))
    assert due('--idle-minutes', str(idle), last_pass=ago(hours=1))[1]['due'] is None
    assert due('--idle-minutes', str(idle), last_pass=ago(hours=4))[1]['due'] == 'active'
    assert due('--idle-minutes', str(idle), last_pass=ago(hours=3, minutes=59, seconds=30))[1]['due'] is None


def test_thresholds_are_flags(session):
    harness, write, due, *_ = session
    write(prompt(harness, 'Fix the parser', ago(minutes=20)), reply(harness, ago(minutes=10)))
    assert due(last_pass=ago(hours=1))[1]['due'] is None
    assert due('--idle-minutes', '5', last_pass=ago(hours=1))[1]['due'] == 'idle'
    assert due('--active-hours', '0.5', last_pass=ago(hours=1))[1]['due'] == 'active'


def test_unattended_session_is_excluded(session):
    harness, write, due, env, tmp_path = session
    write(prompt(harness, 'Fix the parser', ago(minutes=70)))
    env['CHECKLIST_STATE_DIR'] = str(tmp_path / 'checklist')
    (tmp_path / 'checklist').mkdir()
    (tmp_path / 'checklist' / f'{SESSION}.unattended-wrap').write_text('{}')
    assert due()[1] == {'due': None, 'excluded': 'unattended', 'last_activity_at': None}


def test_unknown_activity_is_not_due_and_is_reported(session):
    *_, due, env, tmp_path = session
    code, answer = due()
    assert code == 1
    assert answer['due'] is None and 'activity unknown' in answer['error']


def test_bad_time_is_refused(session):
    harness, write, due, *_ = session
    write(prompt(harness, 'Fix the parser', ago(minutes=70)))
    code, error = due(enrolled='yesterday')
    assert code == 2 and 'ISO time with a timezone' in error


def test_pre_compaction_during_a_pass_still_writes_the_handoff(session):
    """Durable mode keeps the pre-compaction save: same handoff write, same output, no filing."""
    harness, write, _, env, tmp_path = session
    write(prompt(harness, 'Fix the parser', ago(hours=1)), prompt(harness, PASS, ago(minutes=1)))
    env['HIPPOCAMPUS_HARNESS'] = harness
    work = tmp_path / 'work'
    work.mkdir()
    transcript = next((tmp_path / 'home').rglob(f'*{SESSION}.jsonl'))
    payload = {'cwd': str(work), 'session_id': SESSION, 'transcript_path': str(transcript), 'trigger': 'auto'}
    result = subprocess.run([sys.executable, str(ENGINE), 'pre-compact'], input=json.dumps(payload),
                            env=env, text=True, capture_output=True, timeout=9)
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith('COMPACTION IMMINENT — pre-compaction checkpoint written to')
    handoff = json.loads(next((tmp_path / 'state/handoffs').glob('*.json')).read_text())
    assert handoff['trigger'] == 'pre-compact'
    assert not list((tmp_path / 'ledger').glob('settled-identities*'))


def test_quoted_notice_in_a_pass_is_real_activity(session):
    harness, write, due, *_ = session
    if harness == 'codex':
        pytest.skip('Codex preserves its existing prefix handling')
    real = prompt(harness, LOADERS[0], ago(minutes=55))
    write(prompt(harness, PASS, ago(hours=3)), real, reply(harness, ago(minutes=52)))
    assert due(last_pass=ago(hours=3))[1]['due'] == 'idle'
