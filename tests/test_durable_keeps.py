"""A durable pass fails over the carry limit or past a kept item's due date, and loses nothing."""
import json
import os
import shlex
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from test_record_writes import item, requests, store  # Puts scripts/lib on the import path.
from test_durable_checkpoint import invoke, owned_ask_profile
import checklist
import filing_catchup
import handoff

ROOT = Path(__file__).resolve().parents[1]
PROVIDERS = pytest.mark.parametrize('provider', ['claude', 'codex'])


def today():
    return datetime.now(timezone.utc).date()


def day(offset):
    return (today() + timedelta(days=offset)).isoformat()


def stamp(days_ago):
    return (datetime.now(timezone.utc) - timedelta(days=days_ago)).isoformat().replace('+00:00', 'Z')


@pytest.fixture(autouse=True)
def one_utc_date(request):
    """Due dates are relative to the UTC date, so a run that crosses midnight is run again."""
    started = today()
    yield
    if today() != started:
        pytest.fail('the UTC date changed during this test; rerun it')


@pytest.fixture(autouse=True)
def config(tmp_path, monkeypatch):
    path = tmp_path / 'config.json'
    path.write_text('{}')
    monkeypatch.setenv('HIPPOCAMPUS_CONFIG', str(path))
    return lambda **values: path.write_text(json.dumps(values))


def source(text, **extra):
    return {**item(text), 'session_id': 'fixture', 'disposition': 'File later', **extra}


def sources(count):
    return [source(f'Item {n}') for n in range(count)]


def keep(index, offset=3):
    return {'index': index, 'status': 'pending', 'reason': 'Judged: keep', 'due': day(offset)}


def filed(index):
    return {'index': index, 'rule': 'R2', 'status': 'pending', 'read_status': 'ok'}


def record(days_ago, due_offset):
    return {'first_kept': stamp(days_ago), 'due': day(due_offset), 'reason': 'Kept earlier'}


def seed(tmp_path, loop, kept):
    """The ledger row an earlier durable pass left for this item."""
    path = tmp_path / 'ledger/session-touched-paths.fixture.jsonl'
    path.parent.mkdir(exist_ok=True)
    identity = [loop[field] for field in ('session_id', 'produced_at', 'type', 'context')]
    with path.open('a') as handle:
        handle.write(json.dumps({'kind': 'session_item', 'identity': identity,
                                 'items': [{**loop, 'keep_record': kept}]}) + '\n')


def report(tmp_path):
    return json.loads((tmp_path / 'report.json').read_text())


def loops(tmp_path):
    return json.loads((tmp_path / 'handoff.json').read_text())['resume']['open_loops']


def bare(items):
    return [{key: value for key, value in loop.items() if key not in ('keep_record', 'delivered_ask')}
            for loop in items]


def settled(tmp_path):
    path = tmp_path / 'ledger/settled-identities.jsonl'
    return [json.loads(line)['identity']['text'] for line in path.read_text().splitlines()] if path.exists() else []


def assert_nothing_lost(tmp_path, carried, filed_texts=()):
    """Every unfiled item is written with its supplied fields; only filed rows have receipts."""
    spilled = json.loads((tmp_path / 'handoff.json').read_text()).get('spilled_count', 0)
    written = bare(loops(tmp_path))
    assert all(loop in carried for loop in written) and len(written) + spilled == len(carried)
    assert settled(tmp_path) == list(filed_texts)
    assert handoff.lint_file(str(tmp_path / 'handoff.json'))[0] == []
    assert report(tmp_path)['next_action'] == 'Continue fixture work'
    assert len(report(tmp_path)['unfiled']) == len(carried)


@PROVIDERS
def test_keeping_everything_over_the_limit_fails_and_writes_every_item(tmp_path, config, provider):
    config(carry_limit=2)
    result = invoke(tmp_path, provider, items=sources(3), rows=[keep(n) for n in range(3)])
    assert result.returncode == 1, result.stdout + result.stderr
    [error] = report(tmp_path)['errors']
    assert 'carry size 3' in error and 'limit 2' in error
    assert (report(tmp_path)['carry_size'], report(tmp_path)['carry_limit']) == (3, 2)
    assert_nothing_lost(tmp_path, sources(3))
    assert [loop['keep_record']['first_kept'] for loop in loops(tmp_path)] == [report(tmp_path)['started_at']] * 3


@PROVIDERS
def test_filing_down_to_the_limit_passes(tmp_path, config, provider):
    config(carry_limit=2)
    result = invoke(tmp_path, provider, items=sources(3), rows=[filed(0), keep(1), keep(2)])
    assert result.returncode == 0, result.stdout + result.stderr
    assert report(tmp_path)['filed'][0]['receipt']
    assert bare(loops(tmp_path)) == sources(3)[1:]


@PROVIDERS
def test_items_without_a_row_count_toward_the_carry(tmp_path, config, provider):
    config(carry_limit=2)
    assert invoke(tmp_path, provider, items=sources(3), rows=[keep(0)]).returncode == 1
    assert len(report(tmp_path)['carried_without_row']) == 2
    assert 'carry size 3' in str(report(tmp_path)['errors'])
    assert_nothing_lost(tmp_path, sources(3))


@PROVIDERS
def test_a_carry_limit_turned_off_fails_nothing(tmp_path, config, provider):
    config(carry_limit=False)
    result = invoke(tmp_path, provider, items=sources(3), rows=[keep(n) for n in range(3)])
    assert result.returncode == 0, result.stdout + result.stderr
    assert report(tmp_path)['errors'] == []


@PROVIDERS
def test_spilled_items_count_toward_the_carry(tmp_path, config, provider):
    config(carry_limit=2, carry_limit_mode='spill')
    result = invoke(tmp_path, provider, items=sources(3), rows=[keep(n) for n in range(3)])
    assert result.returncode == 1, result.stdout + result.stderr
    assert 'carry size 3' in str(report(tmp_path)['errors'])
    data = json.loads((tmp_path / 'handoff.json').read_text())
    assert len(data['resume']['open_loops']) == 2 and data['spilled_count'] == 1
    assert_nothing_lost(tmp_path, sources(3))


