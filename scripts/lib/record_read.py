#!/usr/bin/env python3
"""Validate a record-read response from stdin, without contacting the record."""
from __future__ import annotations

import argparse
import json
import sys

KINDS = ('ticket_status', 'commitments', 'open_ticket_search', 'waiting_status')
ROW_FIELDS = ('reference', 'title', 'state', 'link')
# The optional settlements of a commitments response: what the read itself filed or found finished.
IDENTITY_FIELDS = ('session_id', 'produced_at', 'type', 'text')
SETTLEMENT_DISPOSITIONS = ('filed', 'dropped', 'done')


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate field {key}')
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError('malformed JSON: non-JSON constant ' + value)


def _fields(value, required, location):
    missing = sorted(set(required) - set(value))
    extra = sorted(set(value) - set(required))
    if missing:
        raise ValueError(f'{location}: missing fields {", ".join(missing)}')
    if extra:
        raise ValueError(f'{location}: unknown fields {", ".join(extra)}')


def _settlements(value):
    if not isinstance(value, list):
        raise ValueError('settlements must be an array')
    identities = set()
    for index, row in enumerate(value):
        location = f'settlements[{index}]'
        if not isinstance(row, dict):
            raise ValueError(f'{location} must be an object')
        _fields(row, ('identity', 'disposition', 'destination'), location)
        identity = row['identity']
        if not isinstance(identity, dict):
            raise ValueError(f'{location}.identity must be an object')
        _fields(identity, IDENTITY_FIELDS, location + '.identity')
        for field, text in [*((f'identity.{name}', identity[name]) for name in IDENTITY_FIELDS),
                            ('destination', row['destination'])]:
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f'{location}.{field} must be a non-empty string')
        if row['disposition'] not in SETTLEMENT_DISPOSITIONS:
            raise ValueError(f'{location}.disposition must be one of ' + ', '.join(SETTLEMENT_DISPOSITIONS))
        key = tuple(identity[name] for name in IDENTITY_FIELDS)
        if key in identities:
            raise ValueError(f'{location}: duplicate identity')
        identities.add(key)


def verdict(text, expected=None):
    """Return (exit status, verdict); an explicit binding error has status 2."""
    try:
        try:
            response = json.loads(text, object_pairs_hook=_object, parse_constant=_reject_constant)
        except json.JSONDecodeError:
            raise ValueError('malformed JSON') from None
        if not isinstance(response, dict):
            raise ValueError('response must be an object')
        kind = response.get('kind')
        if kind == 'error':
            _fields(response, ('kind', 'reason'), 'error')
            reason = response['reason']
            if not isinstance(reason, str) or not reason.strip():
                raise ValueError('error.reason must be a non-empty string')
            # A verdict is always one line, including a multi-line binding reason.
            return 2, 'error: ' + ' '.join(reason.split())
        if kind not in KINDS:
            raise ValueError('unknown shape: kind must be ticket_status, commitments, open_ticket_search, waiting_status, or error')
        if expected is not None and kind != expected:
            raise ValueError(f'expected {expected}, got {kind}')
        optional = ('settlements',) if kind == 'commitments' and 'settlements' in response else ()
        _fields(response, ('kind', 'rows', *optional), kind)
        if optional:
            _settlements(response['settlements'])
        rows = response['rows']
        if not isinstance(rows, list):
            raise ValueError('rows must be an array')
        fields = (*ROW_FIELDS, 'latest_progress') if kind == 'ticket_status' else ROW_FIELDS
        references = set()
        for index, row in enumerate(rows):
            location = f'rows[{index}]'
            if not isinstance(row, dict):
                raise ValueError(f'{location} must be an object')
            row_fields = (*fields, 'answer') if kind == 'waiting_status' and 'answer' in row else fields
            _fields(row, row_fields, location)
            if 'answer' in row and (not isinstance(row['answer'], str) or not row['answer'].strip()):
                raise ValueError(f'{location}.answer must be non-empty text')
            for field in fields:
                if not isinstance(row[field], str):
                    raise ValueError(f'{location}.{field} must be a string')
                blank_allowed = field == 'latest_progress' or (
                    kind == 'ticket_status' and row['state'] == 'not_found' and field in ('title', 'link'))
                if not blank_allowed and not row[field].strip():
                    raise ValueError(f'{location}.{field} must be non-empty')
            if row['reference'] in references:
                raise ValueError(f'{location}: duplicate reference {row["reference"]}')
            if kind == 'open_ticket_search' and row['state'] != 'open':
                raise ValueError(f'{location}.state must be open')
            if kind == 'waiting_status' and row['state'] not in ('pending', 'answered', 'resolved', 'ambiguous', 'not_found'):
                raise ValueError(f'{location}.state is not a waiting state')
            references.add(row['reference'])
        return 0, 'valid'
    except (ValueError, RecursionError) as error:
        return 1, 'invalid: ' + str(error)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expect', choices=KINDS, help='require the response kind for this request')
    args = parser.parse_args(argv)
    try:
        status, message = verdict(sys.stdin.read(), args.expect)
    except (OSError, UnicodeError):
        status, message = 1, 'invalid: cannot read JSON input'
    print(message)
    return status


if __name__ == '__main__':
    raise SystemExit(main())
