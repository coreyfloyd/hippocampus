"""Activity is evidence, independent of scheduler enrollment and exclusions."""
import json
import subprocess
import sys

import pytest

from test_durable_due import ENGINE, SESSION, PASS, ago, prompt, reply, session


def activity(session, last_pass=None):
    harness, _, _, env, _ = session
    command = [sys.executable, str(ENGINE), 'activity', '--session-id', SESSION, '--harness', harness]
    if last_pass:
        command += ['--last-pass', last_pass]
    result = subprocess.run(command, env=env, text=True, capture_output=True, timeout=30)
    return result.returncode, json.loads(result.stdout)


def test_first_pass_and_strict_boundary(session):
    harness, write, *_ = session
    when = ago(hours=8)
    write(prompt(harness, 'Implement the parser', when), reply(harness, when))
    assert activity(session)[1]['activity'] == 'new'
    assert activity(session, ago(hours=9))[1]['changed'] is True
    answer = activity(session, when)[1]
    assert answer['activity'] == 'unchanged' and answer['changed'] is False
    assert answer['last_activity_at'] == when
    assert activity(session, ago(hours=7))[1]['changed'] is False


@pytest.mark.parametrize('maintenance', [PASS, 'Keep-warm wake: check', 'Timed checkpoint: check'])
@pytest.mark.parametrize('shape', ['native', 'event'])
def test_maintenance_then_work_then_unknown(session, maintenance, shape):
    harness, write, _, _, tmp_path = session
    def incoming(text, when, loader=False):
        row = prompt(harness, text, when)
        if harness == 'codex' and shape == 'event':
            row = {'timestamp': when, 'type': 'event_msg',
                   'payload': {'type': 'user_message', 'message': text}}
        if harness == 'claude' and loader:
            row.update(isMeta=True, sourceToolUseID='skill-load')
        return row
    before, boundary, after = ago(hours=3), ago(hours=2), ago(hours=1)
    real = incoming('Implement the parser', before)
    write(real)
    assert activity(session)[1]['activity'] == 'new'
    rows = [real, incoming(maintenance, after),
            incoming('Base directory for this skill: /skills/checkpoint', after, True),
            reply(harness, after)]
    write(*rows)
    assert activity(session, boundary)[1]['activity'] == 'unchanged'
    write(*rows, incoming('Review the parser', after))
    assert activity(session, boundary)[1]['activity'] == 'new'
    transcript = next((tmp_path / 'home').rglob(f'*{SESSION}.jsonl'))
    transcript.unlink()
    code, answer = activity(session, boundary)
    assert code == 1 and answer['activity'] == 'unknown'
    assert answer['changed'] is None and answer['error']
    transcript.mkdir()  # A located path that cannot be read as a transcript.
    code, unreadable = activity(session, boundary)
    assert code == 1 and unreadable['activity'] == 'unknown'
    assert str(transcript) in unreadable['error']


def test_empty_transcript_proves_no_work(session):
    _, write, *_ = session
    write()
    assert activity(session)[1] == {'activity': 'unchanged', 'changed': False,
                                   'last_activity_at': None, 'error': None}


def test_installed_activity_command(session):
    harness, write, _, env, tmp_path = session
    write(prompt(harness, 'Implement the parser', ago(hours=1)))
    install = subprocess.run(['bash', str(ENGINE.parents[2] / 'install.sh')],
                             env=env, text=True, capture_output=True, timeout=60)
    assert install.returncode == 0, install.stdout + install.stderr
    installed = tmp_path / 'home/.local/share/hippocampus/current/scripts/lib/handoff.py'
    result = subprocess.run([sys.executable, str(installed), 'activity', '--session-id', SESSION,
                             '--harness', harness], env=env, text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['activity'] == 'new'
