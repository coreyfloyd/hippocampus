"""File a running interactive session using the shared checklist contracts."""
from __future__ import annotations

import copy
import json
import re
from datetime import timedelta
from pathlib import Path

import checklist
import filing_catchup
import record_read

KEEP_WINDOW = timedelta(days=7)
OVERDUE_TEXT = 100  # Characters of an item's text on its overdue line.


def publication_request(report):
    """Only this executing package supplies its version; an unknown version proves no support."""
    request = {'operation': 'report', 'kind': 'durable_checkpoint', 'report': report}
    try:
        version = (Path(__file__).resolve().parents[2] / 'VERSION').read_text().strip()
    except (OSError, UnicodeError):
        return request
    if re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version):
        request['package_version'] = version
    return request


def publication_settlements(module, request, response, report, data, session_id, *, owed_asks=None,
                           filing_rows=()):
    """Reconcile supported publication evidence, never using carried commands as authority."""
    rows = response.get('settlements')
    if rows is None:
        return []
    version = request.get('package_version', '')
    if (request.get('operation') != 'report' or request.get('kind') != 'durable_checkpoint'
            or not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version)
            or tuple(map(int, version.split('.'))) < (0, 23, 0)):
        return []
    record_read._settlements(rows)
    judgments = {row['index']: row for row in filing_rows}
    items = {module.carry_identity(item): item for item in report['unfiled']}
    entries = {}
    for entry in report.get('items', []):
        entries.setdefault(module.carry_identity(entry['item']), []).append(entry)
    kept = {module.carry_identity(row['item']) for row in report.get('items', [])
            if checklist.explicit_retention(row)}
    accepted, receipts = [], []
    for row in rows:
        key = module.receipt_key(row['identity'])
        item = items.get(key)
        covered = entries.get(key)
        if item is None or not covered or key in kept:
            continue
        entry = covered[-1]
        disposition, destination = row['disposition'], row['destination']
        if disposition == 'dropped' and item.get('type') not in ('progress', 'open_loop', 'artifact'):
            continue
        try:
            # Publication proof resolves filing failures, never the filing policy's refusals.
            for candidate in covered:
                source, rule, binding = candidate['item'], candidate.get('rule'), candidate.get('binding')
                if source.get('applied') and not checklist.evidence_settlement(rule, source) and rule != 'R3':
                    raise ValueError('an applied lesson\'s ask files under R3')
                if binding in checklist.record_write.KINDS:
                    checklist.record_write.check_request(binding, source, candidate)
                    if owed_asks and rule in checklist.OWED_RULES and type(candidate.get('owed')) is not bool:
                        raise ValueError('missing owed judgment')
                if source.get('user_fact') and binding != 'ask':
                    checklist.knowledge.user_answer(source, candidate, saving=disposition != 'dropped')
        except ValueError:
            continue
        ask_receipt = None
        owed_ask = entry.get('files_ask') or checklist.owed_ask_required(item, enabled=owed_asks)
        direct_ask = (entry.get('binding') == 'ask' and entry.get('rule') == 'R3'
                      and disposition != 'dropped')
        if direct_ask and 'original_request' not in item:
            # No saved request, so nothing to look up; a delivered ask still awaits its capture.
            if item.get('delivered_ask') and item.get('type') in ('lesson', 'knowledge') and not item.get('applied'):
                continue
            direct_ask = False
        if owed_ask or direct_ask:
            if disposition != 'filed' or 'original_request' not in item:
                continue
            try:
                payload = checklist.ask_payload(item, data['subject'])
                key_ask = checklist.record_write.identity(item)
                if owed_ask:
                    key_ask = checklist.owed_ask_identity(key_ask)
                # prepare verifies this exact proof against the original local writer ledger.
                proof = checklist.record_write.prepare_ask_request(
                    payload['original_request']['binding'], payload, {'original_request': payload['original_request']},
                    key=key_ask)
                found = checklist.record_write.invoke(proof['binding'], proof['request'])
                if found.get('status') != 'found':
                    continue
                ask_receipt = checklist.record_write.receipt(found, key_ask)
                checklist.require_ask_receipt(proof['binding'], ask_receipt, payload, required_owner=True)
                if destination != ask_receipt['destination']:
                    continue
            except (OSError, ValueError, KeyError, TypeError):
                continue
        elif disposition != 'dropped' and destination not in (
                entry.get('destination'), item.get('delivered_ask'), checklist.record_write.ticket_anchor(item)):
            continue
        receipt = module.settlement_receipt(item, session_id, disposition,
            destination if disposition == 'dropped' else 'confirmed during durable checkpoint publication',
            None if disposition == 'dropped' else destination)
        if not receipt:
            continue
        needs_capture = direct_ask and item.get('type') in ('lesson', 'knowledge') and not item.get('applied')
        if not needs_capture:
            receipts.append(receipt)
        accepted.append((item, covered, row, ask_receipt))
    # A durable receipt precedes ledger and handoff filtering, so retries cannot resurrect it.
    module.write_settlement_receipts(receipts)
    settled = {module.receipt_key(r['identity']) for r in receipts}
    module.settle_session_items([item for item, *_ in accepted
                                 if module.carry_identity(item) in settled], session_id)
    for item, covered, evidence, ask_receipt in accepted:
        for entry in covered:
            if entry.get('error'):
                label = entry['item']['context']
                error = None
                if entry.get('status') == 'read failed':
                    error = f"{label}: read failed: {entry['error']}"
                elif (checklist.evidence_settlement(entry.get('rule'), entry['item'])
                        and judgments.get(entry['index'], {}).get('status') in ('filed', 'dropped')
                        and entry['error'] == 'R1 requires destination naming the evidence'):
                    error = f"{label}: missing R1 destination evidence"
                elif entry.get('ask_source'):
                    if entry.get('ask_status') != 'filed':
                        error = f"{label}: {entry['error']}"
                elif (entry.get('binding') in (*checklist.record_write.KINDS, 'ask')
                      and entry.get('status') not in ('unbound', 'filed')
                      and not (entry.get('native_step') in checklist.NATIVE and entry.get('ask_status') == 'filed')
                      and entry['index'] in judgments):
                    binding = entry.get('binding')
                    status = entry.get('status')
                    write = ' write'
                    if binding in checklist.record_write.KINDS:
                        if judgments[entry['index']].get('status') not in ('pending', 'filed'):
                            write = ''
                    else:
                        status = 'failed'
                    error = f"{label}: {'ask' if entry.get('ask_status') else binding}{write} {status}: {entry['error']}"
                failure_lists = [report['errors']]
                if not entry.get('ask_source'):
                    failure_lists.append(data.get('filing', {}).get('failures', []))
                for errors in failure_lists:
                    if error in errors:
                        errors.remove(error)
            entry.pop('error', None)
            entry.pop('missing_binding', None)
            entry.update(status='dropped' if evidence['disposition'] == 'dropped' else 'filed',
                         settlement=evidence)
            if ask_receipt:
                entry.update(ask_status='filed', ask_receipt=ask_receipt)
                if entry.get('binding') == 'ask':
                    entry['receipt'] = ask_receipt
                    if item.get('type') in ('lesson', 'knowledge') and not item.get('applied'):
                        entry.update(status='pending', reason='Ask delivered; awaiting native capture receipt')
                        item['delivered_ask'] = ask_receipt['destination']
            elif evidence['disposition'] == 'dropped':
                entry.update(binding=None, reason=evidence['destination'])
        if ask_receipt:
            checklist.note_owed_ask_filed(item)
            link = {'ask': ask_receipt['destination'], 'ticket': covered[-1].get('ask_ticket')}
            module.append_ledger(session_id, {'kind': 'ask_link', 'link': link})
    if accepted:
        report['unfiled'] = [item for item in report['unfiled'] if module.carry_identity(item) not in settled]
        report['filed'] = [row for row in report.get('items', []) if row['status'] == 'filed']
        data['resume']['open_loops'] = report['unfiled']
        if str(report.get('next_action', '')).startswith(checklist.UNFILED):
            report['next_action'] = (checklist.UNFILED + '; '.join(item['context'] for item in report['unfiled'])
                                     if report['unfiled'] else 'Session finished.')
            data['resume']['next_action'] = report['next_action']
        data['resume']['ask_links'] = module.ask_links(data['resume'], session_id)
        module.atomic_write(module.resolve_path(data['subject']['working_directory'], session_id),
                            module.spill_handoff(data, session_id))
    return accepted


