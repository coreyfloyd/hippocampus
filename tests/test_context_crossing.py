"""Controlled guard crossings and self-started checkpoint deadlines."""
import json
import os
import signal
from pathlib import Path
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts/lib'))
import handoff as h


@pytest.fixture
def guard(tmp_path, monkeypatch):
    monkeypatch.setenv('HANDOFF_TIMER_DIR', str(tmp_path / 'state'))
    monkeypatch.setattr(h, 'checkpoint_boot_id', lambda: 'controlled-boot')
    monkeypatch.setattr(h, 'is_interactive', lambda p: True)
    monkeypatch.setattr(h, 'remember_transcript', lambda p: None)
    monkeypatch.setattr(h, 'maintenance_only', lambda *a: False)
    monkeypatch.setattr(h._lookup, 'prompt_reminder', lambda p: '')
    transcript = tmp_path / 'transcript'
    transcript.write_text(' ' * (512 * 1024))
    monkeypatch.setattr(h, 'transcript_usage', lambda *a: (80, 100))
    return {'session_id': 'one', 'transcript_path': str(transcript)}


@pytest.mark.parametrize('provider', ['claude', 'codex'])
def test_crossings(guard, monkeypatch, capsys, provider):
    monkeypatch.setenv('HIPPOCAMPUS_HARNESS', provider)
    for _ in range(3):
        h.context_guard(guard)
    assert capsys.readouterr().out.count('CONTEXT USAGE') == 1
    h.context_guard(dict(guard, session_id='two', controller_owned=True))
    text = capsys.readouterr().out
    assert 'CONTEXT USAGE' in text and '/clear' not in text and 'fresh session' not in text
    monkeypatch.setattr(h, 'transcript_usage', lambda *a: (49, 100))
    h.context_guard(guard)
    monkeypatch.setattr(h, 'transcript_usage', lambda *a: (50, 100))
    h.context_guard(guard)
    assert capsys.readouterr().out.count('CONTEXT USAGE') == 1


def test_processes_share_warning_state(guard):
    # Separate interpreters share only the persisted lock and state.
    script = '''import sys
sys.path.insert(0, sys.argv[1])
import handoff as h
h.is_interactive=lambda p: True
h.remember_transcript=lambda p: None
h.maintenance_only=lambda *a: False
h._lookup.prompt_reminder=lambda p: ''
h.transcript_usage=lambda *a: (80,100)
import json
h.context_guard(json.loads(sys.argv[2]))
'''
    def invoke(_):
        return subprocess.run([sys.executable, '-c', script, str(Path(h.__file__).parent),
                               json.dumps(guard)], capture_output=True, text=True, check=True).stdout
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert ''.join(pool.map(invoke, range(8))).count('CONTEXT USAGE') == 1


@pytest.mark.parametrize('provider', ['claude', 'codex'])
@pytest.mark.parametrize('value', [None, 'true', 'false', 'invalid'])
def test_save_reminder_setting(guard, capsys, monkeypatch, provider, value):
    monkeypatch.setenv('HIPPOCAMPUS_HARNESS', provider)
    monkeypatch.delenv('HIPPOCAMPUS_SAVE_REMINDER', raising=False)
    if value is not None:
        monkeypatch.setenv('HIPPOCAMPUS_SAVE_REMINDER', value)
    h.context_guard(guard)
    result = capsys.readouterr()
    if value == 'false':
        assert result.out == result.err == ''
        with pytest.raises(ValueError, match='shown save reminder'):
            h.checkpoint_pass('one', None, begin=True)
        assert not h.timer_file('one', '.checkpoint-pass.json').exists()
        assert not h.read_json(str(h.timer_file('one', '.context-guard.json'))).get('pass_started')
    else:
        assert 'handoff_checkpoint' in result.out
        assert ('HIPPOCAMPUS_SAVE_REMINDER' in result.err) == (value == 'invalid')
        assert h.checkpoint_pass('one', None, begin=True) == 0
    h.context_guard(guard)
    assert capsys.readouterr().err == ''


@pytest.mark.parametrize('provider', ['claude', 'codex'])
@pytest.mark.parametrize('value', [True, False, 'invalid'])
def test_leftover_ownership_is_ignored(guard, capsys, monkeypatch, provider, value):
    monkeypatch.setenv('HIPPOCAMPUS_HARNESS', provider)
    monkeypatch.setenv('HIPPOCAMPUS_CONTROLLER_OWNED', str(value).lower())
    guard['controller_owned'] = value
    h.atomic_write(str(h.timer_file('one', '.context-guard.json')),
                   {'warned': False, 'controller_owned': value})
    h.context_guard(guard)
    result = capsys.readouterr()
    assert 'handoff_checkpoint' in result.out and result.err == ''
    assert all(word not in result.out for word in ('/clear', 'restart', 'fresh session'))
    assert 'controller_owned' not in h.read_json(str(h.timer_file('one', '.context-guard.json')))
    assert h.checkpoint_pass('one', None, begin=True) == 0


