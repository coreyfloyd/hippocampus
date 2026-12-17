"""Repository-free search followed by identity-bound destination evidence."""
import json
import os
import subprocess
import sys

import pytest

from test_sweep import command, sandbox, source, act_profile, read_run  # noqa: F401


def checkout(path, remotes):
    path.mkdir()
    subprocess.run(['git', 'init', '-q', str(path)], check=True)
    for name, url in remotes.items():
        subprocess.run(['git', '-C', str(path), 'remote', 'add', name, url], check=True)
    return path


def resolve(sandbox, response=None, anchor=None, directory=None):
    loop = dict(context='Build the requested export', disposition='file work',
                session_id='original-producer', produced_at='2026-10-01T00:00:00Z')
    if anchor is not None:
        loop['anchor'] = anchor
    path = source(sandbox, directory=directory, loops=[loop])
    candidate, = json.loads(command(sandbox, 'inspect', '--scope', 'all').stdout)['candidates']
    identity = candidate['items'][0]['identity']
    rows = sandbox[0] / 'resolve.json'
    rows.write_text(json.dumps([dict(handoff=str(path), identity=identity,
        search_response=response if response is not None else '{"kind":"open_ticket_search","rows":[]}')]))
    result = command(sandbox, 'resolve-destination', '--scope', 'all', '--decisions', str(rows))
    row, = json.loads(result.stdout)
    assert row['identity'] == identity
    assert row['handoff'] == str(path)
    return row, path


@pytest.mark.parametrize('provider', ['claude', 'codex'])
@pytest.mark.parametrize('remote', ['git@github.com:example/project.git', 'https://github.com/example/project.git'])
def test_empty_search_resolves_source_and_plans_creation(sandbox, remote, provider):
    from test_record_writes import record_write
    sandbox[3].update(HIPPOCAMPUS_HARNESS=provider,
                      CLAUDE_CONFIG_DIR=str(sandbox[0] / 'claude'),
                      CODEX_THREAD_ID='driver' if provider == 'codex' else '')
    repo = checkout(sandbox[0] / 'source-repo', {'origin': remote})
    # The controlled reader receives exactly the public request, without a repository.
    reader = sandbox[0] / 'reader.py'
    reader.write_text('import json,sys\nr=json.load(sys.stdin)\n'
        'assert r == {"kind":"open_ticket_search","text":"Build the requested export"}\n'
        'print(json.dumps({"kind":"open_ticket_search","rows":[]}))\n')
    response = subprocess.run([sys.executable, str(reader)], input=json.dumps(
        dict(kind='open_ticket_search', text='Build the requested export')),
        text=True, capture_output=True, check=True).stdout
    row, _ = resolve(sandbox, response=response, directory=repo)
    assert row['repository'] == 'example/project'
    assert row['outcome'] == 'resolved'
    profile = act_profile(sandbox)
    binding, requests, _ = ticket_writer(sandbox, profile, operation='create_ticket')
    data = json.loads(profile.read_text())
    data['name'] = provider
    profile.write_text(json.dumps(data))
    row = dict(handoff=row['handoff'], identity=row['identity'], rule='R5',
               destination=row['repository'], read_status='ok',
               priority='p2', priority_reason='Requested deliverable')
    rows = sandbox[0] / 'filing.json'
    rows.write_text(json.dumps([row]))
    payload = json.loads(command(sandbox, 'run', '--scope', 'all', '--decisions', str(rows),
                                 '--user-profile', str(profile)).stdout)
    work, = [w for w in payload['work'] if w['operation'] == 'create_ticket']
    assert work['destination'] == 'example/project'
    assert work['identity'] == row['identity']
    assert work['item']['context'] == row['identity']['text']
    filed = record_write.execute(binding, work['binding'], work['item'], work,
                                context=dict(run_id=payload['run_id'], write_operation=work['operation']))
    assert filed['status'] == 'filed' and filed['destination'] == row['destination']
    sent = [json.loads(line) for line in requests.read_text().splitlines()]
    assert [r['operation'] for r in sent] == ['lookup', 'write']
    assert all(r['identity'] == row['identity'] and r['filing']['destination'] == 'example/project' for r in sent)


@pytest.mark.parametrize('anchor', [dict(project='example/project'),
    dict(ticket='example/project#12'), dict(ticket='https://github.com/example/project/issues/12')])
