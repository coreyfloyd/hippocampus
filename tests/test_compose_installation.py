"""Installation composition uses explicit targets and commits them together."""
from pathlib import Path
import importlib.util
import json
import sys

MODULE = Path(__file__).resolve().parents[1] / 'scripts' / 'compose_installation.py'


def installation(config):
    assert MODULE.is_file(), 'generic installation composer is missing'
    spec = importlib.util.spec_from_file_location('installation_composer', MODULE)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.Installation(config)


def test_explicit_targets_preserve_user_text_and_publish_artifacts(tmp_path):
    root = tmp_path / 'knowledge'
    root.mkdir()
    (root / 'policy.md').write_text('Shared rules.\n')
    (root / 'criteria.md').write_text('Installed criteria.\n')
    practices = root / 'practices'
    practices.mkdir()
    (practices / 'a.md').write_text('Practice body.\n')
    target = tmp_path / 'instructions.md'
    target.write_text('User instructions.\n')
    config = {'knowledge_root': str(root), 'required_sources': ['policy.md'],
              'targets': [{'tool': 'codex', 'scope': 'user', 'file': str(target), 'source': 'policy.md'}],
              'artifacts': {'source': 'practices', 'manifest': str(tmp_path / 'index.json')}}
    runner = installation(config)
    completed, failures = runner.refresh()
    assert failures == []
    assert 'User instructions.' in target.read_text()
    assert 'Shared rules.' in target.read_text()
    manifest = json.loads((tmp_path / 'index.json').read_text())
    assert Path(manifest['files'][0]).read_text() == 'Practice body.\n'
    before = target.read_bytes()
    runner.refresh(check=True)
    assert target.read_bytes() == before


def test_invalid_later_source_leaves_all_targets_unchanged(tmp_path):
    root = tmp_path / 'knowledge'
    root.mkdir()
    (root / 'policy.md').write_text('New rules.\n')
    target = tmp_path / 'instructions.md'
    target.write_text('Existing instructions.\n')
    config = {'knowledge_root': str(root), 'required_sources': ['policy.md'], 'targets': [
        {'tool': 'claude', 'scope': 'user', 'file': str(target), 'source': 'policy.md'},
        {'tool': 'codex', 'scope': 'user', 'file': str(tmp_path / 'second.md'), 'source': 'absent.md'}]}
    runner = installation(config)
    import pytest
    with pytest.raises(Exception, match='absent.md'):
        runner.refresh()
    assert target.read_text() == 'Existing instructions.\n'
    assert not (tmp_path / 'second.md').exists()


def test_optional_environment_target_is_skipped_until_configured(tmp_path, monkeypatch):
    root = tmp_path / 'knowledge'
    root.mkdir()
    (root / 'policy.md').write_text('Shared rules.\n')
    target = tmp_path / 'instructions.md'
    monkeypatch.delenv('COMPOSITION_EXTRA_TARGET', raising=False)
    row = {'tool': 'codex', 'scope': 'user', 'file': str(target), 'source': 'policy.md'}
    config = {'knowledge_root': str(root), 'targets': [row, dict(row, file='${COMPOSITION_EXTRA_TARGET}', if_env='COMPOSITION_EXTRA_TARGET')]}
    installation(config).refresh()
    monkeypatch.setenv('COMPOSITION_EXTRA_TARGET', str(target))
    installation(config).refresh()
    assert 'Shared rules.' in target.read_text()


def test_reporting_failure_does_not_hide_successful_publication(tmp_path, capsys):
    root = tmp_path / 'knowledge'
    root.mkdir()
    (root / 'policy.md').write_text('Published policy.\n')
    target = tmp_path / 'instructions.md'
    runner = installation({'knowledge_root': str(root), 'targets': [
        {'tool': 'codex', 'file': str(target), 'source': 'policy.md'}]})
    def unavailable(failures, successes):
        raise RuntimeError('reporting unavailable')
    runner.report = unavailable
    assert runner.refresh_safe() is True
    assert 'Published policy.' in target.read_text()
    output = capsys.readouterr().out
    assert 'reporting unavailable' in output
    assert 'target set unchanged' not in output