def test_deadline_includes_preparation_and_prevents_retry(guard, monkeypatch):
    h.context_guard(guard)
    clock = [100.0]
    monkeypatch.setattr(h.time, 'monotonic', lambda: clock[0])
    assert h.checkpoint_pass('one', None, begin=True) == 0
    clock[0] = 401.0
    assert h.checkpoint_pass('one', []) == 124
    receipt = h.read_json(str(h.timer_file('one', '.checkpoint-pass.json')))
    assert receipt['stopped'] and 'five-minute' in receipt['reason']
    with pytest.raises(ValueError):
        h.checkpoint_pass('one', None, begin=True)


def test_blocking_operation_cancelled_preserves_saved_state(guard, monkeypatch, tmp_path):
    h.context_guard(guard)
    h.checkpoint_pass('one', None, begin=True)
    saved = tmp_path / 'saved'
    saved.write_text('valid prior handoff')
    class Child:
        pid = 12345
        def wait(self, timeout=None):
            if timeout is not None:
                raise subprocess.TimeoutExpired('controlled', timeout)
            return -9
    monkeypatch.setattr(h.subprocess, 'Popen', lambda *a, **kw: Child())
    killed = []
    monkeypatch.setattr(h.os, 'killpg', lambda pid, sig: killed.append(pid))
    assert h.checkpoint_pass('one', [{'label': 'lint', 'argv': ['controlled']}]) == 124
    assert killed and saved.read_text() == 'valid prior handoff'
    receipt = h.read_json(str(h.timer_file('one', '.checkpoint-pass.json')))
    assert receipt['incomplete'] == ['lint'] and receipt['completed'] == []


@pytest.mark.parametrize('outcome,field', [(None, 'close_outcomes[0]'),
    ({'kind': 'wrong'}, 'close_outcomes[0].kind')])
def test_indexed_rejection(outcome, field):
    with pytest.raises(ValueError, match='close_outcomes') as error:
        h.validate_ticket_facts({'close_outcomes': [outcome]})
    assert field in str(error.value)


@pytest.mark.parametrize('cancel_during', ['spawn', 'wait'])
def test_runner_cancellation_stops_operation_and_persists_receipt(guard, monkeypatch, cancel_during):
    h.context_guard(guard)
    h.checkpoint_pass('one', None, begin=True)
    previous = signal.getsignal(signal.SIGTERM)
    killed = []
    reaped = []

    class Child:
        pid = 12345

        def wait(self, timeout=None):
            if timeout is not None:
                signal.raise_signal(signal.SIGTERM)
            reaped.append(self.pid)
            return -9

    def spawn(*args, **kwargs):
        if cancel_during == 'spawn':
            signal.raise_signal(signal.SIGTERM)
        return Child()

    monkeypatch.setattr(h.subprocess, 'Popen', spawn)
    monkeypatch.setattr(h.os, 'killpg', lambda pid, sig: killed.append((pid, sig)))
    with pytest.raises(SystemExit) as error:
        h.checkpoint_pass('one', [{'label': 'filing', 'argv': ['controlled']}])
    assert error.value.code == 128 + signal.SIGTERM
    assert killed == [(Child.pid, signal.SIGKILL)] and reaped == [Child.pid]
    assert signal.getsignal(signal.SIGTERM) == previous
    receipt = h.read_json(str(h.timer_file('one', '.checkpoint-pass.json')))
    assert receipt['stopped'] and 'interrupted' in receipt['reason']
    assert receipt['incomplete'] == ['filing'] and receipt['completed'] == []
    with pytest.raises(ValueError):
        h.checkpoint_pass('one', [])


@pytest.mark.parametrize('boot_id', ['new-boot', None])
def test_reboot_or_unavailable_clock_stops_pass(guard, monkeypatch, boot_id):
    h.context_guard(guard)
    monkeypatch.setattr(h.time, 'monotonic', lambda: 10000.0)
    h.checkpoint_pass('one', None, begin=True)
    monkeypatch.setattr(h.time, 'monotonic', lambda: 1.0)
    monkeypatch.setattr(h, 'checkpoint_boot_id', lambda: boot_id)
    def forbidden(*args, **kwargs):
        pytest.fail('untrusted deadline must not launch an operation')
    monkeypatch.setattr(h.subprocess, 'Popen', forbidden)
    assert h.checkpoint_pass('one', [{'label': 'filing', 'argv': ['controlled']}]) == 124
    receipt = h.read_json(str(h.timer_file('one', '.checkpoint-pass.json')))
    assert receipt['stopped'] and 'boot identity' in receipt['reason']
    assert receipt['incomplete'] == ['filing'] and receipt['completed'] == []
    with pytest.raises(ValueError):
        h.checkpoint_pass('one', [])