def test_anchor_resolves_without_source_checkout(sandbox, anchor):
    row, _ = resolve(sandbox, anchor=anchor, directory=sandbox[0] / 'gone')
    assert row['repository'] == 'example/project'


@pytest.mark.parametrize('remotes', [{}, {'origin': '/tmp/local.git'},
    {'origin': 'https://github.com/example/project with spaces'},
    {'a': 'https://github.com/example/a', 'b': 'https://github.com/example/b'}])
def test_unusable_source_becomes_explicit_uncertainty(sandbox, remotes):
    repo = checkout(sandbox[0] / 'repo', remotes)
    row, path = resolve(sandbox, directory=repo)
    assert row['outcome'] == 'unresolved'
    assert row['repository'] is None
    assert row['reason'] and len(row['choices']) >= 2
    assert path.exists()


def test_conflicting_anchor_evidence_is_not_guessed(sandbox):
    row, _ = resolve(sandbox, anchor=dict(project='example/one', ticket='example/two#1'))
    assert row['outcome'] == 'unresolved'
    assert 'conflict' in row['reason']


@pytest.mark.parametrize('response', ['not json', '{"kind":"error","reason":"unbound"}',
    '{"kind":"open_ticket_search","rows":null}', '{"kind":"commitments","rows":[]}'])
def test_unknown_read_never_resolves(sandbox, response):
    row, path = resolve(sandbox, response=response, anchor=dict(project='example/project'))
    assert row['outcome'] == 'read failed'
    assert row['repository'] is None
    assert path.exists()


@pytest.mark.parametrize('malformation', ['duplicate-fields', 'closed', 'unknown-state', 'duplicate-reference'])
def test_unusable_search_rows_never_become_creation_or_comment(sandbox, malformation):
    ticket = dict(reference='work:export-17', title='Export work', state='open', link='https://example.test/17')
    if malformation in ('closed', 'unknown-state'):
        ticket['state'] = 'closed' if malformation == 'closed' else 'unknown'
    response = json.dumps(dict(kind='open_ticket_search', rows=[ticket, ticket] if
                               malformation == 'duplicate-reference' else [ticket]))
    if malformation == 'duplicate-fields':
        response = response.replace('"kind":', '"kind":"open_ticket_search","kind":', 1)
    row, path = resolve(sandbox, response=response, anchor=dict(project='example/project'))
    assert row['outcome'] == 'read failed' and row['repository'] is None
    assert path.exists()


@pytest.mark.parametrize('count', [1, 2])
def test_search_matches_remain_for_agent_judgment(sandbox, count):
    response = json.dumps(dict(kind='open_ticket_search', rows=[dict(reference=f'example/project#{i}',
        title='Export work', state='open', link=f'https://github.com/example/project/issues/{i}')
        for i in range(1, count + 1)]))
    row, _ = resolve(sandbox, response=response)
    assert row['outcome'] == 'matches'
    assert row['repository'] is None


def test_sole_remote_and_anchor_override_unrelated_runner(sandbox):
    repo = checkout(sandbox[0] / 'repo', {'upstream': 'ssh://git@github.com/example/sole.git'})
    row, _ = resolve(sandbox, directory=repo)
    assert row['repository'] == 'example/sole'
    row, _ = resolve(sandbox, directory=repo, anchor=dict(project='other/owner'))
    assert row['repository'] == 'other/owner'


@pytest.mark.parametrize('case', ['not-offered', 'duplicate-identity', 'malformed-anchor'])
def test_resolution_keeps_structural_and_batch_refusals(sandbox, case):
    loops = [dict(context='First', disposition='file work', session_id='producer',
                  produced_at='2026-10-01T00:00:00Z')]
    if case == 'duplicate-identity':
        loops.append(dict(loops[0]))
    elif case == 'not-offered':
        loops.append(dict(loops[0], context='Second', produced_at='2026-10-02T00:00:00Z'))
        config = json.loads(sandbox[2].read_text())
        config['sweep']['batch_size'] = 1
        sandbox[2].write_text(json.dumps(config))
    else:
        loops[0]['anchor'] = 'bad structure'
    path = source(sandbox, loops=loops)
    inspected = json.loads(command(sandbox, 'inspect', '--scope', 'all').stdout)
    candidate, = inspected['candidates']
    rows = sandbox[0] / 'resolve.json'
    rows.write_text(json.dumps([dict(handoff=str(path), identity=candidate['items'][-1]['identity'],
        search_response='{"kind":"open_ticket_search","rows":[]}')]))
    result = command(sandbox, 'resolve-destination', '--scope', 'all', '--decisions', str(rows),
                     code=0 if case == 'duplicate-identity' else 1)
    if case == 'duplicate-identity':
        assert json.loads(result.stdout) == []
    else:
        assert 'offered item' in result.stderr if case == 'not-offered' else 'anchor must be an object' in result.stderr
    assert path.exists()


