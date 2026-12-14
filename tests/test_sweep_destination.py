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
