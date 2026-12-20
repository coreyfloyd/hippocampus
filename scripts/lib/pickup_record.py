#!/usr/bin/env python3
"""Prepare agent-owned record reads and append only validated skill responses.

Reads a selected pickup report on stdin; copies its chain into the successor ledger.
Never executes a binding or writes to a user record store.
"""
import argparse
import json
import os
from pathlib import Path
import sys

from checklist import ask_binding, compose, has_ask_owner, load_profile, record_read_binding
import record_write
from record_read import verdict
from handoff import (ambient_session_id, carried_items, carry_limit, pickup_filing, record_pickup,
                     retained_session_items, session_item_identity, spill_line)


UNBOUND = 'No record read is bound.'


def line(report, text, provenance="validated: user profile and request preparation", source='record_read'):
    report['briefing'].append({'line': text, 'provenance': provenance, 'source': source})


def profile_path():
    """The user profile path, and whether it was configured explicitly."""
    configured = os.environ.get('CHECKLIST_USER_PROFILE')
    return (Path(configured) if configured else Path(
        os.environ.get('XDG_CONFIG_HOME', str(Path.home() / '.config'))) / 'hippocampus/checklist-profile.md'), bool(configured)


def inherited(session_id):
    """The successor's unsettled retained items that an earlier session produced, every copy.

    One identity can hold several copies; supplying only one would replace the others.
    """
    return [item for item in retained_session_items(session_id)
            if session_item_identity(item)[0] != session_id]


def filing_prerequisite(items):
    """The first missing prerequisite of the durable checkpoint's filing, or None."""
    path, configured = profile_path()
    if not (configured or path.exists() or path.is_symlink()):
        return f'no checklist user profile at {path}'
    try:
        profile = load_profile(path)
        compose([profile])
        writes = record_write.bindings(profile)
        ask = ask_binding(profile)
    except (OSError, ValueError, TypeError, AttributeError) as error:
        return 'no valid checklist user profile: ' + ' '.join(str(error).split())
    if not any(writes.values()):
        return 'no record writes in the checklist user profile'
    # Decisions and items with choices may need the user's approval, raised as an ask.
    if any(item.get('type') == 'decision' or item.get('choices') for item in items) and not has_ask_owner(ask):
        return 'no ask owner (ask.owner_agent or ask.routed_owner) for the inherited items that need an ask'
    return None


def settle_inherited(report, session_id):
    """Report the inherited carry size over the limit and, with pickup filing on, the items to file."""
    items = inherited(session_id)
    spilled = report.get('handoff', {}).get('spilled_count', 0)
    count = len({session_item_identity(item) for item in items})
    try:
        limit = carry_limit()
    except ValueError as error:
        line(report, 'Carry limit not checked: ' + str(error), 'validated: configuration read', 'carry_limit')
        limit = None
    if spilled:
        line(report, spill_line(spilled, limit).strip(),
             'validated: selected handoff spilled_count', 'spilled_items')
    if limit is not None and count > limit:
        sessions = len({item['session_id'] for item in items})
        line(report, f"Inherited carry size {count} from {sessions} earlier session{'s' if sessions != 1 else ''} "
             f"is over the carry limit {limit}. A durable checkpoint (checkpoint --durable) files them.",
             'validated: successor ledger and settled-identity store', 'carry_limit')
    try:
        enabled = pickup_filing()
    except ValueError as error:
        line(report, f'Pickup filing unavailable: {error}; every inherited item stays carried.',
             'validated: configuration read', 'pickup_filing')
        return
    if not enabled:
        return
    missing = filing_prerequisite(items) if items else None
    if missing:
        line(report, f'Pickup filing unavailable: {missing}; every inherited item stays carried.',
             'validated: user profile read', 'pickup_filing')
        return
    report['inherited_to_file'] = {'count': count, 'items': items}