@pytest.mark.parametrize('bound,status', [(False, None), (True, 'failed'), (True, 'written')])
def test_unresolved_destination_uses_owned_identity_bound_ask(sandbox, bound, status):
    from test_sweep_results import complete
    row, path = resolve(sandbox, directory=sandbox[0] / 'missing')
    assert row['outcome'] == 'unresolved'
    profile = act_profile(sandbox)
    config = json.loads(profile.read_text())
    if bound:
        config['ask']['owner_agent'] = 'fixture-owner'
    else:
        config.pop('ask')
    profile.write_text(json.dumps(config))
    decision = dict(handoff=row['handoff'], identity=row['identity'], rule='R3', destination='ask',
                    reason=row['reason'], choices=row['choices'])
    decisions = sandbox[0] / 'filing.json'
    decisions.write_text(json.dumps([decision]))
    payload = json.loads(command(sandbox, 'run', '--scope', 'all', '--decisions', str(decisions),
                                 '--user-profile', str(profile)).stdout)
    run = read_run(payload['report'])
    asks = [w for w in run['work'] if w['operation'] == 'ask']
    if bound:
        ask, = asks
        assert ask['ask']['owner_agent'] == 'fixture-owner'
        assert ask['identity'] == row['identity']
        assert row['reason'] in json.dumps(ask['ask'])
        assert ask['ask']['text'] == row['identity']['text']
    else:
        assert not asks
    if status == 'written':
        results = sandbox[0] / 'owned-ask-results.json'
        results.write_text(json.dumps([dict(write_id=ask['write_id'], status='written',
            destination='ask:saved', receipt=dict(identity=row['identity'], destination='ask:saved',
                                                  owner_agent='fixture-owner'))]))
        command(sandbox, 'complete', '--run-id', run['run_id'], '--results', str(results))
    else:
        complete(sandbox, run, [status] if status else [])
    assert path.exists() == (status != 'written')


@pytest.mark.parametrize('anchor', [dict(project='/tmp/owner/repo'), dict(project='Project Name'),
    dict(ticket='file:///tmp/repo'), dict(project='group/sub/repo')])
def test_unsupported_explicit_evidence_does_not_fall_back(sandbox, anchor):
    repo = checkout(sandbox[0] / 'repo', {'origin': 'https://github.com/example/source.git'})
    row, _ = resolve(sandbox, directory=repo, anchor=anchor)
    assert row['outcome'] == 'unresolved'
    assert row['repository'] is None


def test_ask_binding_retries_lookup_same_identity(sandbox):
    from test_record_writes import record_write
    row, _ = resolve(sandbox, directory=sandbox[0] / 'missing')
    store = sandbox[0] / 'ask-store.py'
    receipt_path = sandbox[0] / 'receipt.json'
    requests = sandbox[0] / 'requests.jsonl'
    store.write_text('''import json, sys
from pathlib import Path
r=json.load(sys.stdin)
p=Path(sys.argv[1])
with Path(sys.argv[2]).open('a') as f:
    f.write(json.dumps(r)+'\\n')
if r['operation']=='lookup':
    out={'status':'found','receipt':json.loads(p.read_text())} if p.exists() else {'status':'not_found'}
else:
    receipt={'identity':r['identity'],'destination':'ask:saved','owner_agent':r['item']['owner_agent']}
    p.write_text(json.dumps(receipt))
    out={'status':'saved','receipt':receipt}
print(json.dumps(out))
''')
    binding = dict(command=[sys.executable, str(store), str(receipt_path), str(requests)])
    item = dict(session_id=row['identity']['session_id'], produced_at=row['identity']['produced_at'],
                context=row['identity']['text'], owner_agent='fixture-owner', choices=row['choices'])
    filing = dict(rule='R3', destination='ask', reason=row['reason'])
    first = record_write.execute(binding, 'asks', item, filing)
    retry = record_write.execute(binding, 'asks', item, filing)
    assert first['status'] == retry['status'] == 'filed'
    assert first['receipt'] == retry['receipt']
    sent = [json.loads(line) for line in requests.read_text().splitlines()]
    assert [r['operation'] for r in sent] == ['lookup', 'write', 'lookup']
    assert all(r['identity'] == row['identity'] for r in sent)


