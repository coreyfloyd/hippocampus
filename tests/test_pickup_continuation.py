"""Continuation regressions on test-owned records for both adapters."""
import json
import pytest
from test_owed_asks import (PROVIDERS, owed_item, user_profile, filing, comment, writes,
                            settlement, finish, receipts, TICKET)
from test_pickup_filing import checkpoint, pickup, run, handoff, configure


@PROVIDERS
@pytest.mark.parametrize('kind', ['decision', 'lesson', 'knowledge', 'commitment', 'progress', 'open_loop'])
def test_commitments_drop_policy(tmp_path, tool, kind):
    user_profile(tmp_path, record_read={'command': '/read'})
    item = owed_item('Retain protected work', session='A', type=kind)
    if kind == 'decision':
        from decision_fixture import complete_user_decision
        item = complete_user_decision(item) | {'author': 'user', 'location': 'fixture'}
    checkpoint(tmp_path, 'A', loops=[item], tool=tool)
    assert (tmp_path / 'A.json').exists()
    report = finish(tmp_path, 'B', pickup(tmp_path, 'B', 'A', tool),
                    {'kind': 'commitments', 'rows': [], 'settlements': [settlement(item, 'dropped', 'Obsolete')]}, tool)
    assert bool(report['resume']['open_loops']) == (kind not in ('progress', 'open_loop'))


@PROVIDERS
@pytest.mark.parametrize('remaining', ['outer; inner; tail', 'inner'])
def test_nested_text_is_rebuilt_from_remaining_items(tmp_path, tool, remaining):
    from checklist import UNFILED
    user_profile(tmp_path, record_read={'command': '/read'})
    items = [owed_item('inner', session='A'), owed_item(remaining, 2, 'A')]
    assert checkpoint(tmp_path, 'A', items, tool=tool).returncode == 0
    path = tmp_path / 'A.json'
    data = json.loads(path.read_text())
    data['resume']['next_action'] = UNFILED + '; '.join(i['context'] for i in items)
    path.write_text(json.dumps(data))
    result = finish(tmp_path, 'B', pickup(tmp_path, 'B', 'A', tool),
                    {'kind': 'commitments', 'rows': [], 'settlements': [settlement(items[0], 'done', 'record:1')]}, tool)
    assert result['resume']['next_action'] == UNFILED + items[1]['context']


@PROVIDERS
def test_missing_ask_binding_prevents_ticket_comment(tmp_path, tool):
    user_profile(tmp_path, ask=None)
    configure(tmp_path, {'pickup': {'filing': True}})
    checkpoint(tmp_path, 'A', [owed_item('Finish', session='A', anchor={'ticket': TICKET})], tool=tool)
    report = pickup(tmp_path, 'B', 'A', tool)
    assert 'inherited_to_file' not in report
    assert any('missing ask binding' in row['line'] for row in report['briefing'])
    assert not writes(tmp_path, 'tickets')


@PROVIDERS
def test_failed_ask_report_names_separate_outcome(tmp_path, tool):
    user_profile(tmp_path, ask='failed')
    result = filing(tmp_path, [owed_item('Finish', anchor={'ticket': TICKET})], [comment(owed=True)], operation='record', tool=tool)
    data = json.loads(result.stdout)
    row = data['filing']['items'][0]
    assert row['receipt']['destination'].startswith('tickets:')
    assert row['ask_status'] == 'failed'
    assert any('ask write failed' in failure for failure in data['filing']['failures'])
    user_profile(tmp_path, ask='ok')
    retry = filing(tmp_path, [row['item']], [comment(owed=True)], operation='record', tool=tool)
    assert retry.returncode == 0, retry.stderr
    assert len(writes(tmp_path, 'tickets')) == 1
    assert len(writes(tmp_path, 'asks')) == 2  # failed attempt, then one successful save