@pytest.mark.parametrize('steps,expected', [
    (None, 'checkpoint-pass.steps must be an array'),
    ([{'label': 'lint', 'argv': []}], 'steps[0].argv'),
    ([{'label': 'filing', 'argv': ['missing']}], 'controlled launch failure'),
])
def test_operation_errors_save_terminal_reason(guard, monkeypatch, steps, expected):
    h.context_guard(guard)
    h.checkpoint_pass('one', None, begin=True)
    def fail_launch(*args, **kwargs):
        raise OSError('controlled launch failure')
    monkeypatch.setattr(h.subprocess, 'Popen', fail_launch)
    with pytest.raises((ValueError, OSError)):
        h.checkpoint_pass('one', steps)
    receipt = h.read_json(str(h.timer_file('one', '.checkpoint-pass.json')))
    assert receipt['stopped'] and expected in receipt['reason']
    assert receipt['incomplete'] and receipt['completed'] == []
    with pytest.raises(ValueError):
        h.checkpoint_pass('one', [])


@pytest.mark.parametrize('provider', ['claude', 'codex'])
def test_boot_permission_refuses_before_admission(guard, monkeypatch, capsys, provider):
    monkeypatch.setenv('HIPPOCAMPUS_HARNESS', provider)
    h.context_guard(guard)
    monkeypatch.undo()
    monkeypatch.setenv('HANDOFF_TIMER_DIR', str(Path(guard['transcript_path']).parent / 'state'))
    monkeypatch.setattr(h.sys, 'platform', 'darwin')
    def denied(*args, **kwargs):
        raise subprocess.CalledProcessError(1, args[0], stderr='Operation not permitted')
    monkeypatch.setattr(h.subprocess, 'check_output', denied)
    with pytest.raises(ValueError, match='admission refused'):
        h.checkpoint_pass('one', None, begin=True)
    diagnostic = capsys.readouterr().err
    assert '/usr/sbin/sysctl -n kern.bootsessionuuid' in diagnostic
    assert 'Operation not permitted' in diagnostic and 'permission' in diagnostic
    assert not h.read_json(str(h.timer_file('one', '.context-guard.json'))).get('pass_started')
    assert not h.timer_file('one', '.checkpoint-pass.json').exists()


@pytest.mark.parametrize('suffix', ['.schedule.lock', '.checkpoint-pass.json', '.context-guard.json'])
def test_state_permission_refuses_before_consumption(guard, monkeypatch, suffix):
    h.context_guard(guard)
    target = h.timer_file('one', suffix)
    if suffix == '.schedule.lock':
        original = Path.open
        def denied(path, *args, **kwargs):
            if path == target:
                raise PermissionError(1, 'open: Operation not permitted', str(path))
            return original(path, *args, **kwargs)
        monkeypatch.setattr(Path, 'open', denied)
    else:
        original = h.atomic_write
        def denied(path, *args, **kwargs):
            if path == str(target):
                raise PermissionError(1, 'atomic write: Operation not permitted', path)
            return original(path, *args, **kwargs)
        monkeypatch.setattr(h, 'atomic_write', denied)
    with pytest.raises(ValueError, match='HANDOFF_TIMER_DIR') as error:
        h.checkpoint_pass('one', None, begin=True)
    assert str(target) in str(error.value)
    assert not h.read_json(str(h.timer_file('one', '.context-guard.json'))).get('pass_started')
    assert not h.timer_file('one', '.checkpoint-pass.json').exists()


def test_missing_boot_identity_does_not_consume_pass(guard, monkeypatch):
    h.context_guard(guard)
    monkeypatch.setattr(h, 'checkpoint_boot_id', lambda: None)
    with pytest.raises(ValueError, match='admission refused'):
        h.checkpoint_pass('one', None, begin=True)
    assert not h.timer_file('one', '.checkpoint-pass.json').exists()
    assert not h.read_json(str(h.timer_file('one', '.context-guard.json'))).get('pass_started')
    monkeypatch.setattr(h, 'checkpoint_boot_id', lambda: 'controlled-boot')
    assert h.checkpoint_pass('one', None, begin=True) == 0
    assert h.checkpoint_pass('one', []) == 0


@pytest.mark.parametrize('provider', ['claude', 'codex'])
def test_disabled_reminder_refuses_previously_shown_pass(guard, monkeypatch, provider):
    monkeypatch.setenv('HIPPOCAMPUS_HARNESS', provider)
    h.context_guard(guard)
    monkeypatch.setenv('HIPPOCAMPUS_SAVE_REMINDER', 'false')
    with pytest.raises(ValueError, match='shown save reminder'):
        h.checkpoint_pass('one', None, begin=True)
    assert not h.timer_file('one', '.checkpoint-pass.json').exists()
    assert not h.read_json(str(h.timer_file('one', '.context-guard.json'))).get('pass_started')