def test_source_root_evidence_and_conflict(sandbox):
    first = checkout(sandbox[0] / 'first', {'origin': 'https://github.com/example/first.git'})
    second = checkout(sandbox[0] / 'second', {'origin': 'https://github.com/example/second.git'})
    row, path = resolve(sandbox, directory=first)
    activity = path.stat().st_mtime
    data = json.loads(path.read_text())
    data['git']['repository_root'] = str(second)
    path.write_text(json.dumps(data))
    os.utime(path, (activity, activity))
    rows = sandbox[0] / 'resolve.json'
    result = command(sandbox, 'resolve-destination', '--scope', 'all', '--decisions', str(rows))
    row, = json.loads(result.stdout)
    assert row['outcome'] == 'unresolved'
    assert row['repository'] is None and 'conflict' in row['reason']
    data['subject']['working_directory'] = str(second)
    path.write_text(json.dumps(data))
    os.utime(path, (activity, activity))
    result = command(sandbox, 'resolve-destination', '--scope', 'all', '--decisions', str(rows))
    row, = json.loads(result.stdout)
    assert row['repository'] == 'example/second'


@pytest.mark.parametrize('reference', ['example/project#oops', 'example/project#', 'example/project#12/more'])
def test_invalid_ticket_reference_does_not_invent_repository(sandbox, reference):
    row, _ = resolve(sandbox, anchor=dict(ticket=reference))
    assert row['outcome'] == 'unresolved'


def test_unreadable_source_git_config_becomes_uncertainty(sandbox):
    repo = checkout(sandbox[0] / 'repo', {'origin': 'https://github.com/example/project.git'})
    (repo / '.git/config').write_text('[unterminated')
    row, path = resolve(sandbox, directory=repo)
    assert row['outcome'] == 'unresolved'
    assert row['repository'] is None and 'could not be read' in row['reason']
    assert path.exists()


def comment_plan(sandbox, profile, target, *, anchored=False):
    """The fixture driver selects a ticket; the engine only transports its judgment."""
    loop = dict(context='Continue the export', disposition='file work',
                session_id='original-producer', produced_at='2026-10-01T00:00:00Z')
    if anchored:
        loop['anchor'] = dict(ticket=target)
    repo = checkout(sandbox[0] / 'source-repo', {'origin': 'https://github.com/example/source.git'})
    path = source(sandbox, loops=[loop], directory=repo)
    candidate, = json.loads(command(sandbox, 'inspect', '--scope', 'all').stdout)['candidates']
    identity = candidate['items'][0]['identity']
    kind = 'ticket_status' if anchored else 'open_ticket_search'
    request = dict(kind=kind, **({'references': [target]} if anchored else {'text': loop['context']}))
    selected = dict(reference=target, title='Export work', state='open', link='https://example.test/export')
    if anchored:
        selected['latest_progress'] = 'Export remains in progress'
    reader = sandbox[0] / 'reader.py'
    reader.write_text('import json,sys\n'
        f'assert json.load(sys.stdin) == {request!r}\n'
        f'print({json.dumps(dict(kind=kind, rows=[selected]))!r})\n')
    response = subprocess.run([sys.executable, str(reader)], input=json.dumps(request),
                              capture_output=True, text=True, check=True).stdout
    validator = subprocess.run([sys.executable, 'scripts/lib/record_read.py', '--expect', kind],
                               input=response, capture_output=True, text=True)
    assert validator.returncode == 0, validator.stdout
    decision = dict(handoff=str(path), identity=identity, rule='R2', read_status='ok',
                    destination=json.loads(response)['rows'][0]['reference'])
    rows = sandbox[0] / 'comments.json'
    rows.write_text(json.dumps([decision]))
    payload = json.loads(command(sandbox, 'run', '--scope', 'all', '--decisions', str(rows),
                                 '--user-profile', str(profile)).stdout)
    return path, decision, read_run(payload['report'])