@PROVIDERS
@pytest.mark.parametrize('values', [{'carry_limit': 'many'}, {'carry_limit_mode': 'sometimes'}])
def test_an_unchecked_carry_limit_fails_the_pass(tmp_path, config, provider, values):
    config(**values)
    result = invoke(tmp_path, provider, items=sources(3), rows=[keep(n) for n in range(3)])
    assert result.returncode == 1, result.stdout + result.stderr
    assert 'carry limit not checked' in str(report(tmp_path)['errors'])
    assert_nothing_lost(tmp_path, sources(3))
    assert len(loops(tmp_path)) == 3


@PROVIDERS
@pytest.mark.parametrize('due', [None, 'soon', '2026-13-40', '20261231'])
def test_a_keep_row_without_a_date_refuses_the_set(tmp_path, provider, due):
    row = {'index': 1, 'status': 'pending', 'reason': 'Later', **({'due': due} if due else {})}
    assert invoke(tmp_path, provider, items=sources(2), rows=[filed(0), row]).returncode == 1
    assert 'filing set refused' in str(report(tmp_path)['errors'])
    assert not (tmp_path / 'store.json').exists()
    assert loops(tmp_path) == sources(2)


@PROVIDERS
@pytest.mark.parametrize('days_ago,offset,accepted', [(2, 6, False), (2, 5, True), (None, 8, False), (None, 7, True)])
def test_due_stays_inside_seven_days_of_the_first_keep(tmp_path, provider, days_ago, offset, accepted):
    [loop] = sources(1)
    earlier = record(days_ago, 1) if days_ago else None
    if earlier:
        seed(tmp_path, loop, earlier)
    result = invoke(tmp_path, provider, items=[loop], rows=[keep(0, offset)])
    assert result.returncode == (0 if accepted else 1), result.stdout + result.stderr
    if not accepted:
        assert 'filing set refused' in str(report(tmp_path)['errors'])
        assert loops(tmp_path)[0].get('keep_record') == earlier
        return
    [kept] = report(tmp_path)['kept']
    assert kept['due'] == day(offset)
    assert kept['first_kept'] == (earlier['first_kept'] if earlier else report(tmp_path)['started_at'])


def overdue_entry(tmp_path, result, *named):
    """The one overdue error, printed on stderr, with a line for each (text, date) and their count."""
    [entry] = [error for error in report(tmp_path)['errors'] if 'overdue' in error]
    assert result.returncode == 1 and entry in result.stderr, result.stderr
    rest = entry
    for text, date in named:
        [line] = [line for line in entry.splitlines() if text in line]
        assert date in line
        rest = rest.replace(text, '').replace(date, '')
    assert str(len(report(tmp_path)['overdue'])) in rest and len(report(tmp_path)['overdue']) == len(named)
    return entry


@PROVIDERS
def test_an_overdue_keep_fails_and_stays_carried(tmp_path, provider):
    result = invoke(tmp_path, provider, items=sources(1), rows=[keep(0, -1)])
    overdue_entry(tmp_path, result, ('Item 0', day(-1)))
    [overdue] = report(tmp_path)['overdue']
    assert overdue['due'] == day(-1) and overdue['text'] == 'Item 0'
    assert overdue['first_kept'] == report(tmp_path)['started_at']
    assert not (tmp_path / 'store.json').exists()
    assert_nothing_lost(tmp_path, sources(1))


@PROVIDERS
def test_every_overdue_item_is_named(tmp_path, provider):
    result = invoke(tmp_path, provider, items=sources(2), rows=[keep(0, -1), keep(1, -1)])
    overdue_entry(tmp_path, result, ('Item 0', day(-1)), ('Item 1', day(-1)))


@PROVIDERS
def test_a_long_overdue_item_takes_one_shortened_line(tmp_path, provider):
    long = source('first words ' + 'a' * 288 + '\nsecond line ' + 'b' * 288, choices=['approve', 'decline'])
    result = invoke(tmp_path, provider, items=[long], rows=[keep(0, -1)])
    entry = overdue_entry(tmp_path, result, ('first words', day(-1)))
    assert 'second line' not in result.stderr and len(entry.splitlines()) == 2


@PROVIDERS
def test_an_overdue_item_is_named_beside_the_carry_size(tmp_path, config, provider):
    config(carry_limit=1)
    result = invoke(tmp_path, provider, items=sources(2), rows=[keep(0), keep(1, -1)])
    overdue_entry(tmp_path, result, ('Item 1', day(-1)))
    assert 'carry size 2' in result.stderr and 'carry size 2' in str(report(tmp_path)['errors'])


@PROVIDERS
def test_the_published_report_says_why_an_overdue_pass_failed(tmp_path, provider):
    script = tmp_path / 'scheduled.py'
    script.write_text("import json,sys; from pathlib import Path; "
                      "Path(__file__).with_suffix('.json').write_text(sys.stdin.read()); "
                      "print(json.dumps({'status':'saved','receipt':{'destination':'Scheduled:fixture'}}))")
    result = invoke(tmp_path, provider, items=sources(1), rows=[keep(0, -1)],
                    extra=['--scheduled-report', f'{sys.executable} {script}'])
    assert result.returncode == 1, result.stdout + result.stderr
    published = json.loads(script.with_suffix('.json').read_text())['report']
    assert 'overdue' in str(published['errors']) and len(published['overdue']) == 1


@PROVIDERS
def test_a_record_past_due_fails_without_a_row(tmp_path, provider):
    carried = sources(2)
    seed(tmp_path, carried[1], record(2, -1))
    result = invoke(tmp_path, provider, items=carried, rows=[filed(0)])
    assert 'Item 0' not in overdue_entry(tmp_path, result, ('Item 1', day(-1))) + result.stderr
    assert [row['text'] for row in report(tmp_path)['overdue']] == ['Item 1']
    assert 'carried_without_row' not in report(tmp_path)
    assert report(tmp_path)['filed'][0]['receipt']
    assert_nothing_lost(tmp_path, carried[1:], ['Item 0'])


