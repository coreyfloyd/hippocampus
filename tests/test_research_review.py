"""Approved research instruction contracts, shared by both clients."""
from pathlib import Path
import re

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / 'skills'
REVIEWED = ('research-topic', 'feature-research', 'feedback-research')
INLINE = ('quick-research', 'dev-research')


@pytest.mark.parametrize('name', REVIEWED + INLINE)
def test_search_plan_precedes_discovery(name):
    text = (SKILLS / name / 'SKILL.md').read_text()
    plan = text.index('## Search plan')
    discovery = text.index({
        'research-topic': '## Scope and source set',
        'feature-research': '## How to Research',
        'feedback-research': '## Phase 0',
        'quick-research': '## Phase 0',
        'dev-research': '## Phase 1',
    }[name])
    assert plan < discovery
    assert 'references/search-plan.md' in text[plan:discovery]


def test_plan_requires_each_blind_spot_and_coverage_receipts():
    text = (SKILLS / 'research-sources/references/search-plan.md').read_text()
    for angle in ('vendor plugin catalogs', 'past decisions', 'already installed', 'user complaints'):
        assert angle in text
    assert 'before searching' in text
    assert 'search each angle' in text
    assert 'unavailable' in text
    assert 'not applicable' in text


@pytest.mark.parametrize('name', REVIEWED)
def test_one_separate_reviewer_before_delivery(name):
    text = (SKILLS / name / 'SKILL.md').read_text()
    assert '## Adversarial review' in text
    assert 'references/adversarial-review.md' in text
    assert 'before delivery' in text


@pytest.mark.parametrize('name', INLINE)
def test_inline_skills_have_no_reviewer(name):
    text = (SKILLS / name / 'SKILL.md').read_text()
    assert 'Do not dispatch a reviewer' in text
    assert 'references/adversarial-review.md' not in text


def test_reviewer_attacks_framing_before_claims_and_records_resolution():
    text = (SKILLS / 'research-sources/references/adversarial-review.md').read_text()
    checks = re.findall(r'^\d\. \*\*(.*?)\*\*', text, re.M)
    assert checks == ['Actual question', 'Right questions', 'Search coverage', 'Past decisions', 'Decisive claims']
    for requirement in ('exactly one', 'separate agent', 'not a vote', 'Claude Code', 'Codex',
                        'findings', 'what changed', 'unresolved', 'unavailable'):
        assert requirement in text