def ticket_writer(sandbox, profile, failure='none', operation='comment'):
    store = sandbox[0] / 'comment-store.py'
    requests = sandbox[0] / 'comment-requests.jsonl'
    saved = sandbox[0] / 'saved-comment.json'
    store.write_text('''import json, sys
from pathlib import Path
r = json.load(sys.stdin)
log, saved = map(Path, sys.argv[1:3])
failure = sys.argv[3]
with log.open('a') as f:
    f.write(json.dumps(r) + '\\n')
assert r['kind'] == 'tickets'
assert r['write_operation'] == sys.argv[4]
assert r['filing']['destination'] in ('work:export-17', 'other/project#23', 'example/project')
if r['operation'] == 'lookup':
    out = ({'status': 'failed', 'error': 'lookup unavailable'} if failure == 'lookup' else
           {'status': 'found', 'receipt': json.loads(saved.read_text())} if saved.exists() else
           {'status': 'not_found'})
elif failure == 'write':
    out = {'status': 'failed', 'error': 'comment rejected'}
elif failure == 'uncertain':
    out = {'status': 'unknown'}
else:
    receipt = {'identity': r['identity'], 'destination': r['filing']['destination'], 'run_id': r['run_id']}
    if failure == 'receipt':
        receipt['identity'] = {'session_id': 'wrong-producer'}
    saved.write_text(json.dumps(receipt))
    out = {'status': 'saved', 'receipt': receipt}
print(json.dumps(out))
''')
    binding = dict(command=[sys.executable, str(store), str(requests), str(saved), failure, operation])
    data = json.loads(profile.read_text())
    data['record_writes']['tickets'] = binding
    # An engine-side read would call a deliberately unusable binding.
    data['record_read'] = dict(command='/fixture-must-not-run-reader')
    profile.write_text(json.dumps(data))
    return binding, requests, saved


@pytest.mark.parametrize('provider', ['claude', 'codex'])
@pytest.mark.parametrize('anchored', [False, True])
@pytest.mark.parametrize('target', ['work:export-17', 'other/project#23'])
@pytest.mark.parametrize('status', ['written', 'already_written'])
def test_selected_comment_survives_plan_write_retry_and_completion(sandbox, provider, anchored, target, status):
    from test_record_writes import record_write
    sandbox[3].update(HIPPOCAMPUS_HARNESS=provider, CLAUDE_CONFIG_DIR=str(sandbox[0] / 'claude'),
                      CODEX_THREAD_ID='driver' if provider == 'codex' else '')
    profile = act_profile(sandbox)
    binding, requests, saved = ticket_writer(sandbox, profile)
    path, judgment, run = comment_plan(sandbox, profile, target, anchored=anchored)
    assert not requests.exists() and not saved.exists()
    work, = run['work']
    assert work['destination'] == judgment['destination'] == target
    assert work['identity'] == judgment['identity']
    assert work['item']['context'] == judgment['identity']['text']
    assert work['source_handoff'] == str(path) and work['directory'] == str(sandbox[0] / 'source-repo')
    assert work['command'] == binding['command']
    context = dict(run_id=run['run_id'], write_operation=work['operation'])
    first = record_write.execute(binding, work['binding'], work['item'], work, context=context)
    # Lost completion reply: the next attempt must find the saved comment.
    retry = record_write.execute(binding, work['binding'], work['item'], work, context=context)
    assert first['status'] == retry['status'] == 'filed'
    assert first['receipt'] == retry['receipt'] == json.loads(saved.read_text())
    assert retry['destination'] == target
    sent = [json.loads(line) for line in requests.read_text().splitlines()]
    assert [r['operation'] for r in sent] == ['lookup', 'write', 'lookup']
    assert all(r['identity'] == judgment['identity'] and r['filing']['destination'] == target for r in sent)
    results = sandbox[0] / 'comment-results.json'
    results.write_text(json.dumps([dict(write_id=work['write_id'], status=status,
        destination=retry['destination'], receipt=retry['receipt'])]))
    payload = json.loads(command(sandbox, 'complete', '--run-id', run['run_id'], '--results', str(results)).stdout)
    done = read_run(payload['report'])
    section = done['directories'][work['directory']]
    row, = section['filing_outcomes']
    assert row['outcome'] == status and not section['unfiled_items']
    assert len(section['comments_added']) == (1 if status == 'written' else 0)
    assert row['identity'] == judgment['identity'] and row['destination'] == target
    assert row['receipt'] == retry['receipt'] and not path.exists()


@pytest.mark.parametrize('failure,expected', [('lookup', 'failed'), ('write', 'failed'),
                                            ('uncertain', 'uncertain'), ('receipt', 'uncertain')])