@PROVIDERS
def test_a_due_date_of_today_is_on_time(tmp_path, provider):
    result = invoke(tmp_path, provider, items=sources(1), rows=[keep(0, 0)])
    assert result.returncode == 0 and result.stderr == '', result.stdout + result.stderr
    assert 'overdue' not in report(tmp_path)


@PROVIDERS
def test_an_overdue_keep_does_not_stop_other_rows(tmp_path, provider):
    assert invoke(tmp_path, provider, items=sources(2), rows=[filed(0), keep(1, -1)]).returncode == 1
    assert report(tmp_path)['filed'][0]['receipt']
    assert_nothing_lost(tmp_path, sources(2)[1:], ['Item 0'])


@PROVIDERS
@pytest.mark.parametrize('offset', [0, -1, None])
def test_an_item_past_its_window_cannot_be_kept_again(tmp_path, provider, offset):
    carried = sources(2)
    seed(tmp_path, carried[1], record(8, -1))
    rows = [filed(0)] + ([] if offset is None else [keep(1, offset)])
    assert invoke(tmp_path, provider, items=carried, rows=rows).returncode == 1
    assert bare(loops(tmp_path))[-1] == carried[1]
    if offset == 0:  # Due today is past the window's end, yesterday.
        assert 'filing set refused' in str(report(tmp_path)['errors'])
    else:
        assert [row['text'] for row in report(tmp_path)['overdue']] == ['Item 1']


@PROVIDERS
def test_a_wait_on_another_person_is_outside_the_window(tmp_path, config, provider):
    wait = source('Wait', status='waiting', anchor={'ask': 'ask:17'})
    seed(tmp_path, wait, record(30, -20))
    result = invoke(tmp_path, provider, items=[wait], rows=[keep(0, 20)])
    assert result.returncode == 0, result.stdout + result.stderr
    config(carry_limit=1)
    result = invoke(tmp_path, provider, items=[wait, source('Other')], rows=[keep(0, -1), keep(1)])
    assert result.returncode == 1
    assert 'overdue' not in report(tmp_path) and 'carry size 2' in str(report(tmp_path)['errors'])
    assert 'overdue' not in result.stderr + str(report(tmp_path)['errors'])


@PROVIDERS
def test_a_wait_with_a_terminal_disposition_is_kept_like_any_wait(tmp_path, provider):
    wait = source('Wait', status='waiting', disposition='filed: ask 42', anchor={'ask': 'ask:17'})
    result = invoke(tmp_path, provider, items=[wait], rows=[keep(0, 20)])
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'overdue' not in report(tmp_path)
    assert bare(loops(tmp_path)) == [wait] and settled(tmp_path) == []


@PROVIDERS
def test_a_wait_with_a_terminal_disposition_is_never_overdue(tmp_path, provider):
    carried = [source('Wait', status='waiting', disposition='filed', anchor={'ask': 'ask:17'}), source('Other')]
    seed(tmp_path, carried[0], record(2, -1))
    invoke(tmp_path, provider, items=carried, rows=[filed(1)])
    assert 'overdue' not in report(tmp_path)
    assert bare(loops(tmp_path)) == carried[:1] and settled(tmp_path) == ['Other']


@PROVIDERS
def test_an_ended_wait_does_not_keep_its_later_due_date(tmp_path, provider):
    carried = sources(2)
    kept = record(30, 20)
    seed(tmp_path, carried[1], kept)
    result = invoke(tmp_path, provider, items=carried, rows=[filed(0)])
    overdue_entry(tmp_path, result, ('Item 1', kept['first_kept'][:10]))
    assert day(20) not in result.stderr + str(report(tmp_path)['errors'])
    [overdue] = report(tmp_path)['overdue']
    assert (overdue['text'], overdue['due']) == ('Item 1', day(20))


def test_a_keep_record_does_not_make_the_same_ask_new():
    [loop] = sources(1)
    loop = {**loop, 'choices': ['approve', 'decline']}
    writer_ask = {'text': 'Where does this go?', 'choices': ['here', 'there']}

    def settle(item):
        return checklist.settle_writer_ask({'writer_ask': writer_ask}, item, {'session_id': 'fixture'})

    asked = settle(loop)['ask']
    kept = {**loop, 'writer_ask': asked, 'keep_record': record(1, 2)}
    assert settle(kept)['ask_raised'] is False
    data = {'filing': {'items': [{'item': loop, 'binding': 'ask'}]},
            'resume': {'open_loops': [{**loop, 'keep_record': record(1, 2)}]}}
    assert len(checklist.report_asks(data, [])) == 1


def test_a_keep_date_written_during_catch_up_is_not_a_content_change(tmp_path):
    [loop] = sources(1)
    path = tmp_path / 'handoffs/fixture.json'
    path.parent.mkdir()

    def listed(kept):
        path.write_text(json.dumps({'written_at': stamp(1), 'subject': {'session_id': 'fixture'},
                                    'resume': {'open_loops': [{**loop, 'keep_record': kept}]}}))
        items, _, _, errors, loop_errors, _ = filing_catchup.inventory(path.parent, stamp(-1), {})
        assert (errors, loop_errors) == ([], [])
        [row] = items.values()
        return row['item']

    assert listed(record(1, 2)) == listed(record(1, 3))


def carried_record(tmp_path, session):
    data = json.loads((tmp_path / f'{session}.json').read_text())
    [loop] = data['resume']['open_loops']
    return loop['keep_record']


def session_command(tmp_path, provider, env, *args, payload=None, session='fixture'):
    """One shipped script run as the named session."""
    result = subprocess.run([sys.executable, str(ROOT / args[0]), *map(str, args[1:])], text=True,
                            input=json.dumps(payload), capture_output=True, cwd=tmp_path,
                            env={**env, 'CLAUDE_SESSION_ID': session,
                                 'CODEX_THREAD_ID': session if provider == 'codex' else ''})
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def session_env(tmp_path, provider):
    return {**os.environ, 'HIPPOCAMPUS_HARNESS': provider, 'CLAUDE_CODE_ENTRYPOINT': 'cli',
            'HANDOFF_PATH': str(tmp_path / 'handoff.json'), 'HANDOFF_LEDGER_DIR': str(tmp_path / 'ledger')}