def acknowledged_receipt(row, ask):
    """The receipt of a pending row's delivered ask, its identity and owner validated, else None."""
    if row.get('status') != 'pending' or row.get('ask_status') != 'filed':
        return None
    native = row.get('binding') == 'ask' and row.get('native_step') in checklist.NATIVE
    if not native and row.get('ask_source') != 'writer':
        return None
    receipt = row.get('receipt') if native else row.get('ask_receipt')
    try:
        checklist.require_ask_receipt(ask, receipt, row.get('ask') or row['item'], required_owner=True)
        checklist.record_write.receipt({'receipt': receipt}, checklist.record_write.identity(row['item']))
    except ValueError:
        return None
    return receipt


def row_succeeded(row, ask):
    """Explicit retention or an acknowledged approval route can succeed without saving the item."""
    if checklist.explicit_retention(row):
        return True
    if row.get('status') == 'filed' or (row.get('status') == 'dropped' and row.get('binding') is None):
        return True
    # A writer's scope question is delivered, but the record write it replaces did not happen.
    return row.get('ask_source') != 'writer' and acknowledged_receipt(row, ask) is not None


def record_delivered_asks(module, loops, rows, ask):
    """Record each delivered ask on every carried copy of its item; return their identities.

    An item with no session-item identity has it on its own written copy.
    """
    handed = set()
    for row in rows:
        receipt = acknowledged_receipt(row, ask)
        if receipt is None:
            continue
        identity = module.session_item_identity(row['item'])
        if identity:
            handed.add(identity)
        unmarked = module.without_carry_marks(row['item'])
        for loop in loops:
            same = (module.session_item_identity(loop) == identity if identity
                    else module.without_carry_marks(loop) == unmarked)
            if same and not module.delivered_ask(loop):
                loop[module.DELIVERED_ASK] = receipt['destination']
    return handed


