#!/usr/bin/env python3
"""Run an attended setup read probe; commitments can create real asks."""
import argparse
import json
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--allow-ask-writes', action='store_true',
                        help='user explicitly permitted real ask writes for this probe')
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    request = sys.stdin.read()
    payload = json.loads(request)
    if not isinstance(payload, dict) or payload.get('kind') not in (
            'commitments', 'ticket_status', 'waiting_status', 'open_ticket_search'):
        raise ValueError('probe requires a record-read request kind')
    if payload['kind'] == 'commitments' and not args.allow_ask_writes:
        raise ValueError('permission required: this commitments probe can create real asks')
    command = args.command[1:] if args.command[:1] == ['--'] else args.command
    if not command:
        raise ValueError('probe requires an executable read-skill invocation')
    return subprocess.run(command, input=request, text=True).returncode


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