def codex_transcript(tmp_path):
    path = tmp_path / 'codex-home/sessions/fixture.jsonl'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'type': 'session_meta', 'payload': {'id': 'fixture', 'source': 'cli'}}) + '\n')
    return path


@PROVIDERS
def test_the_keep_record_survives_every_later_write_and_pickup(tmp_path, provider):
    [loop] = sources(1)
    earlier = record(2, 1)
    seed(tmp_path, loop, earlier)
    assert invoke(tmp_path, provider, items=[loop], rows=[keep(0)]).returncode == 0
    expected = {**earlier, 'due': day(3), 'reason': 'Judged: keep'}

    def carried():
        [written] = loops(tmp_path)
        assert written['keep_record'] == expected

    carried()
    assert invoke(tmp_path, provider, durable=False, items=[]).returncode == 0
    carried()

    transcript = codex_transcript(tmp_path)
    env = session_env(tmp_path, provider)

    def command(*args, payload=None, session='fixture'):
        return session_command(tmp_path, provider, env, *args, payload=payload, session=session)

    command('scripts/lib/handoff.py', 'pre-compact',
            payload={'session_id': 'fixture', 'cwd': str(tmp_path), 'transcript_path': str(transcript)})
    carried()
    # A copy re-supplied without the record, or with a later first keep, never resets the clock.
    for copy in (loop, {**loop, 'keep_record': record(0, 6)}):
        assert invoke(tmp_path, provider, durable=False, items=[copy]).returncode == 0
        carried()

    def listed(path, session):
        [row] = json.loads(command('scripts/lib/handoff.py', 'carried-items', '--path', path,
                                   '--session-id', session, session=session))
        assert row['item']['keep_record'] == expected

    listed(tmp_path / 'handoff.json', 'fixture')
    env.pop('HANDOFF_PATH')
    env['HANDOFF_STATE_DIR'] = str(tmp_path / 'state')
    command('skills/pickup/scripts/pickup.py', '--handoff', tmp_path / 'handoff.json', session='next')
    payload = {'resume': {'headline': 'Next', 'next_action': 'Continue', 'session_summary': 'Resumed the work.',
                          'open_loops': []}, 'decision_capture': {'found': 0, 'reason': 'Fixture'}}
    env['HANDOFF_PATH'] = str(tmp_path / 'next.json')

    def successor(offset, code):
        (tmp_path / 'rows.json').write_text(json.dumps([keep(0, offset)]))
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/lib/handoff.py'), 'checkpoint', '--cwd',
            str(tmp_path), '--session-id', 'next', '--durable', '--user-profile', str(tmp_path / 'profile.json'),
            '--filing', str(tmp_path / 'rows.json'), '--report', str(tmp_path / 'report.json')],
            input=json.dumps(payload), text=True, capture_output=True, cwd=tmp_path,
            env={**env, 'CLAUDE_SESSION_ID': 'next', 'CODEX_THREAD_ID': 'next' if provider == 'codex' else ''})
        assert result.returncode == code, result.stdout + result.stderr

    command('scripts/lib/handoff.py', 'checkpoint', '--cwd', tmp_path, '--session-id', 'next',
            payload=payload, session='next')
    assert carried_record(tmp_path, 'next') == expected
    listed(tmp_path / 'next.json', 'next')
    successor(6, 1)
    assert 'filing set refused' in str(report(tmp_path)['errors'])
    successor(5, 0)
    assert carried_record(tmp_path, 'next')['first_kept'] == earlier['first_kept']


@PROVIDERS
def test_an_item_without_an_identity_keeps_its_record_on_the_written_copy(tmp_path, provider):
    loop = {'context': 'Inherited without identity', 'disposition': 'File later'}
    result = invoke(tmp_path, provider, items=[], loops=[loop], rows=[keep(0)])
    assert result.returncode == 0, result.stdout + result.stderr
    [written] = loops(tmp_path)
    assert written['keep_record']['due'] == day(3)
    assert report(tmp_path)['kept'][0]['first_kept'] == written['keep_record']['first_kept']


@PROVIDERS
def test_a_kept_artifact_keeps_its_record_on_the_written_copy(tmp_path, provider):
    artifact = source('Published page', type='artifact', location='https://example.org/page', disposition='keep')
    ledger = tmp_path / 'ledger/session-touched-paths.fixture.jsonl'
    ledger.parent.mkdir()
    ledger.write_text(json.dumps({'kind': 'artifact', 'status': 'pending', **artifact}) + '\n')
    result = invoke(tmp_path, provider, items=[], loops=[artifact], rows=[keep(0)])
    assert result.returncode == 0, result.stdout + result.stderr
    kept = loops(tmp_path)[0]
    assert invoke(tmp_path, provider, durable=False, items=[], loops=[kept]).returncode == 0
    assert loops(tmp_path)[0]['keep_record'] == kept['keep_record']


def test_a_keep_record_does_not_make_a_kept_item_look_missing_or_changed():
    [loop] = sources(1)
    written = {**loop, 'keep_record': record(1, 2)}
    plan = checklist.compose([{'name': 'fixture'}])
    data = {'resume': {'open_loops': [written], 'next_action': 'Continue'},
            'filing': {'items': [{'index': 0, 'status': 'pending', 'reason': 'Keep', 'item': loop, 'binding': None}]}}
    failures, warnings = checklist.filing_check(plan, data)
    assert failures == [] and any('explicitly kept' in warning for warning in warnings)


# A kept item whose ask has been delivered is waiting on the user (hippocampus#625).

# Each delivery route that leaves an item carried.
ROUTES = pytest.mark.parametrize('route', ['knowledge-R3', 'knowledge-R4', 'lesson-R3', 'lesson-R4', 'unattended'])