def settled_rows(positions, rows):
    """Rows index the loops as supplied. Follow each to its index in the written loops.

    ``positions`` is the checkpoint's own map from each supplied position to its written
    index, None for an item it dropped as settled (such as on a retry), and its loop. Returns the rows to
    file, the items already settled, and the rows skipped with their reason.
    """
    if not isinstance(rows, list):
        return rows, [], []
    result, settled, skipped = [], [], []
    for row in rows:
        index = row.get('index') if isinstance(row, dict) else None
        if type(index) is not int or index < 0:
            result.append(row)
        elif positions is None:
            skipped.append({'row': row, 'reason': 'the checkpoint could not map supplied positions to written loops'})
        elif index >= len(positions):
            result.append(row)  # Out of range: filing validation refuses it.
        elif positions[index][0] is None:
            settled.append(positions[index][1])
        else:
            result.append(dict(row, index=positions[index][0]))
    return result, settled, skipped


def subset(data, rows):
    """Keep the items without a filing row out of the pass; they stay carried unchanged.

    Returns the handoff holding only the rowed items, the rows re-indexed to it, and the
    items left out. Rows the pass would refuse anyway (a bad, repeated or out-of-range
    index) are returned unchanged, so the whole set is refused as before.
    """
    loops = data['resume']['open_loops']
    indices = [row.get('index') if isinstance(row, dict) else None for row in rows] if isinstance(rows, list) else None
    if (indices is None or any(type(i) is not int or not 0 <= i < len(loops) for i in indices)
            or len(set(indices)) != len(indices) or len(indices) == len(loops)):
        return data, rows, []
    rowed = sorted(indices)
    position = {old: new for new, old in enumerate(rowed)}
    left = [(index, loop) for index, loop in enumerate(loops) if index not in position]
    data = dict(data, resume=dict(data['resume'], open_loops=[loops[i] for i in rowed]))
    return data, [dict(row, index=position[row['index']]) for row in rows], left


