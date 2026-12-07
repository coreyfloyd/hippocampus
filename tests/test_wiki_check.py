"""wiki_check.py reports the wiki's link, name, orphan, index and frontmatter structure read-only."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/wiki_check.py'
FM = '---\ntitle: page\n---\n'


def knowledge_root():
    """A complete knowledge root and the profile that names it."""
    root = Path(os.environ['XDG_DATA_HOME']) / 'knowledge'
    for folder in ('raw', 'output', 'docs', 'wiki'):
        (root / folder).mkdir(parents=True, exist_ok=True)
    for name in ('docs/log.md', 'docs/DECISIONS.md', 'wiki/hot.md'):
        (root / name).touch()
    profile = Path(os.environ['XDG_CONFIG_HOME']) / 'hippocampus/profile.md'
    profile.parent.mkdir(parents=True, exist_ok=True)
    profile.write_text('\n'.join([
        '---', 'profile_version: 4', f'knowledge_root: {root}', 'operation_log_file: docs/log.md',
        'decision_log_file: docs/DECISIONS.md', 'hot_file: wiki/hot.md',
        'wiki_followup_destination: Wiki board', 'artifact_followup_destination: Task list', '---', '']))
    return root


def page(root, rel, body='', frontmatter=FM):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(frontmatter + body, encoding='utf-8')


def run():
    return subprocess.run([sys.executable, str(SCRIPT)], text=True, capture_output=True)


def report():
    result = run()
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def snapshot(root):
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob('*')) if p.is_file()}


def test_links_are_resolved_by_path_then_basename_and_sorted_into_categories():
    root = knowledge_root()
    page(root, 'wiki/_master-index.md', '[[wiki/topic-a/_index|topic-a]]\n[[wiki/topic-b/_index|topic-b]]\n', '')
    page(root, 'wiki/topic-a/_index.md', ''.join(f'- [[{name}]]\n' for name in (
        'alpha', 'beta', 'gamma-delta', 'epsilon', 'zeta', 'topic-a/delta', 'kappa')), '')
    page(root, 'wiki/topic-a/alpha.md', '\n'.join([
        'Inline `[[in-code]]` is not a link.',
        '~~~',
        '[[fenced]]',
        '~~~',
        '| cell | [[beta\\|Beta]] |',
        'See [[Gamma Delta]] and [[old-folder/beta|old]].',
        'Source copy: [[epsilon]]. Two pages: [[delta]].',
        'Encoded: [[zeta%23Section]] and [z](zeta.md%23Other).',
        'Same page [[#Heading]]; nested [[topic-a/kappa]] and [[wiki/topic-a/beta]].',
        'Outside: [tool](file:///elsewhere/tool.md), [up](../../../outside.md), [web](https://example.com/a.md), [sp](</abs/a b.md>).',
        '![[diagram.png]] [[nowhere]]', '']))
    for name in ('beta', 'gamma-delta', 'epsilon', 'zeta', 'kappa'):
        page(root, f'wiki/topic-a/{name}.md', '[[alpha]]\n')
    page(root, 'wiki/topic-a/diagram.png', '', '')
    page(root, 'raw/epsilon.md', 'retained source copy\n')
    page(root, 'wiki/topic-a/delta.md', '[[alpha]]\n')
    page(root, 'wiki/topic-b/delta.md', '[[alpha]]\n')
    page(root, 'wiki/topic-b/_index.md', '[[wiki/topic-b/delta]]\n', '')
    before = snapshot(root)

    found = report()

    assert snapshot(root) == before
    assert found['links']['missing'] == [
        {'source': 'wiki/topic-a/alpha.md', 'line': 9, 'target': 'Gamma Delta',
         'near_miss': ['wiki/topic-a/gamma-delta.md']},
        {'source': 'wiki/topic-a/alpha.md', 'line': 14, 'target': 'nowhere', 'near_miss': []}]
    assert found['links']['stale_path'] == [
        {'source': 'wiki/topic-a/alpha.md', 'line': 9, 'target': 'old-folder/beta',
         'resolves_to': ['wiki/topic-a/beta.md']}]
    assert found['links']['ambiguous'] == [
        {'source': 'wiki/topic-a/alpha.md', 'line': 10, 'target': 'delta',
         'candidates': ['wiki/topic-a/delta.md', 'wiki/topic-b/delta.md']}]
    assert found['links']['outside_root'] == [
        {'source': 'wiki/topic-a/alpha.md', 'line': 13, 'target': 'file:///elsewhere/tool.md'},
        {'source': 'wiki/topic-a/alpha.md', 'line': 13, 'target': '../../../outside.md'},
        {'source': 'wiki/topic-a/alpha.md', 'line': 13, 'target': '/abs/a b.md'}]
    assert found['scanned']['links_in_code'] == 2
    assert found['names']['duplicate_basenames'] == [
        {'name': 'delta', 'files': ['wiki/topic-a/delta.md', 'wiki/topic-b/delta.md']}]
    assert found['orphans'] == []


def test_orphans_index_completeness_session_cache_and_frontmatter():
    root = knowledge_root()
    page(root, 'wiki/_master-index.md', '[[wiki/topic-a/_index|topic-a]]\n[[wiki/gone/_index|gone]]\n', '')
    page(root, 'wiki/topic-a/_index.md', '- [[alpha]]\n- [[hub]]\n- [[ghost]]\n', '')
    page(root, 'wiki/topic-a/alpha.md', '[[hub]]\n')
    page(root, 'wiki/topic-a/hub.md', '[[theta]] [[alpha]]\n')
    page(root, 'wiki/topic-a/theta.md', '[[alpha]]\n')
    page(root, 'wiki/topic-a/AGENTS.md', 'agent notes\n', '')
    page(root, 'wiki/topic-b/_index.md', '[[iota]]\n', '')
    page(root, 'wiki/topic-b/iota.md', 'no frontmatter\n', '')
    page(root, 'wiki/topic-b/AGENTS.md', 'agent notes\n', '')
    page(root, 'wiki/topic-c/kappa.md', '[[lonely]]\n', '---\ntitle: open\n')
    page(root, 'wiki/lonely.md', 'body\n', '---\ntitle: x\n: no key\n---\n')
    page(root, 'wiki/orphan.md', 'nobody links here\n')
    page(root, 'docs/note.md', '[[kappa]]\n')
    (root / 'wiki/hot.md').write_text('## Last updated\n' + 'word ' * 501)

    found = report()

    assert found['orphans'] == ['wiki/orphan.md']
    assert found['index'] == {
        'topics_without_index': ['topic-c'],
        'topics_missing_from_master': ['topic-b'],
        'missing_entries': [{'source': 'wiki/_master-index.md', 'line': 2, 'target': 'wiki/gone/_index',
                             'near_miss': []},
                            {'source': 'wiki/topic-a/_index.md', 'line': 3, 'target': 'ghost', 'near_miss': []}],
        'not_in_index': [{'article': 'wiki/topic-a/theta.md', 'index': 'wiki/topic-a/_index.md',
                          'reachable_via': ['wiki/topic-a/hub.md']}],
    }
    assert found['session_cache'] == {'file': 'wiki/hot.md', 'words': 504, 'cap': 500, 'over_cap': True}
    assert found['frontmatter'] == {
        'missing': ['wiki/topic-b/iota.md'],
        'unparseable': [{'file': 'wiki/lonely.md', 'reason': 'line 3 is not a key, list item or comment'},
                        {'file': 'wiki/topic-c/kappa.md', 'reason': 'no closing ---'}]}
    assert found['names']['duplicate_basenames'] == []


def test_alias_collisions_and_a_link_in_another_unicode_form_resolves():
    root = knowledge_root()
    nfd = unicodedata.normalize('NFD', 'café')
    page(root, f'wiki/{nfd}.md', '[[alpha]]\n')
    page(root, 'wiki/alpha.md', '[[' + unicodedata.normalize('NFC', 'café') + ']]\n',
         '---\naliases: [Beta, Solo]\n---\n')
    page(root, 'wiki/beta.md', '[[alpha]]\n', '---\naliases:\n  - beta-two\n---\n')
    page(root, 'wiki/gamma.md', '[[alpha]]\n', '---\naliases: [beta-two]\n---\n')

    found = report()

    assert found['links']['missing'] == []
    assert found['orphans'] == ['wiki/beta.md', 'wiki/gamma.md']
    assert found['names']['alias_collisions'] == [
        {'alias': 'beta', 'pages': ['wiki/alpha.md'], 'files': ['wiki/beta.md']},
        {'alias': 'beta-two', 'pages': ['wiki/beta.md', 'wiki/gamma.md'], 'files': []}]


def test_names_differing_only_by_unicode_form_are_reported():
    # Some file systems store only one form, so the inventory is given here, not created on disk.
    spec = importlib.util.spec_from_file_location('wiki_check', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    nfc, nfd = (unicodedata.normalize(form, 'wiki/café.md') for form in ('NFC', 'NFD'))
    assert module.normalization_collisions([nfc, nfd, 'wiki/plain.md']) == [sorted([nfc, nfd])]
    assert module.normalization_collisions([nfc, 'wiki/Café.md']) == []


def test_a_scan_with_no_articles_fails():
    knowledge_root()
    result = run()
    assert result.returncode == 1
    assert json.loads(result.stdout)['error'] == 'scanned zero wiki articles'


def test_a_link_to_a_folder_heading_is_missing_not_resolved_by_basename():
    root = knowledge_root()
    page(root, 'wiki/topic-a/alpha.md', '[[wiki/topic-a/#Heading]]\n')
    page(root, 'raw/topic-a.md', 'retained source\n')
    found = report()
    assert found['links']['stale_path'] == []
    assert found['links']['missing'] == [
        {'source': 'wiki/topic-a/alpha.md', 'line': 4, 'target': 'wiki/topic-a/#Heading', 'near_miss': []}]


def test_a_parent_path_that_does_not_resolve_inside_the_root_is_outside_it():
    root = knowledge_root()
    page(root, 'wiki/alpha.md', '[doc](../elsewhere/doc.md)\n')
    page(root, 'raw/doc.md', 'retained source\n')
    found = report()
    assert found['links']['missing'] == [] and found['links']['stale_path'] == []
    assert found['links']['outside_root'] == [{'source': 'wiki/alpha.md', 'line': 4, 'target': '../elsewhere/doc.md'}]


def test_near_miss_hints_name_only_wiki_pages():
    root = knowledge_root()
    page(root, 'wiki/alpha.md', '[[sigma-notes]]\n')
    page(root, 'wiki/sigma-notes-guide.md', '[[alpha]]\n')
    page(root, 'raw/sigma-notes-archive.md', 'retained source\n')
    found = report()
    assert found['links']['missing'] == [
        {'source': 'wiki/alpha.md', 'line': 4, 'target': 'sigma-notes', 'near_miss': ['wiki/sigma-notes-guide.md']}]