def handoff_route(tmp_path, monkeypatch, route):
    """The item and ask row for one delivery route; an unattended pass raises its own ask."""
    if route == 'unattended':
        state = tmp_path / 'checklist-state'
        state.mkdir()
        (state / 'fixture.unattended-wrap').write_text('')
        monkeypatch.setenv('CHECKLIST_STATE_DIR', str(state))
        loop = source('Approved fixture proposal', type='decision', entry='record', author='Fixture user',
                      author_role='user', location='fixture conversation',
                      decision_record={'title': 'Fixture decision', 'scope': {'area': 'fixture'},
                                       'text': 'Full proposal', 'options': [], 'why': 'Fixture reason'})
        return loop, {'index': 0, 'rule': 'R7', 'status': 'pending', 'answer': 'approve',
                      'approval_source': 'Fixture user response'}
    kind, rule = route.split('-')
    loop = source('Pending native capture', type=kind, choices=['approve', 'defer'])
    row = {'index': 0, 'rule': rule, 'status': 'pending', 'ask_delivery': 'requested'}
    return loop, {**row, **({'destination': 'ask'} if rule == 'R4' else {})}


def asking(binding):
    return {**owned_ask_profile(binding), 'record_writes': {'decisions': binding, 'tickets': binding}}


def asked(tmp_path):
    path = tmp_path / 'store.json'
    return [row for row in json.loads(path.read_text()) if row['destination'].startswith('asks:')] \
        if path.exists() else []


def pass_with(tmp_path, provider, loop, rows, others=(), **kwargs):
    return invoke(tmp_path, provider, items=[loop, *others], rows=rows,
                  profile=kwargs.pop('profile', asking), **kwargs)


def handed_loop(tmp_path):
    return next(loop for loop in loops(tmp_path) if 'delivered_ask' in loop)


def passes(result, tmp_path, code=0):
    assert result.returncode == code, result.stdout + result.stderr
    assert 'overdue' not in report(tmp_path)
    assert 'retained item missing from handoff' not in str(report(tmp_path))


@PROVIDERS
@ROUTES
def test_an_item_handed_to_the_user_is_never_overdue(tmp_path, monkeypatch, provider, route):
    loop, row = handoff_route(tmp_path, monkeypatch, route)
    seed(tmp_path, loop, record(10, -3))

    passes(pass_with(tmp_path, provider, loop, [row]), tmp_path)
    [entry] = report(tmp_path)['items']
    assert entry['ask_status'] == 'filed'
    receipt = entry['ask_receipt' if route == 'unattended' else 'receipt']
    assert receipt['owner_agent'] == 'fixture-owner'
    [written] = loops(tmp_path)
    assert bare([written]) == [loop]
    assert written['delivered_ask'] == receipt['destination']
    assert len(asked(tmp_path)) == 1

    # Any keep date, or no row at all, is accepted on the later passes.
    for offset in (20, -1):
        passes(pass_with(tmp_path, provider, loop, [keep(0, offset)]), tmp_path)
    other = source('Other', type='progress')
    passes(pass_with(tmp_path, provider, loop, [{**filed(1)}], others=[other]), tmp_path)
    assert [item['text'] for item in report(tmp_path)['carried_without_row']] == [loop['context']]

    # The same ask row again raises no second ask.
    passes(pass_with(tmp_path, provider, loop, [row]), tmp_path)
    assert handed_loop(tmp_path)['delivered_ask'] == receipt['destination']
    assert len(asked(tmp_path)) == 1


@PROVIDERS
def test_an_item_handed_before_it_was_kept_is_outside_the_window(tmp_path, monkeypatch, provider):
    loop, row = handoff_route(tmp_path, monkeypatch, 'knowledge-R3')
    passes(pass_with(tmp_path, provider, loop, [row]), tmp_path)
    assert 'keep_record' not in loops(tmp_path)[0]
    for offset in (20, -1):
        passes(pass_with(tmp_path, provider, loop, [keep(0, offset)]), tmp_path)
        assert loops(tmp_path)[0]['keep_record']['due'] == day(offset)


@PROVIDERS
@pytest.mark.parametrize('kind', ['knowledge', 'lesson'])
@pytest.mark.parametrize('problem', ['no-receipt', 'wrong-identity', 'wrong-owner', 'no-owner', 'failed',
                                     'plain-pending'])
def test_an_unacknowledged_delivery_records_nothing(tmp_path, provider, kind, problem):
    loop = source('Unacknowledged native ask', type=kind, choices=['approve', 'defer'])
    seed(tmp_path, loop, record(10, -3))
    row = dict(index=0, rule='R3', status='pending', ask_delivery='requested')
    if problem in ('no-receipt', 'wrong-identity'):
        row.update(status='filed', destination='asks:claimed')
        if problem == 'wrong-identity':
            row['receipt'] = dict(destination='asks:claimed', owner_agent='fixture-owner',
                                  identity=dict(session_id='other', produced_at=loop['produced_at'],
                                                text=loop['context']))
    if problem == 'plain-pending':
        row.pop('ask_delivery')
        row.update(ask_status='filed', reason='Waiting')

    def profile(binding):
        result = owned_ask_profile(binding)
        if problem == 'no-owner':
            result['ask'].pop('owner_agent')
        if problem == 'wrong-owner':
            script = tmp_path / 'store.py'
            script.write_text(script.read_text().replace("r['item'].get('owner_agent')", "'unrelated'"))
        return result

    result = pass_with(tmp_path, provider, loop, [row], profile=profile,
                       mode='failed' if problem == 'failed' else 'ok')
    assert result.returncode == 1, result.stdout + result.stderr
    assert [item['text'] for item in report(tmp_path)['overdue']] == [loop['context']]
    assert 'delivered_ask' not in loops(tmp_path)[0]


@PROVIDERS
def test_a_failed_redelivery_leaves_the_earlier_delivery(tmp_path, monkeypatch, provider):
    loop, row = handoff_route(tmp_path, monkeypatch, 'knowledge-R3')
    seed(tmp_path, loop, record(10, -3))
    passes(pass_with(tmp_path, provider, loop, [row]), tmp_path)
    earlier = loops(tmp_path)[0]['delivered_ask']
    passes(pass_with(tmp_path, provider, loop, [row], mode='badlookup'), tmp_path, code=1)
    assert report(tmp_path)['items'][0]['status'] == 'failed'
    assert loops(tmp_path)[0]['delivered_ask'] == earlier


