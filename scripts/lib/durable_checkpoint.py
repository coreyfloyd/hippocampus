"""File a running interactive session using the shared checklist contracts."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import checklist
import filing_catchup


def row_succeeded(row, ask):
    """Carry is successful only for an acknowledged approval route, never an unresolved write."""
    if row.get('status') == 'filed' or (row.get('status') == 'dropped' and row.get('binding') is None):
        return True
    if row.get('status') != 'pending' or row.get('ask_status') != 'filed':
        return False
    native = row.get('binding') == 'ask' and row.get('native_step') in checklist.NATIVE
    if not native and row.get('ask_source') != 'unattended':
        return False
    receipt = row.get('receipt') if native else row.get('ask_receipt')
    try:
        checklist.require_ask_receipt(ask, receipt, row.get('ask') or row['item'], required_owner=True)
        checklist.record_write.receipt({'receipt': receipt}, checklist.record_write.identity(row['item']))
    except ValueError:
        return False
    return True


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


def kept(rows, count):
    """Split out keep rows: `status: pending` with a reason and no rule keeps an item carried as judged.

    Returns the other rows and each kept index with its reason. A keep row with a bad index, or one
    sharing an index with another row, refuses the whole set (hippocampus#529).
    """
    if not isinstance(rows, list):
        return rows, {}
    keep = [r for r in rows if isinstance(r, dict) and 'rule' not in r and r.get('status') == 'pending']
    others = [r for r in rows if not any(r is k for k in keep)]
    indices = [r.get('index') for r in keep]
    used = [r.get('index') for r in others if isinstance(r, dict)]
    for row in keep:
        index, reason = row.get('index'), row.get('reason')
        if type(index) is not int or not 0 <= index < count or indices.count(index) > 1 or index in used:
            raise ValueError(f'filing set refused, nothing filed: keep row index {index!r} is invalid or repeated')
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError(f'filing set refused, nothing filed: keep row {index} needs a reason')
    return others, {row['index']: row['reason'] for row in keep}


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
        report['decision_capture'] = decision_capture(supplied)
        rows = json.loads(Path(args.filing).read_text())
        # Retain and validate before writes. Never read an earlier handoff when
        # checkpoint deliberately skipped writing this pass (e.g. keep-warm).
        initial = module.checkpoint(supplied, args.cwd, args.session_id, args.trigger, positions=True)
        output = initial.output
        if initial.exit_code:
            raise ValueError('; '.join(initial.errors) or 'checkpoint failed')
        if not initial.path or not Path(initial.path).is_file():
            raise ValueError('checkpoint wrote no handoff; filing skipped')
        data = module.read_json(initial.path)
        loops = data.get('resume', {}).get('open_loops')
        if not isinstance(loops, list):
            raise ValueError('checkpoint has no open_loops array; filing skipped')
        continuation = data['resume'].get('next_action', continuation)
        report.update(unfiled=copy.deepcopy(loops), next_action=continuation)
        # An empty set while items are carried is an unjudged pass, not success (hippocampus#529).
        if rows == [] and loops:
            raise ValueError(f'no filing rows for {len(loops)} carried items: supply a row for each item judged, '
                             'or a pending row with a reason to keep it; nothing filed')
        rows, report['already_settled'], skipped = settled_rows(initial.positions, rows)
        rows, keep = kept(rows, len(loops))
        if skipped:
            report['skipped_rows'] = skipped
            report['errors'].append('filing rows could not be mapped to written loops; skipped without filing')
        data, rows, without_row = subset(data, rows)
        identity = lambda loop: ({'session_id': loop.get('session_id'), 'produced_at': loop.get('produced_at'),
                                  'type': loop.get('type'), 'text': loop.get('context')} if isinstance(loop, dict) else loop)
        if any(i not in keep for i, _ in without_row):
            report['carried_without_row'] = [identity(loop) for i, loop in without_row if i not in keep]
        if keep:
            report['kept'] = [dict(identity(loops[i]), reason=reason) for i, reason in sorted(keep.items())]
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
            if checklist.filing_binding(row['rule'], item, row) != 'ask':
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
        filed = checklist.file_items(plan, data, rows, ask,
                                     unattended=checklist.session_unattended(args.session_id))
        for entry in filed['filing']['items']:
            # The same delivery as catch-up: an ask the pass raised reaches the user through the ask writer.
            try:
                entry.update(filing_catchup.deliver_raised_ask(ask, entry))
            except (OSError, ValueError, TypeError, KeyError) as error:
                entry['error'] = f"{entry.get('ask_source')} ask: {error}"
            if entry.get('ask_source') and entry.get('ask_status') != 'filed':
                report['errors'].append(f"{entry['item'].get('context')}: {entry.get('error')}")
        filed['resume']['next_action'] = continuation
        filed['resume']['open_loops'] = [*filed['resume'].get('open_loops', []), *without_row]
        module.atomic_write(path, filed)
        code, lint = module.lint_output(path)
        if code:
            report['errors'].append(lint)
        report['filed'] = [r for r in filed['filing']['items'] if r['status'] == 'filed']
        report['unfiled'] = filed['resume']['open_loops']
        report['items'] = filed['filing']['items']
        report['errors'].extend(filed['filing']['failures'])
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        report['errors'].append(str(error))
    report['publication_status'] = ('pending' if reporting is not None else
                                    'failed' if reporting_configured else 'not_configured')
    report['ended_at'] = module.utc_now()
    module.atomic_write(args.report, report)
    if reporting is not None:
        try:
            checklist.scheduled_report_binding({'scheduled_report': reporting})
            response = checklist.record_write.invoke(reporting,
                {'operation': 'report', 'kind': 'durable_checkpoint', 'report': report})
            receipt = response.get('receipt')
            if response.get('status') != 'saved' or not isinstance(receipt, dict) or not receipt.get('destination'):
                raise ValueError('Scheduled report adapter requires a saved destination receipt: '
                                 + str(response.get('error') or response.get('status')))
            report['scheduled_receipt'] = receipt
            report['publication_status'] = 'saved'
        except (ValueError, OSError) as error:
            report['publication_status'] = 'failed'
            report['errors'].append('Scheduled report: ' + str(error))
        module.atomic_write(args.report, report)
    code = int(bool(report['errors']) or any(not row_succeeded(row, ask) for row in report.get('items', [])))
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
