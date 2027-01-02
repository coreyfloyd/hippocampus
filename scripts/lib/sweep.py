#!/usr/bin/env python3
"""Identity-bound sweep planning, open-session protection and safe act execution."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import math
import os
import re
import shlex
from pathlib import Path
import socket
import stat
import subprocess
import sys
import time
import uuid

sys.dont_write_bytecode = True


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HERE = Path(__file__).resolve().parent
handoff = load_module('sweep_handoff', HERE / 'handoff.py')
checklist = load_module('sweep_checklist', HERE / 'checklist.py')
over_limit = load_module('sweep_over_limit', HERE / 'over_limit.py')
record_read = load_module('sweep_record_read', HERE / 'record_read.py')
pickup = load_module('sweep_pickup', HERE.parent.parent / 'skills/pickup/scripts/pickup.py')
SECTIONS = (
    ('asks_raised', 'Asks raised'),
    ('open_sessions', 'Open sessions with idle time'),
    ('new_tickets', 'New tickets with priority'),
    ('comments_added', 'Comments added'),
    ('documents_changed', 'Documents changed'),
    ('items_dropped', 'Items dropped with reasons'),
    ('worktrees_removed', 'Worktrees removed'),
    ('handoffs_archived', 'Handoffs archived'),
)
# Present only with the auto-apply setting on, so a report with it off is unchanged.
APPLY_SECTIONS = (
    ('would_apply', 'Would apply'),
    ('lessons_applied', 'Lessons applied'),
    ('lessons_not_pushed', 'Lesson commits not pushed'),
    ('knowledge_captured', 'Knowledge captured'),
    ('already_settled', 'Already settled'),
)
APPLY_OPERATIONS = {'lessons': 'apply_lesson', 'knowledge': 'apply_knowledge'}
ITEM_TYPES = {'lessons': 'lesson', 'knowledge': 'knowledge'}
DELIVERED = ('pushed', checklist.lessons.PULL_REQUEST)
OPEN_SESSION = 'session is open or active again'
# A blocked driver is silent but still open, so this much silence means it stopped only beside an inspection.
# shortcut: fixed, shorter than a nightly cadence; make it a setting if a working driver outlasts it unseen.
DRIVER_QUIET_SECONDS = 6 * 3600
NOT_INSPECTED = 'idle threshold alone; no checks configured'
LESSON_FIELDS = ('target', 'change', 'added', 'evidence', 'commit', 'checkout', 'branch', 'delivery', 'attempts',
                 'default_branch', 'note', 'lesson_branch', 'local_commit', 'pull_request', 'surfaces', 'reason', 'error')


def settings():
    config = handoff.read_config().get('sweep', {})
    if not isinstance(config, dict):
        raise ValueError('sweep configuration must be an object')
    result = dict(mode='watch-only', idle_days=2, open_session_checks=[],
                  new_ticket_limit=10, report_location=str(Path(handoff.state_dir()).parent / 'sweep-reports'),
                  archive_retention_days=None, binding_timeout_seconds=30, batch_size=50, apply_limit=10)
    result.update(config)
    if result['mode'] not in ('watch-only', 'act'):
        raise ValueError('sweep.mode must be watch-only or act')
    for key in ('idle_days', 'new_ticket_limit', 'archive_retention_days', 'binding_timeout_seconds'):
        value = result[key]
        if key == 'archive_retention_days' and value is None:
            continue
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError(f'sweep.{key} must be a non-negative finite number')
    if result['binding_timeout_seconds'] <= 0:
        raise ValueError('sweep.binding_timeout_seconds must be positive')
    if type(result['new_ticket_limit']) is not int:
        raise ValueError('sweep.new_ticket_limit must be an integer')
    if type(result['batch_size']) is not int or result['batch_size'] < 1:
        raise ValueError('sweep.batch_size must be a positive integer')
    if type(result['apply_limit']) is not int or result['apply_limit'] < 0:
        raise ValueError('sweep.apply_limit must be a non-negative integer')
    checks = result['open_session_checks']
    if not isinstance(checks, list) or not all(isinstance(c, str) and c.strip() for c in checks):
        raise ValueError('sweep.open_session_checks must be a list of non-empty command strings')
    if not isinstance(result['report_location'], str) or not result['report_location'].strip():
        raise ValueError('sweep.report_location must be a non-empty directory path')
    return result


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError('timestamp must be an ISO timestamp with timezone')
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('timestamp requires timezone')
    return parsed.timestamp()


def item_identity(item, data, path):
    """Legacy provenance falls back to its source, never to its item position."""
    subject = data.get('subject')
    subject = subject if isinstance(subject, dict) else {}
    return {'session_id': item.get('session_id') or subject.get('session_id') or data.get('session_id') or path.stem,
            'produced_at': item.get('produced_at') or data.get('written_at') or
                           datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
            'text': item.get('context', '')}


NULL_LOOPS = 'resume.open_loops is null; read as no carried items'


def null_loops_as_empty(data):
    """An existing handoff's null ``open_loops`` read as an empty list, and whether it was null.

    The sweep and the catch-up pass both read existing handoffs this way; lint still
    refuses a null list when a handoff is written.
    """
    resume = data.get('resume') if isinstance(data, dict) else None
    if isinstance(resume, dict) and 'open_loops' in resume and resume['open_loops'] is None:
        return {**data, 'resume': {**resume, 'open_loops': []}}, True
    return data, False


def carried_items(data, path, settled=None):
    """Every open loop is a carried item, typed or not, with the sweep's fallback identity.

    The sweep and the catch-up pass both list items through this function. ``settled``
    stands in for the settled-identity store in a spilled handoff's listing.
    """
    resume = data.get('resume')
    if not isinstance(resume, dict):
        raise ValueError('missing/invalid resume block')
    loops = resume.get('open_loops', [])
    if not isinstance(loops, list):
        raise ValueError('resume.open_loops must be an array')
    if not all(isinstance(item, dict) for item in loops):
        raise ValueError('carried item must be an object')
    if data.get('spilled_count'):
        session = data.get('subject', {}).get('session_id', '')
        loops = [row['item'] for row in handoff.carried_items(data, session, store=settled)]
    return [{'item': item, 'identity': item_identity(item, data, path)} for item in loops]


def identity_key(identity):
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


def hidden_items(data, path, carried):
    """The copies the carry step hides from a spilled handoff, apart from the ``carried`` listing.

    Each is settled by the store or by its own values; an unspilled handoff hides none here.
    """
    if not data.get('spilled_count'):
        return []
    session = data.get('subject', {}).get('session_id', '')
    return [{'item': item, 'identity': item_identity(item, data, path)}
            for item in handoff.hidden_copies(data, session, [row['item'] for row in carried])]


def closing_values(item):
    """The field, bare word and full value that close a hidden copy on its own, else None.

    Only a session item with a receipt identity closes so: never an artifact or untyped loop.
    """
    terminal = handoff.terminal_disposition(item) if handoff.session_item_identity(item) else None
    return dict(zip(('field', 'word', 'value'), terminal)) if terminal else None


def open_identities(rows):
    """The identities a listing carries an open copy of; no other copy of one is closed."""
    return {handoff.session_item_identity(row['item']) for row in rows
            if not handoff.terminal_disposition(row['item'])}


def unread_open_identities(data):
    """The open copies of a handoff the pass could not read: its raw loops and session ledger."""
    data = data if isinstance(data, dict) else {}
    resume, subject = data.get('resume'), data.get('subject')
    loops = resume.get('open_loops') if isinstance(resume, dict) else None
    session = subject.get('session_id') if isinstance(subject, dict) else None
    items = list(loops) if isinstance(loops, list) else []
    if isinstance(session, str):
        items += handoff.retained_session_items(session, set())
    return open_identities([{'item': item} for item in items if isinstance(item, dict)])


def close_copies(rows, settled_by, path):
    """Write the checkpoint's receipt once per identity of ``rows``; each identity's stored receipt."""
    # The copy's own value words the receipt, a copy also marked recorded included.
    items = [{key: value for key, value in row['item'].items() if key != 'recorded'} for row in rows]
    receipts, _ = handoff.closing_receipts(items, settled_by, handoff.settled_identities(path))
    handoff.write_settlement_receipts(receipts, path)
    # Read back, so an identity a concurrent write settled first counts as closed too.
    wanted = {handoff.session_item_identity(item) for item in items}
    return {key: row for row in handoff._ledger_records(path)
            for key in [handoff.settlement_key(row)] if key in wanted}


def subjects(data):
    subject = data.get('subject', {})
    if not isinstance(subject, dict):
        raise ValueError('subject must be an object')
    directory = subject.get('working_directory') or data.get('working_directory') or data.get('cwd')
    if directory and not isinstance(directory, str):
        raise ValueError('working directory must be a string')
    return directory, subject.get('session_id') or data.get('session_id')


def transcript_index(home, codex_home):
    """Reuse pickup's store traversal and both providers' transcript locations."""
    found = {}
    root = pickup.claude_store(home)
    for name in sorted(pickup.list_store_dir(root, 'Claude projects directory') or []):
        project = Path(root) / name
        if project.is_symlink():
            raise ValueError(f'Claude project directory is a symbolic link: {project}')
        if not project.is_dir():
            continue
        for name in pickup.claude_project_transcripts(str(project)) or []:
            path = project / name
            found.setdefault(path.stem, []).append(path)
    for path, session in pickup.codex_rollouts(codex_home):
        found.setdefault(session, []).append(Path(path))
    return found


def read_handoff_source(path):
    """Capture bytes and file identity from one stable read, without rewriting."""
    if path.is_symlink():
        raise ValueError('handoff is a symbolic link; left in place')
    fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns')
    with path.open('rb') as handle:
        before = os.fstat(handle.fileno())
        content = handle.read()
        after = os.fstat(handle.fileno())
    if any(getattr(before, field) != getattr(after, field) for field in fields):
        raise ValueError('handoff changed while reading; left in place')
    return content, {'sha256': hashlib.sha256(content).hexdigest(),
                     **{field: getattr(after, field) for field in fields}}


def check_handoff_source(candidate):
    """Equal JSON is insufficient: any byte or file-identity change keeps it."""
    _, current = read_handoff_source(Path(candidate['path']))
    if current != candidate['source_snapshot']:
        raise ValueError('handoff changed since discovery')


# Only these approved lint messages are non-blocking for sweep. Full matches
# deliberately keep any new lint rule blocking, even within the same field.
WARN_ONLY_LINT = (
    r'spawned_processes must be an array',
    r'spawned_processes\[\d+\] not an object',
    r'spawned_processes\[\d+\] missing pid\+started_at — identity reconcile \(F4\) is impossible without both; kill -0 alone can hit a stranger',
    r'open_loops\[\d+\]\.context is \d+ chars — that reads like durable progress; put it in the record and leave a pointer here',
    r"open_loops\[\d+\] has no context — put the loop's text in context",
    r'open_loops\[\d+\] has no anchor \(ticket\|project\|ask\|thread\) and no disposition — an un-anchored loop MUST say where it will be filed',
)


def discover(scope, config, now):
    store = Path(handoff.state_dir()).resolve()
    scoped = None if scope == 'all' else handoff.canonical_subject(scope)
    repo = handoff.repository_root(scoped) if scoped else None
    result = {'scope': scope if scoped is None else scoped, 'candidates': [], 'errors': []}
    try:
        transcripts = transcript_index(os.path.expanduser('~'),
                                       os.path.expanduser(os.environ.get('CODEX_HOME', '~/.codex')))
    except (OSError, ValueError, pickup.SourceError) as exc:
        result['errors'].append({'path': 'transcript stores', 'reason': str(exc), 'blocks_sweep': True})
        return result
    if not store.exists():
        return result
    # The settled-identity store beside this handoff store, as catch-up reads it.
    receipt_path = handoff.settled_store_path(str(store))
    settled = handoff.settled_identities(receipt_path)
    receipts = {handoff.settlement_key(row): row for row in handoff._ledger_records(receipt_path)
                if handoff.settlement_key(row)}
    auto_apply = checklist.partial_auto_apply_state()
    indexes = {kind: ledger_index(kind, []) for binding, kind in ITEM_TYPES.items()
               if auto_apply and auto_apply.get(binding) == 'apply'}
    unread_open = set()
    unreadable = []
    for path in sorted(store.glob('*.json')):
        data = None
        outside_scope = False
        parsed = False
        try:
            source_bytes, source_snapshot = read_handoff_source(path)
            data = json.loads(source_bytes)
            parsed = True
            # Scope identifiable sources before lint so unrelated repositories'
            # contract failures do not leak into a directory-scoped report.
            if scoped and isinstance(data, dict):
                subject = data.get('subject')
                subject = subject if isinstance(subject, dict) else {}
                directory = subject.get('working_directory') or data.get('working_directory') or data.get('cwd')
                if isinstance(directory, str) and directory:
                    directory = handoff.canonical_subject(directory)
                    git = data.get('git')
                    git = git if isinstance(git, dict) else {}
                    stored_repo = git.get('repository_root')
                    actual_repo = handoff.repository_root(directory)
                    source_repo = actual_repo or (handoff.canonical_subject(stored_repo)
                        if isinstance(stored_repo, str) and stored_repo else None)
                    if not ((repo and source_repo == repo) or (not repo and directory == scoped)):
                        outside_scope = True
                        unread_open |= unread_open_identities(data)
                        continue
            data, null_loops = null_loops_as_empty(data)
            errors, warnings = handoff.lint_data(data)
            if null_loops:
                warnings.append(NULL_LOOPS)
            blocking = []
            for error in errors:
                if any(re.fullmatch(pattern, error) for pattern in WARN_ONLY_LINT):
                    warnings.append(error)
                else:
                    blocking.append(error)
            if blocking:
                raise ValueError('; '.join(blocking))
            directory, session = subjects(data)
            # v1 did not require a subject. Keep it decidable in all scope,
            # but never guess that an unidentified directory matches a scope.
            if scoped and not directory:
                raise ValueError('legacy handoff has no directory; cannot assign directory scope')
            if directory:
                directory = handoff.canonical_subject(directory)
            activity = path.stat().st_mtime
            if data.get('written_at'):
                activity = max(activity, timestamp(data['written_at']))
            for transcript in transcripts.get(session, []):
                activity = max(activity, transcript.stat().st_mtime)
            idle = max(0, now.timestamp() - activity)
            carried = carried_items(data, path, settled=set())
            written = data.get('resume', {}).get('open_loops', [])
            items, kept_open, skipped = [], [], 0
            for index, item in enumerate(carried):
                raw = item['item']
                key = handoff.carry_identity(raw) or handoff.receipt_key(
                    handoff.loop_receipt_identity(raw, data, index))
                kind = raw.get('type')
                ledger = indexes.get(kind)
                recorded = ledger and any(is_settled(kind, outcome) for _, outcome in
                    ledger['found'].get(handoff.session_item_identity(raw), []))
                if key in settled and not handoff.terminal_disposition(raw) and handoff.carry_identity(raw) and any(
                        handoff.carry_identity(row) == key for row in written):
                    try:
                        kept = timestamp(receipts[key].get('settled_at')) < timestamp(data.get('written_at'))
                    except (ValueError, TypeError, KeyError):
                        kept = True
                    if kept:
                        kept_open.append(raw)
                if recorded:
                    item['settled_apply'] = True
                    items.append(item)
                elif key in settled:
                    skipped += 1
                else:
                    items.append(item)
            hidden = hidden_items(data, path, carried)
            skipped += sum(1 for copy in hidden if handoff.terminal_disposition(copy['item'])
                           and handoff.carry_identity(copy['item']) in settled)
            closing = [dict(copy, type=copy['item']['type'], **values)
                       for copy in hidden
                       if (values := closing_values(copy['item']))
                       and handoff.session_item_identity(copy['item']) not in settled]
            occurrences = Counter(identity_key(item['identity']) for item in items)
            for item in items:
                item['identity_occurrences'] = occurrences[identity_key(item['identity'])]
            result['candidates'].append({'path': str(path), 'directory': directory or 'unknown directory',
                'session_id': session or path.stem, 'activity_at': activity, 'idle_seconds': idle,
                'abandoned': idle > config['idle_days'] * 86400,
                'items': items, 'settled_loops': skipped, 'kept_open': kept_open, 'terminal_closed': closing,
                'handoff': data, 'source_snapshot': source_snapshot, 'warnings': warnings})
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            result['errors'].append({'path': str(path), 'reason': str(exc)})
            if not parsed or outside_scope:
                unreadable.append(str(path))
            else:
                try:
                    unread_open |= unread_open_identities(data)
                except (OSError, ValueError, TypeError, AttributeError):
                    unreadable.append(str(path))
    # Open copies anywhere in the store keep their identities open.
    still_open = unread_open | open_identities(
        [row for candidate in result['candidates'] for row in candidate['items']])
    for candidate in result['candidates']:
        candidate['terminal_closed'] = [row for row in candidate['terminal_closed'] if candidate['abandoned']
                                        and handoff.session_item_identity(row['item']) not in still_open]
        if unreadable:
            for row in candidate['terminal_closed']:
                row['reason'] = 'unreadable handoff: ' + ', '.join(unreadable)
    return result


@contextmanager
def store_lock():
    """Lock a directory inode: no lock file or state directory is written.

    An absent store locks its nearest existing ancestor. This can conservatively
    serialize two empty stores but still changes nothing outside the report.
    """
    path = Path(handoff.state_dir()).resolve()
    while not path.exists():
        path = path.parent
    fd = os.open(path, os.O_RDONLY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError('a sweep is already running over this handoff store') from exc
        yield
    finally:
        os.close(fd)


def read_open_sessions(path):
    if path is None:
        return {'session_ids': [], 'method': NOT_INSPECTED}
    data = json.loads(path.read_text())
    if (not isinstance(data, dict) or not isinstance(data.get('session_ids'), list)
            or not all(isinstance(s, str) and s for s in data['session_ids'])
            or not isinstance(data.get('method'), str) or not data['method'].strip()):
        raise ValueError('open-session evidence requires session_ids and a non-empty method')
    return data


def open_session_checks(config, evidence):
    """Union successful checks; any failure protects the entire scope."""
    result = dict(evidence, results=[], failed=False)
    sessions = set(result['session_ids'])
    for command in config['open_session_checks']:
        row = {'command': command, 'session_ids': []}
        try:
            done = subprocess.run(checklist.record_write.argv(command), capture_output=True, text=True,
                                  timeout=config['binding_timeout_seconds'])
            if done.returncode:
                raise ValueError(done.stderr.strip() or f'check exited {done.returncode}')
            row.update(outcome='ok', session_ids=done.stdout.split())
            sessions.update(row['session_ids'])
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            row.update(outcome='failed', error=str(exc))
            result['failed'] = True
        result['results'].append(row)
    result['session_ids'] = sorted(sessions)
    if config['open_session_checks']:
        result['method'] = 'configured commands' + (' and ' + evidence['method'] if evidence['method'] != NOT_INSPECTED else '')
    return result


def ask_history_path(config):
    return Path(config['report_location']).expanduser().resolve() / 'open-session-asks.json'


def read_ask_history(config):
    path = ask_history_path(config)
    if path.is_symlink():
        raise ValueError('open-session ask history is a symbolic link')
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    if not isinstance(data, dict) or not all(isinstance(v, (int, float)) for v in data.values()):
        raise ValueError('malformed open-session ask history')
    return data


def save_ask_history(config, history):
    path = ask_history_path(config)
    temporary = path.with_suffix('.' + uuid.uuid4().hex + '.tmp')
    try:
        with temporary.open('x') as handle:
            json.dump(history, handle)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


# Outcomes whose judgment did not hold: the item is offered for judgment again.
REOFFERED = ('pending judgment', 'read failed', 'failed')


def judged_path(config):
    return Path(config['report_location']).expanduser().resolve() / 'judged-items.json'


def read_judged(config):
    """The re-offer record: judged items' decisions, and how often each unjudged item was offered."""
    path = judged_path(config)
    repair = f'sweep re-offer record {path} is malformed; repair it or delete it (every item is then offered again)'
    if path.is_symlink():
        raise ValueError(f'sweep re-offer record {path} is a symbolic link; replace it with a regular file')
    if not path.exists():
        return {'judged': {}, 'offers': {}}
    try:
        data = json.loads(path.read_text())
    except ValueError as exc:
        raise ValueError(f'{repair}: {exc}') from None
    if (not isinstance(data, dict) or set(data) != {'judged', 'offers'}
            or not isinstance(data['judged'], dict) or not all(isinstance(v, dict) for v in data['judged'].values())
            or not isinstance(data['offers'], dict)
            or not all(type(v) is int and v > 0 for v in data['offers'].values())):
        raise ValueError(repair)
    return data