@PROVIDERS
def test_a_validated_filed_row_records_the_delivery(tmp_path, provider):
    loop = source('Already asked', type='knowledge', choices=['approve', 'defer'])
    seed(tmp_path, loop, record(10, -3))
    receipt = {'owner_agent': 'fixture-owner', 'destination': 'asks:earlier',
               'identity': {'session_id': loop['session_id'], 'produced_at': loop['produced_at'],
                            'text': loop['context']}}
    row = {'index': 0, 'rule': 'R3', 'status': 'filed', 'destination': 'asks:earlier', 'receipt': receipt}
    passes(pass_with(tmp_path, provider, loop, [row]), tmp_path)
    assert loops(tmp_path)[0]['delivered_ask'] == 'asks:earlier'


@PROVIDERS
def test_a_delivered_writer_question_is_not_overdue(tmp_path, provider):
    loop = source('Approved fixture proposal', type='decision', entry='record', author='Fixture user',
                  author_role='user', location='fixture conversation',
                  decision_record={'title': 'Fixture decision', 'scope': {'area': 'unplaced'},
                                   'text': 'Full proposal', 'options': [], 'why': 'Fixture reason'})
    seed(tmp_path, loop, record(10, -3))

    def profile(binding):
        asks = store(tmp_path, 'ok', 'asks')
        script = tmp_path / 'asks.py'
        script.write_text(script.read_text().replace(
            "data.append(receipt);", "receipt['owner_agent'] = r['item'].get('owner_agent'); data.append(receipt);"))
        return {'name': 'fixture', 'record_writes': {'decisions': binding},
                'ask': {'command': shlex.join(asks['command']), 'owner_agent': 'fixture-owner'}}

    row = {'index': 0, 'rule': 'R7', 'status': 'pending', 'answer': 'approve',
           'approval_source': 'Fixture user response'}
    passes(pass_with(tmp_path, provider, loop, [row], profile=profile, mode='ask'), tmp_path, code=1)
    [entry] = report(tmp_path)['items']
    assert (entry['status'], entry['ask_status']) == ('pending', 'filed')
    assert loops(tmp_path)[0]['delivered_ask'] == entry['ask_receipt']['destination']


@PROVIDERS
def test_a_handed_item_counts_toward_the_carry(tmp_path, config, monkeypatch, provider):
    loop, row = handoff_route(tmp_path, monkeypatch, 'knowledge-R3')
    seed(tmp_path, loop, record(10, -3))
    config(carry_limit=1)
    result = pass_with(tmp_path, provider, loop, [row, keep(1)], others=[source('Other', type='progress')])
    passes(result, tmp_path, code=1)
    assert 'carry size 2' in str(report(tmp_path)['errors'])


@PROVIDERS
@pytest.mark.parametrize('end', ['filed', 'dropped'])
def test_a_settled_item_takes_its_delivered_ask_and_no_write_sees_it(tmp_path, monkeypatch, provider, end):
    loop, row = handoff_route(tmp_path, monkeypatch, 'knowledge-R3')
    passes(pass_with(tmp_path, provider, loop, [row]), tmp_path)
    if end == 'filed':
        settle = {'index': 0, 'rule': 'R2', 'status': 'pending', 'read_status': 'ok'}
    else:
        settle = {'index': 0, 'rule': 'R6', 'status': 'dropped', 'reason': 'No longer wanted'}

    def profile(binding):
        # The record write has its own store, so its lookup never finds the ask's receipt.
        return {**owned_ask_profile(binding), 'record_writes': {'tickets': store(tmp_path, 'ok', 'tickets')}}

    passes(pass_with(tmp_path, provider, loop, [settle], profile=profile), tmp_path)

    assert loops(tmp_path) == [] and settled(tmp_path) == [loop['context']]
    listed = session_command(tmp_path, provider, session_env(tmp_path, provider), 'scripts/lib/handoff.py',
                             'carried-items', '--path', tmp_path / 'handoff.json', '--session-id', 'fixture')
    assert json.loads(listed) == []
    writes = requests(tmp_path, 'tickets')
    assert [call['operation'] for call in writes] == (['lookup', 'write'] if end == 'filed' else [])
    assert all(call['item'] == loop and 'delivered_ask' not in json.dumps(call) for call in writes)


