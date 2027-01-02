"""Controlled guard process boundaries and self-started pass deadlines."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts/lib' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize('provider', ['claude', 'codex'])
def test_crossings_across_concurrent_processes(tmp_path, provider):
    source = '''
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location('handoff', sys.argv[1])
h = importlib.util.module_from_spec(spec); spec.loader.exec_module(h)
h.is_interactive = lambda p: True
h.remember_transcript = lambda p: None
h.maintenance_only = lambda *a: False
h.transcript_usage = lambda *a: (int(sys.argv[4]), 100)
h.resolve_path = lambda *a: '/handoff'
h._lookup.prompt_reminder = lambda *a: None
os.environ['HANDOFF_STATE_DIR'] = sys.argv[2]
os.environ['HIPPOCAMPUS_HARNESS'] = sys.argv[5]
h.context_guard({'session_id': sys.argv[3], 'transcript_path': sys.argv[6],
                 'controller_owned': {'true': True, 'false': False, 'missing': None}.get(sys.argv[7], sys.argv[7])})
'''
    transcript = tmp_path / 'transcript'
    transcript.write_text(' ' * (512 * 1024))

    def invoke(session='one', usage=80, owned='false'):
        return subprocess.run([sys.executable, '-B', '-c', source,
                               str(ROOT / 'scripts/lib/handoff.py'), str(tmp_path / 'state'),
                               session, str(usage), provider, str(transcript), owned],
                              text=True, capture_output=True, check=True).stdout

    with ThreadPoolExecutor(max_workers=4) as pool:
        outputs = list(pool.map(lambda _: invoke(), range(8)))
    assert sum('CONTEXT USAGE' in out for out in outputs) == 1
    assert invoke() == ''
    assert invoke(usage=49) == ''
    assert 'CONTEXT USAGE' in invoke()
    controlled = invoke('two', owned='true')
    assert 'CONTEXT USAGE' in controlled
    assert 'handoff_checkpoint' in controlled and '/clear' not in controlled
    assert 'fresh session' not in controlled
    for invalid in ('missing', 'invalid'):
        session = 'ownership-' + invalid
        assert 'CONTEXT USAGE' in invoke(session, owned=invalid)
        assert invoke(session, owned=invalid) == ''
        assert invoke(session, usage=49, owned=invalid) == ''
        assert 'CONTEXT USAGE' in invoke(session, owned=invalid)


def test_deadline_preserves_progress_and_never_launches_retry(tmp_path, monkeypatch):
    runner = load('context_checkpoint')
    state = tmp_path / 'pass.json'
    saved = tmp_path / 'handoff'
    saved.write_text('saved despite lint failure')
    runner.save(state, {'deadline': 300, 'status': 'active', 'completed': [], 'incomplete': []})
    monkeypatch.setattr(runner.time, 'monotonic', lambda: 301)
    start = Mock()
    monkeypatch.setattr(runner.subprocess, 'Popen', start)
    result = runner.run(state, [{'argv': ['never-start']}])
    assert result['status'] == 'stopped: five-minute limit'
    runner.run(state, [{'argv': ['never-retry']}])
    start.assert_not_called()
    assert saved.read_text() == 'saved despite lint failure'


def test_stalled_operation_is_cancelled(tmp_path, monkeypatch):
    runner = load('context_checkpoint')
    path = tmp_path / 'pass.json'
    runner.save(path, {'deadline': 300, 'status': 'active', 'completed': [], 'incomplete': []})
    monkeypatch.setattr(runner.time, 'monotonic', lambda: 299)
    process = Mock(pid=123)
    process.wait.side_effect = [subprocess.TimeoutExpired('stall', 1), 0]
    monkeypatch.setattr(runner.subprocess, 'Popen', Mock(return_value=process))
    kill = Mock()
    monkeypatch.setattr(runner.os, 'killpg', kill)
    result = runner.run(path, [{'argv': ['stall']}, {'argv': ['not-run']}])
    assert result['status'] == 'stopped: five-minute limit'
    assert process.wait.call_args_list[0].kwargs['timeout'] == 1
    kill.assert_called_with(123, runner.signal.SIGKILL)
    assert len(result['incomplete']) == 2


@pytest.mark.parametrize('field,value', [('kind', 'bad'), ('produced_at', 'bad'), ('total', -1)])
def test_close_outcome_diagnostic_names_index(field, value):
    h = load('handoff')
    row = dict(kind='epic', state='open', title='Example', triggering_ticket='example/thing#1',
               produced_at='2026-01-01T00:00:00+00:00', done=0, total=1)
    row[field] = value
    with pytest.raises(ValueError, match=r'resume.close_outcomes\[0\]\.' + field):
        h.validate_ticket_facts({'close_outcomes': [row]})


def test_failed_lint_stops_without_discarding_written_handoff(tmp_path, monkeypatch):
    runner = load('context_checkpoint')
    path = tmp_path / 'pass.json'
    runner.save(path, {'deadline': 300, 'status': 'active', 'completed': [], 'incomplete': []})
    monkeypatch.setattr(runner.time, 'monotonic', lambda: 10)
    process = Mock(pid=123)
    process.wait.return_value = 1
    start = Mock(return_value=process)
    monkeypatch.setattr(runner.subprocess, 'Popen', start)
    monkeypatch.setattr(runner.os, 'killpg', Mock())
    result = runner.run(path, [{'argv': ['write-and-lint']}, {'argv': ['file']}])
    assert result['completed'][0]['exit_code'] == 1
    assert result['incomplete'] == [{'argv': ['file']}]
    runner.run(path, [{'argv': ['retry']}])
    assert start.call_count == 1


@pytest.mark.parametrize('error', [FileNotFoundError('missing executable'),
                                   PermissionError('not executable'),
                                   ValueError('embedded null byte')])
def test_launch_failure_preserves_progress_and_stops_retry(tmp_path, monkeypatch, error):
    runner = load('context_checkpoint')
    path = tmp_path / 'pass.json'
    runner.save(path, {'deadline': 300, 'status': 'active', 'completed': [], 'incomplete': []})
    monkeypatch.setattr(runner.time, 'monotonic', lambda: 10)
    process = Mock(pid=123)
    process.wait.return_value = 0
    start = Mock(side_effect=[process, error])
    monkeypatch.setattr(runner.subprocess, 'Popen', start)
    monkeypatch.setattr(runner.os, 'killpg', Mock())
    steps = [{'argv': ['save']}, {'argv': ['cannot-launch']}, {'argv': ['file']}]
    with pytest.raises(type(error)):
        runner.run(path, steps)
    state = json.loads(path.read_text())
    assert state['status'] == 'stopped: steps[1].argv could not launch'
    assert state['completed'] == [{'argv': ['save'], 'exit_code': 0}]
    assert state['incomplete'] == steps[1:]
    assert runner.run(path, [{'argv': ['replacement']}]) == state
    assert start.call_count == 2