def item_identity(loop):
    return ({'session_id': loop.get('session_id'), 'produced_at': loop.get('produced_at'),
             'type': loop.get('type'), 'text': loop.get('context')} if isinstance(loop, dict) else loop)


def keep_records(module, loops, rows, started_at):
    """The loops with the keep record each keep row gives its item, and the identities judged.

    A keep row needs a due date inside seven days of the item's first keep; a wait on
    another person or a delivered ask is exempt from the window. One bad row refuses the set.
    """
    records = {}
    for row in rows if isinstance(rows, list) else []:
        index = row.get('index') if isinstance(row, dict) else None
        if (type(index) is not int or not 0 <= index < len(loops) or not isinstance(loops[index], dict)
                or not checklist.explicit_retention(row)):
            continue  # Filing validation judges every other row.
        item, due = loops[index], module.calendar_date(row.get('due'))
        if due is None:
            raise ValueError(f'keep row {index} needs a due date (YYYY-MM-DD)')
        previous = module.keep_record(item)
        first_kept = min([started_at, *([previous['first_kept']] if previous else [])], key=module.keep_time)
        last = module.keep_time(first_kept).date() + KEEP_WINDOW
        if due > last and not module.outside_keep_window(item):
            raise ValueError(f'keep row {index} due {due} is later than {last}, '
                             f'{KEEP_WINDOW.days} days after the item was first kept')
        # Copies of one identity share one record; the earliest due holds.
        key = module.session_item_identity(item) or index
        records[key] = {'first_kept': first_kept, 'due': min(row['due'], records.get(key, row)['due']),
                        'reason': row.get('reason')}
    result = []
    for index, loop in enumerate(loops):
        record = records.get(module.session_item_identity(loop) or index)
        result.append(dict(loop, **{module.KEEP_RECORD: record}) if record else loop)
    return result, set(records)


def judge_carry(module, report, loops):
    """Fail a pass that leaves the carry over its limit, or leaves a kept item past its due date."""
    report['carry_size'] = len(loops)  # Written and spilled items alike.
    try:
        module.carry_limit_mode()
        limit = module.carry_limit()
    except ValueError as error:
        report['errors'].append(f'carry limit not checked: {error}')
    else:
        report['carry_limit'] = False if limit is None else limit
        if limit is not None and len(loops) > limit:
            report['errors'].append(f'carry size {len(loops)} is over the carry limit {limit}')
    today = module.keep_time(report['started_at']).date()
    overdue, lines = [], []
    for loop in loops:
        record = module.keep_record(loop)
        if not record or module.outside_keep_window(loop):
            continue
        # A date recorded while the item was a wait may reach past its window.
        window_end = module.keep_time(record['first_kept']).date() + KEEP_WINDOW
        due = module.calendar_date(record['due'])
        if min(due, window_end) < today:
            overdue.append(dict(item_identity(loop), due=record['due'], first_kept=record['first_kept']))
            text = ' '.join(loop['context'].split())
            if len(text) > OVERDUE_TEXT:
                text = text[:OVERDUE_TEXT] + '...'
            why = f'due {due}' if due < today else f"first kept {module.keep_time(record['first_kept']).date()}"
            lines.append(f'- {text} ({why})')
    if not overdue:
        return
    report['overdue'] = overdue
    report['errors'].append('\n'.join([f'overdue items: {len(overdue)}', *lines]))
    late = [{key: value for key, value in row.items() if key not in ('due', 'first_kept')} for row in overdue]
    without_row = [row for row in report.pop('carried_without_row', []) if row not in late]
    if without_row:
        report['carried_without_row'] = without_row