@PROVIDERS
def test_the_delivered_ask_survives_every_later_write_and_pickup(tmp_path, monkeypatch, provider):
    loop, row = handoff_route(tmp_path, monkeypatch, 'knowledge-R3')
    passes(pass_with(tmp_path, provider, loop, [row]), tmp_path)
    destination = loops(tmp_path)[0]['delivered_ask']
    env = session_env(tmp_path, provider)

    def command(*args, payload=None, session='fixture'):
        return session_command(tmp_path, provider, env, *args, payload=payload, session=session)

    def listed(path='handoff.json', session='fixture'):
        [entry] = json.loads(command('scripts/lib/handoff.py', 'carried-items', '--path', tmp_path / path,
                                     '--session-id', session, session=session))
        assert entry['item']['delivered_ask'] == destination

    assert invoke(tmp_path, provider, durable=False, items=[]).returncode == 0
    listed()
    transcript = codex_transcript(tmp_path)
    command('scripts/lib/handoff.py', 'pre-compact',
            payload={'session_id': 'fixture', 'cwd': str(tmp_path), 'transcript_path': str(transcript)})
    listed()
    (tmp_path / 'handoff.json').unlink()
    command('scripts/lib/handoff.py', 'guard-decide', payload={'session_id': 'fixture', 'cwd': str(tmp_path)})
    assert json.loads((tmp_path / 'handoff.json').read_text())['skeleton'] is True
    listed()
    assert invoke(tmp_path, provider, durable=False, items=[loop]).returncode == 0
    listed()

    env.pop('HANDOFF_PATH')
    env['HANDOFF_STATE_DIR'] = str(tmp_path / 'state')
    command('skills/pickup/scripts/pickup.py', '--handoff', tmp_path / 'handoff.json', session='next')
    env['HANDOFF_PATH'] = str(tmp_path / 'next.json')
    other = source('Filed by the successor', type='progress', session_id='next')
    payload = {'resume': {'headline': 'Next', 'next_action': 'Continue', 'session_summary': 'Resumed the work.',
                          'open_loops': []}, 'session_items': [other]}
    command('scripts/lib/handoff.py', 'checkpoint', '--cwd', tmp_path, '--session-id', 'next',
            payload=payload, session='next')
    listed_items = json.loads(command('scripts/lib/handoff.py', 'carried-items', '--path', tmp_path / 'next.json',
                                      '--session-id', 'next', session='next'))
    assert [entry['item'].get('delivered_ask') for entry in listed_items
            if entry['item']['context'] == loop['context']] == [destination]

    ledger = tmp_path / 'ledger/session-touched-paths.next.jsonl'
    with ledger.open('a') as handle:
        handle.write(json.dumps({'kind': 'session_item', 'identity': [loop[field] for field in
            ('session_id', 'produced_at', 'type', 'context')],
            'items': [{**loop, 'keep_record': record(10, -3)}]}) + '\n')
    carried = [entry['item']['context'] for entry in listed_items]
    (tmp_path / 'rows.json').write_text(json.dumps([filed(carried.index(other['context']))]))
    command('scripts/lib/handoff.py', 'checkpoint', '--cwd', tmp_path, '--session-id', 'next', '--durable',
            '--user-profile', tmp_path / 'profile.json', '--filing', tmp_path / 'rows.json',
            '--report', tmp_path / 'report.json',
            payload={**payload, 'decision_capture': {'found': 0, 'reason': 'Fixture'}}, session='next')
    assert 'overdue' not in report(tmp_path) and report(tmp_path)['filed'][0]['receipt']
    assert [item['text'] for item in report(tmp_path)['carried_without_row']] == [loop['context']]
    listed('next.json', 'next')


@PROVIDERS
def test_a_copied_delivered_ask_does_not_exempt_a_rewritten_item(tmp_path, monkeypatch, provider):
    loop, row = handoff_route(tmp_path, monkeypatch, 'knowledge-R3')
    passes(pass_with(tmp_path, provider, loop, [row]), tmp_path)
    [written] = loops(tmp_path)

    # A new text is a new identity, which no ask was delivered for.
    rewritten = {**written, 'context': 'Rewritten after the delivery'}
    result = invoke(tmp_path, provider, items=[rewritten], rows=[keep(0, -1)])
    assert result.returncode == 1, result.stdout + result.stderr
    assert [item['text'] for item in report(tmp_path)['overdue']] == [rewritten['context']]
    assert {item['context']: item.get('delivered_ask') for item in loops(tmp_path)} == {
        loop['context']: written['delivered_ask'], rewritten['context']: None}


@PROVIDERS
@pytest.mark.parametrize('identified', [True, False])
def test_a_hand_written_delivered_ask_is_dropped(tmp_path, provider, identified):
    loop = (source('Never delivered', type='knowledge') if identified
            else {'context': 'Never delivered', 'disposition': 'File later'})
    supplied = {**loop, 'delivered_ask': 'requested'}
    result = invoke(tmp_path, provider, items=[], loops=[supplied], rows=[keep(0, -1)])
    assert result.returncode == 1, result.stdout + result.stderr
    assert [item['text'] for item in report(tmp_path)['overdue']] == [loop['context']]
    assert 'delivered_ask' not in loops(tmp_path)[0]


@PROVIDERS
def test_an_item_without_an_identity_keeps_the_delivered_ask_of_its_written_copy(tmp_path, provider):
    loop = {'context': 'Handed without identity', 'disposition': 'File later', 'delivered_ask': 'asks:earlier'}
    (tmp_path / 'handoff.json').write_text(json.dumps({'resume': {'open_loops': [loop]}}))
    result = invoke(tmp_path, provider, durable=False, items=[], loops=[loop])
    assert result.returncode == 0, result.stdout + result.stderr
    assert loops(tmp_path)[0]['delivered_ask'] == 'asks:earlier'