def test_comment_write_failure_keeps_source(sandbox, failure, expected):
    from test_record_writes import record_write
    profile = act_profile(sandbox)
    binding, requests, _ = ticket_writer(sandbox, profile, failure)
    path, _, run = comment_plan(sandbox, profile, 'work:export-17')
    work, = run['work']
    filed = record_write.execute(binding, work['binding'], work['item'], work,
                                context=dict(run_id=run['run_id'], write_operation='comment'))
    assert filed['status'] == expected and filed['error']
    results = sandbox[0] / 'failed-comment.json'
    results.write_text(json.dumps([dict(write_id=work['write_id'], status=expected, error=filed['error'])]))
    payload = json.loads(command(sandbox, 'complete', '--run-id', run['run_id'], '--results', str(results)).stdout)
    section = read_run(payload['report'])['directories'][work['directory']]
    assert path.exists() and not section['comments_added'] and not section['new_tickets']
    assert section['unfiled_items'][0]['error']
    sent = [json.loads(line) for line in requests.read_text().splitlines()]
    assert [r['operation'] for r in sent] == (['lookup'] if failure == 'lookup' else ['lookup', 'write'])


@pytest.mark.parametrize('target', [None, '', '   ', 17, {'ticket': 'work:export-17'}])
def test_incomplete_comment_fails_alone_without_creation_fallback(sandbox, target):
    from test_sweep import decisions
    from test_sweep_results import complete
    path = source(sandbox, loops=[dict(context=text, disposition='file work') for text in ('Invalid', 'Valid')])
    profile = act_profile(sandbox)
    entry = dict(rule='R2', read_status='ok')
    if target is not None:
        entry['destination'] = target
    args = decisions(sandbox, [entry, dict(rule='R2', read_status='ok', destination='work:export-17')])
    payload = json.loads(command(sandbox, 'run', '--scope', 'all', *args, '--user-profile', str(profile)).stdout)
    run = read_run(payload['report'])
    work, = run['work']
    assert work['operation'] == 'comment' and work['identity']['text'] == 'Valid'
    failed, valid = run['directories'][str(sandbox[0])]['filing_outcomes']
    assert failed['outcome'] == 'failed' and 'destination' in failed['error']
    assert valid['outcome'] == 'intent'
    done = complete(sandbox, run)
    section = done['directories'][str(sandbox[0])]
    assert path.exists() and not section['new_tickets']
    assert len(section['comments_added']) == 1 and len(section['unfiled_items']) == 1


def test_unbound_comment_writer_keeps_source(sandbox):
    from test_sweep_results import complete
    profile = act_profile(sandbox)
    data = json.loads(profile.read_text())
    data['record_writes'].pop('tickets')
    profile.write_text(json.dumps(data))
    path, _, run = comment_plan(sandbox, profile, 'work:export-17')
    assert not run['work']
    done = complete(sandbox, run, [])
    section = done['directories'][str(sandbox[0] / 'source-repo')]
    assert path.exists() and section['unfiled_items'][0]['outcome'] == 'unbound'
    assert not section['comments_added'] and not section['new_tickets']


@pytest.mark.parametrize('bad', ['missing', 'identity', 'blank', 'mismatch'])
def test_unusable_comment_completion_receipt_cannot_consume_source(sandbox, bad):
    profile = act_profile(sandbox)
    path, _, run = comment_plan(sandbox, profile, 'work:export-17')
    work, = run['work']
    receipt = dict(identity=work['identity'], destination=work['destination'])
    if bad == 'identity':
        receipt['identity'] = dict(work['identity'], session_id='different-producer')
    elif bad == 'blank':
        receipt['destination'] = ' '
    elif bad == 'mismatch':
        receipt['destination'] = 'work:different'
    rows = sandbox[0] / 'bad-receipt.json'
    rows.write_text(json.dumps([dict(write_id=work['write_id'], status='written',
        destination=work['destination'], receipt=None if bad == 'missing' else receipt)]))
    result = command(sandbox, 'complete', '--run-id', run['run_id'], '--results', str(rows), code=1)
    assert 'receipt' in result.stderr and path.exists()
    retained = read_run(sandbox[0] / 'reports' / (run['run_id'] + '.md'))
    assert retained['phase'] == 'planned'
    row, = retained['directories'][work['directory']]['filing_outcomes']
    assert row['outcome'] == 'intent' and 'receipt' not in row
