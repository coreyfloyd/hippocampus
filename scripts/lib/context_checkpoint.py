#!/usr/bin/env python3
"""Five-minute command budget for a context-nudge checkpoint, shared by both tools."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


def save(path, state):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(state))
    temporary.replace(path)


def run(path, steps):
    state = json.loads(path.read_text())
    if state['status'] != 'active':
        return state
    state['incomplete'] = steps
    if time.monotonic() >= state['deadline']:
        state['status'] = 'stopped: five-minute limit'
        save(path, state)
        return state
    for index, step in enumerate(steps):
        remaining = state['deadline'] - time.monotonic()
        if remaining <= 0:
            state['status'] = 'stopped: five-minute limit'
            break
        if (not isinstance(step, dict) or not isinstance(step.get('argv'), list)
                or not step['argv'] or not all(isinstance(x, str) for x in step['argv'])):
            raise ValueError(f'steps[{index}].argv must be a nonempty string array')
        state['incomplete'] = steps[index:]
        save(path, state)
        # Commands inherit neither a shell nor permission to outlive this pass.
        try:
            process = subprocess.Popen(step['argv'], start_new_session=True)
        except (OSError, ValueError):
            state['status'] = f'stopped: steps[{index}].argv could not launch'
            save(path, state)
            raise
        try:
            code = process.wait(timeout=max(0.001, state['deadline'] - time.monotonic()))
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            state['status'] = 'stopped: five-minute limit'
            save(path, state)
            break
        finally:
            # Also cancel descendants left by a command which already exited.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        state['completed'].append({'argv': step['argv'], 'exit_code': code})
        state['incomplete'] = steps[index + 1:]
        if code:
            state['status'] = 'stopped: operation failed; inspect output for lint failure'
        save(path, state)
        if code:
            break
    else:
        state['status'] = 'completed'
    save(path, state)
    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('begin', 'run', 'status'))
    parser.add_argument('--state', required=True, type=Path)
    args = parser.parse_args()
    args.state.parent.mkdir(parents=True, exist_ok=True)
    with args.state.with_suffix('.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.operation == 'begin':
            # Exclusive creation prevents a repeated begin from renewing the budget.
            with args.state.open('x') as handle:
                json.dump({'deadline': time.monotonic() + 300, 'status': 'active',
                           'completed': [], 'incomplete': ['pass not submitted']}, handle)
        if args.operation == 'run':
            steps = json.load(sys.stdin)
            if not isinstance(steps, list):
                raise ValueError('steps must be an array')
            state = run(args.state, steps)
        else:
            state = json.loads(args.state.read_text())
            if state['status'] == 'active' and time.monotonic() >= state['deadline']:
                state['status'] = 'stopped: five-minute limit'
                save(args.state, state)
        print(json.dumps(state))
        return 0 if state['status'] in ('active', 'completed') else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError) as error:
        print(f'context checkpoint: {error}; preserve saved progress and report incomplete work', file=sys.stderr)
        sys.exit(1)
