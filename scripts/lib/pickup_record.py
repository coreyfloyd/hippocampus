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

from checklist import (UNFILED, ask_binding, compose, explicit_retention, has_ask_owner, load_profile, owed_ask_identity, owed_ask_required, owed_ticket_destination, owned_ask,
                       record_read_binding)
import record_write
from record_read import verdict
from handoff import (_session_item_rows, ambient_session_id, carried_items, carry_identity, carry_limit,
                     loop_receipt_identity, pickup_filing, append_ledger, ask_links, receipt_key, record_pickup, retained_session_items,
                     session_item_identity, settle_session_items, settled_identities, settlement_receipt,
                     spill_line, write_settlement_receipts)


UNBOUND = 'No record read is bound.'


def line(report, text, provenance="validated: user profile and request preparation", source='record_read'):
    report['briefing'].append({'line': text, 'provenance': provenance, 'source': source})


def profile_path():
    """The user profile path, and whether it was configured explicitly."""
    configured = os.environ.get('CHECKLIST_USER_PROFILE')
    return (Path(configured) if configured else Path(
        os.environ.get('XDG_CONFIG_HOME', str(Path.home() / '.config'))) / 'hippocampus/checklist-profile.md'), bool(configured)


def settled_key(item, handoff):
    """The identity a settlement receipt names for this item, else None."""
    if not isinstance(item, dict):
        return None
    return carry_identity(item) or receipt_key(loop_receipt_identity(item, handoff))


def without_settled_texts(next_action, loops, handoff, settled):
    """The wrap's unfiled-items line without the items settled since it was written."""
    if not (isinstance(next_action, str) and next_action.startswith(UNFILED)):
        return next_action
    # The line names spilled items too, which only the producing session's ledger still holds.
    ledger, _ = _session_item_rows(handoff['subject'].get('session_id') or '')
    copies = [*loops, *(item for items in ledger.values() for item in items)]
    remaining = {}
    for item in copies:
        if isinstance(item, dict) and isinstance(item.get('context'), str) and not settled(item):
            key = settled_key(item, handoff) or json.dumps(item, sort_keys=True)
            remaining.setdefault(key, item['context'])
    return UNFILED + '; '.join(remaining.values()) if remaining else 'Session finished.'



def drop_settled(report, store=None):
    """Leave items with a settlement receipt out of everything this pickup shows, requests or files."""
    if report.get('source') != 'handoff' or 'error' in report:
        return
    handoff = report['handoff']
    if store is None:
        store = settled_identities()

    kept = {settled_key(entry.get('item'), handoff) for entry in handoff.get('filing', {}).get('items', [])
            if isinstance(entry, dict) and explicit_retention(entry)}

    def settled(item):
        return settled_key(item, handoff) not in kept and settled_key(item, handoff) in store

    gone, renamed = set(), {}
    written = handoff['resume'].get('open_loops')
    written = list(written) if isinstance(written, list) else []
    for resume in (handoff['resume'], report.get('resume') or {}):
        before = resume.get('next_action')
        after = without_settled_texts(before, written, handoff, settled)
        if after != before:
            resume['next_action'] = renamed[before] = after
        loops = resume.get('open_loops')
        if isinstance(loops, list):
            gone.update(prefix + json.dumps(loop, ensure_ascii=False) for loop in loops if settled(loop)
                        for prefix in ('', 'Commitments from handoff: '))
            resume['open_loops'] = [loop for loop in loops if not settled(loop)]
    filing = handoff.get('filing')
    if isinstance(filing, dict) and isinstance(filing.get('items'), list):
        filing['items'] = [row for row in filing['items']
                           if not (isinstance(row, dict) and settled(row.get('item')))]
    report['briefing'] = [dict(row, line=renamed[row['line']]) if row['line'] in renamed else row
                          for row in report['briefing'] if row['line'] not in gone]
    pending = report.get('inherited_to_file')
    if pending:
        items = [item for item in pending['items'] if not settled(item)]
        if items:
            report['inherited_to_file'] = {'count': len({session_item_identity(item) for item in items}),
                                           'items': items}
        else:
            del report['inherited_to_file']


