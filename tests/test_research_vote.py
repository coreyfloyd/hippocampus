"""Caller-controlled vote policy, accounting and profile/setup boundaries."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))


def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / f'{name}.py')
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def vote():
    assert (ROOT / 'scripts/research_vote.py').is_file(), 'missing deterministic vote helper'
    return module('research_vote')


def claim(i=1):
    return {'id': f'c{i}', 'text': f'Claim {i}', 'sources': ['https://example.org/source'],
            'reason': 'Changes the recommendation', 'decisive': True}


def settings(count=3, limit=2, policy='on-request'):
    return {'research_vote_policy': policy, 'research_vote_claim_limit': str(limit),
            'research_vote_verifier_count': str(count)}


def result(dispatch, judgment='supported', evidence=None):
    return {**dispatch, 'judgment': judgment, 'evidence': ['source: passage'] if evidence is None else evidence,
            'agent_identity': 'session-' + dispatch['verifier_id'],
            'reason': 'Independently read the source'}


@pytest.mark.parametrize('skill', ['research-topic', 'research-sources'])
def test_request_policy_and_recommendation_never_imply_authority(skill):
    api = vote()
    for fields in ({}, settings(), settings(policy='disabled')):
        for requested in (False, True):
            plan = api.plan(fields, skill, requested, [claim()], recommendation='A decisive source is disputed')
            permitted = requested and fields.get('research_vote_policy') != 'disabled'
            assert bool(plan['dispatches']) == permitted
            assert plan['voting_ran'] is False
            assert plan['recommendation'] == 'A decisive source is disputed'
            rendered = api.render(plan)
            assert plan['recommendation'] in rendered['response']
            assert plan['recommendation'] in rendered['evidence_record']
    with pytest.raises(ValueError):
        api.plan(settings(policy='automatic'), skill, True, [claim()])
    with pytest.raises(ValueError):
        api.plan({}, skill, 'true', [claim()])
    with pytest.raises(ValueError):
        api.plan({}, skill, False, [], recommendation=' ')


@pytest.mark.parametrize('skill', ['quick-research', 'dev-research', 'feature-research', 'feedback-research'])
def test_excluded_paths_have_no_vote_or_recommendation(skill):
    plan = vote().plan(settings(), skill, True, [claim()], recommendation='Check this')
    assert plan['dispatches'] == []
    assert plan['recommendation'] is None
    assert plan['status'] == 'ineligible'


def test_selection_limits_and_independent_receipts():
    api = vote()
    for limit, eligible, count in [(1, 3, 4), (5, 2, 1), (3, 3, 5)]:
        plan = api.plan(settings(count, limit), 'research-sources', True,
                        [claim(i) for i in range(eligible)])
        assert len(plan['claims']) == min(limit, eligible)
        assert len(plan['dispatches']) == min(limit, eligible) * count
        assert len({r['verifier_id'] for r in plan['dispatches']}) == len(plan['dispatches'])
        assert all(set(row) == {'claim_id', 'verifier_id'} for row in plan['dispatches'])
    for claims in ([claim(), claim()], [{**claim(), 'text': ''}], [{**claim(), 'sources': []}],
                   [claim(), {**claim(2), 'text': claim()['text']} ]):
        with pytest.raises(ValueError):
            api.plan(settings(), 'research-topic', True, claims)


@pytest.mark.parametrize('count,judgments,expected,complete', [
    (1, ['refuted'], 'removed', True),
    (3, ['refuted', 'refuted', 'supported'], 'removed', True),
    (4, ['refuted', 'refuted', 'supported', 'supported'], 'disputed', True),
    (5, ['refuted', 'refuted'], 'disputed', False),
    (5, ['refuted', 'refuted', 'refuted'], 'removed', False),
    (3, ['unverified'] * 3, 'unverified', True),
    (3, ['supported', 'unverified', 'unverified'], 'supported', True),
    (3, ['refuted', 'supported', 'unverified'], 'disputed', True),
    (3, [], 'unverified', False),
])
def test_strict_majority_and_uncertainty(count, judgments, expected, complete):
    api = vote()
    plan = api.plan(settings(count), 'research-topic', True, [claim()])
    rows = [result(d, j, [] if j == 'unverified' else None)
            for d, j in zip(plan['dispatches'], judgments)]
    record = api.tally(plan, rows)
    assert record['removal_threshold'] == count // 2 + 1
    assert record['claims'][0]['disposition'] == expected
    assert record['status'] == ('vote-complete' if complete else 'vote-incomplete')
    assert record['claims'][0]['recommendation_eligible'] == (expected == 'supported')
    assert record['results'] == rows
    assert len(record['missing_checks']) == count - len(rows)


def test_malformed_duplicate_unknown_and_failed_results_do_not_count():
    api = vote()
    plan = api.plan(settings(3), 'research-sources', True, [claim()])
    d = plan['dispatches']
    for rows in ([result(d[0], 'supported', [])], [result(d[0], 'mystery')],
                 [result(d[0]), result(d[0])], [{**result(d[0]), 'claim_id': 'unknown'}],
                 [{**d[0], 'error': 'dispatch unavailable'}], [None],
                 [result(d[0], evidence=[None])]):
        record = api.tally(plan, rows)
        assert record['status'] == 'vote-incomplete'
        assert not record['claims'][0]['recommendation_eligible']
        assert record['invalid_results']
    record = api.tally(plan, [result(d[0], 'unverified', [])])
    assert record['claims'][0]['disposition'] == 'unverified'
    assert not record['invalid_results']


def test_actual_verifier_identity_and_incomplete_response_are_required():
    api = vote()
    plan = api.plan(settings(3), 'research-sources', True, [claim()])
    rows = [result(d) for d in plan['dispatches']]
    rows[1]['agent_identity'] = rows[0]['agent_identity']
    rows[2].pop('agent_identity')
    record = api.tally(plan, rows)
    assert record['status'] == 'vote-incomplete'
    assert not record['claims'][0]['recommendation_eligible']
    assert 'vote-incomplete' in record['response']
    assert 'c1' in record['response']
    assert len(record['missing_checks']) == 3


def test_defaults_resolve_without_pinning_shipped_configuration(tmp_path):
    reader = module('validate_profile')
    effective = reader.research_vote_settings({})
    assert effective['research_vote_policy'] in ('disabled', 'on-request')
    assert all(type(effective[key]) is int and effective[key] >= 1 for key in
               ('research_vote_claim_limit', 'research_vote_verifier_count'))
    setup = module('knowledge_setup')
    profile = tmp_path / 'profile.md'
    preview = setup.plan(profile, str(tmp_path / 'knowledge'),
                         {'wiki_followup_destination': 'Queue', 'artifact_followup_destination': 'Work'})
    setup.apply(profile, preview['approval_fingerprint'], str(tmp_path / 'knowledge'),
                {'wiki_followup_destination': 'Queue', 'artifact_followup_destination': 'Work'})
    _, fields = reader.validate(profile)
    api = vote()
    planned = api.plan(fields, 'research-topic', False, [claim()])
    assert planned['dispatches'] == []
    assert all(planned[k] == v for k, v in effective.items())


def test_cli_record_preserves_evidence_dissent_and_recommendation(tmp_path):
    api = vote()
    plan = api.plan(settings(3), 'research-topic', True, [claim(), claim(2)],
                    recommendation='Conflicting evidence affects the choice')
    rows = [result(d, 'refuted' if d['claim_id'] == 'c1' else 'unverified',
                   None if d['claim_id'] == 'c1' else []) for d in plan['dispatches']]
    path = tmp_path / 'input.json'
    path.write_text(json.dumps({'plan': plan, 'results': rows}))
    run = subprocess.run([sys.executable, str(ROOT / 'scripts/research_vote.py'), 'tally', str(path)],
                         capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    record = json.loads(run.stdout)
    assert record['removed_claims'] == ['c1']
    assert record['claims'][1]['disposition'] == 'unverified'
    assert record['no_supported_recommendation']
    assert 'Claim 1' in record['evidence_record']
    assert 'source: passage' in record['evidence_record']
    assert 'vote-complete' in record['evidence_record']
    # Edited/tampered receipts cannot lower the configured denominator.
    plan['removal_threshold'] = 1
    with pytest.raises(ValueError):
        api.tally(plan, rows)


@pytest.mark.parametrize('key', ['research_vote_claim_limit', 'research_vote_verifier_count'])
def test_profile_counts_accept_positive_integers_only(key):
    reader = module('validate_profile')
    assert hasattr(reader, 'research_vote_settings'), 'missing profile vote settings'
    for number in ('1', '17', '1000000000000000000000000000000'):
        assert reader.research_vote_settings({key: number})[key] == int(number)
    for bad in ('0', '-1', '1.5', 'true', '', 'many', True, 1.5):
        with pytest.raises(ValueError):
            reader.research_vote_settings({key: bad})


def test_setup_preview_apply_and_existing_profile_validation(tmp_path):
    setup = module('knowledge_setup')
    profile = tmp_path / 'profile.md'
    root = tmp_path / 'knowledge'
    routes = {'wiki_followup_destination': 'Maintenance queue', 'artifact_followup_destination': 'Tasks queue'}
    fields = settings(count=7, limit=2, policy='disabled')
    preview = setup.plan(profile, str(root), routes, research_vote=fields)
    assert preview['ready']
    assert not profile.exists()
    setup.apply(profile, preview['approval_fingerprint'], str(root), routes, research_vote=fields)
    _, values = module('validate_profile').validate(profile)
    assert all(values[k] == v for k, v in fields.items())
    before = profile.read_bytes()
    assert setup.plan(profile)['status'] == 'complete'
    assert profile.read_bytes() == before
    with pytest.raises(ValueError):
        setup.apply(profile, preview['approval_fingerprint'], research_vote=settings())
    profile.write_text(before.decode().replace('research_vote_verifier_count: 7', 'research_vote_verifier_count: 0'))
    with pytest.raises(SystemExit):
        module('validate_profile').validate(profile)