@PROVIDERS
@pytest.mark.parametrize('disposition', ['filed', 'done', 'dropped'])
def test_evidenced_untyped_loop(tmp_path, tool, disposition):
    user_profile(tmp_path, record_read={'command': '/read'})
    checkpoint(tmp_path, 'A', loops=[{'context': 'Legacy loop', 'disposition': 'File in record'}], tool=tool)
    data = handoff(tmp_path, 'A')
    evidence = {'identity': {'session_id': 'A', 'produced_at': data['written_at'],
                            'type': 'untyped_loop', 'text': 'Legacy loop'},
                'disposition': disposition, 'destination': 'record:proof'}
    report = finish(tmp_path, 'B', pickup(tmp_path, 'B', 'A', tool),
                    {'kind': 'commitments', 'rows': [], 'settlements': [evidence]}, tool)
    assert report['resume']['open_loops'] == []




@PROVIDERS
@pytest.mark.parametrize('state', ['answered', 'resolved', 'pending', 'unavailable', 'mismatched'])
def test_answered_links_stay_pruned_in_successor(tmp_path, tool, state):
    user_profile(tmp_path, record_read={'command': '/read'})
    checkpoint(tmp_path, 'A', tool=tool)
    path = tmp_path / 'A.json'
    data = handoff(tmp_path, 'A')
    link = {'ask': 'asks:1', 'ticket': TICKET}
    data['resume']['ask_links'] = [link]
    path.write_text(json.dumps(data))
    report = pickup(tmp_path, 'B', 'A', tool)
    response = {'kind': 'waiting_status', 'rows': [dict(reference='asks:1', title='Wait', state=state, link='asks:1')]}
    if state == 'mismatched':
        response['rows'][0].update(reference='other:1', state='answered')
    if state == 'unavailable':
        response = {'kind': 'error', 'reason': 'offline'}
    raw = tmp_path / 'waiting.json'
    raw.write_text(json.dumps(response))
    result = run(tmp_path, 'B', 'scripts/lib/pickup_record.py', '--waiting-status', raw, payload=report, tool=tool)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['resume'].get('ask_links', []) == ([] if state in ('answered', 'resolved') else [link])
    checkpoint(tmp_path, 'B', tool=tool)
    assert handoff(tmp_path, 'B')['resume'].get('ask_links', []) == ([] if state in ('answered', 'resolved') else [link])


@PROVIDERS
def test_candidate_next_action_uses_receipts_without_copying_chain(tmp_path, tool):
    from test_pickup_filing import settle
    from checklist import UNFILED
    user_profile(tmp_path)
    items = [owed_item('Finished', session='A'), owed_item('Remaining', 2, 'A')]
    checkpoint(tmp_path, 'A', items, tool=tool)
    data = handoff(tmp_path, 'A')
    data['resume']['next_action'] = UNFILED + '; '.join(i['context'] for i in items)
    (tmp_path / 'state').mkdir(exist_ok=True)
    (tmp_path / 'state/A.json').write_text(json.dumps(data))
    settle(tmp_path, items[:1])
    result = run(tmp_path, 'B', 'skills/pickup/scripts/pickup.py', '--handoff-candidates', tmp_path / 'state', tmp_path, tool=tool)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['candidates'][0]['next_action'] == UNFILED + 'Remaining'
    assert not (tmp_path / 'ledger/session-touched-paths.B.jsonl').exists()


@PROVIDERS
@pytest.mark.parametrize('enabled', [True, False])
def test_kept_filing_copy_survives_other_copy_settlement(tmp_path, tool, enabled):
    from test_pickup_filing import settle
    user_profile(tmp_path, owed=enabled, record_read={'command': '/read'})
    kept = owed_item('Deliberately open', session='A')
    other = owed_item('Ordinary', 2, 'A')
    checkpoint(tmp_path, 'A', [kept, other], tool=tool)
    data = handoff(tmp_path, 'A')
    data['filing'] = {'items': [{'index': 0, 'status': 'pending', 'reason': 'Deliberate continuation', 'item': kept}]}
    (tmp_path / 'A.json').write_text(json.dumps(data))
    settle(tmp_path, [kept, other])
    report = pickup(tmp_path, 'B', 'A', tool)
    assert report['resume']['open_loops'] == [kept]
    assert report['handoff']['filing']['items'][0]['item'] == kept
    checkpoint(tmp_path, 'B', tool=tool)
    assert handoff(tmp_path, 'B')['resume']['open_loops'] == [kept]
    assert pickup(tmp_path, 'C', 'B', tool)['resume']['open_loops'] == [kept]
    checkpoint(tmp_path, 'B', [dict(kept, recorded=True)], tool=tool)
    checkpoint(tmp_path, 'B', tool=tool)
    final = handoff(tmp_path, 'B')
    assert final['resume']['open_loops'] == []
    assert not final.get('filing', {}).get('items')