def save_judged(config, judged):
    path = judged_path(config)
    temporary = path.with_suffix('.' + uuid.uuid4().hex + '.tmp')
    try:
        with temporary.open('x') as handle:
            json.dump(judged, handle)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def produced(identity):
    """When an item was produced; an unreadable time sorts last."""
    try:
        return timestamp(identity['produced_at'])
    except ValueError:
        return math.inf


def offer(discovery, record, size):
    """Offer unjudged items of abandoned sessions for judgment, at most size distinct identities.

    Items offered fewer times go first, then the oldest, so items that keep failing never starve fresh ones.
    One copy of each identity is offered; its other copies in other handoffs name it in `copy_of`
    and take its judgment (hippocampus#522).
    """
    judged, offers = record['judged'], record['offers']
    waiting, earlier = [], 0
    for candidate in discovery['candidates']:
        for item in candidate['items']:
            item['offered'] = item['judged'] = False
            if item.get('settled_apply') or not candidate['abandoned'] or item['identity_occurrences'] > 1:
                continue
            key = identity_key(item['identity'])
            if key in judged:
                item['judged'] = True
                earlier += 1
            else:
                item['offer_attempts'] = offers.get(key, 0)
                waiting.append((candidate['path'], item))

    def age(entry):
        return entry[1]['offer_attempts'], produced(entry[1]['identity']), entry[0], entry[1]['identity']['text']

    waiting.sort(key=age)
    first = {}
    for path, item in waiting:
        first.setdefault(identity_key(item['identity']), (path, item))
    chosen = {key: entry for key, entry in list(first.items())[:size]}
    for path, item in chosen.values():
        item['offered'] = True
    copies = 0
    for _, item in waiting:
        key = identity_key(item['identity'])
        if not item['offered'] and key in chosen:
            item['copy_of'] = chosen[key][0]
            copies += 1
    discovery['batch'] = dict(batch_size=size, items_offered=len(chosen), copies_offered=copies,
                              items_judged_earlier=earlier)


def one_judgment(discovery, decisions):
    """A decision for one copy of an identity applies to every copy in other handoffs.

    A copy with its own decision keeps it. Copies repeated inside one handoff stay ambiguous.
    """
    by_identity = {}
    for (_, key), row in decisions.items():
        by_identity.setdefault(key, row)
    result = dict(decisions)
    for candidate in discovery['candidates']:
        for item in candidate['items']:
            key = identity_key(item['identity'])
            if key in by_identity and item['identity_occurrences'] == 1:
                result.setdefault((candidate['path'], key), dict(by_identity[key], handoff=candidate['path']))
    return result


def replayed(discovery, record):
    """Recorded decisions for judged items, pointed at the handoff that carries each now."""
    return {(candidate['path'], identity_key(item['identity'])):
            dict(record['judged'][identity_key(item['identity'])], handoff=candidate['path'])
            for candidate in discovery['candidates'] for item in candidate['items'] if item.get('judged')}


def record_judged(report, discovery, record, decisions):
    """The re-offer record after this act run: held judgments kept, failed ones dropped, offers counted."""
    judged, offers = dict(record['judged']), dict(record['offers'])
    keys = {identity_key(item['identity']) for candidate in discovery['candidates'] for item in candidate['items']}
    if discovery['scope'] == 'all' and not discovery['errors']:
        # The whole store was read: an identity no handoff carries any more is done.
        judged = {key: value for key, value in judged.items() if key in keys}
        offers = {key: value for key, value in offers.items() if key in keys}
    offered = {identity_key(item['identity']) for candidate in discovery['candidates']
               for item in candidate['items'] if item.get('offered')}
    for section in report['directories'].values():
        for row in section['filing_outcomes']:
            key = identity_key(row['identity'])
            decision = decisions.get((row['source_handoff'], key))
            if decision is not None and row['outcome'] not in REOFFERED:
                judged[key] = decision
                offers.pop(key, None)
            elif row['outcome'] in REOFFERED:
                # A recorded decision that no longer validates is judged afresh.
                judged.pop(key, None)
                if key in offered or decision is not None:
                    offers[key] = offers.get(key, 0) + 1
    return {'judged': judged, 'offers': offers}


def forget_restored(config, report, before_write=None):
    """Items of handoffs an undo restored are judged afresh: drop them from the re-offer record."""
    record = read_judged(config)
    changed = False
    for row in report['items']:
        if row['kind'] != 'handoff' or row['outcome'] != 'reversed':
            continue
        path = Path(row['path'])
        try:
            data, _ = null_loops_as_empty(json.loads(path.read_bytes()))
            items = carried_items(data, path)
        except (OSError, ValueError, TypeError, AttributeError):
            continue
        for item in items:
            for part in ('judged', 'offers'):
                changed |= record[part].pop(identity_key(item['identity']), None) is not None
    if changed:
        if before_write:
            before_write()
        save_judged(config, record)


def read_decisions(path, discovery):
    rows = [] if path is None else json.loads(path.read_text())
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError('decisions must be an array of objects')
    allowed = {(c['path'], identity_key(i['identity'])): i['identity_occurrences']
               for c in discovery['candidates'] for i in c['items']}
    result = {}
    for row in rows:
        key = (row.get('handoff'), identity_key(row.get('identity')))
        if key not in allowed:
            raise ValueError('stale or unknown decision identity; inspect again')
        if allowed[key] > 1:
            # No decision can select one copy without extending the identity.
            # Report every ambiguous copy, regardless of supplied judgments.
            continue
        if key in result:
            raise ValueError('duplicate decision for unique item identity; inspect again')
        result[key] = row
    return result