@PROVIDERS
@pytest.mark.parametrize('case', ['durable', 'ordinary', 'omitted', 'destination', 'content', 'undelivered'])
def test_untyped_delivered_ask_through_pickup(tmp_path, provider, case):
    loop = source('Untyped waiting item', choices=['approve', 'defer'], keep_record=record(10, -3))
    loop.pop('type', None)
    other = source('Another item', type='progress')
    row = {'index': 0, 'rule': 'R3', 'status': 'pending', 'ask_delivery': 'requested'}
    bad = {'index': 1, 'rule': 'R5', 'status': 'pending', 'read_status': 'ok'}
    result = invoke(tmp_path, provider, items=[other], loops=[loop], rows=[row, bad], profile=asking)
    assert result.returncode == 1
    original = loops(tmp_path)[0]
    destination = original['delivered_ask']
    if case == 'undelivered':
        data = json.loads((tmp_path / 'handoff.json').read_text())
        del data['resume']['open_loops'][0]['delivered_ask']
        (tmp_path / 'handoff.json').write_text(json.dumps(data))
    env = session_env(tmp_path, provider)
    env.pop('HANDOFF_PATH')
    env['HANDOFF_STATE_DIR'] = str(tmp_path / 'state')
    session_command(tmp_path, provider, env, 'skills/pickup/scripts/pickup.py', '--handoff',
                    tmp_path / 'handoff.json', session='next')
    env['HANDOFF_PATH'] = str(tmp_path / 'next.json')
    supplied = dict(original)
    if case == 'destination':
        supplied['delivered_ask'] = 'asks:changed'
    if case == 'content':
        supplied['disposition'] = 'Changed disposition'
    next_other = source('Successor filing', type='progress', session_id='next')
    def checkpoint(session, items, durable=False):
        payload = {'resume': {'headline': 'Next', 'next_action': 'Continue', 'session_summary': 'Resumed work.',
                              'open_loops': items}, 'session_items': [next_other],
                   'decision_capture': {'found': 0, 'reason': 'Fixture'}}
        args = [sys.executable, str(ROOT / 'scripts/lib/handoff.py'), 'checkpoint', '--cwd', str(tmp_path),
                '--session-id', session]
        if durable:
            (tmp_path / 'rows.json').write_text(json.dumps([filed(1)]))
            args += ['--durable', '--user-profile', str(tmp_path / 'profile.json'), '--filing',
                     str(tmp_path / 'rows.json'), '--report', str(tmp_path / 'report.json')]
        return subprocess.run(args, input=json.dumps(payload), text=True, capture_output=True,
                              env={**env, 'CLAUDE_SESSION_ID': session,
                                   'CODEX_THREAD_ID': session if provider == 'codex' else ''})
    if case in ('ordinary', 'omitted'):
        assert checkpoint('next', [supplied] if case == 'ordinary' else []).returncode == 0
    result = checkpoint('next', [supplied], durable=True)
    written = json.loads((tmp_path / 'next.json').read_text())['resume']['open_loops'][0]
    if case in ('destination', 'content', 'undelivered'):
        assert result.returncode == 1, result.stdout + result.stderr + json.dumps(report(tmp_path))
        assert report(tmp_path)['overdue'][0]['text'] == loop['context']
        assert 'delivered_ask' not in written
        return
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'overdue' not in report(tmp_path)
    assert report(tmp_path)['carried_without_row'][0]['text'] == loop['context']
    assert written['delivered_ask'] == destination
    def listed(session):
        entries = json.loads(session_command(tmp_path, provider, env, 'scripts/lib/handoff.py', 'carried-items',
                                             '--path', env['HANDOFF_PATH'], '--session-id', session, session=session))
        assert next(e['item'] for e in entries if e['item']['context'] == loop['context'])['delivered_ask'] == destination
    listed('next')
    if case == 'ordinary':
        env.pop('HANDOFF_PATH')
        session_command(tmp_path, provider, env, 'skills/pickup/scripts/pickup.py', '--handoff',
                        tmp_path / 'next.json', session='third')
        env['HANDOFF_PATH'] = str(tmp_path / 'third.json')
        assert checkpoint('third', [written]).returncode == 0
        assert json.loads((tmp_path / 'third.json').read_text())['resume']['open_loops'][0]['delivered_ask'] == destination
        listed('third')


def test_copies_differing_only_in_the_delivered_ask_are_one_catch_up_item(tmp_path):
    [loop] = sources(1)
    store_path = tmp_path / 'handoffs'
    store_path.mkdir()
    for name, copy in [('fixture', {**loop, 'delivered_ask': 'asks:0'}), ('next', loop)]:
        (store_path / f'{name}.json').write_text(json.dumps({'written_at': stamp(1),
            'subject': {'session_id': name}, 'resume': {'open_loops': [copy]}}))
    items, _, _, errors, loop_errors, _ = filing_catchup.inventory(store_path, stamp(-1), {})
    assert (errors, loop_errors) == ([], [])
    [row] = items.values()
    assert 'delivered_ask' not in row['item']

@PROVIDERS
@pytest.mark.parametrize('kind', ['lesson', 'knowledge', 'progress', None])
@pytest.mark.parametrize('delivery', ['requested', 'filed', 'failed'])
def test_delivery_survives_a_later_filing_error(tmp_path, provider, kind, delivery):
    loop = source('Asked before failure', choices=['approve', 'defer'])
    if kind:
        loop['type'] = kind
    else:
        loop.pop('type', None)
    if kind:
        seed(tmp_path, loop, record(10, -3))
    else:
        # Untyped items have no session-item identity; their record lives on the handoff.
        loop['keep_record'] = record(10, -3)
    other = source('Bad priority', type='progress')
    row = {'index': 0, 'rule': 'R3', 'status': 'pending', 'ask_delivery': 'requested'}
    if delivery == 'filed':
        receipt = {'owner_agent': 'fixture-owner', 'destination': 'asks:earlier',
                   'identity': {'session_id': loop['session_id'], 'produced_at': loop['produced_at'],
                                'text': loop['context']}}
        row = {'index': 0, 'rule': 'R3', 'status': 'filed', 'destination': 'asks:earlier', 'receipt': receipt}
    bad = {'index': 1, 'rule': 'R5', 'status': 'pending', 'read_status': 'ok'}
    def run(rows, mode='ok'):
        if kind is None:
            return invoke(tmp_path, provider, items=[other], loops=[loops(tmp_path)[0] if (tmp_path / 'handoff.json').exists() else loop], rows=rows, profile=asking, mode=mode)
        return pass_with(tmp_path, provider, loop, rows, others=[other], mode=mode)
    result = run([row, bad], mode='failed' if delivery == 'failed' else 'ok')
    assert result.returncode == 1, result.stdout + result.stderr
    assert 'priority' in str(report(tmp_path)['errors'])
    assert bare(loops(tmp_path)) == bare([loop, other])
    assert not settled(tmp_path)
    if delivery == 'failed':
        assert 'overdue' in report(tmp_path)
        assert 'delivered_ask' not in loops(tmp_path)[0]
        return
    assert 'overdue' not in report(tmp_path)
    destination = loops(tmp_path)[0]['delivered_ask']
    assert report(tmp_path)['unfiled'][0]['delivered_ask'] == destination
    listed = session_command(tmp_path, provider, session_env(tmp_path, provider), 'scripts/lib/handoff.py',
                             'carried-items', '--path', tmp_path / 'handoff.json', '--session-id', 'fixture')
    assert json.loads(listed)[0]['item']['delivered_ask'] == destination
    assert len(asked(tmp_path)) == (delivery == 'requested')
    passes(run([filed(1)]), tmp_path)
    assert report(tmp_path)['carried_without_row'][0]['text'] == loop['context']
    passes(run([row]), tmp_path)
    assert len(asked(tmp_path)) == (delivery == 'requested')
    if kind in ('lesson', 'knowledge'):
        assert loops(tmp_path)[0]['delivered_ask'] == destination
    else:
        assert not loops(tmp_path)