@PROVIDERS
@pytest.mark.parametrize('enabled', [True, False])
@pytest.mark.parametrize('kind', ['untyped', 'artifact'])
@pytest.mark.parametrize('disposition', ['done', 'filed', 'dropped'])
def test_kept_receipt_identity_chain(tmp_path, tool, enabled, kind, disposition):
    user_profile(tmp_path, owed=enabled, record_read={'command': '/read'})
    item = ({'context': 'Kept legacy', 'disposition': 'Keep open'} if kind == 'untyped'
            else owed_item('Kept artifact', session='A', type='artifact',
                           disposition='keep', location='https://example.org/artifact'))
    assert checkpoint(tmp_path, 'A', loops=[item], tool=tool).returncode == 0
    data = handoff(tmp_path, 'A')
    data['filing'] = {'items': [{'index': 0, 'status': 'pending',
                               'reason': 'Deliberate continuation', 'item': item}]}
    (tmp_path / 'A.json').write_text(json.dumps(data))
    identity = dict(session_id='A', produced_at=data['written_at'] if kind == 'untyped' else item['produced_at'],
                    type='untyped_loop' if kind == 'untyped' else 'artifact', text=item['context'])
    receipt = dict(identity=identity, disposition=disposition,
                   destination=None if disposition == 'dropped' else 'proof:1',
                   reason='Sibling complete', settled_at='2026-12-29T12:00:00Z', settled_by='X')
    (tmp_path / 'receipt').write_text(json.dumps(receipt) + '\n')
    assert run(tmp_path, 'X', 'scripts/lib/handoff.py', 'settle-identity', '--receipts', tmp_path / 'receipt', tool=tool).returncode == 0
    assert pickup(tmp_path, 'B', 'A', tool)['resume']['open_loops'] == [item]
    for session, source in [('B', 'A'), ('C', 'B'), ('D', 'C')]:
        if session != 'B':
            pickup(tmp_path, session, source, tool)
        assert checkpoint(tmp_path, session, tool=tool).returncode == 0
        loops = handoff(tmp_path, session)['resume']['open_loops']
        assert len(loops) == 1
        assert loops[0]['session_id'] == identity['session_id']
        assert loops[0]['produced_at'] == identity['produced_at']
        assert loops[0]['context'] == item['context']
    # A later explicit settlement removes the kept row as well as its loop.
    assert checkpoint(tmp_path, 'D', extra=(), tool=tool,
                      loops=[], items=[dict(loops[0], recorded=True)]).returncode == 0
    assert handoff(tmp_path, 'D')['resume']['open_loops'] == []
    assert not handoff(tmp_path, 'D').get('filing', {}).get('items')
    assert checkpoint(tmp_path, 'D', tool=tool).returncode == 0
    assert handoff(tmp_path, 'D')['resume']['open_loops'] == []