def settle_from_record(report, rows):
    """A receipt for each settlement naming an item of the handoff read; any other changes nothing.

    A ticket alone does not settle owed work whose ask is still missing.
    """
    if not rows:
        return
    session_id = ambient_session_id()
    if not session_id:
        line(report, 'Settlements from record: not applied; no current session id',
             'validated: environment read')
        return
    handoff = report['handoff']
    try:
        items = {}
        for copy_ in carried_items(handoff, handoff['subject'].get('session_id', '')):
            key = settled_key(copy_['item'], handoff)
            if key:
                items.setdefault(key, copy_['item'])
        store = settled_identities()
        receipts, matched, outcomes = [], [], []
        for row in rows:
            identity, disposition, destination = row['identity'], row['disposition'], row['destination']
            key = receipt_key(identity)
            named = f"{disposition}: {destination}: {identity['text']}"
            item = items.get(key)
            if item is None:
                outcomes.append(('already settled; nothing changed: ' if key in store
                                 else 'matched no item of the handoff; nothing changed: ') + named)
            elif any(
                    explicit_retention(entry) and settled_key(entry.get('item'), handoff) == key
                    for entry in handoff.get('filing', {}).get('items', [])):
                outcomes.append('explicitly retained; nothing changed: ' + named)
            elif disposition == 'dropped' and key[2] not in ('progress', 'open_loop', 'artifact', 'untyped_loop', 'empty_loop'):
                outcomes.append('protected item cannot be dropped; nothing changed: ' + named)
            elif disposition == 'filed' and owed_ask_required(item) and owed_ticket_destination(item, destination):
                outcomes.append('owed work still has no ask, which a ticket alone does not replace; '
                                'nothing changed: ' + named)
            else:
                dropped = disposition == 'dropped'
                reason = (f'dropped by the record read: {destination}' if dropped
                          else f'{disposition}, as the record read reported')
                receipt = settlement_receipt(item, session_id, disposition, reason,
                                             None if dropped else destination, handoff=handoff)
                if receipt:
                    receipts.append(receipt)
                    matched.append(item)
                    outcomes.append('settled ' + named)
                else:
                    outcomes.append('matched no item of the handoff; nothing changed: ' + named)
        # Receipts first: the ledger marks only what the machine's store now holds.
        write_settlement_receipts(receipts)
        settle_session_items(matched, session_id)
    except (OSError, ValueError) as error:
        line(report, 'Settlements from record: not applied: ' + ' '.join(str(error).split()),
             'validated: settled-identity store write')
        return
    for outcome in outcomes:
        line(report, 'Settlement from record ' + outcome, 'validated: record-read validator and handoff identity')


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
    fresh = []
    for item in items:
        if item.get('original_request'):
            try:
                key = record_write.identity(item)
                if item['original_request'].get('request', {}).get('identity') == owed_ask_identity(key):
                    key = owed_ask_identity(key)
                record_write.prepare_ask_request({}, item, {}, key=key)
            except (OSError, ValueError, AttributeError) as error:
                return 'original request proof unavailable: ' + str(error)
        else:
            fresh.append(item)
    owed = [item for item in fresh if profile.get('owed_asks')
            and item.get('type') in ('progress', 'open_loop', 'commitment')]
    if owed:
        if not ask:
            return 'missing ask binding for inherited owed work'
        if not has_ask_owner(ask) and not all(owned_ask(item, ask).get('owner_agent') for item in owed):
            return 'no ask owner for inherited owed work'
    # Native capture proposals and applied lessons can ask without choices.
    asks = [item for item in fresh if not record_write.user_decision(item)
            and (item.get('choices') or item.get('applied') or item.get('proposed') or item.get('user_fact'))]
    if asks and not ask:
        return 'missing ask binding for inherited items that need an ask'
    if not has_ask_owner(ask) and any(not owned_ask(item, ask).get('owner_agent') for item in asks):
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
    links = ask_links(handoff['resume'], handoff['subject'].get('session_id', ''))
    references = list(dict.fromkeys(link['ask'] for link in links
                                   if isinstance(link, dict) and isinstance(link.get('ask'), str)))
    if references:
        requests['waiting_status'] = {'kind': 'waiting_status', 'references': references}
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
            if kind in ('ticket_status', 'waiting_status') and set(request['references']) != {
                    row['reference'] for row in response['rows']}:
                raise ValueError('response does not cover exactly the requested references')
        except (OSError, UnicodeError, ValueError) as error:
            line(report, 'record read unavailable: ' + kind + ': ' + ' '.join(str(error).split()),
                 'validated: record-read response check')
            continue
        read['results'][kind] = response
        if kind == 'waiting_status':
            answered = {row['reference'] for row in response['rows'] if row['state'] in ('answered', 'resolved')}
            session = ambient_session_id()
            if session:
                for reference in answered:
                    append_ledger(session, {'kind': 'ask_link_settled', 'ask': reference})
                for resume in (report['handoff']['resume'], report.get('resume', {})):
                    resume['ask_links'] = [link for link in resume.get('ask_links', [])
                                           if not (isinstance(link, dict) and link.get('ask') in answered)]
                report['briefing'] = [row for row in report['briefing']
                                      if not (row['line'].startswith('Ask from handoff: ')
                                              and any(json.dumps(ref) in row['line'] for ref in answered))]
        if kind == 'commitments':
            settle_from_record(report, response.get('settlements'))
            drop_settled(report)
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
    parser.add_argument('--refresh-only', action='store_true')
    parser.add_argument('--no-commitments', action='store_true')
    parser.add_argument('--ticket-status', type=Path, help='raw skill response file')
    parser.add_argument('--waiting-status', type=Path, help='raw waiting status response file')
    parser.add_argument('--commitments', type=Path, help='raw skill response file')
    parser.add_argument('--complete', action='store_true', help='finish even if neither skill returned output')
    args = parser.parse_args()
    report = json.load(sys.stdin)
    if args.refresh_only:
        drop_settled(report)
        print(json.dumps(report, ensure_ascii=False))
        return 0
    session_id = None
    if not (args.complete or args.ticket_status is not None or args.commitments is not None or args.waiting_status is not None):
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
        drop_settled(report)
    report = prepare(report, args.no_commitments)
    if session_id:
        settle_inherited(report, session_id)
    if args.complete or args.ticket_status is not None or args.commitments is not None or args.waiting_status is not None:
        complete(report, {'ticket_status': args.ticket_status, 'commitments': args.commitments, 'waiting_status': args.waiting_status})
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