REPOSITORY = re.compile(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+')


def anchor_repository(value):
    """Accept hosted repository/ticket references, never local paths or project labels."""
    if not isinstance(value, str):
        return None
    if ':' not in value and '#' in value and not re.fullmatch(r'[^#]+#[1-9][0-9]*', value):
        return None
    reference = value.split('#', 1)[0]
    slug = over_limit.repository_slug(reference) if ':' in reference else reference
    if slug:
        slug = re.sub(r'/issues/[1-9][0-9]*$', '', slug)
    if slug and REPOSITORY.fullmatch(slug) and all(p not in ('.', '..') for p in slug.split('/')):
        return slug
    return None


def destination_evidence(candidate, item):
    """Resolve explicit anchors first, then only the producing session's checkout evidence."""
    anchor = item.get('anchor')
    if anchor is not None and not isinstance(anchor, dict):
        raise ValueError('anchor must be an object')
    values = [(anchor or {}).get(key) for key in ('ticket', 'project')]
    if item.get('ticket'):
        values.append(item['ticket'])
    explicit = [value for value in values if value]
    repositories = {anchor_repository(value) for value in explicit}
    if explicit:
        if None in repositories:
            return None, 'item anchor does not name a supported hosted repository'
        if len(repositories) != 1:
            return None, 'item anchors conflict about the creation repository'
        return repositories.pop(), 'item anchor names the repository; confirm the item belongs there'
    roots = [candidate['handoff'].get('git', {}).get('repository_root'), candidate['directory']]
    repositories = set()
    for directory in dict.fromkeys(root for root in roots if root and root != 'unknown directory'):
        # Do not let git discover the unrelated sweep runner's checkout.
        if not Path(directory).is_absolute() or not Path(directory).is_dir():
            return None, 'source session checkout is absent or is not an absolute directory'
        try:
            result = subprocess.run(['git', '-C', directory, 'remote', '-v'],
                                    capture_output=True, text=True, timeout=30,
                                    env=dict(os.environ, GIT_OPTIONAL_LOCKS='0'))
        except (OSError, subprocess.SubprocessError) as error:
            return None, f'source session repository could not be read: {error}'
        if result.returncode:
            return None, 'source session repository could not be read'
        remotes = {}
        for line in result.stdout.splitlines():
            name, address = line.split('\t', 1)
            url, direction = address.rsplit(' ', 1)
            if direction == '(fetch)':
                remotes[name] = url
        remote = 'origin' if 'origin' in remotes else next(iter(remotes)) if len(remotes) == 1 else None
        slug = anchor_repository(remotes[remote]) if remote else None
        if not slug:
            return None, 'source session repository has no unambiguous supported hosted remote'
        repositories.add(slug)
    if len(repositories) != 1:
        return None, 'source session repository evidence is absent or conflicting'
    return repositories.pop(), 'source session remote names the repository; confirm the item belongs there'


def resolve_destinations(discovery, rows):
    """Read-only evidence for offered items; the agent still judges rules and runs bindings."""
    result = []
    for candidate in discovery['candidates']:
        for entry in candidate['items']:
            key = (candidate['path'], identity_key(entry['identity']))
            if key not in rows:
                continue
            if not entry.get('offered') or entry['identity_occurrences'] != 1:
                raise ValueError('destination resolution requires a unique offered item; inspect again')
            row = dict(handoff=candidate['path'], identity=entry['identity'], repository=None)
            response = rows[key].get('search_response')
            status, message = record_read.verdict(response if isinstance(response, str) else '',
                                                  'open_ticket_search')
            if status:
                row.update(outcome='read failed', reason=message)
            elif json.loads(response)['rows']:
                row.update(outcome='matches', reason='Judge search matches before resolving a new ticket')
            else:
                repository, reason = destination_evidence(candidate, entry['item'])
                row.update(repository=repository, reason=reason,
                           outcome='resolved' if repository else 'unresolved')
                if not repository:
                    row['choices'] = [f'name the repository that owns this work ({reason})', 'leave the item carried']
            result.append(row)
    return result


def claimed_decision(item, row, plan):
    """A user decision judged already recorded needs a hit in the decisions record write.

    A handoff's own "filed" claim is no receipt. On a lookup hit the R1 row keeps the
    record's receipt; with no hit, or no decisions binding to look in, the decision is
    unfiled and goes through the decisions record write. A failed lookup raises: unknown is not unfiled.
    """
    step = next((step for step in plan if step['id'] == 'record'), {})
    binding = step.get('record_writes', {}).get('decisions')
    if binding:
        key = checklist.record_write.identity(item)
        found = checklist.record_write.invoke(
            binding, checklist.record_write.lookup_request('decisions', key, item, row))
        if found.get('status') == 'found':
            receipt = checklist.record_write.receipt(found, key)
            return dict(row, record_receipt=receipt, destination=receipt['destination'], read_status='ok')
        if found != {'status': 'not_found'}:
            raise ValueError('malformed decisions lookup: expected found receipt or not_found')
    return {'rule': 'R7', 'destination': 'decisions',
            'reason': 'No decisions record found; file the stated decision'}


def plan_item(candidate, item, decision, plan, ask):
    base = dict(identity=item['identity'], source_handoff=candidate['path'], item=item['item'])
    occurrences = item['identity_occurrences']
    if occurrences > 1:
        return dict(base, rule=None, outcome='ambiguous identity', identity_occurrences=occurrences,
                    reason=f'Identity occurs {occurrences} times in this handoff; kept for manual judgment; '
                           'no filing decision applied')
    if decision is None:
        return dict(base, rule=None, outcome='pending judgment', reason='No agent filing decision supplied')
    row = {k: v for k, v in decision.items() if k not in ('handoff', 'identity')}
    if row.get('rule') == 'R1' and checklist.record_write.user_decision(item['item']):
        row = claimed_decision(item['item'], row, plan)
    rule = row.get('rule')
    retained = checklist.explicit_retention(row)
    row['index'] = 0
    if not retained:
        row['status'] = 'dropped' if rule in ('R1', 'R6') else 'filed'
    validation_item = item['item']
    if rule == 'R4' and 'type' not in validation_item and row.get('destination') in ('lessons', 'knowledge'):
        # The agent's chosen slot classifies a legacy item for the shared
        # validator. Preserve the original item and identity in the report.
        validation_item = dict(validation_item, type='lesson' if row['destination'] == 'lessons' else 'knowledge')
    # Reuse the wrap's validation, binding resolution, read failure handling and
    # ask payload. It only does bookkeeping; no binding command is ever invoked.
    single = dict(candidate['handoff'], subject={'working_directory': candidate['directory'],
                  'session_id': candidate['session_id']}, resume={'open_loops': [validation_item]})
    checked = checklist.file_items(plan, single, [row], ask, execute_writes=False)['filing']['items'][0]
    if retained:
        # Kept, not judged away: a later run offers it again.
        return dict(base, rule=None, outcome='pending judgment',
                    **{key: checked[key] for key in ('reason', 'due') if key in checked})
    if checked.get('binding') in checklist.record_write.KINDS:
        writes = next(step for step in plan if step['id'] == 'record')['record_writes']
        binding = writes.get(checked['binding'])
        if binding:
            # Keep the selected command with its receipt for user-started undo.
            checked['command'] = binding['command']
    checked.pop('index', None)
    if 'ask' in checked:
        checked['ask']['identity'] = item['identity']
    status = checked.pop('status')
    if checked.get('native_step') in checklist.NATIVE and checked.get('ask_status') == 'filed':
        # Validation used a hypothetical ask receipt; the driving agent must still deliver it.
        checked.update(ask_status='planned', reason='Native capture pending; deliver ask')
        status = 'filed'
    return dict(base, **{k: v for k, v in checked.items() if k != 'item'},
                outcome=('carried' if checked.get('binding') in checklist.NATIVE else 'dry run')
                if status in ('filed', 'dropped') else status)


def git_read(directory, *args):
    done = subprocess.run(['git', '-C', directory, *args], capture_output=True, text=True,
                          env=dict(os.environ, GIT_OPTIONAL_LOCKS='0'))
    return done.returncode, done.stdout.strip(), done.stderr.strip()


def protection_evidence(discovery, checks, retained=None):
    """Export observations only; unknown facts never authorize cleanup."""
    rows = []
    inspected = bool(checks.get('method')) and not checks.get('failed') and checks['method'] != NOT_INSPECTED
    for candidate in discovery['candidates']:
        directory = candidate['directory']
        check = archive_worktree_check(candidate)
        rows.append(dict(
            directory=directory, source_handoff=candidate['path'],
            session_id=candidate['session_id'],
            open_session=('yes' if candidate['session_id'] in checks['session_ids']
                          else 'no' if inspected else 'unknown'),
            retained=('yes' if candidate.get('kept_open') or
                      (retained is not None and candidate['path'] in retained)
                      else 'no' if retained is not None else 'unknown'),
            activity_at=candidate['activity_at'], idle_seconds=candidate['idle_seconds'],
            active='no' if candidate['abandoned'] else 'yes',
            substantive_activity='unknown',
            uncommitted_files=candidate['handoff'].get('uncommitted_files', []),
            archive_worktree_check=check,
            uncommitted_work=('yes' if candidate['handoff'].get('uncommitted_files') else
                              'no' if check and check['clean'] else
                              'yes' if check and check['reason'] == 'uncommitted or untracked changes'
                              else 'unknown'),
            nested_subjects=[dict(directory=other['directory'], source_handoff=other['path'],
                                  session_id=other['session_id'])
                             for other in discovery['candidates']
                             if Path(directory) in Path(other['directory']).parents],
            retention_reason=candidate.get('worktree_retention_reason'),
        ))
    return dict(subjects=rows, errors=discovery['errors'],
                open_session_checks=checks, authority='evidence only; no cleanup permission')


def worktree_protection(discovery, report, checks, act=False):
    """Gather every source's veto before planning any shared-path removal."""
    retained = {row['path'] for section in report['directories'].values()
                for row in section['handoffs_kept']} if not act else set()
    if act:
        for section in report['directories'].values():
            for row in section['filing_outcomes'] + section['asks_raised'] + section.get('terminal_closed', []):
                if row['outcome'] not in ('written', 'already_written', 'dropped', 'closed'):
                    retained.add(row['source_handoff'])
    report['protection_evidence'] = protection_evidence(discovery, checks, retained)
    report['protection_evidence']['errors'] = report['errors']
    protected = {}
    for candidate in discovery['candidates']:
        reasons = protected.setdefault(candidate['directory'], set())
        if not candidate['abandoned'] or candidate['session_id'] in checks['session_ids']:
            reasons.add('another open or active session uses this worktree')
        if candidate['handoff'].get('uncommitted_files'):
            reasons.add('handoff lists uncommitted files: ' + candidate['path'])
        if candidate['path'] in retained or candidate.get('kept_open'):
            reasons.add('handoff is kept: ' + candidate['path'])
        if candidate.get('worktree_retention_reason'):
            reasons.add(candidate['worktree_retention_reason'])
    for row in report['protection_evidence']['subjects']:
        row['veto_reasons'] = sorted(protected.get(row['directory'], set()))
    return {directory: '; '.join(sorted(reasons)) for directory, reasons in protected.items() if reasons}


def worktree_plan(candidate, protected):
    """Read-only eligibility checks, repeated immediately before plain removal."""
    # repository_root identifies the shared repository, not this checkout.
    # A subdirectory subject must resolve to its containing linked worktree.
    code, root, _ = git_read(candidate['directory'], 'rev-parse', '--show-toplevel')
    if code or not root:
        return None
    directory = handoff.canonical_subject(root)
    code, output, error = git_read(directory, 'worktree', 'list', '--porcelain')
    if code:
        return {'path': directory, 'outcome': 'kept', 'reason': error or 'worktree lookup failed'}
    entries = [dict(line.split(' ', 1) if ' ' in line else (line, '')
                    for line in block.splitlines()) for block in output.split('\n\n')]
    match = next((e for e in entries if e.get('worktree') == directory), None)
    if not match or directory == entries[0].get('worktree'):
        return None  # never propose removing the main checkout
    row = {'path': directory, 'branch': match.get('branch', '').removeprefix('refs/heads/'),
           'commit': match.get('HEAD'), 'outcome': 'dry run'}
    reason = None
    # Subjects are canonical directories, but an active subject may be below
    # this worktree root. Compare path components, not string prefixes.
    reasons = {why for active, why in protected.items()
               if Path(directory) == Path(active) or Path(directory) in Path(active).parents}
    if reasons:
        reason = '; '.join(sorted(reasons))
    status, dirty, error = git_read(directory, 'status', '--porcelain', '--untracked-files=all')
    if status or dirty:
        reason = error or 'uncommitted or untracked changes'
    code, trunk, _ = git_read(directory, 'symbolic-ref', 'refs/remotes/origin/HEAD')
    if code:
        # A bare origin may have no symbolic remote HEAD; require an existing
        # conventional remote trunk rather than guessing a local branch.
        trunk = next((ref for ref in ('refs/remotes/origin/main', 'refs/remotes/origin/master')
                      if git_read(directory, 'rev-parse', '--verify', ref)[0] == 0), '')
    merged = bool(trunk) and git_read(directory, 'merge-base', '--is-ancestor', row['commit'], trunk)[0] == 0
    if not merged:
        reason = 'branch not contained in the locally observed pushed trunk'
    if not row['branch']:
        reason = 'detached worktree has no local branch'
    if candidate['handoff'].get('uncommitted_files'):
        reason = 'handoff lists uncommitted files'
    if sum(e.get('branch') == match.get('branch') for e in entries) > 1:
        reason = 'local branch is used by another worktree'
    row['checks'] = {'clean': status == 0 and not dirty, 'contained_in_pushed_trunk': merged,
                     'plain_removal': 'not attempted in watch-only mode'}
    if reason:
        row.update(outcome='kept', reason=reason)
    return row


def archive_worktree_check(candidate):
    """Archive needs a clean repository even when no removal is proposed."""
    directory = candidate['directory']
    previous = candidate.get('archive_worktree_check') or {}
    root = (handoff.repository_root(directory) or previous.get('path') or
            candidate['handoff'].get('git', {}).get('repository_root'))
    if not root:
        return None
    code, output, error = git_read(directory, 'status', '--porcelain', '--untracked-files=all')
    return {'path': root, 'clean': code == 0 and not output,
            'reason': (error or 'worktree status read failed') if code else
                      ('uncommitted or untracked changes' if output else 'worktree is clean')}


def add_ask(section, candidate, text, choices, reason, ask):
    identity = {'session_id': candidate['session_id'],
                'produced_at': datetime.fromtimestamp(candidate['activity_at'], timezone.utc).isoformat(),
                'text': text}
    section['asks_raised'].append({'rule': 'R3', 'outcome': 'dry run' if ask else 'unbound', 'reason': reason,
        'source_handoff': candidate['path'], 'identity': identity, 'ask': {'text': text, 'identity': identity, 'session_id': candidate['session_id'],
        'directory': candidate['directory'], 'ticket': None, 'choices': choices}})
    section['asks_raised'][-1]['ask'] = checklist.owned_ask(section['asks_raised'][-1]['ask'], ask)


def build_report(discovery, decisions, plan, ask, checks, interactive, started, history=None, auto_apply=None):
    report = {'run_id': uuid.uuid4().hex, 'host': socket.gethostname(), 'started_at': started.isoformat(),
              'scope': discovery['scope'], 'mode': 'watch-only', 'interactive': interactive, 'ask_binding': ask,
              'open_session_checks': [checks], 'errors': discovery['errors'], 'directories': {}}
    if auto_apply:
        report['auto_apply'] = auto_apply
    # Read once, in both modes, so watch-only lists what act mode would skip as already settled.
    indexes = ({binding: ledger_index(kind, report['errors']) for binding, kind in ITEM_TYPES.items()}
               if auto_apply else {})
    asked_sessions = set()
    batch = discovery.get('batch', {'batch_size': None, 'apply_limit': math.inf})
    applying = []
    for candidate in discovery['candidates']:
        is_open = candidate['session_id'] in checks['session_ids']
        if not candidate['abandoned'] and not is_open and not checks.get('failed'):
            continue
        section = report['directories'].setdefault(candidate['directory'],
            {**{key: [] for key, _ in SECTIONS}, **{key: [] for key, _ in APPLY_SECTIONS if auto_apply},
             'filing_outcomes': [], 'worktrees_kept': [], 'handoffs_kept': [], 'handoff_warnings': []})
        if candidate.get('warnings'):
            section['handoff_warnings'].append({'path': candidate['path'], 'warnings': candidate['warnings']})
        if is_open:
            section['open_sessions'].append({key: candidate[key] for key in
                                            ('session_id', 'idle_seconds', 'activity_at', 'path')})
            if (candidate['idle_seconds'] > discovery['idle_days'] * 86400
                    and (history or {}).get(candidate['session_id'], -1) < candidate['activity_at']
                    and candidate['session_id'] not in asked_sessions):
                add_ask(section, candidate, 'Open idle session: ' + candidate['session_id'],
                        ['wrap it', 'leave it', 'close it'],
                        'present directly to user' if interactive else 'would raise an ask; no ask sent in watch-only', ask)
                asked_sessions.add(candidate['session_id'])
                section['asks_raised'][-1].update(open_session=True, activity_at=candidate['activity_at'])
                section['asks_raised'][-1]['ask']['activity_at'] = candidate['activity_at']
            continue
        if not candidate['abandoned']:
            section['handoffs_kept'].append(dict(path=candidate['path'], outcome='kept',
                reason='open-session check failed; abandonment unknown'))
            continue
        if candidate.get('terminal_closed'):
            section.setdefault('terminal_closed', []).extend(
                dict(row, source_handoff=candidate['path'], outcome='dry run') for row in candidate['terminal_closed'])
        outcomes = []
        for item in candidate['items']:
            decision = decisions.get((candidate['path'], identity_key(item['identity'])))
            if item.get('settled_apply'):
                decision = {'rule': 'R4', 'destination': {'lesson': 'lessons', 'knowledge': 'knowledge'}[item['item']['type']]}
            try:
                if decision is None and item.get('offered') is False and item['identity_occurrences'] == 1:
                    row = dict(identity=item['identity'], source_handoff=candidate['path'], item=item['item'],
                               rule=None, outcome='not offered',
                               reason=f"Left for a later sweep run; batch size {batch['batch_size']}")
                else:
                    row = plan_item(candidate, item, decision, plan, ask)
            except Exception as exc:
                # One item's validation or planning failure must not hide the
                # run. Keep its source and continue reporting the other items.
                row = dict(identity=item['identity'], source_handoff=candidate['path'], item=item['item'],
                           rule=decision.get('rule') if decision else None,
                           destination=decision.get('destination') if decision else None,
                           outcome='failed', error=f'{type(exc).__name__}: {exc}')
            outcomes.append(row)
            section['filing_outcomes'].append(row)
            binding = row.get('binding')
            if auto_apply and binding in APPLY_OPERATIONS and row['outcome'] == 'carried':
                if auto_apply[binding] == 'apply':
                    plan_apply(section, row, candidate['session_id'], indexes[binding], candidate['directory'], ask)
                    if row['outcome'] == 'would apply':
                        applying.append((section, row))
                else:
                    row['reason'] = auto_apply['reason']
            if binding == 'ask':
                section['asks_raised'].append(row)
            elif row.get('rule') in ('R1', 'R6') and row['outcome'] == 'dry run':
                section['items_dropped'].append(row)
            elif row.get('rule') in ('R2', 'R5', 'R7') and row['outcome'] in ('dry run', 'unbound'):
                key = {'R2': 'comments_added', 'R5': 'new_tickets', 'R7': 'documents_changed'}[row['rule']]
                section[key].append(row)
        dirty = candidate['handoff'].get('uncommitted_files', [])
        if dirty:
            add_ask(section, candidate, 'Uncommitted files for session ' + candidate['session_id'] +
                    ' in ' + candidate['directory'] + ': ' + ', '.join(dirty),
                    ['keep work', 'review files'], 'handoff lists uncommitted files', ask)
        clean_check = archive_worktree_check(candidate)
        candidate['archive_worktree_check'] = clean_check
        archive = (not candidate.get('kept_open') and not dirty and not any(row.get('reason') for row in candidate.get('terminal_closed', []))
                   and (clean_check is None or clean_check['clean']) and
                   not any(row.get('native_step') in checklist.NATIVE for row in outcomes) and
                   all(row['outcome'] == 'dry run' or
                       (row.get('already_settled') and row['outcome'] in ('already_written', 'dropped'))
                       for row in outcomes))
        key = 'handoffs_archived' if archive else 'handoffs_kept'
        section[key].append({'path': candidate['path'], 'outcome': 'dry run' if archive else 'kept',
            'worktree_check': clean_check,
            'destination': str(Path(candidate['path']).parent / 'archive' / Path(candidate['path']).name),
            'reason': 'all items would be filed or dropped' if archive else 'unfiled items, unbound ask, or uncommitted files',
            'kept_open': candidate.get('kept_open', []), **handled_counts(candidate)})
    # The oldest items, lessons and knowledge alike, are applied first; the rest wait for a later run.
    # Copies of one item in several handoffs share one slot: its shared ledger settles them together.
    applying.sort(key=lambda entry: (produced(entry[1]['identity']), entry[1]['source_handoff']))
    slot = lambda row: handoff.session_item_identity(ledger_item(row))
    allowed = set(list(dict.fromkeys(slot(row) for _, row in applying))[:batch['apply_limit']])
    for section, row in applying:
        if slot(row) in allowed:
            continue
        section['would_apply'].remove(row)
        row.update(outcome='carried', apply_limited=True, reason='Apply limit reached; a later run applies it')
    protected = worktree_protection(discovery, report, checks)
    for candidate in discovery['candidates']:
        if not candidate['abandoned']:
            continue
        section = report['directories'][candidate['directory']]
        worktree = worktree_plan(candidate, protected)
        if worktree:
            if worktree['outcome'] == 'dry run':
                if worktree not in section['worktrees_removed']:
                    section['worktrees_removed'].append(worktree)
            else:
                section['worktrees_kept'].append(worktree)
                add_ask(section, candidate, 'Keep worktree ' + worktree['path'] + ': ' + worktree['reason'],
                        ['review worktree', 'leave it'], worktree['reason'], ask)
                section['asks_raised'][-1]['worktree'] = True
                if ask is None:
                    for row in list(section['handoffs_archived']):
                        if row['path'] == candidate['path']:
                            section['handoffs_archived'].remove(row)
                            row.update(outcome='kept', reason='unbound worktree ask')
                            section['handoffs_kept'].append(row)
    if 'batch' in discovery:
        rows = [row for section in report['directories'].values() for row in section['filing_outcomes']]
        over = [row for row in rows if row.get('apply_limited')]
        # Distinct identities, not copies: the real backlog.
        left = {identity_key(row['identity']): row for row in rows if row['outcome'] in (*REOFFERED, 'not offered')}
        report['batch'] = dict(discovery['batch'], items_left=len(left),
                               decisions_left=sum(1 for row in left.values()
                                                  if isinstance(row.get('item'), dict) and row['item'].get('type') == 'decision'),
                               apply_limit_reached=bool(over), items_over_limit=len(over),
                               lessons_over_limit=sum(1 for row in over if row.get('binding') == 'lessons'))
    report['nothing_to_do'] = not report['directories'] and not report['errors']
    report['ended_at'] = datetime.now(timezone.utc).isoformat()
    return report


def leave_judged(discovery, decisions):
    """An identity also offered with a judgment is left to it, never closed by its own value."""
    judged = {handoff.session_item_identity(item['item']) for candidate in discovery['candidates']
              if candidate['abandoned'] for item in candidate['items']
              if (candidate['path'], identity_key(item['identity'])) in decisions}
    for candidate in discovery['candidates']:
        candidate['terminal_closed'] = [row for row in candidate['terminal_closed']
                                        if handoff.session_item_identity(row['item']) not in judged]


def handled_counts(candidate):
    """This handoff's settled loops the sweep skipped and hidden copies it closes, when any."""
    counts = {'settled_loops': candidate.get('settled_loops'),
              'terminal_closed': len(candidate.get('terminal_closed', []))}
    return {key: count for key, count in counts.items() if count}


def close_terminal(report):
    """Act mode's receipts for the listed hidden copies; a failed write leaves each row ``dry run``."""
    rows = [row for section in report['directories'].values() for row in section.get('terminal_closed', [])
            if not row.get('reason')]
    if not rows:
        return
    path = handoff.settled_store_path(str(Path(handoff.state_dir()).resolve()))
    try:
        receipts = close_copies(rows, 'sweep', path)
    except OSError as error:
        report['errors'].append({'path': path, 'reason': 'settled store write failed: ' + str(error)})
        return
    for row in rows:
        receipt = receipts.get(handoff.session_item_identity(row['item']))
        if receipt:
            row.update(outcome='closed', receipt=receipt)


def pending_path():
    store = Path(handoff.state_dir()).resolve()
    return store.parent / ('.' + store.name + '.sweep-pending.json')


def require_idle():
    if pending_path().exists() or pending_path().is_symlink():
        raise RuntimeError('sweep already running: incomplete plan; complete the reserved run first '
                           '(inspect names it and its recovery step)')


def driver_state(report, journal, checks, now):
    """Whether a planned act run's driver is `leftover`, `live` or `unknown`, and why."""
    driver = report.get('driver_session_id')
    if not driver:
        return 'unknown', 'the journal names no driver session'
    if checks['failed']:
        return 'unknown', 'an open-session check failed'
    if checks['method'] == NOT_INSPECTED:
        return 'unknown', 'open sessions were not inspected; inspect again with --open-sessions'
    if driver in checks['session_ids']:
        return 'live', f'driver session {driver} is open'
    try:
        transcripts = transcript_index(os.path.expanduser('~'),
                                       os.path.expanduser(os.environ.get('CODEX_HOME', '~/.codex'))).get(driver)
        if not transcripts:
            return 'unknown', f'no transcript found for driver session {driver}'
        last_write = max(path.stat().st_mtime for path in [journal, *transcripts])
        quiet = int(now - last_write)
    except (OSError, ValueError, pickup.SourceError) as exc:
        return 'unknown', f'driver activity cannot be read: {exc}'
    if 'ended_drivers' in checks:
        proofs = checks['ended_drivers']
        if not isinstance(proofs, list) or len(proofs) != 1:
            return 'unknown', 'ended-driver evidence must name exactly one reserved run'
        proof = proofs[0]
        if (not isinstance(proof, dict) or proof.get('run_id') != report['run_id']
                or proof.get('driver_session_id') != driver
                or proof.get('descendants_ended') is not True):
            return 'unknown', 'ended-driver evidence is incomplete or names another run or driver'
        try:
            ended = timestamp(proof.get('ended_at'))
            started = timestamp(report['started_at'])
            if not started <= ended <= now:
                return 'unknown', 'driver end time is outside the reserved run'
        except (TypeError, ValueError, OverflowError):
            return 'unknown', 'driver end time is invalid'
        if journal.stat().st_mtime > ended:
            envelope = read_journal(journal)
            # Only the exact revision saved after validated takeover owns this newer write.
            if (report.get('recovery_proof') == proof
                    and envelope.get('recovery_mtime_ns') == journal.stat().st_mtime_ns):
                last_write = max(path.stat().st_mtime for path in transcripts)
        if last_write > ended:
            return 'live', 'driver transcript or journal was written after the stated end'
        return 'leftover', f'driver session {driver} and all its descendants ended at {proof["ended_at"]}'
    reason = f'driver session {driver} and its journal were last written {quiet} seconds ago'
    return ('leftover' if quiet > DRIVER_QUIET_SECONDS else 'live'), reason


def held_reservation(checks, now):
    """The held store reservation as inspect reports it; only a leftover run gets a recovery step."""
    try:
        reservation = read_reservation()
        run_id, mode = reservation['run_id'], reservation['mode']
        path, report = reserved_operation(run_id, mode)
        journal = journal_path(path)
        started = timestamp(report['started_at']) if 'started_at' in report else journal.stat().st_mtime
        pending = (sum(row.get('outcome') == 'intent' for row in report['work']) if mode == 'act'
                   else len(report['work']) if report['phase'] == 'planned' else 0)
        if report['phase'] == 'completed':
            state, reason = 'leftover', 'the run completed but its reservation was not released'
        elif mode == 'undo':
            state, reason = 'unknown', 'a user-started undo; only the user finishes it, with complete-undo'
        else:
            state, reason = driver_state(report, journal, checks, now)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        return dict(state='unknown', reason=str(exc), recovery=None)
    recovery = None
    if state == 'leftover':
        verb = 'complete' if mode == 'act' else 'complete-undo'
        step = (f'python3 {shlex.quote(str(HERE / "sweep.py"))} {verb} --run-id {run_id} '
                '--results <results-file>')
        if report['phase'] == 'completed':
            recovery = f'Write [] to a results file, then run: {step}'
        else:
            recovery = (f'Before judging or running a new sweep, and writing nothing: for each intent in '
                        f'payload.work of {journal}, look up its identity; report written or already_written only with a real receipt, '
                        'failed with the reason where no write occurred and uncertain where one cannot be ruled out. '
                        f'Inspect the open sessions again, then run: {step} --open-sessions <evidence-file> . '
                        'Repeat for new intents until phase is completed, then inspect again.')
    return dict(run_id=run_id, mode=mode, phase=report['phase'], age_seconds=int(now - started),
                pending=pending, journal=str(journal), state=state, reason=reason, recovery=recovery)


def save_act(path, report):
    if report['phase'] == 'completed':
        report.setdefault('ended_at', datetime.now(timezone.utc).isoformat())
    else:
        report.pop('ended_at', None)
    save_operation(path, report)


def shared_intent(report, row, operation):
    """The intent another copy of this item already planned for the same step, or None."""
    def key(other, step):
        item = other.get('item')
        # An owed write or ask never stands in for one that owes nothing, or for another write's,
        # and a write never stands in for one to another kind of record.
        return (step, identity_key(other['identity']), item.get('type') if isinstance(item, dict) else None,
                None if step == 'ask' else other.get('binding'),
                other.get('settles'), other.get('owed_for'), bool(other.get('files_ask')))
    wanted = key(row, operation)
    return next((first for first in report['work'] if key(first, first['operation']) == wanted), None)


def ask_reference(outcome):
    receipt = outcome.get('receipt')
    return receipt.get('destination') if isinstance(receipt, dict) else receipt


def add_intent(report, row, directory, operation):
    """Plan one intent per operation and item identity; every other copy shares its result."""
    for key in ('item', 'ask'):
        if isinstance(row.get(key), dict):
            carried = row[key]
            row[key] = checklist.record_write._as_judged(carried)
            if 'original_request' in carried:
                row[key]['original_request'] = carried['original_request']
    if operation == 'ask' and 'ask_binding' not in report:
        raise ValueError('act report missing ask_binding; replan delivery with the user profile; pending work retained')
    first = shared_intent(report, row, operation)
    row.update(directory=directory, operation=operation, outcome='intent',
               run_id=report['run_id'], session_id=row['identity']['session_id'],
               text=row['identity']['text'])
    if operation == 'ask':
        row.update(destination='ask', binding='ask')
    elif operation == 'read_ask':
        row.update(request=dict(kind='waiting_status', references=[ask_reference(row['escalation'])])
                   if row['escalation'].get('ask_delivered') else None)
    elif operation == 'native_step':
        row.update(native_step=row['binding'], unattended=True,
                   command=checklist.NATIVE[row['binding']]['command'])
    elif operation in APPLY_OPERATIONS.values():
        row.update(native_step=row['binding'], command=checklist.NATIVE[row['binding']]['command'])
    if first is not None:
        # The copy that proves the original request supplies the ask, so its receipt is checked.
        if (operation == 'ask' and first['outcome'] == 'intent' and 'original_request' in row['ask']
                and 'original_request' not in first['ask']):
            set_ask(report, first, row['ask'])
            settle_shared_asks(report, first)
        row.update(shares_ask=first['write_id'],
                   reason='One intent per item: shares the one planned for ' + first['source_handoff'])
        share_result(row, first)
        return
    row['write_id'] = hashlib.sha256((report['run_id'] + ':' + str(len(report['work'])) + ':' +
                                     identity_key(row['identity'])).encode()).hexdigest()
    if operation == 'ask':
        set_ask(report, row, row['ask'])
    report['work'].append(row)


def set_ask(report, row, ask):
    """Put an ask on its intent, confirming any original request it carries."""
    row['ask'] = checklist.owned_ask(ask, report.get('ask_binding'))
    if 'original_request' in row['ask']:
        try:
            checklist.record_write.prepare_ask_request(report['ask_binding'], row['ask'], row['ask'],
                                                       key=row['identity'])
        except ValueError as error:
            row.update(outcome='failed', error='ask: ' + str(error))
    row.update({key: row['ask'].get(key) for key in ('choices', 'ticket')})


def slot_ask(row, directory, binding):
    slot = row.get('slot') or row['binding']
    return dict(row, binding='ask', destination='ask',
                outcome='dry run' if binding else 'unbound',
                ask=checklist.owned_ask(dict(text=row['identity']['text'], identity=row['identity'],
                         session_id=row['identity']['session_id'], directory=directory,
                         ticket=(row['item'].get('anchor') or {}).get('ticket'),
                         choices=['save through ' + slot, 'leave it']), binding))


def ledger_item(row):
    """The item as its ledger knows it: its own identity, or the source's for a legacy item."""
    item = {'disposition': 'apply through its native step', **row['item'], 'type': row['item_kind']}
    for field in ('session_id', 'produced_at'):
        item[field] = item.get(field) or row['identity'][field]
    return item


def single_item(row):
    """One item as the wrap's modules read a payload."""
    item = ledger_item(row)
    return item, {'subject': {'session_id': row['ledger_session']}, 'resume': {'open_loops': [item]}}


def outcome_for(item, outcomes):
    """This item's outcome among a module's rows, or None when none is recorded."""
    key = handoff.session_item_identity(item)
    return next((outcome for outcome in outcomes if tuple(outcome['identity']) == key), None)


def module_for(kind):
    return checklist.lessons if kind == 'lesson' else checklist.knowledge


# The terminal statuses a ledger row may carry; any other status is a malformed row.
STATUSES = {'lesson': checklist.lessons.STATUSES, 'knowledge': ('captured', 'dropped', 'asked', 'failed')}


def is_settled(kind, outcome):
    """An outcome no later run repeats; a fact about the user settles when its ask is delivered.

    A new-skill lesson stays carried after its ask is delivered, and after the user's yes and its
    hand-off to the skill creator, until the user's answer or a skip reporting the skill written
    drops it.
    """
    if kind == 'lesson':
        return outcome['status'] in ('applied', 'dropped')
    return outcome['status'] in ('captured', 'dropped') or (not outcome.get('sweep_escalation') and bool(outcome.get('ask_delivered')))


def ledger_outcomes(kind, session, errors=None, damaged=None):
    """The latest outcome per item in one session's ledger; a malformed row fails only itself.

    `damaged` collects the identity of each malformed row whose identity still reads, so the
    item it names is applied by nobody until the row is repaired.
    """
    path = handoff.ledger_path(session)
    latest = {}
    for number, row in enumerate(handoff._ledger_records(path), 1):
        if row.get('kind') != module_for(kind).OUTCOME:
            continue
        key = None
        try:
            outcome = row['outcome']
            key = tuple(outcome['identity'])
            if not key or not all(isinstance(part, str) for part in key):
                key = None
                raise ValueError('an outcome needs a string identity')
            if outcome.get('status') not in STATUSES[kind]:
                raise ValueError('unknown status ' + repr(outcome.get('status')))
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            if errors is not None:
                errors.append({'path': path, 'reason': 'ledger row ' + str(number) + ' is malformed (' +
                               error_text(exc) + '); the other rows were searched'})
            if damaged is not None and key is not None:
                damaged.add(key)
            continue
        latest[key] = outcome
    return list(latest.values())


def ledger_index(kind, errors):
    """Every recorded outcome by identity, across every session's ledger, and the damaged identities.

    A wrap records under its own session, which may be neither the producer nor the handoff's.
    """
    found, damaged = {}, set()
    for session in handoff.ledger_sessions():
        if kind == 'lesson':
            checklist.lessons.confirm_waiting(handoff, session)
        for outcome in ledger_outcomes(kind, session, errors, damaged):
            found.setdefault(tuple(outcome['identity']), []).append((session, outcome))
    return {'found': found, 'damaged': damaged}


def recorded_outcome(row, session, index):
    """A settled outcome and the ledger holding it, else the producer's ledger and None.

    The producer's ledger is shared by every handoff carrying the item, so two handoffs never
    apply it twice.
    """
    item = ledger_item(row)
    producer = item['session_id']
    settled = [(ledger, outcome) for ledger, outcome in index['found'].get(handoff.session_item_identity(item), [])
               if is_settled(row['item_kind'], outcome)]
    settled.sort(key=lambda found: (found[0] != producer, found[0] != session))
    return settled[0] if settled else (producer, None)


def settle_lesson(row, outcome):
    """Copy a lesson's outcome onto its row. A lesson in a checkout stays `applied` until it is delivered."""
    if outcome['status'] == 'asked':
        # A new-skill lesson is never written: it stays carried, its handoff kept.
        carry_new_skill(row)
        return
    row['applied_kind'] = 'lesson'
    if outcome['status'] == 'dropped':
        row.update(outcome='dropped', reason=outcome.get('reason'))
    elif outcome['status'] == 'failed':
        row.update(outcome='failed', error=outcome.get('error'))
    else:
        done = 'already_written' if row.get('already_settled') else 'written'
        row.update({key: outcome[key] for key in LESSON_FIELDS if outcome.get(key) not in (None, [])})
        row.update(receipt=outcome.get('commit') or outcome.get('target'), destination=outcome.get('target'),
                   ask_required=bool(outcome.get('ask')) and not outcome.get('ask_delivered'),
                   outcome='applied' if outcome.get('checkout') and outcome.get('delivery') not in DELIVERED else done)


def settle_capture(row, outcome):
    if outcome['status'] == 'dropped':
        row.update(outcome='dropped', reason=outcome['reason'])
        return
    row.update(applied_kind='knowledge', capture=outcome.get('capture'))
    if outcome.get('status') == 'asked':
        row.update(receipt=outcome.get('receipt') or 'ask delivered', destination='ask', outcome='already_written')
        return
    files = [*outcome.get('created', []), *outcome.get('updated', [])]
    row.update(created=outcome.get('created', []), updated=outcome.get('updated', []),
               receipt=', '.join(files) or outcome.get('capture'), destination=files[0] if files else None,
               outcome='already_written' if row.get('already_settled') else 'written')


def settle_prior(row, outcome):
    """An outcome this run found, not one it made: never its work, and never in its undo."""
    row['already_settled'] = True
    (settle_lesson if row['item_kind'] == 'lesson' else settle_capture)(row, outcome)
    if row['outcome'] != 'dropped':
        row['reason'] = 'Already settled; its ledger holds the receipt'


def recorded_ask(section, row, found, directory, ask):
    """A new-skill lesson whose ask is not delivered raises its recorded ask again, with no new
    assessment. A delivered or answered one goes to the agent's assessment, which carries the answer."""
    item = ledger_item(row)
    asked = [(ledger, outcome) for ledger, outcome in found if outcome['status'] == 'asked']
    if any(outcome.get('ask_delivered') or outcome.get('approved') for _, outcome in asked):
        return False  # Delivered or answered in some ledger: never raised again.
    found = next(((ledger, outcome) for ledger, outcome in asked if isinstance(outcome.get('choices'), list)), None)
    if found is None:
        return False
    try:
        payload = checklist.ask_payload(checklist.lessons.asking(item, found[1]['choices']),
                                        {'session_id': found[0], 'working_directory': directory}, ask)
    except ValueError:
        return False  # An ask that cannot be rebuilt goes back to the agent's assessment.
    row.update(ledger_session=found[0], item_kind='lesson')
    followup = dict(row, binding='ask', destination='ask', outcome='dry run' if ask else 'unbound',
                    settles='lesson', directory=directory,
                    reason='New-skill lesson: its recorded ask is raised again until delivered',
                    ask=dict(payload, identity=row['identity']))
    carry_new_skill(row)
    section['asks_raised'].append(followup)
    return True


def protected_proposal(section, row, found, directory, ask):
    """A lesson proposed for a protected target takes no apply slot while the target is unchanged: it
    stays carried, and its recorded ask is raised again until delivered. A changed target goes back to
    the agent's assessment, which drops the lesson once its change is in the file."""
    proposed = [(ledger, outcome) for ledger, outcome in found
                if outcome['status'] == 'asked' and outcome.get('protected') is True
                and outcome.get('target_sha256') is not None
                and outcome['target_sha256'] == checklist.lessons.target_fingerprint(outcome['target'])]
    if not proposed:
        return False
    ledger, outcome = proposed[0]
    followup = None
    if not any(outcome.get('ask_delivered') for _, outcome in found):
        try:
            payload = checklist.ask_payload(checklist.lessons.proposing(ledger_item(row), outcome),
                                            {'session_id': ledger, 'working_directory': directory}, ask)
        except (KeyError, ValueError):
            return False  # An ask that cannot be rebuilt goes back to the agent's assessment.
        followup = dict(row, ledger_session=ledger, item_kind='lesson', binding='ask', destination='ask',
                        outcome='dry run' if ask else 'unbound', settles='lesson', directory=directory,
                        reason=PROTECTED_REASON, ask=dict(payload, identity=row['identity']))
    row.update(ledger_session=ledger, outcome='carried', protected_proposal=True,
               reason='Protected proposal awaiting its owner: its target is unchanged since the ask, so it takes '
                      'no apply slot')
    if followup:
        section['asks_raised'].append(followup)
    return True


def carry_new_skill(row):
    """The lesson's filing row stays carried, so its handoff is kept, until the user answers."""
    row.update(binding='ask', destination='ask', outcome='carried',
               reason="New-skill lesson: carried until the user answers its ask")


def save_item_outcome(row, **fields):
    outcome = dict(identity=list(handoff.session_item_identity(ledger_item(row))), **fields)
    handoff.append_ledger(row['ledger_session'], {'kind': module_for(row['item_kind']).OUTCOME,
                                               'outcome': outcome})
    return outcome


def executable_proposal(row, proposal):
    if not isinstance(proposal, dict):
        return False
    if row['item_kind'] == 'knowledge':
        try:
            checklist.knowledge._validate([dict(proposal, index=0)], [ledger_item(row)])
        except ValueError:
            return False
        return True
    return (proposal.get('recommend') == 'apply' and bool(proposal.get('target'))
            and bool(proposal.get('edits')))


def plan_answered_item(report, row, proposal=None):
    """A read authorizes a separate native step; it never stands in for a capture."""
    followup = {key: value for key, value in row.items()
                if key not in ('write_id', 'shares_ask', 'escalation', 'sweep_escalation', 'request', 'applying')}
    if proposal is not None:
        followup['approved_proposal'] = proposal
        followup['escalation'] = row['escalation']
    else:
        followup['sweep_failures'] = 0
    add_intent(report, followup, row['directory'], APPLY_OPERATIONS[row['binding']])
    section = report['directories'][row['directory']]
    section['filing_outcomes'] = [followup if old is row else old for old in section['filing_outcomes']]
    row.update(outcome='escalated', reason='Owner answered; native step planned')


def escalate_item(report, row, assessment):
    question = assessment.get('question')
    choices = assessment.get('choices')
    if (not isinstance(question, str) or not question.strip() or not isinstance(choices, list)
            or 'discard' not in choices
            or ('apply' in choices and not executable_proposal(row, assessment.get('proposal')))
            or ('applied' if assessment.get('protected') else
                'apply' if executable_proposal(row, assessment.get('proposal')) else 'reassess') not in choices
            or assessment.get('recommendation') not in choices
            or not assessment.get('evidence') or not isinstance(assessment.get('proposal'), dict)):
        raise ValueError('ask requires an item-specific question, evidence, proposal, executable choices and recommendation')
    prior = outcome_for(ledger_item(row), ledger_outcomes(row['item_kind'], row['ledger_session']))
    outcome = prior if prior and prior.get('sweep_escalation') else save_item_outcome(
        row, status='asked', sweep_escalation=True, assessment=assessment, reason=question)
    row.update(outcome='escalated', sweep_escalation=True, reason=question)
    if outcome.get('ask_delivered'):
        return
    item = dict(ledger_item(row), context=question + '\nChecked: ' + str(assessment['evidence']) +
                '\nProposal: ' + json.dumps(assessment['proposal']) +
                '\nRecommendation: ' + assessment['recommendation'], choices=choices)
    raise_item_ask(report, row, item, row['item_kind'], question)
    row.update(outcome='escalated', sweep_escalation=True, reason=question if report['ask_bound'] else question + '; undelivered: no ask binding')


def plan_apply(section, row, session, index, directory, ask):
    """Mark what act mode would apply, unless a ledger already settles it."""
    row.update(item_kind=ITEM_TYPES[row['binding']], handoff_session=session)
    try:
        if handoff.session_item_identity(ledger_item(row)) in index['damaged']:
            row.update(outcome='carried', ledger_damaged=True,
                       reason='A ledger row for this item is malformed; nothing is applied until it is repaired')
            return
        row['ledger_session'], prior = recorded_outcome(row, session, index)
    except Exception as exc:
        row.update(outcome='failed', error=error_text(exc))
        return
    found = index['found'].get(handoff.session_item_identity(ledger_item(row)), [])
    row['sweep_failures'] = max((outcome.get('sweep_failures', 0) for _, outcome in found), default=0)
    pending = next(((ledger, outcome) for ledger, outcome in found if outcome.get('sweep_escalation')), None)
    if not prior and pending:
        ledger, escalation = pending
        row.update(outcome='waiting', ledger_session=ledger, escalation=escalation, reason=escalation['reason'])
        return
    if not prior and row['item_kind'] == 'lesson' and (protected_proposal(section, row, found, directory, ask)
                                                       or recorded_ask(section, row, found, directory, ask)):
        return
    if prior:
        settle_prior(row, prior)
        if row['outcome'] == 'applied':
            row['reason'] = (prior['delivery'] if prior.get('delivery') in
                             (checklist.lessons.WRITTEN_WAITING, checklist.lessons.DELIVERY_WAITING)
                             else 'Committed, not pushed; act mode delivers it')
        section['already_settled'].append(row)
    else:
        row.update(outcome='would apply', reason='Auto-apply setting on; act mode applies this item')
        section['would_apply'].append(row)


def compact_batch_marks(candidate):
    """Keep the original accounting join without duplicating item bodies."""
    candidate['items'] = [{key: item[key] for key in ('identity', 'offered', 'judged') if key in item}
                          for item in candidate.get('items', [])]


def plan_act(report, discovery, ask, config, path, persist=None):
    """Journal intents only. The driving agent performs all profile bindings."""
    for candidate in discovery['candidates']:
        candidate['planned_source'] = True
        compact_batch_marks(candidate)
    report.update(mode='act', phase='planned', work=[], undo_items=[],
                  driver_session_id=handoff.ambient_session_id(),
                  discovery=discovery, ask_bound=ask is not None, ask_binding=ask)
    if report.get('auto_apply'):
        report['persist_binding'] = persist
    close_terminal(report)
    created = 0
    tripwires = {}
    for directory, section in report['directories'].items():
        section['worktrees_removed'] = []
        section['worktrees_kept'] = []
        section['handoffs_archived'] = []
        section['handoffs_kept'] = []
        if report.get('auto_apply'):
            section['would_apply'] = []
        # These proposals depend on checks repeated after filing. Never expose
        # them as deliverable intents until completion has refreshed the premise.
        section['asks_raised'] = [row for row in section['asks_raised']
                                  if not row.get('worktree') and not row.get('open_session')]
        for index, row in enumerate(section['filing_outcomes']):
            row['directory'] = directory
            if row['rule'] == 'R4' and row['outcome'] == 'unbound' and row.get('binding') != 'ask':
                row = slot_ask(row, directory, ask)
                section['filing_outcomes'][index] = row
                section['asks_raised'].append(row)
            if row['outcome'] in ('would apply', 'waiting'):
                add_intent(report, row, directory, 'read_ask' if row.get('escalation') else APPLY_OPERATIONS[row['binding']])
                continue
            if row['outcome'] != 'dry run' and not (row['outcome'] == 'carried' and row.get('binding') in checklist.NATIVE
                                                    and not row.get('ledger_damaged') and not row.get('apply_limited')
                                                    and not row.get('protected_proposal')):
                continue
            if checklist.evidence_settlement(row['rule'], row['item']):
                disposition = checklist.evidence_settlement(row['rule'], row['item'])
                item = ledger_item(dict(row, item_kind=row['item']['type']))
                receipt = handoff.settlement_receipt(item, 'sweep', disposition,
                                                    'already in place under R1', row['destination'])
                handoff.write_settlement_receipts([receipt])
                row.update(outcome='already_written', receipt=receipt)
            elif row['rule'] in ('R1', 'R6'):
                row['outcome'] = 'dropped'
            elif row.get('binding') != 'ask':
                operation = {'R2': 'comment', 'R5': 'create_ticket', 'R7': 'edit_document',
                             'R4': 'native_step'}[row['rule']]
                if operation == 'create_ticket' and not shared_intent(report, row, operation) and not (
                        checklist.owed_ask_due(row['item']) and
                        checklist.confirmed_owed_ticket_destination(row['item'], row['destination'])):
                    if created >= config['new_ticket_limit']:
                        row.update(outcome='tripwire', reason='new-ticket limit reached')
                        tripwires[directory] = row['source_handoff']
                        continue
                    created += 1
                add_intent(report, row, directory, operation)
        for row in section['asks_raised']:
            if row['outcome'] == 'dry run':
                add_intent(report, row, directory, 'ask')
    if tripwires:
        directory, source = next(iter(tripwires.items()))
        candidate = next(c for c in discovery['candidates'] if c['path'] == source)
        section = report['directories'][directory]
        add_ask(section, candidate, 'New-ticket limit reached in ' + ', '.join(sorted(tripwires)),
                ['review unfiled items', 'raise limit'], 'tripwire', ask)
        row = section['asks_raised'][-1]
        if ask:
            add_intent(report, row, directory, 'ask')
    save_act(path, report)


def reserve(path, report):
    reservation = dict(run_id=report['run_id'], mode=report['mode'], journal=str(path))
    if pending_path().is_symlink():
        raise ValueError('reservation is a symbolic link')
    if pending_path().exists():
        if read_reservation() != reservation:
            raise ValueError('journal does not own the store reservation')
        return
    with pending_path().open('x') as handle:
        json.dump(reservation, handle)
        handle.flush()
        os.fsync(handle.fileno())


OLD_FORMAT = ('old embedded-Markdown recovery format is unsupported; preserve artifacts and '
              'finish with the matching old package; see docs/sweep.md#previous-format-recovery')
JOURNAL_FORMAT = 'hippocampus-sweep-journal-v1'


class DurableSaveError(Exception):
    """A failed save stops the operation, including inside per-source error handlers."""


def read_reservation():
    if pending_path().is_symlink():
        raise ValueError('reservation is a symbolic link')
    reservation = json.loads(pending_path().read_text())
    if isinstance(reservation, dict) and 'report' in reservation:
        raise ValueError(OLD_FORMAT)
    if not isinstance(reservation, dict) or set(reservation) != {'run_id', 'mode', 'journal'}:
        raise ValueError('invalid sweep reservation')
    return reservation


def reserved_operation(run_id, mode):
    reservation = read_reservation()
    if reservation['run_id'] != run_id or reservation['mode'] != mode:
        raise ValueError('run id does not own the incomplete ' + mode + ' plan')
    envelope = read_journal(Path(reservation['journal']))
    report = envelope['payload']
    if report['run_id'] != run_id or report['mode'] != mode:
        raise ValueError('journal identity differs from the reservation')
    return Path(envelope['report']), report


def load_results(path, work, statuses, ask_binding=None):
    rows = json.loads(path.read_text())
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError('results must be an array of objects')
    known = {row['write_id']: row for row in work}
    applying = {row['write_id']: ('apply_lesson' if row.get('item_kind') == 'lesson' else 'apply_knowledge')
                if row.get('operation') == 'read_ask' else row['operation']
                for row in work if row.get('operation') in (*APPLY_OPERATIONS.values(), 'read_ask')}
    native = {row['write_id'] for row in work if row.get('operation') == 'native_step'} | set(applying)
    result = {}
    for row in rows:
        key = row.get('write_id')
        if key not in known or key in result:
            raise ValueError('unknown or duplicate write id')
        if key in applying and row.get('status') in ('written', 'already_written', 'carried', 'nothing', 'declined', 'not configured'):
            result[key] = dict(write_id=key, status='failed', error='apply rows require an assessment; leave-it results are refused')
            continue
        if key in native and row.get('status') in ('written', 'already_written'):
            raise ValueError('an unattended native step carries items and applies nothing')
        if row.get('status') == 'assessed':
            field = 'lesson' if applying.get(key) == 'apply_lesson' else 'knowledge'
            if key not in applying or not isinstance(row.get(field), dict):
                raise ValueError('assessed requires an applied item and its ' + field + ' row')
        if key not in native and row.get('status') in ('carried', 'nothing', 'not configured', 'declined'):
            raise ValueError('native outcomes require a native step')
        if row.get('status') not in statuses:
            raise ValueError('unsupported result status')
        if row['status'] in ('written', 'already_written'):
            original = known[key]
            if original.get('binding') in checklist.record_write.KINDS:
                receipt = checklist.record_write.receipt(row, original['identity'])
                if row.get('destination') != receipt['destination']:
                    raise ValueError('confirmed write destination must match its receipt')
            elif original.get('operation') == 'ask' and 'original_request' in original.get('ask', {}):
                payload = original['ask']
                checklist.record_write.prepare_ask_request(ask_binding, payload, payload, key=original['identity'])
                saved = checklist.record_write.receipt(row, original['identity'])
                if row.get('destination') != saved['destination']:
                    raise ValueError('confirmed ask destination must match its receipt')
                checklist.require_ask_receipt(ask_binding, saved, payload)
            elif original.get('operation') == 'ask' and (original.get('ask', {}).get('owner_agent')
                                                         or (ask_binding or {}).get('routed_owner')):
                checklist.require_ask_receipt(ask_binding, row.get('receipt'), original['ask'])
                if not isinstance(row.get('destination'), str) or not row['destination'].strip():
                    raise ValueError('confirmed asks require destination')
            elif not all(isinstance(row.get(k), str) and row[k].strip()
                         for k in ('receipt', 'destination')):
                raise ValueError('confirmed writes require receipt and destination')
        if row['status'] == 'failed' and not (row.get('error') or row.get('reason')):
            raise ValueError('failed results require an error')
        result[key] = row
    questions = {}
    for key, row in result.items():
        assessment = row.get('lesson') or row.get('knowledge') or {}
        if row['status'] == 'assessed' and isinstance(assessment, dict) and assessment.get('recommend') == 'ask':
            question = assessment.get('question')
            if not isinstance(question, str) or not question.strip():
                result[key] = dict(write_id=key, status='failed', error='ask requires an item-specific question')
            else:
                questions.setdefault(question, []).append(key)
    for keys in questions.values():
        if len({identity_key(known[key]['identity']) for key in keys}) > 1:
            for key in keys:
                result[key] = dict(write_id=key, status='failed', error='different items require different questions')
    return result


def rehydrate(report):
    """Restore shared outcome rows after a JSON round trip."""
    work = {row['write_id']: row for row in report['work']}
    for section in report['directories'].values():
        for key, rows in section.items():
            section[key] = [work.get(row.get('write_id'), row) for row in rows]


def error_text(error):
    return str(error) or type(error).__name__


def required_outcome(item, outcomes):
    outcome = outcome_for(item, outcomes)
    if outcome is None:
        raise ValueError('the step recorded no outcome for this item')
    return outcome


def apply_lesson(report, row, assessment):
    """Write one assessed lesson through the wrap's module."""
    item, payload = single_item(row)
    protected_target = checklist.lessons._protected(assessment) if assessment.get('recommend') == 'apply' and assessment.get('target') else None
    if protected_target:
        escalate_item(report, row, dict(question='Apply this protected proposal through its owner, or discard: ' + item['context'],
            choices=['applied', 'discard'], recommendation='applied', evidence=assessment.get('evidence'),
            proposal=assessment, protected=True))
        return
    done = checklist.lessons.apply(payload, [dict(assessment, index=0)], handoff, row['ledger_session'])
    if done['protected_asked']:
        raise_item_ask(report, row, done['resume']['open_loops'][0], 'lesson', PROTECTED_REASON)
        row['reason'] = PROTECTED_CARRIED
    elif done['new_skill_asked']:
        raise_item_ask(report, row, done['resume']['open_loops'][0], 'lesson',
                       'New-skill lesson: no skill is created without the user')
    elif done['skill_creator_handoffs'] or done['skill_creator_waiting']:
        # The user said yes. A hand-off is no receipt: the lesson stays carried in its handoff until a
        # skip reports the skill written, and is handed to the creator once, in one run at most.
        carry_new_skill(row)
        key = list(handoff.session_item_identity(item))
        handed = report.setdefault('skill_creator_handed', [])
        if done['skill_creator_handoffs'] and key not in handed:
            handed.append(key)
            row.update(skill_creator=done['skill_creator_handoffs'][0],
                       reason="New-skill lesson approved: hand the proposal to the running tool's skill creator; "
                              'it stays carried in ' + row['source_handoff'] + ' until a skill is reported written')
        else:
            row.update(skill_creator_waiting=True,
                       reason='Handed to the skill creator, waiting for the skill; the proposal is kept in '
                              + row['source_handoff'])
    elif new_skill_open(item, done):
        carry_new_skill(row)
        if (outcome_for(item, done['lesson_outcomes']) or {}).get('protected'):
            row['reason'] = PROTECTED_CARRIED
    else:
        settle_lesson(row, required_outcome(item, done['lesson_outcomes']))


PROTECTED_REASON = 'Protected target: the proposed change goes to an ask; nothing is written or committed'
PROTECTED_CARRIED = 'Protected target: carried until its proposed change is applied through its own authorization'


def new_skill_open(item, done):
    """A new-skill lesson whose delivered ask awaits the user's answer: still carried, unchanged,
    with no outcome in this ledger or an `asked` one (a failed or always-loaded lesson is not)."""
    outcome = outcome_for(item, done['lesson_outcomes'])
    return (outcome is None or outcome['status'] == 'asked') and any(
        handoff.session_item_identity(kept) == handoff.session_item_identity(item) and not kept.get('applied')
        for kept in done['resume'].get('open_loops', []))


def apply_knowledge(report, row, assessment, profile):
    """Check one capture through the wrap's module, measured from this run's start."""
    item, payload = single_item(row)
    done = checklist.knowledge.apply(payload, [dict(assessment, index=0)], handoff, row['ledger_session'],
                                     checklist.knowledge.profile_path(profile),
                                     datetime.fromisoformat(report['started_at']))
    outcome = required_outcome(item, done['knowledge_outcomes'])
    if outcome['status'] == 'failed':
        row.update(outcome='failed', error=outcome['error'])
    elif outcome['status'] == 'captured':
        settle_capture(row, outcome)
    else:
        raise_item_ask(report, row, done['resume']['open_loops'][0], 'knowledge',
                       'Fact about the user: never saved without the user')


def share_result(row, first):
    """Copy the one journaled intent's standing onto a row that shares it."""
    outcome = 'dry run' if first['outcome'] == 'intent' else first['outcome']
    if outcome == 'written' and first['operation'] != 'ask':
        outcome = 'already_written'  # One write: reports and undo name it once.
    row['outcome'] = outcome
    for key in ('receipt', 'destination', 'error'):
        if key in first:
            row[key] = first[key]


def journal_ask(report, followup):
    if report['ask_bound']:
        add_intent(report, followup, followup['directory'], 'ask')


def settle_shared_asks(report, first):
    """Give every row sharing an intent its result; `shares_ask` names the intent, of any operation."""
    for section in report['directories'].values():
        for rows in section.values():
            for row in (rows if isinstance(rows, list) else []):
                if isinstance(row, dict) and row.get('shares_ask') == first['write_id']:
                    share_result(row, first)


def raise_item_ask(report, row, item, settles, reason):
    """A fact about the user or a new-skill lesson is an ordinary ask; delivering it is what
    settles the item here."""
    section = report['directories'][row['directory']]
    ask = checklist.ask_payload(item, {'session_id': row['ledger_session'], 'working_directory': row['directory']}, report['ask_binding'])
    followup = {key: value for key, value in row.items()
                if key not in ('write_id', 'shares_ask', 'native_step', 'command', 'operation', 'applying')}
    followup.update(binding='ask', destination='ask', outcome='dry run' if report['ask_bound'] else 'unbound',
                    settles=settles, reason=reason,
                    ask=dict(ask, identity=row['identity']))
    if row.get('sweep_escalation'):
        row.update(outcome='escalated')
    elif settles == 'lesson':
        carry_new_skill(row)  # Only the ask is delivered; the lesson waits for the answer.
    else:
        row.update(outcome='asked')
        section['filing_outcomes'] = [followup if old is row else old for old in section['filing_outcomes']]
    section['asks_raised'].append(followup)
    journal_ask(report, followup)


def raise_owed_ask(report, row, target):
    """Owed work's record write is confirmed; the item stays unfiled until its ask is too."""
    identity = row['identity']
    row['record_outcome'] = row['outcome']
    item = dict(row['item'], session_id=identity['session_id'], produced_at=identity['produced_at'])
    try:
        if 'original_request' not in item:
            _, name, lines = checklist._owed_asks_lines(item)
            if not any(line.get('request_pending') and all(line.get(field) == value for field, value in name.items())
                       for line in lines):
                raise ValueError('missing original request proof; owed item retained without another ask write')
            if not report['ask_bound']:
                row.update(outcome='unbound', missing_binding='ask', error='missing ask binding',
                           reason='Record written; missing ask binding; the item stays carried')
                return
        ticket = checklist.owed_ticket(row['rule'], row['binding'], item, row['destination'], target)
        subject = {'working_directory': row['directory']}
        ask = (checklist.ask_payload(item, subject, report['ask_binding']) if 'original_request' in item
               else checklist.owed_ask_payload(item, subject, report['ask_binding'], ticket))
        proof = checklist.record_write.prepare_ask_request(report['ask_binding'], ask, ask,
                                                          key=checklist.owed_ask_identity(identity))
        ask = dict(proof['request']['item'], original_request=proof)
        row['item']['original_request'] = proof
    except ValueError as error:
        row.update(outcome='failed', error='ask: ' + str(error))
        return
    asked_as = checklist.owed_ask_identity(identity)
    followup = dict(rule=row['rule'], binding='ask', destination='ask', outcome='dry run',
                    reason='Owed work: file its ask', source_handoff=row['source_handoff'],
                    identity=asked_as, directory=row['directory'], item=row['item'],
                    ask=dict(ask, identity=asked_as), owed_for=row['write_id'])
    row['outcome'] = 'ask pending'
    report['directories'][row['directory']]['asks_raised'].append(followup)
    add_intent(report, followup, row['directory'], 'ask')


def settle_owed_ask(report, followup):
    """Only a confirmed ask settles the owed item whose record write it follows."""
    row = next(row for row in report['work'] if row['write_id'] == followup['owed_for'])
    if followup['outcome'] in ('written', 'already_written'):
        try:
            checklist.require_ask_receipt(report['ask_binding'], followup.get('receipt'), followup['ask'])
        except ValueError as error:
            followup.update(outcome='failed', error=str(error))
        else:
            checklist.note_owed_ask_filed(row['item'])
            row.update(outcome=row['record_outcome'], ask_status='filed', ask_receipt=followup['receipt'])
            settle_shared_asks(report, row)
            return
    row.update(outcome=followup['outcome'], error='ask: ' + (followup.get('error') or followup['outcome']))
    settle_shared_asks(report, row)


def landed(row, error):
    """What an error left behind: work the ledger holds stands, and goes on to delivery."""
    kind = row['item_kind']
    try:
        outcome = outcome_for(ledger_item(row), ledger_outcomes(kind, row['ledger_session']))
    except Exception:
        outcome = None
    if outcome and outcome.get('status') == ('applied' if kind == 'lesson' else 'captured'):
        (settle_lesson if kind == 'lesson' else settle_capture)(row, outcome)
        row.pop('error', None)
        row['warning'] = 'Applied, then a later step failed: ' + error_text(error)
    else:
        row.update(outcome='failed', error=error_text(error))


def apply_assessed(report, row, result, profile):
    """Whatever one assessment raises fails only its own item; the others still apply."""
    try:
        recorded = outcome_for(ledger_item(row), ledger_outcomes(row['item_kind'], row['ledger_session']))
        if recorded and is_settled(row['item_kind'], recorded) and not row.get('applying'):
            # Another handoff in this run carried the item and got there first.
            settle_prior(row, recorded)
        elif row.get('approved_proposal'):
            if result.get('knowledge') != row['approved_proposal']:
                raise ValueError('capture must match the approved proposal')
            apply_knowledge(report, row, row['approved_proposal'], profile)
        elif row.get('escalation'):
            pending = row['escalation']
            assessment = result.get('lesson') or result.get('knowledge') or {}
            if not pending.get('ask_delivered'):
                escalate_item(report, row, pending['assessment'])
            elif assessment.get('answer') in ('apply', 'discard', 'applied', 'reassess'):
                status = assessment.get('waiting_status')
                if (not isinstance(status, dict) or record_read.verdict(json.dumps(status), 'waiting_status')[0]
                        or not any(entry['state'] in ('answered', 'resolved') and entry['reference'] ==
                                   ask_reference(pending)
                                   and entry.get('answer') == assessment['answer'] for entry in status['rows'])):
                    raise ValueError('answer requires an answered waiting_status read; ask kept open')
                answer = assessment['answer']
                if answer not in pending['assessment']['choices']:
                    raise ValueError('answer is not a recorded choice')
                if answer in ('discard', 'applied'):
                    outcome = save_item_outcome(row, status='dropped', reason=assessment.get('reason') or 'Owner chose ' + answer)
                    (settle_lesson if row['item_kind'] == 'lesson' else settle_capture)(row, outcome)
                elif answer == 'reassess':
                    save_item_outcome(row, status='failed', reason='Owner requested reassessment', sweep_failures=0)
                    plan_answered_item(report, row)
                else:
                    proposal = pending['assessment']['proposal']
                    if row['item_kind'] == 'knowledge':
                        plan_answered_item(report, row, proposal)
                        return
                    apply_lesson(report, row, proposal)
            else:
                row.update(outcome='escalated', reason='Ask answer unreadable or pending; kept open')
        elif (result.get('lesson') or result.get('knowledge') or {}).get('recommend') == 'ask':
            escalate_item(report, row, result.get('lesson') or result['knowledge'])
        elif row['item_kind'] == 'knowledge' and result['knowledge'].get('recommend') == 'discard':
            reason = result['knowledge'].get('reason')
            if not isinstance(reason, str) or not reason.strip():
                raise ValueError('discard requires a reason')
            settle_capture(row, save_item_outcome(row, status='dropped', reason=reason))
        elif row['operation'] == 'apply_lesson':
            apply_lesson(report, row, result['lesson'])
        else:
            apply_knowledge(report, row, result['knowledge'], profile)
    except SystemExit:
        # The profile validator exits after printing why; the item keeps its source.
        row.update(outcome='failed', error='the knowledge profile is invalid')
    except Exception as exc:
        if row.get('escalation'):
            row.update(outcome='escalated', reason='Unreadable answer; ask kept open', error=error_text(exc))
        else:
            landed(row, exc)


def mark_applying(row):
    """Committed with the intent: an outcome a retry then finds is this run's own work."""
    try:
        recorded = outcome_for(ledger_item(row), ledger_outcomes(row['item_kind'], row['ledger_session']))
    except Exception:
        return  # An unreadable ledger fails the item when it is applied.
    if not (recorded and is_settled(row['item_kind'], recorded)):
        row['applying'] = True


def record_delivered_ask(row):
    """Keep the delivery beside the outcome, so a later run never raises the same ask."""
    module = module_for(row['settles'])
    try:
        outcome = outcome_for(ledger_item(row), ledger_outcomes(row['settles'], row['ledger_session']))
        receipt = row.get('receipt')
        if outcome and not (outcome.get('ask_delivered') and outcome.get('receipt') == receipt):
            handoff.append_ledger(row['ledger_session'], {'kind': module.OUTCOME, 'outcome': {
                **outcome, 'ask_delivered': True, 'receipt': receipt}})
    except Exception as exc:
        row['warning'] = 'Ask delivered, but its ledger was not updated: ' + error_text(exc)


def lesson_rows(report, *outcomes):
    return [row for section in report['directories'].values() for row in section['filing_outcomes']
            if row.get('applied_kind') == 'lesson' and row['outcome'] in outcomes]


def not_pushed(rows, error):
    for row in rows:
        row.update(outcome='not pushed', error=error, delivery=checklist.lessons.NOT_PUSHED if row.get('commit')
                   else checklist.lessons.CARRIED)


def deliver_lessons(report, rows):
    """Push through the wrap's delivery, once per ledger; only a delivered commit is a receipt."""
    bound = report['persist_binding'] is not None
    for session in sorted({row['ledger_session'] for row in rows}):
        group = [row for row in rows if row['ledger_session'] == session]
        try:
            delivered = checklist.lessons.deliver(handoff, session, bound, checklist.lessons.routing_rules())
        except Exception as exc:
            not_pushed(group, error_text(exc))
            continue
        for row in group:
            outcome = outcome_for(ledger_item(row), delivered)
            if outcome is None:
                not_pushed([row], 'delivery recorded no outcome for this commit')
                continue
            settle_lesson(row, outcome)
            if row['outcome'] == 'applied':
                not_pushed([row], outcome.get('error') or 'not pushed')
            else:
                row.pop('error', None)


def raise_lesson_ask(report, row):
    """An applied lesson's ask is text only, written once its delivered commit is known."""
    section = report['directories'][row['directory']]
    outcome = required_outcome(ledger_item(row), ledger_outcomes('lesson', row['ledger_session']))
    item = {key: value for key, value in row['item'].items() if key != 'choices'}
    item.update(applied=True, commit=outcome.get('commit'), ask_text=checklist.lessons.ask_text(outcome))
    ask = checklist.ask_payload(item, {'session_id': row['ledger_session'], 'working_directory': row['directory']}, report['ask_binding'])
    followup = dict(rule='R3', outcome='dry run' if report['ask_bound'] else 'unbound', binding='ask',
                    destination='ask', reason='Applied lesson for an always-loaded rules file',
                    source_handoff=row['source_handoff'], identity=row['identity'], directory=row['directory'],
                    item=row['item'], ask=dict(ask, identity=row['identity']), settles='lesson',
                    item_kind='lesson', ledger_session=row['ledger_session'])
    section['asks_raised'].append(followup)
    journal_ask(report, followup)


def advance_lessons(report, protected, save):
    """Move applied lessons toward delivery; true while new work awaits the driving agent.

    Worktree and archive checks wait for this, so they see delivered commits. A commit whose
    session is open again is held: not pushed now, delivered by a later sweep.
    """
    rows = lesson_rows(report, 'applied')
    waiting = [row for row in rows if row.get('delivery') in
               (checklist.lessons.WRITTEN_WAITING, checklist.lessons.DELIVERY_WAITING)]
    for row in waiting:
        row.update(outcome='not pushed', error=row.get('reason') or row['delivery'])
    rows = [row for row in rows if row not in waiting]
    held = [row for row in rows if protected(row)]
    not_pushed(held, OPEN_SESSION + '; delivery waits for a later sweep')
    rows = [row for row in rows if row not in held]
    if rows:
        persist = next((row for row in report['work'] if row['operation'] == 'persist'), None)
        if report['persist_binding'] and persist is None:
            directory = rows[0]['directory']
            row = dict(report['persist_binding'], binding='persist', rule=None, source_handoff=None, directory=directory,
                       checkouts=sorted({row['checkout'] for row in rows}),
                       surfaces=[surface for row in rows for surface in row.get('surfaces', [])],
                       identity={'session_id': report['run_id'], 'produced_at': report['started_at'],
                                 'text': 'Persist lesson commits'})
            add_intent(report, row, directory, 'persist')
            return True
        if persist and persist['outcome'] not in ('written', 'already_written'):
            not_pushed(rows, 'persist did not confirm (' + persist['outcome'] + '): ' + (persist.get('error') or 'no error given'))
        else:
            save()
            deliver_lessons(report, rows)
            save()
    # Only a delivered commit raises its ask; a commit not pushed keeps the handoff and asks later.
    for row in lesson_rows(report, 'written', 'already_written'):
        if row.get('ask_required') and not protected(row):
            row['ask_required'] = False
            try:
                raise_lesson_ask(report, row)
            except Exception as exc:
                # The ask stays owed: a failed row keeps the handoff, and the next run raises it.
                report['directories'][row['directory']]['asks_raised'].append(dict(
                    rule='R3', outcome='failed', error=error_text(exc), source_handoff=row['source_handoff'],
                    identity=row['identity'], directory=row['directory'], item=row['item']))
    return any(row['outcome'] == 'intent' for row in report['work'])


def resume_cleanup(report):
    """Reconcile a saved pre-action boundary without repeating a confirmed effect."""
    for section in report['directories'].values():
        for row in list(section['worktrees_removed']):
            if row['outcome'] != 'uncertain':
                continue
            if Path(row['path']).exists():
                # No removal happened; repeat live safety checks before trying it.
                section['worktrees_removed'].remove(row)
                report['attempted_paths'] = [path for path in report.get('attempted_paths', [])
                                             if path != row['path']]
            else:
                row.update(outcome='removed', reason='removal observed after interrupted save',
                           branch_deleted=False, branch_error='local branch deletion not confirmed')
                report['removed_paths'] = sorted(set(report.get('removed_paths', [])) | {row['path']})
        for row in list(section['handoffs_archived']):
            if row['outcome'] != 'uncertain':
                continue
            entry = next(item for item in report['undo_items']
                         if item['kind'] == 'handoff' and item['path'] == row['path']
                         and item['archive'] == row['destination'])
            destination = Path(row['destination'])
            if Path(row['path']).exists() and not (destination.exists() or destination.is_symlink()):
                section['handoffs_archived'].remove(row)
                report['undo_items'].remove(entry)
            else:
                # A recreated source does not undo a confirmed archive move.
                _, snapshot = read_handoff_source(destination)
                if any(snapshot[key] != value for key, value in entry['snapshot'].items()
                       if key != 'st_ctime_ns'):
                    raise ValueError('interrupted archive changed: ' + row['destination'])
                row.update(outcome='archived', reason='archive move observed after interrupted save')


def complete_act(config, run_id, results_path, evidence=None, knowledge_profile=None):
    path, report = reserved_operation(run_id, 'act')
    if report['phase'] == 'completed':
        publish_committed(path, report)
        pending_path().unlink()
        return path, report
    if 'ask_binding' not in report:
        raise ValueError('act report missing ask_binding; replan delivery with the user profile; pending work retained')
    for row in report['work']:
        if row.get('operation') == 'ask':
            row['ask'] = checklist.owned_ask(row['ask'], report['ask_binding'])
            if row.get('outcome') in ('written', 'already_written') or row.get('ask_status') == 'filed':
                checklist.require_ask_receipt(report['ask_binding'], row.get('receipt'), row['ask'])
    rehydrate(report)
    for section in report['directories'].values():
        section.pop('unfiled_items', None)  # A copy an earlier package journaled; never refreshed.
    resume_cleanup(report)
    # Before any early return: a later call may omit it, and a live session must stay protected.
    discovery = report['discovery']
    if evidence is not None:
        discovery['open_session_evidence'] = evidence
    # Evidence and current activity are read on this call, ahead of every write: a session
    # named open now is never applied to, committed or pushed for.
    checks = open_session_checks(config, discovery.get('open_session_evidence',
                                                       read_open_sessions(None)))
    if ('ended_drivers' in checks
            and handoff.ambient_session_id() != report.get('driver_session_id')):
        state, reason = driver_state(report, journal_path(path), checks,
                                     datetime.now(timezone.utc).timestamp())
        if state != 'leftover':
            raise ValueError('ended-driver recovery refused: ' + reason)
        report['recovery_proof'] = checks['ended_drivers'][0]
    report['open_session_checks'] = [checks]
    current = discover('all', config, datetime.now(timezone.utc))
    discovery_failed = any(error.get('blocks_sweep') for error in current['errors'])
    for error in current['errors']:
        if error not in report['errors']:
            report['errors'].append(error)
    originals = {c['path']: c for c in discovery['candidates']}
    for candidate in current['candidates']:
        if candidate['path'] not in originals:
            candidate['worktree_retention_reason'] = 'handoff was not in this run plan: ' + candidate['path']
            discovery['candidates'].append(candidate)
        elif not candidate['abandoned']:
            originals[candidate['path']]['abandoned'] = False
    for candidate in discovery['candidates']:
        if candidate.get('planned_source'):
            compact_batch_marks(candidate)
        else:
            candidate.pop('items', None)
        if discovery_failed or checks['failed'] or candidate['session_id'] in checks['session_ids']:
            candidate['abandoned'] = False
    # Open producers and ledger owners may have no handoff in discovery.
    live = set(checks['session_ids']) | {candidate['session_id'] for candidate in discovery['candidates']
                                       if not candidate['abandoned']}

    def protected(row):
        """An item whose handoff's or producing session is open, or whose abandonment is unknown."""
        return (discovery_failed or checks['failed'] or row['identity']['session_id'] in live
                or row.get('handoff_session') in live or row.get('ledger_session') in live)

    report['protection_evidence'] = protection_evidence(discovery, checks)
    report['protection_evidence']['errors'] = report['errors']
    results = load_results(results_path, report['work'],
                           ('written', 'already_written', 'failed', 'uncertain', 'carried', 'nothing', 'not configured', 'declined', 'assessed'),
                           report['ask_binding'])

    def save():
        save_act(path, report)

    # The journal is committed only around an external effect and once as the call ends. A row with no
    # effect stays uncommitted until then, so an interrupted call is retried with the same results file.
    for row in list(report['work']):
        if row['outcome'] != 'intent':
            continue
        result = results.get(row['write_id'], dict(status='uncertain', error='missing result'))
        target = row.get('destination')
        # Copies of an applied item are applied from its one assessment, each under its own protection.
        copies = [copy for section in report['directories'].values() for copy in section['filing_outcomes']
                  if copy.get('shares_ask') == row['write_id']] if row['operation'] in (*APPLY_OPERATIONS.values(), 'read_ask') else []
        lead = next((each for each in (row, *copies) if not protected(each)), None)
        applies = result['status'] == 'assessed' and lead is not None
        confirmed = result['status'] in ('written', 'already_written')
        owes_ask = bool(row.get('files_ask')) and row['operation'] != 'ask' and (
            confirmed or result['status'] == 'uncertain')
        effect = applies or owes_ask or confirmed and bool(row.get('settles') or row.get('owed_for'))
        if applies:
            mark_applying(lead)
        if effect:
            save()  # Before the row changes: a retry must still find its intent.
        row.update(outcome=result['status'])
        for key in ('receipt', 'destination', 'error', 'reason'):
            if key in result:
                row[key] = result[key]
        if (row['operation'] == 'ask' and row.get('native_step') in checklist.NATIVE
                and row['outcome'] in ('written', 'already_written')):
            row.update(ask_outcome=row['outcome'], ask_status='filed', outcome='carried',
                       reason='Ask delivered; native capture remains pending')
        if row['outcome'] == 'written' and row['operation'] not in ('ask', 'persist'):
            report['undo_items'].append(dict(row, kind='record',
                write_operation=row['operation'], write_outcome='written'))
        if result['status'] == 'assessed':
            applied = None  # The first copy applied; if it fails, the later ones share its failure.
            for each in (row, *copies):
                if protected(each):
                    each.update(outcome='carried', reason=OPEN_SESSION + '; the sweep applies nothing from it')
                elif applied and applied['outcome'] == 'failed':
                    share_result(each, applied)
                else:
                    apply_assessed(report, each, result, knowledge_profile)
                    applied = applied or each
        else:
            for copy in copies:
                share_result(copy, row)
        if row['operation'] in APPLY_OPERATIONS.values() and row['outcome'] == 'failed' and lead is not None:
            prior = outcome_for(ledger_item(lead), ledger_outcomes(lead['item_kind'], lead['ledger_session']))
            error = row.get('error') or row.get('reason') or 'assessment failed'
            failures = lead.get('sweep_failures', 0) + 1
            # A failed approved step must retain its proposal and original ask receipt.
            pending = dict(lead.get('escalation') or (prior if prior and prior.get('sweep_escalation') else {}))
            pending.pop('identity', None)
            pending.update(status='failed', error=error, sweep_failures=failures)
            save_item_outcome(lead, **pending)
            if failures >= 2 and not pending.get('sweep_escalation'):
                proposal = result.get('lesson') or result.get('knowledge') or {}
                escalate_item(report, lead, dict(question='How should this item be settled: ' + lead['identity']['text'],
                    choices=['apply' if executable_proposal(lead, proposal) else 'reassess', 'discard'],
                    recommendation='discard', evidence=error, proposal=proposal))
                for copy in copies:
                    share_result(copy, lead)
                    copy['reason'] = lead['reason']
        for each in (row, *copies):
            each.pop('applying', None)
        if owes_ask:
            # The item as carried, which is what a later R1 or R6 judgment is checked with.
            checklist.note_owed_ask_due(row['item'], target, row.get('destination'))
            if row['outcome'] != 'uncertain':
                if row.get('binding') == 'tickets':
                    checklist.note_owed_ticket_receipt(row['item'], row)
                raise_owed_ask(report, row, target)
        if row.get('owed_for'):
            settle_owed_ask(report, row)
        if row['operation'] not in (*APPLY_OPERATIONS.values(), 'read_ask'):
            settle_shared_asks(report, row)
        if row.get('settles') and row['outcome'] in ('written', 'already_written'):
            record_delivered_ask(row)
        if row['operation'] == 'file_slot' and row['outcome'] == 'failed' and result.get('pending') is True:
            section = report['directories'][row['directory']]
            followup = slot_ask(row, row['directory'], report['ask_binding'])
            followup.pop('write_id', None)
            section['filing_outcomes'] = [followup if old is row else old for old in section['filing_outcomes']]
            section['asks_raised'].append(followup)
            if report['ask_bound']:
                add_intent(report, followup, row['directory'], 'ask')
        if effect:
            save()
    advancing = report.get('auto_apply') and advance_lessons(report, protected, save)
    # An owed item's ask is new work for the driving agent, like a lesson's delivery.
    if advancing or any(row['outcome'] == 'intent' for row in report['work']):
        save()
        return path, report
    history_config = dict(config, report_location=str(path.parent))
    history = read_ask_history(history_config)
    recorded_history = dict(history)
    for section in report['directories'].values():
        for key in ('new_tickets', 'comments_added', 'documents_changed', 'items_dropped',
                    *(key for key, _ in APPLY_SECTIONS if report.get('auto_apply'))):
            section[key] = []
        section['handoffs_kept'] = []
        for row in section['filing_outcomes']:
            if row.get('already_settled') and row['outcome'] in ('already_written', 'dropped'):
                section['already_settled'].append(row)
                continue
            if row.get('applied_kind') and row['outcome'] in ('written', 'not pushed'):
                key = ('knowledge_captured' if row['applied_kind'] == 'knowledge' else
                       'lessons_applied' if row['outcome'] == 'written' else 'lessons_not_pushed')
                section[key].append(row)
            if row['outcome'] == 'dropped':
                section['items_dropped'].append(row)
                continue
            # A ticket or comment written before its owed ask failed is still reported.
            if row.get('record_outcome', row['outcome']) == 'written' and row['rule'] in ('R2', 'R5', 'R7'):
                section[{'R2': 'comments_added', 'R5': 'new_tickets', 'R7': 'documents_changed'}[row['rule']]].append(row)
        for row in section['asks_raised']:
            if row.get('open_session') and row['outcome'] in ('written', 'already_written'):
                history[row['identity']['session_id']] = row['activity_at']
    if history != recorded_history:
        save()
        save_ask_history(history_config, history)
    for candidate in discovery['candidates']:
        if candidate.get('planned_source') and not candidate['abandoned']:
            section = report['directories'].get(candidate['directory'])
            if section is not None:
                section['handoffs_kept'].append(dict(path=candidate['path'], outcome='kept',
                    reason='session became active, open, or abandonment check failed', **handled_counts(candidate)))
    for check in checks['results']:
        if check['outcome'] == 'failed' and check not in report['errors']:
            report['errors'].append(dict(check, reason='open-session check failed; no session counts as abandoned'))
    ask = report['ask_binding']

    def send_ask(row):
        previous = next((old for old in report['work'] if old['operation'] == 'ask'
                         and old['source_handoff'] == row['source_handoff']
                         and old['identity'] == row['identity']), None)
        if previous is not None:
            section = report['directories'][row['directory']]
            section['asks_raised'].remove(row)
            return
        direct = row.get('open_session') and report['interactive']
        if ask or direct:
            add_intent(report, row, row['directory'], 'ask')
            if direct:
                row.update(delivery='direct', binding='direct')
        else:
            row.update(outcome='unbound', binding='ask', destination='ask')

    # Open-idle asks, like worktree-retention asks, use post-filing evidence.
    # Seed configured checks from agent evidence, never their previous results.
    for section in report['directories'].values():
        section['open_sessions'] = []
    asked_sessions = set()
    for candidate in current['candidates']:
        original = originals.get(candidate['path'])
        if not original or not original.get('planned_source') or candidate['session_id'] not in checks['session_ids']:
            continue
        section = report['directories'].get(candidate['directory'])
        if section is None:
            continue
        section['open_sessions'].append({key: candidate[key] for key in
                                        ('session_id', 'idle_seconds', 'activity_at', 'path')})
        if (not checks['failed'] and candidate['idle_seconds'] > config['idle_days'] * 86400
                and history.get(candidate['session_id'], -1) < candidate['activity_at']
                and candidate['session_id'] not in asked_sessions):
            add_ask(section, candidate, 'Open idle session: ' + candidate['session_id'],
                    ['wrap it', 'leave it', 'close it'], 'open session remains idle after filing', ask)
            row = section['asks_raised'][-1]
            row.update(open_session=True, activity_at=candidate['activity_at'], directory=candidate['directory'])
            row['ask']['activity_at'] = candidate['activity_at']
            send_ask(row)
            asked_sessions.add(candidate['session_id'])
    finish_act(report, discovery, ask, path, save, send_ask)
    if report['phase'] == 'completed':
        pending_path().unlink()
    return path, report


def finish_act(report, discovery, ask, path, save, send_ask):
    # All sections finish filing before a worktree can be removed. Include
    # sibling sources below the worktree root, not just exact directory peers.
    checks = report['open_session_checks'][0]
    archived_sources = {row['path'] for section in report['directories'].values()
                        for row in section['handoffs_archived'] if row['outcome'] == 'archived'}
    for candidate in discovery['candidates']:
        if any(Path(candidate['directory']) == Path(root) or Path(root) in Path(candidate['directory']).parents for root in report.get('removed_paths', [])):
            continue
        if candidate['path'] in archived_sources:
            continue
        try:
            check_handoff_source(candidate)
            initial = candidate.get('archive_worktree_check')
            current = archive_worktree_check(candidate)
            if any(check is not None and not check['clean'] for check in (initial, current)):
                candidate['worktree_retention_reason'] = 'related handoff has unconfirmed clean worktree: ' + candidate['path']
        except (ValueError, OSError) as exc:
            candidate['worktree_retention_reason'] = 'related handoff changed or unreadable: ' + candidate['path'] + ': ' + str(exc)
            section = report['directories'].get(candidate['directory'])
            if section is not None:
                for row in section['handoffs_kept']:
                    if row['path'] == candidate['path']:
                        row['error'] = str(exc)
    protected = worktree_protection(discovery, report, checks, act=True)
    removed_paths = set(report.get('removed_paths', []))
    attempted_paths = set(report.get('attempted_paths', []))
    for directory, section in report['directories'].items():
        for candidate in discovery['candidates']:
            if (candidate['directory'] != directory or not candidate['abandoned']
                    or not candidate.get('planned_source')):
                continue
            if any(Path(directory) == Path(root) or Path(root) in Path(directory).parents
                   for root in attempted_paths):
                continue
            proposed = worktree_plan(candidate, protected)
            if not proposed:
                continue
            worktree = proposed['path']
            attempted_paths.add(worktree)
            report['attempted_paths'] = sorted(attempted_paths)
            if proposed['outcome'] != 'dry run':
                if not any(r['path'] == proposed['path'] for r in section['worktrees_kept']):
                    section['worktrees_kept'].append(proposed)
                    temporary = {'asks_raised': []}
                    add_ask(temporary, candidate, 'Keep worktree ' + worktree + ': ' + proposed['reason'],
                            ['review worktree', 'leave it'], proposed['reason'], ask)
                    failure = temporary['asks_raised'][0]
                    failure['directory'] = directory
                    section['asks_raised'].append(failure)
                    send_ask(failure)
                continue
            row = proposed
            try:
                related = [c for c in discovery['candidates']
                           if Path(worktree) == Path(c['directory']) or Path(worktree) in Path(c['directory']).parents]
                for source in related:
                    check_handoff_source(source)
                # Resolve the main checkout before removing this linked checkout.
                _, output, _ = git_read(worktree, 'worktree', 'list', '--porcelain')
                main = output.splitlines()[0].removeprefix('worktree ')
                row.update(outcome='uncertain', reason='plain worktree removal pending')
                section['worktrees_removed'].append(row)
                save()
                for source in related:
                    check_handoff_source(source)
                code, _, error = git_read(main, 'worktree', 'remove', worktree)
                row['checks']['plain_removal'] = code == 0
                if code:
                    raise ValueError(error or 'plain worktree removal failed')
                removed_paths.add(worktree)
                report['removed_paths'] = sorted(removed_paths)
                row.update(outcome='removed', reason='clean branch contained in pushed trunk')
                # Compare-and-delete preserves a concurrently moved branch.
                code, _, error = git_read(main, 'update-ref', '-d',
                    'refs/heads/' + row['branch'], row['commit'])
                row['branch_deleted'] = code == 0
                if code:
                    row['branch_error'] = error or 'local branch deletion failed'
                save()
            except (ValueError, OSError) as exc:
                row.update(outcome='kept', reason=str(exc))
                attempted = row in section['worktrees_removed']
                if attempted:
                    section['worktrees_removed'].remove(row)
                section['worktrees_kept'].append(row)
                temporary = {'asks_raised': []}
                add_ask(temporary, candidate, 'Keep worktree ' + worktree + ': ' + str(exc),
                        ['review worktree', 'leave it'], str(exc), ask)
                failure = temporary['asks_raised'][0]
                failure['directory'] = directory
                section['asks_raised'].append(failure)
                send_ask(failure)
                if attempted:
                    save()
    if any(row['outcome'] == 'intent' for row in report['work']):
        save()
        return
    archive_settled_handoffs(report, discovery, save)


def archive_settled_handoffs(report, discovery, save):
    archived_sources = {row['path'] for section in report['directories'].values()
                        for row in section['handoffs_archived'] if row['outcome'] == 'archived'}
    removed_paths = set(report.get('removed_paths', []))
    for directory, section in report['directories'].items():
        for candidate in discovery['candidates']:
            if (candidate['directory'] != directory or not candidate['abandoned']
                    or not candidate.get('planned_source')):
                continue
            if candidate['session_id'] in report['open_session_checks'][0]['session_ids']:
                continue
            source = candidate['path']
            if source in archived_sources:
                continue
            outcomes = [r for r in section['filing_outcomes'] if r['source_handoff'] == source]
            asks = [r for r in section['asks_raised'] if r['source_handoff'] == source]
            unclosed = any(r['source_handoff'] == source and r['outcome'] != 'closed'
                           for r in section.get('terminal_closed', []))
            initial_check = candidate.get('archive_worktree_check')
            live_check = (initial_check if any(Path(directory) == Path(root) or Path(root) in Path(directory).parents
                                              for root in removed_paths) else archive_worktree_check(candidate))
            clean = all(check is None or check['clean'] for check in (initial_check, live_check))
            archived = (not candidate.get('kept_open') and clean and not unclosed and not candidate['handoff'].get('uncommitted_files') and
                        all(r['outcome'] in ('written', 'already_written', 'dropped') for r in outcomes) and
                        all(r['outcome'] in ('written', 'already_written') for r in asks))
            row = dict(path=source, outcome='kept', worktree_check=live_check,
                       reason='unfiled items, asks, or uncommitted files', kept_open=candidate.get('kept_open', []),
                       **handled_counts(candidate))
            if unclosed:
                row['reason'] = 'a settlement receipt was not written'
            unpushed = [r for r in outcomes if r['outcome'] == 'not pushed']
            if unpushed:
                row['reason'] = 'lesson commits not pushed: ' + '; '.join(
                    (r.get('commit') or 'not committed') + ': ' + r['error'] for r in unpushed)
            if not clean:
                failed_check = next(check for check in (initial_check, live_check)
                                    if check is not None and not check['clean'])
                row['reason'] = 'worktree is not confirmed clean: ' + failed_check['reason']
            if archived:
                try:
                    original = Path(source)
                    check_handoff_source(candidate)
                    target = original.parent / 'archive'
                    if target.is_symlink():
                        raise ValueError('archive is a symbolic link')
                    target.mkdir(exist_ok=True)
                    target = target / original.name
                    if target.exists() or target.is_symlink():
                        target = target.with_name(report['run_id'] + '-' + original.name)
                    row.update(destination=str(target), outcome='uncertain', reason='archive move pending')
                    report['undo_items'].append(dict(kind='handoff', path=source,
                        archive=str(target), snapshot=candidate['source_snapshot']))
                    section['handoffs_archived'].append(row)
                    save()
                    check_handoff_source(candidate)
                    original.rename(target)
                    row.update(outcome='archived', reason='every item filed or dropped')
                    save()
                except (ValueError, OSError) as exc:
                    row.update(outcome='kept', error=str(exc))
                    section['handoffs_kept'].append(row)
                    if row in section['handoffs_archived']:
                        section['handoffs_archived'].remove(row)
                        save()
            else:
                section['handoffs_kept'].append(row)
    report['phase'] = 'completed'
    save()


def report_fields(value, label=''):
    """Render nested report facts as labeled text, without JSON or repr syntax."""
    if isinstance(value, dict):
        return '; '.join(report_fields(child, (label + ' ' + key.replace('_', ' ')).strip())
                         for key, child in value.items()) or (label.capitalize() + ': none')
    if isinstance(value, list):
        return '; '.join(report_fields(child, label + (f' {index}' if len(value) > 1 else ''))
                         for index, child in enumerate(value, 1)) or (label.capitalize() + ': none')
    text = 'not assigned' if value is None else str(value).lower() if isinstance(value, bool) else str(value)
    text = ' '.join(text.splitlines())
    return (label.capitalize() + ': ' if label else '') + text


def report_row(row):
    # Put the filing decision first; retain all remaining facts as labeled text.
    keys = ('item', 'path', 'session_id', 'rule', 'destination', 'outcome', 'reason')
    ordered = {key: row[key] for key in keys if key in row}
    ordered.update({key: value for key, value in row.items() if key not in ordered})
    return '- ' + report_fields(ordered)


def report_header(report, journal=None, revision=None):
    lines = ['# Sweep ' + report['mode'] + ' report', '']
    for key in ('run_id', 'host', 'started_at', 'ended_at', 'scope', 'mode', 'phase', 'interactive'):
        if key in report or key == 'phase':
            lines.append(report_fields(report.get(key, 'completed'), key.replace('_', ' ')))
    if journal is not None:
        lines.extend(['', f'Sweep journal: {journal} (committed revision {revision}).'])
    if report.get('auto_apply'):
        rows = {identity_key(row['identity']): row for section in report.get('directories', {}).values()
                for row in section.get('filing_outcomes', []) if row.get('item_kind')}
        counts = Counter(row.get('outcome') for row in rows.values() if not row.get('already_settled'))
        lines.extend(['', 'Items applied: ' + str(counts['written']) +
                      '; discarded: ' + str(counts['dropped']) + '; escalated: ' + str(counts['escalated']) +
                      '; failed: ' + str(counts['failed'])])
    if report.get('note'):
        lines.extend(['', report['note']])
    return lines


def human_row(row):
    # Identity text and the item are already displayed by the primary text field.
    row = dict(row)
    if isinstance(row.get('identity'), dict):
        row['identity'] = {key: value for key, value in row['identity'].items() if key != 'text'}
    if 'item' in row:
        row.pop('text', None)
    return report_row(row)


def render_operation_report(report, journal=None, revision=None):
    lines = report_header(report, journal, revision)
    for key in ('archive_retention_days', 'applied_note', 'applied_left_in_place'):
        if report.get(key) is not None:
            lines.extend(['', report_fields(report[key], key.replace('_', ' '))])
    if report.get('items'):
        lines.extend(['', '## Items', '', *[human_row(row) for row in report['items']]])
    return '\n'.join(lines) + '\n'


def render_report(report, journal=None, revision=None):
    lines = report_header(report, journal, revision)
    lines.extend(['', ('Watch-only: every action below is proposed; no action executed.'
                      if report['mode'] == 'watch-only' else
                      'Act incomplete: binding work remains pending; intent rows are not executed. Confirmed outcomes and receipts are shown.'
                      if report.get('phase') == 'planned' else
                      'Act: confirmed outcomes and receipts are shown. New this run lists created tickets.')])
    if report.get('phase') == 'planned':
        lines.append(f"Pending work: {sum(row.get('outcome') == 'intent' for row in report.get('work', []))}")
    judged = sum(row.get('outcome') not in ('not offered', 'ambiguous identity') for section in report['directories'].values()
                 for row in section['filing_outcomes'])
    sources = {row['path'] for section in report['directories'].values()
               for key in ('handoffs_archived', 'handoffs_kept', 'open_sessions') for row in section[key]}
    sources.update(candidate['path'] for candidate in report.get('discovery', {}).get('candidates', []))
    lines.extend([f'Run judged items: {judged:16d}', f'Run sources: {len(sources):16d}',
                  f'Run work entries: {len(report.get("work", [])):16d}'])
    # Counts use a fixed width so pending inventory growth adds no report bytes.
    for key, value in report.get('batch', {}).items():
        value = f'{value:16d}' if type(value) is int else report_fields(value)
        lines.append('Batch ' + key.replace('_', ' ') + ': ' + value)
    if report.get('auto_apply'):
        lines.extend(['', report_fields(report['auto_apply'], 'auto apply')])
    if report.get('protection_evidence'):
        lines.extend(['', '## Protection evidence',
                      report_fields(report['protection_evidence'])])
    if report['nothing_to_do']:
        lines.extend(['', 'Nothing to do.'])
    for directory, section in sorted(report['directories'].items()):
        section = dict(section)
        kept = list(section['handoffs_kept'])
        known = {row['path'] for row in (*kept, *section['handoffs_archived'], *section['open_sessions'])}
        if report.get('phase') == 'planned':
            for candidate in report.get('discovery', {}).get('candidates', []):
                if candidate['directory'] == directory and candidate['path'] not in known:
                    kept.append(dict(path=candidate['path'], outcome='kept', reason='pending completion'))
                    known.add(candidate['path'])
        ambiguous = {row.get('source_handoff') for row in section['filing_outcomes']
                     if row['outcome'] == 'ambiguous identity'}
        section['handoffs_kept'] = [dict(row, reason=row.get('reason', '') + '; ambiguous identity requires manual judgment')
                                    if row['path'] in ambiguous else row for row in kept]
        details, seen = [], set()
        for key, title in (*(APPLY_SECTIONS if report.get('auto_apply') else ()), *SECTIONS,
                           ('filing_outcomes', 'Judged filing outcomes'),
                           ('terminal_closed', 'Closed by their own values'),
                           ('handoff_warnings', 'Handoff lint warnings'),
                           ('worktrees_kept', 'Worktrees kept'), ('handoffs_kept', 'Handoffs kept')):
            rows = []
            for row in section.get(key, []):
                if row.get('outcome') in ('not offered', 'ambiguous identity'):
                    continue
                identity = (('source', key, row['path']) if key == 'handoffs_kept' else
                            ('write', row['write_id']) if row.get('write_id') else
                            ('row', json.dumps(row, sort_keys=True)))
                if identity not in seen:
                    seen.add(identity)
                    rows.append(human_row(row))
            if rows:
                details.extend(['', '### ' + title, *rows])
        if details:
            lines.extend(['', '## ' + directory, *details])
    persists = [row for row in report.get('work', []) if row['operation'] == 'persist']
    if persists:
        lines.extend(['', '## Persist for lesson commits', *[human_row(row) for row in persists]])
    if report['errors']:
        lines.extend(['', '## Errors; sources left in place', *[report_row(e) for e in report['errors']]])
    return '\n'.join(lines) + '\n'


def file_signature(status):
    return status.st_ino, status.st_size, status.st_mtime_ns


def atomic_write(path, text, mtime_ns=None):
    """Replace ``path`` with ``text``; return the written file's signature."""
    if path.is_symlink():
        raise ValueError(str(path) + ' is a symbolic link')
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with temporary.open('x') as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
            if mtime_ns is not None:
                os.utime(handle.fileno(), ns=(mtime_ns, mtime_ns))
                os.fsync(handle.fileno())
            signature = file_signature(os.fstat(handle.fileno()))
        if path.is_symlink():
            raise ValueError(str(path) + ' is a symbolic link')
        temporary.replace(path)
        return signature
    finally:
        temporary.unlink(missing_ok=True)


def journal_path(path):
    return path.with_suffix('.journal.json')


# Journal path -> (revision, file signature) as this process last read or wrote it.
known_journals = {}


def read_journal(path):
    if path.is_symlink():
        raise ValueError('journal is a symbolic link: ' + str(path))
    if not path.exists():
        old_report = path.with_suffix('').with_suffix('.md')
        if old_report.is_file() and not old_report.is_symlink():
            with old_report.open() as handle:
                if any(line.rstrip() == '```json' for line in handle):
                    raise ValueError(OLD_FORMAT)
        raise ValueError('sweep journal is missing: ' + str(path))
    with path.open() as handle:
        signature = file_signature(os.fstat(handle.fileno()))
        envelope = json.loads(handle.read())
    if not isinstance(envelope, dict) or envelope.get('format') != JOURNAL_FORMAT:
        raise ValueError('unsupported sweep journal format: ' + str(path))
    report = envelope.get('payload')
    if (not isinstance(report, dict) or report.get('mode') not in ('act', 'undo')
            or report.get('phase') not in ('planned', 'completed')
            or type(envelope.get('revision')) is not int or envelope['revision'] < 1):
        raise ValueError('invalid sweep journal state: ' + str(path))
    associated = Path(envelope['report'])
    expected = report['run_id'] + ('.undo.md' if report['mode'] == 'undo' else '.md')
    if (not associated.is_absolute() or associated.name != expected
            or journal_path(associated) != path or not isinstance(report.get('work'), list)):
        raise ValueError('inconsistent sweep journal identity or report association: ' + str(path))
    if not all(isinstance(row, dict) for row in report['work']):
        raise ValueError('invalid journal work rows')
    work = {row['write_id']: row for row in report['work']}
    if len(work) != len(report['work']):
        raise ValueError('duplicate journal work identities')
    if report['mode'] == 'act':
        directories = report.get('directories')
        if (not isinstance(directories, dict) or not isinstance(report.get('discovery'), dict)
                or not isinstance(report.get('undo_items'), list)):
            raise ValueError('invalid act journal state')
        if report['phase'] == 'completed' and any(row.get('outcome') == 'intent' for row in report['work']):
            raise ValueError('completed journal contains pending intents')
        for row in report['work']:
            if row['run_id'] != report['run_id']:
                raise ValueError('journal work belongs to another run')
        for section in directories.values():
            if not isinstance(section, dict):
                raise ValueError('invalid journal directory state')
            for rows in section.values():
                if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
                    raise ValueError('invalid journal outcome rows')
                for row in rows:
                    if row.get('write_id') in work and row != work[row['write_id']]:
                        raise ValueError('inconsistent shared work state in journal')
    else:
        for key in ('items', 'archive_restorations'):
            if not isinstance(report.get(key), list) or not all(isinstance(row, dict) for row in report[key]):
                raise ValueError('invalid undo journal state')
    known_journals[str(path)] = envelope['revision'], signature
    return envelope


def publish_committed(path, report):
    publish_report(path, report, read_journal(journal_path(path))['revision'])


def publish_report(path, report, revision):
    try:
        atomic_write(path, (render_report if report['mode'] == 'act' else render_operation_report)(
            report, journal_path(path), revision))
    except (OSError, ValueError) as exc:
        raise DurableSaveError(f'Journal committed at {journal_path(path)}; report publication failed: {exc}') from exc


def save_operation(path, report):
    """Commit complete state and its reservation before publishing the derived report."""
    if report['mode'] not in ('act', 'undo'):
        atomic_write(path, render_report(report) if 'directories' in report else render_operation_report(report))
        return
    journal = journal_path(path)
    committed = False
    try:
        # Refuse either destination before committing any new state.
        for target in (path, journal):
            if target.is_symlink():
                raise ValueError(str(target) + ' is a symbolic link')
        key, revision = str(journal), 1
        if key not in known_journals and journal.exists():
            read_journal(journal)
        if key in known_journals:
            previous, signature = known_journals[key]
            if file_signature(journal.stat()) != signature:
                raise ValueError('journal was changed or replaced by another process')
            revision = previous + 1
        if pending_path().exists() or pending_path().is_symlink():
            reservation = read_reservation()
            if reservation != dict(run_id=report['run_id'], mode=report['mode'], journal=str(journal)):
                raise ValueError('journal does not own the store reservation')
        envelope = dict(format=JOURNAL_FORMAT, report=str(path), revision=revision, payload=report)
        recovery_mtime = None
        if (report.get('recovery_proof')
                and handoff.ambient_session_id() != report.get('driver_session_id')):
            recovery_mtime = time.time_ns()
            envelope['recovery_mtime_ns'] = recovery_mtime
        signature = atomic_write(journal, json.dumps(envelope, separators=(',', ':'),
                                                     ensure_ascii=False) + '\n', recovery_mtime)
        committed = True
        known_journals[key] = revision, signature
        reserve(journal, report)
        publish_report(path, report, revision)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        status = 'Journal committed at' if committed else 'Journal save failed at'
        raise DurableSaveError(f'{status} {journal}; no next effect attempted: {exc}') from exc


def auto_apply_for(discovery):
    """The setting's state; an unreadable input stops only what it governs, and is reported."""
    state = checklist.partial_auto_apply_state()
    if state and state['lessons'] == 'failed':
        discovery['errors'].append({'path': 'auto-apply', 'reason': state['reason']})
    return state


def report_directory(config):
    destination = Path(config['report_location']).expanduser().resolve()
    store = Path(handoff.state_dir()).resolve()
    if destination == store or store in destination.parents:
        raise ValueError('report location must be outside the handoff store')
    return destination


def run_path(config, run_id, suffix='.md'):
    if not run_id or any(c not in '0123456789abcdef' for c in run_id):
        raise ValueError('run id must be a hexadecimal sweep run id')
    return report_directory(config) / (run_id + suffix)


def left_in_place(original):
    """What undo keeps: an applied lesson is undone by reverting its commit, not by the sweep."""
    fields = ('applied_kind', 'target', 'change', 'commit', 'delivery', 'pull_request', 'capture', 'created', 'updated')
    return [{key: row[key] for key in fields if key in row}
            for section in original['directories'].values()
            for key in ('lessons_applied', 'lessons_not_pushed', 'knowledge_captured')
            for row in section.get(key, []) if not row.get('already_settled')]


def plan_undo(config, run_id):
    if pending_path().exists() or pending_path().is_symlink():
        reservation = read_reservation()
        if reservation['run_id'] == run_id and reservation['mode'] == 'undo':
            path, report = reserved_operation(run_id, 'undo')
            publish_committed(path, report)
            return path, report
    require_idle()
    original = read_journal(journal_path(run_path(config, run_id)))['payload']
    if original.get('mode') != 'act' or original.get('phase') != 'completed':
        raise ValueError('undo requires a completed act run')
    path = run_path(config, run_id, '.undo.md')
    report = read_journal(journal_path(path))['payload'] if journal_path(path).exists() else dict(
        mode='undo', run_id=run_id, items=[dict(row, outcome='failed')
            for row in original['undo_items']],
        note='Worktree removal and local branch deletion cannot be reversed. '
             'Asks remain delivered. Check each target immediately before reversal; '
             'changes between the check and reversal are not detected. Only failed items retry.')
    applied = left_in_place(original)
    if applied:
        report.update(applied_left_in_place=applied, applied_note='Applied lessons and captures stay in place; '
                      'revert a lesson commit through the repository\'s normal delivery.')
    report.update(phase='planned', work=[], archive_restorations=[])
    for index, row in enumerate(report['items']):
        row.setdefault('write_id', hashlib.sha256((run_id + ':undo:' + str(index)).encode()).hexdigest())
        if row['outcome'] == 'failed':
            if row['kind'] == 'handoff':
                report['archive_restorations'].append(row)
            else:
                report['work'].append(dict(row, operation='reverse'))
    save_operation(path, report)
    return path, report


def complete_undo(config, run_id, results_path):
    path, report = reserved_operation(run_id, 'undo')
    if report.get('phase') == 'completed':
        publish_committed(path, report)
        forget_restored(dict(config, report_location=str(path.parent)), report)
        pending_path().unlink()
        return path, report
    if report.get('phase') != 'planned':
        raise ValueError('undo needs a plan before completion')
    results = load_results(results_path, report['work'], ('reversed', 'conflict', 'failed'))
    ids = {row['write_id'] for row in report['work']}
    for row in report['items']:
        if row['write_id'] not in ids or row['outcome'] != 'failed':
            continue
        result = results.get(row['write_id'], dict(status='failed', error='missing reversal result'))
        row.update(outcome=result['status'], reason=result.get('reason') or result.get('error') or result['status'])
    store = Path(handoff.state_dir()).resolve()
    archive = store / 'archive'
    for row in report['items']:
        if row['kind'] != 'handoff' or row['outcome'] != 'failed':
            continue
        save_operation(path, report)
        try:
            source, target = Path(row['archive']), Path(row['path'])
            if (archive.is_symlink() or source.parent != archive or target.parent != store
                    or source.is_symlink() or target.is_symlink()):
                raise ValueError('restore paths must be regular handoffs in this store and archive')
            if target.exists():
                # Recover a crash between the non-overwriting link and unlink.
                restored = False
                if not source.exists():
                    _, current = read_handoff_source(target)
                    restored = all(current[k] == v for k, v in row['snapshot'].items()
                                   if k != 'st_ctime_ns')
                if restored:
                    row.update(outcome='reversed')
                elif source.exists() and os.path.samefile(source, target):
                    source.unlink()
                    row.update(outcome='reversed')
                else:
                    row.update(outcome='conflict', reason='original path is occupied; archived handoff preserved')
            elif not source.exists():
                raise ValueError('archived handoff is missing (possibly removed by retention)')
            else:
                _, current = read_handoff_source(source)
                if any(current[k] != v for k, v in row['snapshot'].items() if k != 'st_ctime_ns'):
                    row.update(outcome='conflict', reason='archived handoff changed')
                else:
                    # link is exclusive: a newly written handoff is never overwritten.
                    os.link(source, target, follow_symlinks=False)
                    source.unlink()
                    row.update(outcome='reversed')
        except FileExistsError:
            row.update(outcome='conflict', reason='original path is occupied')
        except (OSError, ValueError) as exc:
            row.update(outcome='failed', reason=str(exc))
        save_operation(path, report)
    forget_restored(dict(config, report_location=str(path.parent)), report,
                    lambda: save_operation(path, report))
    report['phase'] = 'completed'
    save_operation(path, report)
    pending_path().unlink()
    return path, report


def execute_retention(config, now, save=None):
    report = dict(mode='retention', started_at=now.isoformat(),
                  archive_retention_days=config['archive_retention_days'], items=[])
    archive = Path(handoff.state_dir()).resolve() / 'archive'
    days = config['archive_retention_days']
    if days is None or not archive.exists():
        if save:
            save(report)
        return report
    if archive.is_symlink():
        raise ValueError('archive is a symbolic link')
    for path in sorted(archive.glob('*.json')):
        if path.is_symlink() or not path.is_file():
            continue
        row = dict(path=str(path), outcome='kept')
        report['items'].append(row)
        try:
            _, snapshot = read_handoff_source(path)
            row['modified_at'] = snapshot['st_mtime_ns'] / 1e9
            if now.timestamp() - row['modified_at'] > days * 86400:
                row.update(outcome='failed', reason='deletion pending')
                if save:
                    save(report)
                _, current = read_handoff_source(path)
                if current != snapshot:
                    raise ValueError('archived handoff changed during retention')
                path.unlink()
                row.update(outcome='deleted', reason='strictly older than configured age')
            else:
                row['reason'] = 'at or newer than age boundary'
        except (OSError, ValueError) as exc:
            row.update(outcome='failed', reason=str(exc))
        if save:
            save(report)
    if save:
        save(report)
    return report


# What prune-reports owns: retention reports, the judged-items and open-session-ask stores and other names stay.
RUN_FILE = re.compile(r'([0-9a-f]{32})(?:\.md|\.md\.gz|\.journal\.json|\.undo\.md|\.undo\.journal\.json)')


def run_hold(files, reserved):
    """The file that keeps a whole old run, with the reason; None when all of them may be deleted."""
    journals = [path for path in files if path.name.endswith('.journal.json')]
    if reserved:
        return (journals or list(files))[-1], 'reserved by the store reservation'
    for path, status in files.items():
        if not stat.S_ISREG(status.st_mode):
            return path, 'not a regular file'
    for path in journals:
        try:
            if read_journal(path)['payload']['phase'] != 'completed':
                return path, 'unfinished sweep run'
        except (OSError, ValueError, TypeError, KeyError, RecursionError) as exc:
            return path, f'unreadable journal: {exc}'
    return None


def prune_reports(config, now, days, apply):
    """Delete the reports and journals of runs untouched for ``days``; a dry run unless ``apply``.

    The caller holds the store lock, so no sweep starts, completes or reserves a run meanwhile.
    """
    if days < 1:
        raise ValueError('prune-reports: --days must be a positive integer')
    result = dict(applied=apply, days=days, files=0, bytes=0, kept=[], errors=[])
    directory = report_directory(config)
    if not directory.exists():
        return result
    reserved = read_reservation()['run_id'] if pending_path().exists() or pending_path().is_symlink() else None
    runs = {}
    for path in sorted(directory.iterdir()):
        match = RUN_FILE.fullmatch(path.name)
        if match:
            runs.setdefault(match[1], []).append(path)
    cutoff = now.timestamp() - days * 86400
    for run_id, paths in runs.items():
        try:
            files = {path: path.lstat() for path in paths}
        except OSError as exc:
            result['errors'].append(dict(path=str(exc.filename), reason=str(exc)))
            continue
        if any(status.st_mtime >= cutoff for status in files.values()):
            continue
        held = run_hold(files, run_id == reserved)
        if held:
            result['kept'].append(dict(path=str(held[0]), reason=held[1]))
            continue
        # Journals last, and stop at a failure: a report is never left without its journal.
        for path in sorted(files, key=lambda path: path.name.endswith('.journal.json')):
            if apply:
                try:
                    path.unlink()
                except OSError as exc:
                    result['errors'].append(dict(path=str(path), reason=str(exc)))
                    break
            result['files'] += 1
            result['bytes'] += files[path].st_size
    return result


def deliver_waiting_report(path):
    report = read_journal(journal_path(path))['payload']
    if report['mode'] != 'act':
        raise ValueError('deliver-waiting requires an act report')
    rehydrate(report)
    report['ask_binding'] = checklist.load_ask_binding()
    report['ask_bound'] = report['ask_binding'] is not None
    rows = lesson_rows(report, 'not pushed', 'applied')
    pending_asks = any(row.get('settles') == 'lesson' and row.get('outcome') not in ('written', 'already_written')
                       for section in report['directories'].values() for row in section['asks_raised'])
    owed = any(row.get('ask_required') for row in lesson_rows(report, 'written', 'already_written'))
    if not rows and not pending_asks and not owed:
        return report
    config = settings()
    discovery = report['discovery']
    checks = open_session_checks(config, discovery.get('open_session_evidence', read_open_sessions(None)))
    report['open_session_checks'] = [checks]
    current = discover('all', config, datetime.now(timezone.utc))
    failed = checks['failed'] or any(error.get('blocks_sweep') for error in current['errors'])
    current_candidates = {candidate['path']: candidate for candidate in current['candidates']}
    for candidate in discovery['candidates']:
        if candidate['path'] in current_candidates:
            candidate['abandoned'] = current_candidates[candidate['path']]['abandoned']
        if failed or candidate['session_id'] in checks['session_ids']:
            candidate['abandoned'] = False
    live = set(checks['session_ids']) | {candidate['session_id']
                                       for candidate in current['candidates'] + discovery['candidates']
                                       if not candidate['abandoned']}

    def protected(row):
        return (failed or row['identity']['session_id'] in live
                or row.get('handoff_session') in live or row.get('ledger_session') in live)

    if rows and all(protected(row) for row in rows) and not pending_asks and not owed:
        return report
    for session in sorted({row['ledger_session'] for row in rows}):
        if any(protected(row) for row in rows if row['ledger_session'] == session):
            continue
        checklist.lessons.deliver_waiting(handoff, session, checklist.lessons.routing_rules())
        for row in rows:
            if row['ledger_session'] == session:
                outcome = outcome_for(ledger_item(row), checklist.lessons.outcomes(handoff, session))
                if outcome and outcome.get('sweep_escalation'):
                    escalate_item(report, row, outcome['assessment'])
                elif outcome:
                    settle_lesson(row, outcome)
                    if row['outcome'] == 'applied':
                        row.update(outcome='not pushed', error=outcome.get('error') or outcome.get('delivery'))
    def save():
        save_act(path, report)
    for row in lesson_rows(report, 'written', 'already_written'):
        if row.get('ask_required') and not protected(row):
            raise_lesson_ask(report, row)
            row['ask_required'] = False
    def send_ask(row):
        if row.get('outcome') in ('written', 'already_written'):
            return
        binding = report['ask_binding']
        if not binding:
            row.update(outcome='unbound', error='missing ask binding')
            return
        result = checklist.record_write.execute(binding, 'asks', row['ask'], row['ask'],
                                               key=row['identity'])
        if result['status'] == 'filed':
            row.update(outcome='written', receipt=result['receipt'])
            if row.get('settles'):
                record_delivered_ask(row)
        else:
            row.update(outcome='failed', error=result.get('error'))
        save()
    for section in report['directories'].values():
        for row in section['asks_raised']:
            if row.get('settles') == 'lesson' and not protected(row):
                send_ask(row)
    for section in report['directories'].values():
        section['lessons_applied'] = [row for row in section['filing_outcomes']
                                      if row.get('applied_kind') == 'lesson' and row['outcome'] == 'written']
        section['lessons_not_pushed'] = [row for row in section['filing_outcomes']
                                         if row.get('applied_kind') == 'lesson' and row['outcome'] == 'not pushed']
    archive_settled_handoffs(report, discovery, save)
    save()
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('deliver-waiting', 'inspect', 'resolve-destination', 'run', 'complete', 'verify-complete', 'undo', 'complete-undo', 'retention', 'prune-reports'))
    parser.add_argument('--report', type=Path)
    parser.add_argument('--scope', help='all or a directory')
    parser.add_argument('--decisions', type=Path)
    parser.add_argument('--user-profile', type=Path)
    parser.add_argument('--open-sessions', type=Path, help='agent-supplied session_ids and method JSON')
    parser.add_argument('--interactive', action='store_true')
    parser.add_argument('--run-id')
    parser.add_argument('--results', type=Path)
    parser.add_argument('--journal', type=Path)
    parser.add_argument('--user-started', action='store_true')
    parser.add_argument('--knowledge-profile', type=Path,
                        help='complete: the knowledge profile (default ~/.config/hippocampus/profile.md)')
    parser.add_argument('--days', type=int, default=7, help='prune-reports: keep runs modified within this window')
    parser.add_argument('--apply', action='store_true', help='prune-reports: delete; without it, a dry run')
    args = parser.parse_args(argv)
    try:
        if args.command == 'deliver-waiting':
            if args.report is None:
                raise ValueError('deliver-waiting requires --report')
            with store_lock():
                report = deliver_waiting_report(args.report)
            print(json.dumps({'report': str(args.report), 'phase': report['phase']}))
            return 0
        if args.command == 'verify-complete':
            if args.journal is None:
                raise ValueError('verify-complete requires --journal')
            report = read_journal(args.journal)['payload']
            if report['mode'] != 'act':
                raise ValueError('verify-complete requires an act journal')
            pending = sum(row.get('outcome') == 'intent' for row in report['work'])
            print(f"Run {report['run_id']}: phase {report['phase']}; pending work: {pending}.")
            if report['phase'] != 'completed':
                print('Resume the same run: perform pending intents and submit results with complete until completed.', file=sys.stderr)
                return 1
            return 0
        config = settings()
        if args.command == 'prune-reports':
            with store_lock():
                result = prune_reports(config, datetime.now(timezone.utc), args.days, args.apply)
            print(json.dumps(result))
            return 1 if result['errors'] else 0
        if args.command in ('complete', 'undo', 'complete-undo', 'retention'):
            with store_lock():
                if args.command in ('complete', 'complete-undo'):
                    if args.results is None:
                        raise ValueError('completion requires --results')
                    if args.command == 'complete':
                        evidence = read_open_sessions(args.open_sessions) if args.open_sessions else None
                        path, report = complete_act(config, args.run_id, args.results, evidence,
                                                    args.knowledge_profile)
                    else:
                        path, report = complete_undo(config, args.run_id, args.results)
                elif args.command == 'undo':
                    if not args.user_started:
                        raise ValueError('undo must be explicitly user-started with --user-started')
                    path, report = plan_undo(config, args.run_id)
                else:
                    require_idle()
                    destination = report_directory(config)
                    destination.mkdir(parents=True, exist_ok=True)
                    path = destination / (uuid.uuid4().hex + '.retention.md')
                    execute_retention(config, datetime.now(timezone.utc),
                                      lambda report: save_operation(path, report))
                    print(path)
                    return 0
                output = dict(report=str(path), journal=str(journal_path(path)), run_id=report['run_id'], work=report.get('work', []),
                              phase=report['phase'], protection_evidence=report.get('protection_evidence'), archive_restorations=report.get('archive_restorations', []))
                if report.get('applied_left_in_place'):
                    output['applied_left_in_place'] = report['applied_left_in_place']
                print(json.dumps(output))
            return 0
        if args.scope is None:
            raise ValueError('inspect, resolve-destination and run require --scope')
        evidence = read_open_sessions(args.open_sessions)
        if args.interactive and args.open_sessions is None and not config['open_session_checks']:
            raise ValueError('interactive sweep requires open-session inspection evidence, including an empty result')
        with store_lock():
            if args.command == 'run':
                if pending_path().exists() or pending_path().is_symlink():
                    reservation = read_reservation()
                    if reservation['mode'] == 'act':
                        path, saved = reserved_operation(reservation['run_id'], 'act')
                        envelope = read_journal(journal_path(path))
                        expected = render_report(saved, journal_path(path), envelope['revision'])
                        repair = (saved['scope'] == args.scope and not path.is_symlink()
                                  and (not path.exists() or path.read_text() != expected))
                        # A completed run has nothing left to reserve the store for, once published.
                        completed = saved['phase'] == 'completed'
                        if repair or completed:
                            publish_committed(path, saved)
                        if completed:
                            pending_path().unlink()
                        if repair:
                            print(json.dumps(dict(report=str(path), journal=str(journal_path(path)),
                                run_id=saved['run_id'], phase=saved['phase'], work=saved['work'],
                                protection_evidence=saved.get('protection_evidence'))))
                            return 0
                require_idle()
            started = datetime.now(timezone.utc)
            checks = open_session_checks(config, evidence)
            history = read_ask_history(config)
            discovery = discover(args.scope, config, started)
            discovery['idle_days'] = config['idle_days']
            discovery['open_session_checks'] = checks
            discovery['open_session_evidence'] = evidence
            for check in checks['results']:
                if check['outcome'] == 'failed':
                    discovery['errors'].append(dict(check, reason='open-session check failed; no session counts as abandoned'))
            for candidate in discovery['candidates']:
                if checks['failed'] or candidate['session_id'] in checks['session_ids']:
                    candidate['abandoned'] = False
                    candidate['terminal_closed'] = []
            record = read_judged(config)
            offer(discovery, record, config['batch_size'])
            discovery['batch']['apply_limit'] = config['apply_limit']
            discovery['protection_evidence'] = protection_evidence(discovery, checks)
            if args.command == 'inspect':
                # First in the output, so a driver reads it before judging anything.
                if pending_path().exists() or pending_path().is_symlink():
                    discovery = {'reservation': held_reservation(checks, started.timestamp()), **discovery}
                print(json.dumps(discovery, indent=2))
                return 0
            if args.command == 'resolve-destination':
                if args.decisions is None:
                    raise ValueError('destination resolution requires --decisions with search responses')
                print(json.dumps(resolve_destinations(discovery, read_decisions(args.decisions, discovery))))
                return 0
            rows = one_judgment(discovery, {**replayed(discovery, record), **read_decisions(args.decisions, discovery)})
            leave_judged(discovery, rows)
            profile_path = args.user_profile
            if profile_path is None:
                profile_path = Path(os.environ.get('CHECKLIST_USER_PROFILE') or
                    str(Path(os.environ.get('XDG_CONFIG_HOME', os.path.expanduser('~/.config'))) / 'hippocampus/checklist-profile.md'))
                if not profile_path.exists():
                    profile_path = None
            profiles = [checklist.load_profile(profile_path)] if profile_path else []
            plan = checklist.compose(profiles)
            ask = checklist.ask_binding(profiles[0]) if profiles else None
            auto_apply = auto_apply_for(discovery)
            report = build_report(discovery, rows, plan, ask, checks, args.interactive, started, history, auto_apply)
            destination = Path(config['report_location']).expanduser().resolve()
            store = Path(handoff.state_dir()).resolve()
            if destination == store or store in destination.parents:
                raise ValueError('report location must be outside the handoff store')
            destination.mkdir(parents=True, exist_ok=True)
            path = destination / (report['run_id'] + '.md')
            if config['mode'] == 'act' and args.decisions is not None:
                # Written before the plan publishes its reservation, so a failed write leaves no pending run.
                save_judged(config, record_judged(report, discovery, record, rows))
                plan_act(report, discovery, ask, config, path,
                         next(step for step in plan if step['id'] == 'persist').get('binding'))
                print(json.dumps(dict(report=str(path), journal=str(journal_path(path)), run_id=report['run_id'], work=report['work'], phase=report['phase'], protection_evidence=report['protection_evidence'])))
            else:
                save_operation(path, report)
                print(path)
        return 0
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (OSError, ValueError, TypeError, KeyError, DurableSaveError) as exc:
        print('sweep: ' + str(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