def prepare(report, no_commitments=False):
    """Resolve only the user profile; a read never starts a checklist plan."""
    if report.get('source') != 'handoff' or 'error' in report:
        return report
    previous = report.pop('record_read', {})
    no_commitments = no_commitments or previous.get('commitments_skipped', False)
    report['briefing'] = [row for row in report['briefing']
                          if row.get('source') != 'record_read' and row['line'] != UNBOUND]
    if no_commitments:
        line(report, 'Commitments from record: skipped (--no-commitments)')
    path, configured = profile_path()
    try:
        # Only an absent default is configured-nothing. An explicit path that
        # cannot be read, including an unavailable link, is still configured.
        binding = None
        if configured or path.exists() or path.is_symlink():
            try:
                profile = load_profile(path)
                # Reuse checklist validation without executing any plan steps.
                compose([profile])
                binding = record_read_binding(profile)
            except (ValueError, TypeError, AttributeError) as error:
                raise ValueError(f'{path}: invalid profile: {error}') from error
    except (OSError, ValueError, TypeError, AttributeError) as error:
        line(report, 'record read unavailable: user profile: ' + ' '.join(str(error).split()))
        return report
    if binding is None:
        line(report, UNBOUND)
        return report
    handoff = report['handoff']
    references = []
    # Ticket pointers are typed anchors, not text mined from a transcript.
    loops = handoff['resume'].get('open_loops', [])
    if handoff.get('spilled_count'):
        # Spilled loops sit in the producing session's ledger, not the handoff.
        try:
            loops = [row['item'] for row in carried_items(handoff, handoff['subject'].get('session_id', ''))]
        except (OSError, ValueError) as error:
            line(report, 'Spilled items not read for ticket status: ' + ' '.join(str(error).split()))
    for loop in loops:
        anchor = loop.get('anchor') if isinstance(loop, dict) else None
        reference = anchor.get('ticket') if isinstance(anchor, dict) else None
        if isinstance(reference, str) and reference.strip() and reference not in references:
            references.append(reference)
    requests = {'ticket_status': {'kind': 'ticket_status', 'references': references}}
    if not no_commitments:
        requests['commitments'] = {
            'kind': 'commitments', 'session_id': handoff['subject'].get('session_id'),
            'repository': handoff['git'].get('repository_root') or handoff['subject']['working_directory'],
            'handoff': handoff}
    report['record_read'] = dict(command=binding['command'], requests=requests,
                                 commitments_skipped=no_commitments)
    for kind in requests:
        line(report, 'record read pending: ' + kind)
    return report


def complete(report, responses):
    """Each request succeeds independently; failed reads have no rows to render."""
    read = report.get('record_read')
    if not read:
        return report
    report['briefing'] = [row for row in report['briefing']
                          if not (row.get('source') == 'record_read'
                                  and row['line'].startswith('record read pending:'))]
    read['results'] = {}
    for kind, request in read['requests'].items():
        path = responses.get(kind)
        if path is None:
            line(report, 'record read unavailable: ' + kind + ': binding returned no response',
                 'validated: binding returned no response')
            continue
        try:
            text = path.read_text(encoding='utf-8')
            status, message = verdict(text, kind)
            if status:
                raise ValueError(message)
            response = json.loads(text)
            if kind == 'ticket_status' and set(request['references']) != {
                    row['reference'] for row in response['rows']}:
                raise ValueError('response does not cover exactly the requested references')
        except (OSError, UnicodeError, ValueError) as error:
            line(report, 'record read unavailable: ' + kind + ': ' + ' '.join(str(error).split()),
                 'validated: record-read response check')
            continue
        read['results'][kind] = response
        label = 'Tickets from record' if kind == 'ticket_status' else 'Commitments from record'
        if not response['rows']:
            line(report, label + ': none (validated empty response)',
                 'validated: record-read validator; binding reported no rows')
        for row in response['rows']:
            fields = ['reference', 'title', 'state', 'link']
            if kind == 'ticket_status':
                fields.append('latest_progress')
            line(report, label + ': ' + '; '.join(field + ': ' + row[field] for field in fields),
                 'validated: record-read validator and reference coverage; state reported by binding')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--no-commitments', action='store_true')
    parser.add_argument('--ticket-status', type=Path, help='raw skill response file')
    parser.add_argument('--commitments', type=Path, help='raw skill response file')
    parser.add_argument('--complete', action='store_true', help='finish even if neither skill returned output')
    args = parser.parse_args()
    report = json.load(sys.stdin)
    session_id = None
    if not (args.complete or args.ticket_status is not None or args.commitments is not None):
        if report.get('source') == 'handoff' and 'error' not in report:
            try:
                session_id = ambient_session_id()
                closed = record_pickup(report['handoff_path'], report['handoff'], session_id)
                if closed:
                    # Carried items closed for a terminal disposition are reported, never silent.
                    report['terminal_closed'] = closed
            except (OSError, ValueError) as error:
                report.update(error='chain_copy_failed', message=str(error))
                print(json.dumps(report, ensure_ascii=False, indent=2))
                return 1
    report = prepare(report, args.no_commitments)
    if session_id:
        settle_inherited(report, session_id)
    if args.complete or args.ticket_status is not None or args.commitments is not None:
        complete(report, {'ticket_status': args.ticket_status, 'commitments': args.commitments})
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