def decision_capture(supplied):
    """The pass's decision-capture result: the decision items it found, or none with a reason.

    Decision capture is skill text; this makes a pass that skipped it fail instead of
    filing as if no decision was made (hippocampus#497).
    """
    capture = supplied.pop('decision_capture', None) if isinstance(supplied, dict) else None
    items = supplied.get('session_items') if isinstance(supplied, dict) else None
    found = [i for i in items if isinstance(i, dict) and i.get('type') == 'decision'] if isinstance(items, list) else []
    if found:
        return {'found': len(found)}
    if (isinstance(capture, dict) and capture.get('found') == 0
            and isinstance(capture.get('reason'), str) and capture['reason'].strip()):
        return {'found': 0, 'reason': capture['reason']}
    raise ValueError('decision capture missing: supply each decision found as a type "decision" session item, '
                     'or decision_capture {"found": 0, "reason": "..."}; nothing filed')


def run(module, supplied, args):
    if not args.report:
        raise ValueError('durable requires --report')
    path = module.resolve_path(args.cwd, args.session_id)
    if Path(args.report).resolve() == Path(path).resolve():
        raise ValueError('durable report must differ from the handoff')
    report = dict(session_id=args.session_id, started_at=module.utc_now(),
                  filed=[], unfiled=copy.deepcopy(module.supplied_session_items(supplied)), errors=[],
                  already_settled=[])
    resume = supplied.get('resume') if isinstance(supplied, dict) else None
    continuation = resume.get('next_action') if isinstance(resume, dict) else None
    report['next_action'] = continuation
    output = ''
    carried = None  # Every item the pass leaves, written or spilled, once a handoff exists.
    data = None
    owed_asks = None
    reporting = None
    reporting_configured = args.scheduled_report is not None
    if args.scheduled_report is not None:
        reporting = {'command': args.scheduled_report}
    try:
        report['unfiled'] = module.merge_session_items(report['unfiled'], args.session_id)
        module.atomic_write(args.report, report)
        if not args.user_profile or not args.filing:
            raise ValueError('durable requires --user-profile and --filing')
        profiles = checklist.load_profiles(Path(args.user_profile), [Path(p) for p in args.repository_profile])
        reporting_configured = reporting_configured or 'scheduled_report' in profiles[0]
        profile_reporting = checklist.scheduled_report_binding(profiles[0])
        if reporting is None:
            reporting = profile_reporting
        plan, ask = checklist.compose(profiles), checklist.ask_binding(profiles[0])
        owed_asks = profiles[0].get('owed_asks', False)
        report['decision_capture'] = decision_capture(supplied)
        rows = json.loads(Path(args.filing).read_text())
        # Retain and validate before writes. Never read an earlier handoff when
        # checkpoint deliberately skipped writing this pass (e.g. keep-warm).
        initial = module.checkpoint(supplied, args.cwd, args.session_id, args.trigger,
                                    positions=True, owed_asks=owed_asks)
        output = initial.output
        if initial.exit_code:
            raise ValueError('; '.join(initial.errors) or 'checkpoint failed')
        if not initial.path or not Path(initial.path).is_file():
            raise ValueError('checkpoint wrote no handoff; filing skipped')
        # Filing positions include spilled items; only the persisted handoff is bounded.
        data = initial.filing_data
        loops = data.get('resume', {}).get('open_loops')
        if not isinstance(loops, list):
            raise ValueError('checkpoint has no open_loops array; filing skipped')
        carried = loops
        continuation = data['resume'].get('next_action', continuation)
        report.update(unfiled=copy.deepcopy(loops), next_action=continuation)
        # An empty set while items are carried is an unjudged pass, not success (hippocampus#529).
        if rows == [] and loops:
            raise ValueError(f'no filing rows for {len(loops)} carried items: supply a row for each item judged, '
                             'or a pending row with a reason to keep it; nothing filed')
        rows, report['already_settled'], skipped = settled_rows(initial.positions, rows)
        if skipped:
            report['skipped_rows'] = skipped
            report['errors'].append('filing rows could not be mapped to written loops; skipped without filing')
        try:
            recorded, judged = keep_records(module, loops, rows, report['started_at'])
        except ValueError as error:
            raise ValueError(f'filing set refused, nothing filed: {error}') from error
        data = dict(data, resume=dict(data['resume'], open_loops=recorded))
        data, rows, without_row = subset(data, rows)
        if without_row:
            report['carried_without_row'] = [item_identity(loop) for _, loop in without_row]
        without_row = [loop for _, loop in without_row]
        # Validate the entire set before dispatching asks. Their writer shares
        # the record lookup protocol; file_items validates the returned owner.
        try:
            checklist.file_items(plan, data, rows, ask, execute_writes=False)
        except ValueError as error:
            raise ValueError(f'filing set refused, nothing filed: {error}') from error
        rows = copy.deepcopy(rows)
        for row in rows:
            item = data['resume']['open_loops'][row['index']]
            if checklist.explicit_retention(row) or checklist.filing_binding(row['rule'], item, row) != 'ask':
                continue
            if row.get('status') == 'filed':
                try:
                    checklist.require_ask_receipt(ask, row.get('receipt'), item, required_owner=True)
                    checklist.record_write.receipt(row, checklist.record_write.identity(item))
                except ValueError as error:
                    row.update(status='failed', error=str(error))
                    row.pop('ask_status', None)
            if row.get('status') == 'pending' and row.get('ask_delivery') == 'requested':
                try:
                    outcome = filing_catchup.file_item(dict(item=item, subject=data['subject']), row, plan, ask)
                    row.update({k: v for k, v in outcome.items() if k != 'index'})
                    # Revalidate the delivered ask as filed; checklist keeps native capture pending.
                    if outcome.get('status') == 'pending' and outcome.get('ask_status') == 'filed':
                        row['status'] = 'filed'
                    if row['rule'] == 'R4':
                        row['destination'] = 'ask'
                except (OSError, ValueError, TypeError, KeyError) as error:
                    row.update(status='failed', error=str(error))
        try:
            filed = checklist.file_items(plan, data, rows, ask, required_owner=True,
                                         unattended=checklist.session_unattended(args.session_id))
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            deliveries = []
            for row in rows:
                item = data['resume']['open_loops'][row['index']]
                if row.get('status') != 'filed' or checklist.filing_binding(row['rule'], item, row) != 'ask':
                    continue
                deliveries.append(dict(item=item, status='pending', ask_status='filed', binding='ask',
                                       native_step='knowledge', receipt=row.get('receipt')))
            handed = record_delivered_asks(module, carried, deliveries, ask)
            module.retain_session_items(
                [loop for loop in carried if module.session_item_identity(loop) in handed],
                args.session_id, foreign=True, judged=True)
            module.atomic_write(path, module.spill_handoff(initial.filing_data, args.session_id))
            report['unfiled'] = copy.deepcopy(carried)
            raise
        for entry in filed['filing']['items']:
            # The same delivery as catch-up: an ask the pass raised reaches the user through the ask writer.
            try:
                entry.update(filing_catchup.deliver_raised_ask(ask, entry))
            except (OSError, ValueError, TypeError, KeyError) as error:
                entry['error'] = f"{entry.get('ask_source')} ask: {error}"
            if entry.get('ask_source') and entry.get('ask_status') != 'filed':
                report['errors'].append(f"{entry['item'].get('context')}: {entry.get('error')}")
        filed['resume']['open_loops'] = [*filed['resume'].get('open_loops', []), *without_row]
        carried = filed['resume']['open_loops']
        handed = record_delivered_asks(module, carried, filed['filing']['items'], ask)
        # Before spilling, which re-reads the ledger: the new due dates and delivered asks must be there.
        module.retain_session_items(
            [loop for loop in carried if module.session_item_identity(loop) in judged | handed],
            args.session_id, foreign=True, judged=True)
        module.atomic_write(path, module.spill_handoff(filed, args.session_id))
        code, lint = module.lint_output(path)
        if code:
            report['errors'].append(lint)
        report['kept'] = [dict(item_identity(r['item']), reason=r['reason'],
                               **{key: r['item'][module.KEEP_RECORD][key] for key in ('due', 'first_kept')})
                          for r in filed['filing']['items'] if checklist.explicit_retention(r)]
        report['filed'] = [r for r in filed['filing']['items'] if r['status'] == 'filed']
        report['unfiled'] = filed['resume']['open_loops']
        report['items'] = filed['filing']['items']
        report['errors'].extend(filed['filing']['failures'])
        data = filed
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        report['errors'].append(str(error))
    before_carry = len(report['errors'])
    if carried is not None:
        judge_carry(module, report, carried)
    carry_errors = report['errors'][before_carry:]
    unsuccessful_error = None
    unsuccessful = [row for row in report.get('items', []) if not row_succeeded(row, ask)]
    if unsuccessful:
        lines = [f"- {row['item'].get('context')}: {row.get('status')}"
                 + (f" (ask: {row['ask_status']})" if row.get('ask_status') else '')
                 + (f" (missing {row['missing_binding']} binding)" if row.get('missing_binding') else '')
                 for row in unsuccessful]
        unsuccessful_error = '\n'.join([f'unsuccessful filing rows: {len(unsuccessful)}', *lines])
        report['errors'].append(unsuccessful_error)
    report['publication_status'] = ('pending' if reporting is not None else
                                    'failed' if reporting_configured else 'not_configured')
    report['ended_at'] = module.utc_now()
    module.atomic_write(args.report, report)
    if reporting is not None:
        try:
            checklist.scheduled_report_binding({'scheduled_report': reporting})
            request = publication_request(report)
            response = checklist.record_write.invoke(reporting, request)
            receipt = response.get('receipt')
            if response.get('status') != 'saved' or not isinstance(receipt, dict) or not receipt.get('destination'):
                raise ValueError('Scheduled report adapter requires a saved destination receipt: '
                                 + str(response.get('error') or response.get('status')))
            report['scheduled_receipt'] = receipt
            report['publication_status'] = 'saved'
            if data is not None and publication_settlements(module, request, response, report, data,
                                                           args.session_id, owed_asks=owed_asks,
                                                           filing_rows=rows):
                report['errors'] = [error for error in report['errors']
                                    if error not in [*carry_errors, unsuccessful_error]]
                report.pop('overdue', None)
                judge_carry(module, report, report['unfiled'])
                code, lint = module.lint_output(path)
                if code:
                    report['errors'].append(lint)
                remaining = [row for row in report.get('items', []) if not row_succeeded(row, ask)]
                if remaining:
                    report['errors'].append(f'unsuccessful filing rows: {len(remaining)}')
        except (ValueError, OSError) as error:
            report['publication_status'] = 'failed'
            report['errors'].append('Scheduled report: ' + str(error))
        module.atomic_write(args.report, report)
    code = int(bool(report['errors'])
               or any(not row_succeeded(row, ask) for row in report.get('items', [])))
    return module.CheckpointResult(path, code, output + f'Durable filing report: {args.report}\nPublication: {report["publication_status"]}\n', report['errors'])


def schedule_request(session_id, cwd):
    """Build the scheduler adapter's request to enable FILE-4H for one running session."""
    if not isinstance(session_id, str) or not session_id.strip():
        raise ValueError('schedule requires a session')
    return dict(operation='ensure_job', kind='durable_checkpoint',
                job_key='FILE-4H:' + session_id, target_session=session_id,
                working_directory=cwd, interval_seconds=4 * 60 * 60,
                checkpoint_option='durable', report_surface='Scheduled')


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Explicitly enable FILE-4H through a configured scheduler adapter')
    parser.add_argument('--session-id', required=True)
    parser.add_argument('--cwd', required=True)
    parser.add_argument('--adapter', required=True)
    args = parser.parse_args()
    try:
        request = schedule_request(args.session_id, args.cwd)
        response = checklist.record_write.invoke({'command': args.adapter}, request)
        receipt = response.get('receipt')
        if (response.get('status') != 'saved' or not isinstance(receipt, dict)
                or receipt.get('job_key') != request['job_key'] or not receipt.get('destination')):
            raise ValueError('scheduler must acknowledge the job key and Scheduled destination')
        print(json.dumps(response, indent=2))
        return 0
    except (OSError, ValueError, TypeError, KeyError) as error:
        import sys
        print(str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