@PROVIDERS
def test_owned_progress_with_ownerless_approved_decision(tmp_path, tool):
    from test_owed_asks import owned_profile, OWNER
    from test_record_writes import store
    from decision_fixture import complete_user_decision
    path = owned_profile(tmp_path)
    profile = json.loads(path.read_text().split('\n', 1)[1].rsplit('```', 1)[0])
    profile['ask'].pop('owner_agent')
    profile['record_writes']['decisions'] = store(tmp_path, 'ok', 'decisions')
    configure(tmp_path, {'pickup': {'filing': True}}, profile)
    items = [owed_item('Owned progress', session='A', owner_agent=OWNER, anchor={'ticket': TICKET}),
             complete_user_decision(owed_item('Approved decision', 2, 'A', type='decision')) |
             {'author': 'Fixture user', 'location': 'fixture conversation'}]
    assert checkpoint(tmp_path, 'A', items, tool=tool).returncode == 0
    report = pickup(tmp_path, 'B', 'A', tool)
    assert report['inherited_to_file']['items'] == items
    rows = [comment(owed=True), dict(index=1, rule='R7', status='pending',
                                    answer='approve', approval_source='Fixture response')]
    (tmp_path / 'rows').write_text(json.dumps(rows))
    result = checkpoint(tmp_path, 'B', items, tool=tool, extra=[
        '--durable', '--user-profile', path, '--filing', tmp_path / 'rows', '--report', tmp_path / 'report'])
    assert result.returncode == 0, result.stdout + result.stderr
    assert [len(writes(tmp_path, kind)) for kind in ['tickets', 'asks', 'decisions']] == [1, 1, 1]


@PROVIDERS
@pytest.mark.parametrize('kind', ['progress', 'open_loop', 'commitment', 'lesson', 'knowledge', 'proposed'])
@pytest.mark.parametrize('owner', ['missing', None, False, 'fixture-agent'])
def test_mixed_batch_checks_only_required_ask_owners(tmp_path, tool, kind, owner):
    from test_owed_asks import owned_profile, OWNER
    path = owned_profile(tmp_path)
    profile = json.loads(path.read_text().split('\n', 1)[1].rsplit('```', 1)[0])
    profile['ask'].pop('owner_agent')
    configure(tmp_path, {'pickup': {'filing': True}}, profile)
    sibling = owed_item('Sibling', 2, 'A', type=kind)
    if kind == 'proposed':
        sibling.update(type='lesson', proposed=True, ask_text='Owner applies this change')
    if kind in ('lesson', 'knowledge'):
        sibling['choices'] = ['capture', 'decline']
    if owner != 'missing':
        sibling['owner_agent'] = owner
    items = [owed_item('Owned', session='A', owner_agent=OWNER), sibling]
    assert checkpoint(tmp_path, 'A', items, tool=tool).returncode == 0
    report = pickup(tmp_path, 'B', 'A', tool)
    assert ('inherited_to_file' in report) == (owner == OWNER)
    assert not writes(tmp_path, 'tickets')


@PROVIDERS
@pytest.mark.parametrize('kind', ['lesson', 'knowledge'])
def test_native_capture_without_ask_choices_needs_no_owner(tmp_path, tool, kind):
    user_profile(tmp_path)
    configure(tmp_path, {'pickup': {'filing': True}})
    item = owed_item('Native capture', session='A', type=kind)
    assert checkpoint(tmp_path, 'A', [item], tool=tool).returncode == 0
    assert pickup(tmp_path, 'B', 'A', tool)['inherited_to_file']['items'] == [item]


@PROVIDERS
@pytest.mark.parametrize('change', ['removed', 'changed'])
def test_pickup_preserves_original_authority_after_binding_change(tmp_path, tool, change):
    from test_owed_asks import owned_profile
    path = owned_profile(tmp_path, ask='lost')
    source = owed_item('Original authority', anchor={'ticket': TICKET})
    first = filing(tmp_path, [source], [comment(owed=True)], operation='record', tool=tool)
    assert first.returncode == 1
    [kept] = json.loads(first.stdout)['resume']['open_loops']
    original = kept['original_request']
    assert checkpoint(tmp_path, 'S', [kept], tool=tool).returncode == 0
    profile = json.loads(path.read_text().split('\n', 1)[1].rsplit('```', 1)[0])
    if change == 'removed':
        profile.pop('ask')
    else:
        profile['ask']['owner_agent'] = 'different-owner'
    configure(tmp_path, {'pickup': {'filing': True}}, profile)
    [inherited] = pickup(tmp_path, 'B', 'S', tool)['inherited_to_file']['items']
    assert inherited['original_request'] == original
    assert len(writes(tmp_path, 'asks')) == 1
