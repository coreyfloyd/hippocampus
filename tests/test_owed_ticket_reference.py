"""GitHub writer receipts satisfy an ask writer's short ticket contract."""
import json
import re

import pytest

from test_owed_asks import (TICKET, comment, durable, filing, owned_profile, owed_item,
                            writes, sweep_run, source, handoff)
from test_sweep import sandbox  # noqa: F401
from test_sweep_results import complete
import checklist

URL = 'https://github.com/example/project/issues/7'


@pytest.mark.parametrize('reference', [URL, URL + '#issuecomment-42', TICKET, 'private',
                                      'https://example.org/work/7', 'tickets:0'])
def test_reference_and_settlement(reference, tmp_path, monkeypatch):
    expected = TICKET if reference.startswith(URL) else reference
    assert checklist.owed_ticket('R5', 'tickets', {}, reference) == expected
    assert checklist.owed_ticket('R2', 'tickets', {}, 'receipt', reference) == expected
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path))
    item = owed_item('Finish')
    checklist._add_owed_asks_line(item, tickets=[URL])
    for destination in (TICKET, URL, URL + '#issuecomment-42'):
        assert checklist.owed_ticket_destination(item, destination)


def strict_writers(tmp_path, destination):
    owned_profile(tmp_path)
    ticket = tmp_path / 'tickets.py'
    ticket.write_text(ticket.read_text().replace("r['kind'] + ':' + str(len(data))", repr(destination)))
    ask = tmp_path / 'asks.py'
    ask.write_text(ask.read_text().replace('import json, sys', 'import json, sys, re').replace(
        "    receipt =", "    assert r['item']['ticket'] == 'private' or re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+#[1-9]\\d*', r['item']['ticket'])\n    receipt ="))


@pytest.mark.parametrize('tool', ['claude', 'codex'])
@pytest.mark.parametrize('destination', [URL, URL + '#issuecomment-42'])
@pytest.mark.parametrize('rule', ['R2', 'R5'])
@pytest.mark.parametrize('operation', ['checkpoint', 'pickup-filing'])
def test_strict_writer_and_retry(tmp_path, tool, destination, rule, operation):
    strict_writers(tmp_path, destination)
    item = owed_item('Finish')
    row = dict(comment(owed=True, destination=destination), rule=rule,
               priority='p2', priority_reason='Fixture work')
    for _ in range(2):
        result = (durable(tmp_path, tool, item, row) if operation == 'checkpoint' else
                  filing(tmp_path, [item], [row], operation='record', tool=tool))
        assert result.returncode == 0, result.stdout + result.stderr
        data = handoff(tmp_path, 'S') if operation == 'checkpoint' else json.loads(result.stdout)
        assert data['resume']['open_loops'] == []
    assert len(writes(tmp_path, 'tickets')) == len(writes(tmp_path, 'asks')) == 1
    assert writes(tmp_path, 'asks')[0]['item']['ticket'] == TICKET


@pytest.mark.parametrize('tool', ['claude', 'codex'])
@pytest.mark.parametrize('destination', [URL, URL + '#issuecomment-42'])
@pytest.mark.parametrize('rule', ['R2', 'R5'])
def test_sweep_short_ticket_and_retry(sandbox, tool, destination, rule):
    sandbox[3]['HIPPOCAMPUS_HARNESS'] = tool
    path = source(sandbox, loops=[owed_item('Finish', session='source')])
    planned = sweep_run(sandbox, rule=rule, destination=destination, owed=True,
                        priority='p2', priority_reason='Fixture work')
    planned = complete(sandbox, planned)
    ask = planned['work'][1]['ask']
    assert ask['ticket'] == 'private' or re.fullmatch(
        r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+#[1-9]\d*', ask['ticket'])
    assert ask['ticket'] == TICKET
    done = complete(sandbox, planned)
    assert done['phase'] == 'completed' and not path.exists()
    retry = sweep_run(sandbox, rule=rule, destination=destination, owed=True,
                      priority='p2', priority_reason='Fixture work')
    assert not retry['work']


@pytest.mark.parametrize('rule', ['R2', 'R5'])
@pytest.mark.parametrize('destination', [URL, URL + '#issuecomment-42'])
def test_pickup_catchup_strict_writer(tmp_path, monkeypatch, rule, destination):
    import filing_catchup
    strict_writers(tmp_path, destination)
    monkeypatch.setenv('HANDOFF_LEDGER_DIR', str(tmp_path / 'ledger'))
    profile = checklist.load_profile(tmp_path / 'config/hippocampus/checklist-profile.md')
    row = {'item': owed_item('Finish'),
           'subject': {'session_id': 'S', 'working_directory': str(tmp_path)}}
    decision = dict(rule=rule, destination=destination, read_status='ok', owed=True,
                    priority='p2', priority_reason='Fixture work')
    for _ in range(2):
        filed = filing_catchup.file_item(row, decision, checklist.compose([profile]),
                                         checklist.ask_binding(profile))
        assert filed['status'] == 'filed', filed
        assert filed['ask']['ticket'] == TICKET
    assert len(writes(tmp_path, 'tickets')) == len(writes(tmp_path, 'asks')) == 1
